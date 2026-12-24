"""Persistent Playwright BrowserManager with lazy tab loading and idle reaping."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from playwright.async_api import BrowserContext, Page, Playwright, async_playwright

from config import Settings

logger = logging.getLogger(__name__)


def find_system_chrome() -> Path | None:
    """Locate the user's regular Google Chrome binary (non-automated)."""
    candidates: list[Path] = []
    if sys.platform == "win32":
        for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.getenv(env_var)
            if base:
                candidates.append(Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe")
    elif sys.platform == "darwin":
        candidates.append(Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"))

    for path in candidates:
        if path.is_file():
            return path

    for name in ("chrome", "google-chrome", "google-chrome-stable"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def build_setup_chrome_cmd(chrome_exe: Path, profile_dir: Path, urls: list[str]) -> list[str]:
    """Build standard Chrome launch command with persistent profile (no automation flags)."""
    return [
        str(chrome_exe),
        f"--user-data-dir={profile_dir}",
        "--window-size=1280,800",
        "--no-first-run",
        "--no-default-browser-check",
        *urls,
    ]


@dataclass
class TabState:
    """Tracks a single provider browser tab for lazy lifecycle management."""

    page: Page
    opened_at: float = field(default_factory=time.monotonic)
    last_used: float = field(default_factory=time.monotonic)

    def is_alive(self) -> bool:
        try:
            return not self.page.is_closed()
        except Exception:
            return False


class BrowserManager:
    """Manages one persistent Chromium context with per-provider lazy tabs."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._playwright: Playwright | None = None
        self._context: BrowserContext | None = None
        self._anchor_page: Page | None = None
        self._tabs: dict[str, TabState] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._reaper_task: asyncio.Task[None] | None = None
        self._mode: str = settings.browser_mode
        self._started: bool = False

    @property
    def is_running(self) -> bool:
        return self._started and self._context is not None

    @property
    def mode(self) -> str:
        return self._mode

    def _build_launch_options(self, mode: str) -> dict[str, Any]:
        normalized = mode.strip().lower()
        if normalized == "headless":
            headless = True
            viewport = {"width": 1920, "height": 1080}
            args = [
                "--headless=new",
                "--window-size=1920,1080",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-dev-shm-usage",
            ]
        elif normalized in {"visible", "setup"}:
            headless = False
            viewport = {"width": 1280, "height": 800}
            args = [
                "--window-size=1280,800",
                "--disable-session-crashed-bubble",
                "--no-first-run",
                "--no-default-browser-check",
            ]
        else:
            # Default: offscreen real Chromium window (keeps cookies & full rendering)
            normalized = "offscreen"
            headless = False
            viewport = {"width": 1920, "height": 1080}
            args = [
                "--window-position=-32000,-32000",
                "--window-size=1920,1080",
                "--disable-session-crashed-bubble",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-dev-shm-usage",
            ]

        self._mode = normalized
        profile_dir = self.settings.profile_path
        profile_dir.mkdir(parents=True, exist_ok=True)

        options: dict[str, Any] = {
            "user_data_dir": str(profile_dir),
            "headless": headless,
            "viewport": viewport,
            "args": args,
            "accept_downloads": False,
        }
        if self.settings.browser_channel:
            options["channel"] = self.settings.browser_channel
        return options

    async def start(self, mode: str | None = None, *, enable_reaper: bool = True) -> None:
        """Start the persistent Chromium context with zero provider tabs opened."""
        if self._started:
            return

        launch_mode = mode or self.settings.browser_mode
        options = self._build_launch_options(launch_mode)
        logger.info(
            "Starting persistent Chromium (mode=%s, profile=%s, channel=%s)",
            self._mode,
            options["user_data_dir"],
            self.settings.browser_channel or "chromium",
        )

        self._playwright = await async_playwright().start()
        try:
            self._context = await self._playwright.chromium.launch_persistent_context(**options)
        except Exception:
            await self._playwright.stop()
            self._playwright = None
            raise

        # Keep one blank anchor page so closing idle provider tabs never exits the browser.
        existing = list(self._context.pages)
        if existing:
            self._anchor_page = existing[0]
            try:
                if self._anchor_page.url != "about:blank":
                    await self._anchor_page.goto("about:blank")
            except Exception:
                pass
            for extra_page in existing[1:]:
                try:
                    await extra_page.close()
                except Exception:
                    pass
        else:
            self._anchor_page = await self._context.new_page()

        self._started = True
        if enable_reaper and self.settings.idle_timeout_seconds > 0:
            self._reaper_task = asyncio.create_task(self._idle_reaper_loop(), name="idle-tab-reaper")

    async def _idle_reaper_loop(self) -> None:
        interval = max(5, self.settings.idle_check_interval_seconds)
        try:
            while self._started:
                await asyncio.sleep(interval)
                closed = await self.reap_idle_tabs()
                if closed:
                    logger.info("Reaped idle tabs: %s", ", ".join(closed))
        except asyncio.CancelledError:
            return

    def get_lock(self, provider_id: str) -> asyncio.Lock:
        lock = self._locks.get(provider_id)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[provider_id] = lock
        return lock

    async def acquire_page(self, provider_id: str) -> Page:
        """Return an existing live tab for `provider_id` or open a new lazy tab."""
        if self._context is None:
            raise RuntimeError("BrowserManager is not started")

        now = time.monotonic()
        tab = self._tabs.get(provider_id)
        if tab is not None and tab.is_alive():
            tab.last_used = now
            return tab.page

        # Stale or closed tab cleanup
        if tab is not None:
            self._tabs.pop(provider_id, None)

        logger.info("[%s] Opening lazy browser tab", provider_id)
        page = await self._context.new_page()
        self._tabs[provider_id] = TabState(page=page, opened_at=now, last_used=now)
        return page

    async def open_new_page(self) -> Page:
        """Open a standalone page (used by --setup and --inspect)."""
        if self._context is None:
            raise RuntimeError("BrowserManager is not started")
        return await self._context.new_page()

    def touch(self, provider_id: str) -> None:
        tab = self._tabs.get(provider_id)
        if tab is not None:
            tab.last_used = time.monotonic()

    async def close_tab(self, provider_id: str) -> bool:
        tab = self._tabs.pop(provider_id, None)
        if tab is None:
            return False
        if tab.is_alive():
            try:
                await tab.page.close()
            except Exception as exc:
                logger.debug("[%s] Error closing tab: %s", provider_id, exc)
        return True

    async def reap_idle_tabs(self, now: float | None = None) -> list[str]:
        """Close unlocked tabs that exceeded `idle_timeout_seconds`."""
        if self.settings.idle_timeout_seconds <= 0:
            return []

        current = time.monotonic() if now is None else now
        closed: list[str] = []
        for provider_id, tab in list(self._tabs.items()):
            lock = self._locks.get(provider_id)
            if lock is not None and lock.locked():
                continue
            if not tab.is_alive():
                self._tabs.pop(provider_id, None)
                closed.append(provider_id)
                continue
            idle_for = current - tab.last_used
            if idle_for >= self.settings.idle_timeout_seconds:
                logger.info(
                    "[%s] Closing idle tab after %.1fs (timeout=%ss)",
                    provider_id,
                    idle_for,
                    self.settings.idle_timeout_seconds,
                )
                await self.close_tab(provider_id)
                closed.append(provider_id)
        return closed

    def get_status(self) -> dict[str, Any]:
        """Return diagnostic information for `GET /health`."""
        now = time.monotonic()
        open_tabs: dict[str, dict[str, Any]] = {}
        for provider_id, tab in list(self._tabs.items()):
            if not tab.is_alive():
                self._tabs.pop(provider_id, None)
                continue
            lock = self._locks.get(provider_id)
            open_tabs[provider_id] = {
                "url": tab.page.url,
                "idle_seconds": round(max(0.0, now - tab.last_used), 1),
                "open_seconds": round(max(0.0, now - tab.opened_at), 1),
                "busy": bool(lock and lock.locked()),
            }
        return {
            "running": self.is_running,
            "mode": self._mode,
            "profile_dir": str(self.settings.profile_path),
            "idle_timeout_seconds": self.settings.idle_timeout_seconds,
            "open_tab_count": len(open_tabs),
            "open_tabs": open_tabs,
        }

    async def stop(self) -> None:
        """Stop the reaper, close all tabs and persistent context cleanly to flush cookies."""
        self._started = False
        if self._reaper_task is not None:
            self._reaper_task.cancel()
            try:
                await self._reaper_task
            except asyncio.CancelledError:
                pass
            self._reaper_task = None

        for provider_id in list(self._tabs.keys()):
            await self.close_tab(provider_id)

        if self._context is not None:
            try:
                await self._context.close()
            except Exception as exc:
                logger.debug("Error closing browser context: %s", exc)
            self._context = None
            self._anchor_page = None

        if self._playwright is not None:
            try:
                await self._playwright.stop()
            except Exception as exc:
                logger.debug("Error stopping Playwright: %s", exc)
            self._playwright = None

        logger.info("BrowserManager stopped cleanly")
