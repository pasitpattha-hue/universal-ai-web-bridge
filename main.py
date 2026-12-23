"""CLI entrypoint for Universal Free AI Web Bridge.

Modes:
  python main.py --setup [provider1 provider2 ... | --all]
  python main.py --run [--offscreen | --headless | --visible] [--host H] [--port P]
  python main.py --inspect <provider>
  python main.py --list
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys

import uvicorn

from api import create_app
from browser_manager import BrowserManager
from config import ProvidersConfig, Settings, load_providers_config


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


def _print_providers(providers_cfg: ProvidersConfig) -> None:
    print(
        f"{'ID':<13} {'ENABLED':<8} {'LOGIN':<7} {'ADAPTER':<9} {'GROUP':<12} {'URL'}"
    )
    print("-" * 92)
    for p in providers_cfg.providers.values():
        print(
            f"{p.id:<13} {'yes' if p.enabled else 'no':<8} "
            f"{'yes' if p.requires_login else 'no':<7} {p.adapter:<9} "
            f"{p.group:<12} {p.url}"
        )
    print()
    fallback = [p.id for p in providers_cfg.get_fallback_providers()]
    print(f"Fallback order: {' -> '.join(fallback)}")


async def _run_setup(
    settings: Settings,
    providers_cfg: ProvidersConfig,
    selected: list[str],
    open_all: bool,
) -> int:
    if open_all:
        targets = [p for p in providers_cfg.get_enabled_providers()]
    elif selected:
        targets = []
        for pid in selected:
            cfg = providers_cfg.get_provider(pid.lower())
            if cfg is None:
                print(f"[ERROR] Unknown provider: {pid}", file=sys.stderr)
                return 1
            targets.append(cfg)
    else:
        default_ids = providers_cfg.setup_defaults or list(providers_cfg.providers.keys())[:6]
        targets = [
            providers_cfg.providers[pid]
            for pid in default_ids
            if pid in providers_cfg.providers
        ]

    if not targets:
        print("[ERROR] No providers selected for setup.", file=sys.stderr)
        return 1

    print("=" * 70)
    print("Universal Free AI Web Bridge — Setup Mode (1280x800 Persistent Profile)")
    print(f"Profile folder : {settings.profile_path}")
    print(f"Opening {len(targets)} provider(s): {', '.join(p.id for p in targets)}")
    print("=" * 70)
    print("1) ล็อกอินและยืนยันตัวตน / ผ่าน Captcha ด้วยตนเองในแต่ละแท็บที่เปิดขึ้น")
    print("2) เมื่อเรียบร้อยแล้ว ให้กลับมาที่หน้าต่างนี้แล้วกด Enter เพื่อบันทึก Session และปิดเบราว์เซอร์")
    print()

    browser_mgr = BrowserManager(settings)
    await browser_mgr.start(mode="setup", enable_reaper=False)
    try:
        for p in targets:
            page = await browser_mgr.open_new_page()
            print(f"  -> Opening [{p.id}] {p.url}")
            try:
                await page.goto(p.url, wait_until="domcontentloaded", timeout=30000)
            except Exception as exc:
                print(f"     Warning: failed to load {p.url}: {exc}")

        await asyncio.to_thread(input, "\nPress Enter after finishing login to save session and exit... ")
    except (KeyboardInterrupt, EOFError):
        print("\nSaving session and closing browser...")
    finally:
        await browser_mgr.stop()

    print("Session saved to:", settings.profile_path)
    return 0


async def _run_inspect(
    settings: Settings,
    providers_cfg: ProvidersConfig,
    provider_id: str,
) -> int:
    cfg = providers_cfg.get_provider(provider_id.lower())
    if cfg is None:
        print(f"[ERROR] Unknown provider: {provider_id}", file=sys.stderr)
        print("Available providers:", ", ".join(providers_cfg.providers.keys()))
        return 1

    print("=" * 70)
    print(f"Playwright Inspector Mode — {cfg.display_name} ({cfg.id})")
    print(f"URL                 : {cfg.url}")
    print(f"input_selector      : {cfg.input_selector}")
    print(f"submit_selector     : {cfg.submit_selector}")
    print(f"response_selector   : {cfg.response_selector}")
    print(f"stop_button_selector: {cfg.stop_button_selector}")
    print(f"new_chat_selector   : {cfg.new_chat_selector}")
    print("=" * 70)
    print("ใช้ Playwright Inspector (Pick locator / Explore) เพื่อหา CSS Selector ล่าสุด")
    print("จากนั้นนำไปอัปเดตใน providers.json และกด Resume หรือปิดหน้าต่างเมื่อเสร็จ")
    print()

    browser_mgr = BrowserManager(settings)
    await browser_mgr.start(mode="visible", enable_reaper=False)
    try:
        page = await browser_mgr.open_new_page()
        page.set_default_timeout(0)
        await page.goto(cfg.url, wait_until="domcontentloaded", timeout=0)
        await page.pause()
    except Exception as exc:
        print(f"Inspector closed: {exc}")
    finally:
        await browser_mgr.stop()
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Universal Free AI Web Bridge (OpenAI-compatible local API)"
    )
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument(
        "--setup",
        nargs="*",
        metavar="PROVIDER",
        help="Open visible 1280x800 Chrome to log in and save sessions (optional provider IDs)",
    )
    mode_group.add_argument(
        "--run",
        action="store_true",
        help="Run the OpenAI-compatible FastAPI bridge server",
    )
    mode_group.add_argument(
        "--inspect",
        metavar="PROVIDER",
        help="Open Playwright Inspector on a provider to inspect/update CSS selectors",
    )
    mode_group.add_argument(
        "--list",
        action="store_true",
        help="List all configured providers and fallback order",
    )

    parser.add_argument(
        "--all",
        action="store_true",
        help="With --setup: open all enabled providers",
    )
    display_group = parser.add_mutually_exclusive_group()
    display_group.add_argument(
        "--offscreen",
        action="store_true",
        help="Run Chromium off-screen (-32000,-32000, 1920x1080) [default]",
    )
    display_group.add_argument(
        "--headless",
        action="store_true",
        help="Run Chromium in --headless=new mode",
    )
    display_group.add_argument(
        "--visible",
        action="store_true",
        help="Run Chromium visibly for debugging",
    )
    parser.add_argument("--host", default=None, help="Bind host (default from .env: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Bind port (default from .env: 8000)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)

    settings = Settings()
    if args.host:
        settings.host = args.host
    if args.port:
        settings.port = args.port
    if args.headless:
        settings.browser_mode = "headless"
    elif args.offscreen:
        settings.browser_mode = "offscreen"
    elif args.visible:
        settings.browser_mode = "visible"

    _configure_logging(settings.log_level)
    providers_cfg = load_providers_config(settings.providers_path)

    if args.list:
        _print_providers(providers_cfg)
        return 0

    if args.setup is not None:
        return asyncio.run(_run_setup(settings, providers_cfg, args.setup, args.all))

    if args.inspect:
        return asyncio.run(_run_inspect(settings, providers_cfg, args.inspect))

    if args.run:
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())

        app = create_app(settings=settings, providers_config=providers_cfg)
        print("=" * 70)
        print("Universal Free AI Web Bridge")
        print(f"API Endpoint : http://{settings.host}:{settings.port}/v1/chat/completions")
        print(f"Models List  : http://{settings.host}:{settings.port}/v1/models")
        print(f"Health Check : http://{settings.host}:{settings.port}/health")
        print(f"Browser Mode : {settings.browser_mode}")
        print(f"Idle Timeout : {settings.idle_timeout_seconds}s")
        print("=" * 70)
        uvicorn.run(
            app,
            host=settings.host,
            port=settings.port,
            log_level=settings.log_level.lower(),
            loop="asyncio",
        )
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
