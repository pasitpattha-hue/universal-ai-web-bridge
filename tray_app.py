"""Silent System Tray + Native WebView desktop app for Universal Free AI Web Bridge.

Status icon colors:
  - Blue  (#2F81F7): Ready / Idle
  - Green (#3FB950): Working / Processing AI request or re-login
  - Red   (#F85149): Error / Login expired (needs attention)
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
import threading
import time
import webbrowser
from pathlib import Path

import httpx
import pystray
import uvicorn
from PIL import Image, ImageDraw

from api import create_app
from config import BASE_DIR, Settings, load_providers_config

STATE_COLORS: dict[str, tuple[int, int, int, int]] = {
    "ready": (47, 129, 247, 255),    # Blue
    "working": (63, 185, 80, 255),   # Green
    "error": (248, 81, 73, 255),     # Red
}

STATE_LABELS: dict[str, str] = {
    "ready": "พร้อมใช้งาน (Blue)",
    "working": "กำลังทำงาน... (Green)",
    "error": "พบข้อผิดพลาด / ต้องล็อกอินใหม่ (Red)",
}


def make_status_icon(state: str = "ready", size: int = 64) -> Image.Image:
    """Render a crisp circular status badge icon for the Windows System Tray."""
    color = STATE_COLORS.get(state, STATE_COLORS["ready"])
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer dark ring for contrast on both light and dark taskbars
    pad = 2
    draw.ellipse((pad, pad, size - pad, size - pad), fill=(13, 17, 23, 255))
    # Colored status fill
    inner = 6
    draw.ellipse((inner, inner, size - inner, size - inner), fill=color)
    # Minimal "AI" bridge mark (subtle white center ring)
    center = 18
    draw.ellipse((center, center, size - center, size - center), outline=(255, 255, 255, 235), width=4)
    return img


def _setup_file_logging(log_level: str) -> Path:
    log_dir = BASE_DIR / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "bridge.log"
    # Under pythonw.exe (no console), sys.stdout and sys.stderr are None, which can
    # crash Playwright/Uvicorn/libraries writing to them. Redirect to the log file.
    if sys.stdout is None:
        sys.stdout = open(log_file, "a", encoding="utf-8", buffering=1)
    if sys.stderr is None:
        sys.stderr = open(log_file, "a", encoding="utf-8", buffering=1)
    handlers: list[logging.Handler] = [
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    logging.basicConfig(
        level=getattr(logging, log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
        handlers=handlers,
        force=True,
    )
    return log_file


def _wake_existing_instance(base_url: str) -> bool:
    """If the bridge is already running on localhost, ask it to show its WebView window."""
    try:
        with httpx.Client(timeout=1.5) as client:
            r = client.post(f"{base_url}/v1/ui/show")
            return r.status_code == 200
    except Exception:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Universal Free AI Web Bridge (Tray + WebView)")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to System Tray")
    parser.add_argument("--no-webview", action="store_true", help="Run server + System Tray only")
    args = parser.parse_args(argv)

    settings = Settings()
    log_file = _setup_file_logging(settings.log_level)
    logger = logging.getLogger("tray_app")
    base_url = f"http://{settings.host}:{settings.port}"

    # Single-instance guard: wake existing app window if already listening
    if _wake_existing_instance(base_url):
        logger.info("Existing instance found at %s; woke its WebView window.", base_url)
        return 0

    providers_cfg = load_providers_config(settings.providers_path)
    state_lock = threading.Lock()
    shared = {
        "quitting": False,
        "window": None,
        "icon": None,
        "server": None,
        "last_state": "ready",
        "last_notified_error": "",
    }

    def show_window() -> None:
        win = shared["window"]
        if win is not None:
            try:
                win.show()
                win.restore()
            except Exception as exc:
                logger.debug("show_window error: %s", exc)
        else:
            webbrowser.open(f"{base_url}/")

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        on_show_ui=show_window,
    )
    service = app.state.bridge_service

    # Run Uvicorn + FastAPI in a background thread
    server_config = uvicorn.Config(
        app,
        host=settings.host,
        port=settings.port,
        log_level=settings.log_level.lower(),
        log_config=None,
        loop="asyncio",
    )
    server = uvicorn.Server(server_config)
    shared["server"] = server

    def _run_server() -> None:
        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
        try:
            server.run()
        except Exception as exc:
            logger.exception("Server thread crashed: %s", exc)

    server_thread = threading.Thread(target=_run_server, name="bridge-uvicorn", daemon=True)
    server_thread.start()

    # Wait briefly for health endpoint before rendering UI
    startup_ok = False
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline and not shared["quitting"]:
        try:
            with httpx.Client(timeout=2.0) as client:
                r = client.get(f"{base_url}/health")
                if r.status_code == 200:
                    startup_ok = True
                    break
        except Exception:
            pass
        time.sleep(0.35)

    initial_state = "ready" if startup_ok else "error"
    if not startup_ok:
        logger.error("Bridge did not start cleanly within 25s (check if Setup Chrome holds browser_profile).")

    def trigger_relogin_from_tray(_icon=None, _item=None) -> None:
        try:
            with httpx.Client(timeout=5.0) as client:
                client.post(f"{base_url}/v1/auth/relogin")
        except Exception as exc:
            logger.warning("Failed to trigger relogin from tray: %s", exc)

    def open_log(_icon=None, _item=None) -> None:
        try:
            if sys.platform == "win32":
                os.startfile(str(log_file))
            else:
                webbrowser.open(log_file.as_uri())
        except Exception as exc:
            logger.warning("Failed to open log file: %s", exc)

    def quit_app(_icon=None, _item=None) -> None:
        with state_lock:
            shared["quitting"] = True
        server.should_exit = True
        win = shared["window"]
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
        icon = shared["icon"]
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                pass

    def _status_text(_item=None) -> str:
        return f"สถานะ: {STATE_LABELS.get(shared['last_state'], shared['last_state'])}"

    menu = pystray.Menu(
        pystray.MenuItem("เปิดหน้าต่าง AI Bridge (WebView)", lambda *_: show_window(), default=True),
        pystray.MenuItem(_status_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("🔐 ล็อกอินใหม่ (Chrome)", trigger_relogin_from_tray),
        pystray.MenuItem("เปิดใน Browser ภายนอก", lambda *_: webbrowser.open(f"{base_url}/")),
        pystray.MenuItem("เปิด Swagger /docs", lambda *_: webbrowser.open(f"{base_url}/docs")),
        pystray.MenuItem("เปิดไฟล์ Log", open_log),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("ออกจากโปรแกรม (Quit)", quit_app),
    )

    icon_cache = {s: make_status_icon(s) for s in STATE_COLORS}
    tray_icon = pystray.Icon(
        "universal-ai-web-bridge",
        icon_cache[initial_state],
        f"Universal AI Web Bridge — {STATE_LABELS[initial_state]}",
        menu,
    )
    shared["icon"] = tray_icon
    shared["last_state"] = initial_state

    def _monitor_status() -> None:
        while not shared["quitting"]:
            try:
                rt = service.get_runtime_state()
                state = rt["state"] if startup_ok else "error"
                if state != shared["last_state"]:
                    shared["last_state"] = state
                    tray_icon.icon = icon_cache.get(state, icon_cache["ready"])
                    tray_icon.title = f"Universal AI Web Bridge — {STATE_LABELS.get(state, state)}"
                    try:
                        tray_icon.update_menu()
                    except Exception:
                        pass

                # Notify user once per new login-needed / error alert
                needs = rt.get("needs_login") or {}
                err = rt.get("last_error")
                sig = ""
                title = ""
                body = ""
                if needs:
                    names = ", ".join(needs.keys())
                    sig = f"login:{names}"
                    title = "ต้องล็อกอินใหม่ — AI Web Bridge"
                    body = f"Session หลุด: {names} (คลิกขวาที่ Tray -> ล็อกอินใหม่ หรือรอ Chrome เด้ง)"
                elif err:
                    sig = f"err:{err.get('provider')}:{err.get('code')}:{err.get('at')}"
                    title = "พบข้อผิดพลาด — AI Web Bridge"
                    body = f"[{err.get('provider')}] {err.get('message', '')[:160]}"

                if sig and sig != shared["last_notified_error"]:
                    shared["last_notified_error"] = sig
                    try:
                        tray_icon.notify(body, title)
                    except Exception:
                        pass
                elif not sig:
                    shared["last_notified_error"] = ""
            except Exception:
                pass
            time.sleep(0.5)

    monitor_thread = threading.Thread(target=_monitor_status, name="tray-monitor", daemon=True)
    monitor_thread.start()

    tray_icon.run_detached()
    if not startup_ok:
        try:
            tray_icon.notify(
                "สตาร์ทไม่สำเร็จ (อาจมีหน้าต่าง Setup Chrome เปิดค้างอยู่) — คลิกขวาดู Log",
                "Universal AI Web Bridge",
            )
        except Exception:
            pass

    if args.no_webview:
        while not shared["quitting"]:
            time.sleep(0.5)
    else:
        import webview

        window = webview.create_window(
            title="Universal Free AI Web Bridge",
            url=f"{base_url}/",
            width=1240,
            height=820,
            min_size=(760, 520),
            hidden=args.minimized,
        )
        shared["window"] = window

        def _on_closing() -> bool:
            if shared["quitting"]:
                return True
            try:
                window.hide()
            except Exception:
                pass
            return False

        window.events.closing += _on_closing
        webview.start(gui="edgechromium")

    # Graceful shutdown
    with state_lock:
        shared["quitting"] = True
    server.should_exit = True
    try:
        tray_icon.stop()
    except Exception:
        pass
    server_thread.join(timeout=8)
    logger.info("Tray app exited cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
