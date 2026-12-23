"""Custom adapter for Google Gemini web UI."""

from __future__ import annotations

import asyncio
import logging

from playwright.async_api import Locator, Page

from .base import BaseWebAdapter

logger = logging.getLogger(__name__)


class GeminiAdapter(BaseWebAdapter):
    """Handles Gemini's Quill rich-textarea editor and model-response elements."""

    async def select_model(self, page: Page, submodel: str | None) -> None:
        if not submodel:
            return
        selector = str(self.config.extra.get("model_selector", "")).strip()
        if not selector:
            return
        btn = await self._first_visible(page, selector, timeout_ms=2000)
        if btn is None:
            return
        try:
            await btn.click(timeout=2500)
            await asyncio.sleep(0.3)
            option = page.get_by_text(submodel, exact=False).first
            if await option.is_visible():
                await option.click(timeout=2500)
                await asyncio.sleep(0.3)
            else:
                await page.keyboard.press("Escape")
        except Exception as exc:
            logger.warning("[gemini] Failed to select submodel '%s': %s", submodel, exc)

    async def _fill_input(self, page: Page, input_loc: Locator, prompt: str) -> None:
        await input_loc.click(timeout=5000)
        await page.keyboard.press("Control+A")
        await page.keyboard.press("Backspace")
        lines = prompt.split("\n")
        for idx, line in enumerate(lines):
            if line:
                await page.keyboard.insert_text(line)
            if idx < len(lines) - 1:
                await page.keyboard.press("Shift+Enter")

    async def _extract_response_text(self, locator: Locator) -> str:
        text = await locator.inner_text(timeout=3000)
        # Drop Gemini's screen-reader prefix if present
        cleaned = text.strip()
        for prefix in ("Gemini said\n", "Gemini said"):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix) :].strip()
        return cleaned
