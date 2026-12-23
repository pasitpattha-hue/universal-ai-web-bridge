"""Config-driven base adapter for web-based AI chat platforms."""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any
from urllib.parse import urlparse

from playwright.async_api import Locator, Page

from config import ProviderConfig

from .exceptions import (
    ChallengeRequiredError,
    ProviderError,
    RateLimitError,
    ResponseTimeoutError,
    SelectorNotFoundError,
    SessionExpiredError,
)

logger = logging.getLogger(__name__)

# Indicators of human-verification gates. Detected only to fail fast and fall back
# (never clicked through, solved, waited out, or bypassed).
CHALLENGE_SELECTORS: tuple[str, ...] = (
    "iframe[src*='challenges.cloudflare.com']",
    "iframe[src*='recaptcha']",
    "iframe[src*='hcaptcha']",
    "div.cf-turnstile",
    "#challenge-running",
    "#cf-challenge-running",
)

CHALLENGE_TEXT_MARKERS: tuple[str, ...] = (
    "verify you are human",
    "checking your browser before accessing",
    "just a moment...",
    "complete the security check",
    "enable javascript and cookies to continue",
)


class BaseWebAdapter:
    """Generic Playwright adapter driven entirely by `ProviderConfig`.

    Subclasses in `adapters/` can override hooks (`ensure_ready`, `select_model`,
    `_extract_response_text`, etc.) for complex DOMs without duplicating flow logic.
    """

    def __init__(self, config: ProviderConfig) -> None:
        self.config = config
        self.provider_id = config.id

    def format_messages(self, messages: list[dict[str, Any]]) -> str:
        """Convert OpenAI-style chat messages into a clean web prompt."""
        cleaned: list[tuple[str, str]] = []
        for msg in messages:
            role = str(msg.get("role", "user")).strip().lower()
            raw_content = msg.get("content", "")
            if isinstance(raw_content, list):
                text_parts = [
                    str(part.get("text", ""))
                    for part in raw_content
                    if isinstance(part, dict) and part.get("type") == "text"
                ]
                content = "\n".join(p for p in text_parts if p).strip()
            else:
                content = str(raw_content).strip()
            if content:
                cleaned.append((role, content))

        if not cleaned:
            raise ProviderError(
                self.provider_id,
                "Request contains no non-empty message content",
                code="invalid_request",
                http_status=400,
                retryable=False,
            )

        if len(cleaned) == 1 and cleaned[0][0] == "user":
            return cleaned[0][1]

        system_parts = [content for role, content in cleaned if role == "system"]
        convo_parts = [(role, content) for role, content in cleaned if role != "system"]

        if len(convo_parts) == 1 and convo_parts[0][0] == "user" and system_parts:
            system_text = "\n".join(system_parts)
            return f"System instruction:\n{system_text}\n\nUser:\n{convo_parts[0][1]}"

        lines: list[str] = []
        if system_parts:
            lines.append("System instruction:")
            lines.extend(system_parts)
            lines.append("")
        for role, content in convo_parts:
            label = {
                "user": "User",
                "assistant": "Assistant",
                "tool": "Tool",
            }.get(role, role.capitalize())
            lines.append(f"{label}: {content}")
        lines.append("Assistant:")
        return "\n".join(lines).strip()

    async def _first_visible(self, page: Page, selector: str, timeout_ms: int = 0) -> Locator | None:
        """Return the first visible element matching a Playwright selector list."""
        if not selector.strip():
            return None
        loc = page.locator(selector)
        deadline = time.monotonic() + (timeout_ms / 1000.0)
        while True:
            try:
                count = await loc.count()
                for idx in range(min(count, 10)):
                    candidate = loc.nth(idx)
                    if await candidate.is_visible():
                        return candidate
            except Exception:
                pass
            if timeout_ms <= 0 or time.monotonic() >= deadline:
                return None
            await asyncio.sleep(0.25)

    def _same_origin(self, current_url: str, target_url: str) -> bool:
        if not current_url or current_url == "about:blank":
            return False
        cur = urlparse(current_url)
        tgt = urlparse(target_url)
        return cur.scheme == tgt.scheme and cur.netloc.lower() == tgt.netloc.lower()

    async def _dismiss_optional_dialogs(self, page: Page) -> None:
        """Click non-CAPTCHA onboarding/cookie buttons listed in `extra.dismiss_selectors`."""
        selectors = self.config.extra.get("dismiss_selectors", [])
        if not isinstance(selectors, list):
            return
        for sel in selectors:
            if not isinstance(sel, str) or not sel.strip():
                continue
            try:
                btn = await self._first_visible(page, sel, timeout_ms=0)
                if btn is not None:
                    await btn.click(timeout=2000)
                    await asyncio.sleep(0.4)
            except Exception:
                continue

    async def _detect_challenge(self, page: Page) -> bool:
        """Detect CAPTCHA / human-verification gates without interacting with them."""
        for sel in CHALLENGE_SELECTORS:
            try:
                if await page.locator(sel).first.is_visible():
                    return True
            except Exception:
                continue

        try:
            title = (await page.title()).lower()
            if any(marker in title for marker in CHALLENGE_TEXT_MARKERS):
                return True
        except Exception:
            pass

        try:
            body_text = (await page.locator("body").inner_text(timeout=1500))[:2000].lower()
            if any(marker in body_text for marker in CHALLENGE_TEXT_MARKERS):
                return True
        except Exception:
            pass

        return False

    async def _detect_login_required(self, page: Page) -> bool:
        if not self.config.requires_login:
            return False
        for sel in self.config.login_indicators:
            if not sel.strip():
                continue
            try:
                if await page.locator(sel).first.is_visible():
                    return True
            except Exception:
                continue
        return False

    async def _detect_rate_limit(self, page: Page) -> str | None:
        keywords = [k.lower() for k in self.config.rate_limit_keywords if k]
        if not keywords:
            return None
        try:
            body_text = (await page.locator("body").inner_text(timeout=1500))[-4000:].lower()
        except Exception:
            return None
        for kw in keywords:
            if kw in body_text:
                return kw
        return None

    async def _check_page_health(self, page: Page, *, check_login: bool = True) -> None:
        if await self._detect_challenge(page):
            raise ChallengeRequiredError(
                self.provider_id,
                f"Human verification / CAPTCHA detected on {self.config.url}. "
                f"Please run: python main.py --setup {self.provider_id}",
            )
        if check_login and await self._detect_login_required(page):
            raise SessionExpiredError(
                self.provider_id,
                f"Login required or session expired on {self.config.url}. "
                f"Please run: python main.py --setup {self.provider_id}",
            )

    async def ensure_ready(self, page: Page) -> Locator:
        """Navigate to provider URL if needed, validate health, and return input locator."""
        if not self._same_origin(page.url, self.config.url):
            logger.info("[%s] Navigating to %s", self.provider_id, self.config.url)
            try:
                await page.goto(self.config.url, wait_until="domcontentloaded", timeout=30000)
            except Exception as exc:
                raise ProviderError(
                    self.provider_id,
                    f"Failed to load {self.config.url}: {exc}",
                    code="navigation_error",
                    http_status=502,
                    retryable=True,
                ) from exc
            await asyncio.sleep(1.5)

        if await self._detect_challenge(page):
            raise ChallengeRequiredError(
                self.provider_id,
                f"Human verification / CAPTCHA detected on {self.config.url}. "
                f"Please run: python main.py --setup {self.provider_id}",
            )

        await self._dismiss_optional_dialogs(page)

        input_loc = await self._first_visible(page, self.config.input_selector, timeout_ms=10000)
        if input_loc is None:
            await self._check_page_health(page, check_login=True)
            raise SelectorNotFoundError(
                self.provider_id,
                f"Input selector not visible ({self.config.input_selector}). "
                f"Run: python main.py --inspect {self.provider_id}",
            )

        # Some sites render a chat input preview behind a login wall.
        if self.config.requires_login and await self._detect_login_required(page):
            raise SessionExpiredError(
                self.provider_id,
                f"Login button/prompt detected on {self.config.url}. "
                f"Please run: python main.py --setup {self.provider_id}",
            )

        return input_loc

    async def select_model(self, page: Page, submodel: str | None) -> None:
        """Optional hook for providers that allow selecting a sub-model in the UI."""
        return None

    async def _fill_input(self, page: Page, input_loc: Locator, prompt: str) -> None:
        tag_name = (await input_loc.evaluate("el => el.tagName.toLowerCase()")).strip()
        is_editable = await input_loc.evaluate("el => Boolean(el.isContentEditable)")

        await input_loc.click(timeout=5000)
        if tag_name in {"textarea", "input"} and not is_editable:
            await input_loc.fill(prompt, timeout=10000)
            return

        # Contenteditable editors (ProseMirror, Quill, OpenWebUI, etc.)
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        lines = prompt.split("\n")
        for idx, line in enumerate(lines):
            if line:
                await page.keyboard.insert_text(line)
            if idx < len(lines) - 1:
                await page.keyboard.press("Shift+Enter")

    async def _submit(self, page: Page, input_loc: Locator) -> None:
        await asyncio.sleep(0.2)
        if self.config.submit_selector.strip():
            btn = await self._first_visible(page, self.config.submit_selector, timeout_ms=800)
            if btn is not None:
                try:
                    disabled = await btn.is_disabled()
                    aria_disabled = (await btn.get_attribute("aria-disabled")) == "true"
                    if not disabled and not aria_disabled:
                        await btn.click(timeout=5000)
                        return
                except Exception:
                    pass
        await input_loc.press(self.config.submit_key)

    async def _extract_response_text(self, locator: Locator) -> str:
        text = await locator.inner_text(timeout=3000)
        return text.strip()

    async def _is_generating(self, page: Page) -> bool:
        if not self.config.stop_button_selector.strip():
            return False
        stop_btn = await self._first_visible(page, self.config.stop_button_selector, timeout_ms=0)
        return stop_btn is not None

    async def _wait_for_response(
        self,
        page: Page,
        initial_count: int,
        previous_last_text: str,
        timeout_sec: int,
    ) -> str:
        deadline = time.monotonic() + timeout_sec
        stable_needed = max(0.5, self.config.stable_ms / 1000.0)
        last_text = ""
        last_change_at = time.monotonic()
        saw_update = False
        poll_count = 0

        resp_locator = page.locator(self.config.response_selector)

        while time.monotonic() < deadline:
            poll_count += 1
            if poll_count % 8 == 0:
                if await self._detect_challenge(page):
                    raise ChallengeRequiredError(
                        self.provider_id,
                        f"Human verification / CAPTCHA appeared while waiting for {self.provider_id}. "
                        f"Run: python main.py --setup {self.provider_id}",
                    )
                rate_hit = await self._detect_rate_limit(page)
                if rate_hit and not last_text:
                    raise RateLimitError(
                        self.provider_id,
                        f"Detected rate limit keyword '{rate_hit}' on {self.provider_id}",
                    )

            try:
                count = await resp_locator.count()
            except Exception:
                count = 0

            current_text = ""
            if count > initial_count:
                current_text = await self._extract_response_text(resp_locator.nth(count - 1))
                saw_update = True
            elif count > 0 and count == initial_count:
                candidate = await self._extract_response_text(resp_locator.nth(count - 1))
                if candidate and candidate != previous_last_text:
                    current_text = candidate
                    saw_update = True

            generating = await self._is_generating(page)
            if current_text:
                if current_text != last_text:
                    last_text = current_text
                    last_change_at = time.monotonic()
                elif not generating and (time.monotonic() - last_change_at) >= stable_needed:
                    return last_text
            elif saw_update and not generating and last_text:
                if (time.monotonic() - last_change_at) >= stable_needed:
                    return last_text

            await asyncio.sleep(0.25)

        if last_text:
            logger.warning(
                "[%s] Response hit timeout (%ss); returning partial text (%d chars)",
                self.provider_id,
                timeout_sec,
                len(last_text),
            )
            return last_text

        rate_hit = await self._detect_rate_limit(page)
        if rate_hit:
            raise RateLimitError(
                self.provider_id,
                f"Detected rate limit keyword '{rate_hit}' on {self.provider_id}",
            )

        raise ResponseTimeoutError(
            self.provider_id,
            f"No response received from {self.provider_id} within {timeout_sec}s "
            f"(selector: {self.config.response_selector})",
        )

    async def send_message(
        self,
        page: Page,
        messages: list[dict[str, Any]],
        *,
        submodel: str | None = None,
        timeout_sec: int = 120,
    ) -> str:
        """Send chat messages to the provider page and return the assistant reply."""
        effective_timeout = self.config.response_timeout_sec or timeout_sec
        prompt = self.format_messages(messages)

        input_loc = await self.ensure_ready(page)
        if submodel:
            await self.select_model(page, submodel)

        resp_locator = page.locator(self.config.response_selector)
        try:
            initial_count = await resp_locator.count()
            previous_last_text = (
                await self._extract_response_text(resp_locator.nth(initial_count - 1))
                if initial_count > 0
                else ""
            )
        except Exception:
            initial_count = 0
            previous_last_text = ""

        await self._fill_input(page, input_loc, prompt)
        await self._submit(page, input_loc)
        return await self._wait_for_response(
            page,
            initial_count=initial_count,
            previous_last_text=previous_last_text,
            timeout_sec=effective_timeout,
        )
