"""Custom adapter for TH-AI Passport / AiPASS (de.aipass.net)."""

from __future__ import annotations

import asyncio
import logging

from playwright.async_api import Locator, Page

from .base import BaseWebAdapter

logger = logging.getLogger(__name__)


class AiPassAdapter(BaseWebAdapter):
    """Handles OpenWebUI-based TH-AI Passport UI including optional model selection."""

    async def select_model(self, page: Page, submodel: str | None) -> None:
        target = (submodel or self.config.extra.get("default_model") or "").strip()
        if not target:
            return

        selector = str(self.config.extra.get("model_selector", "")).strip()
        if not selector:
            return

        btn = await self._first_visible(page, selector, timeout_ms=2500)
        if btn is None:
            logger.warning("[aipass] Model selector button not found; keeping current model")
            return

        try:
            current_label = (await btn.inner_text(timeout=1500)).strip().lower()
            if target.lower() in current_label:
                return

            await btn.click(timeout=3000)
            await asyncio.sleep(0.3)

            search_sel = str(self.config.extra.get("model_search_selector", "")).strip()
            if search_sel:
                search_input = await self._first_visible(page, search_sel, timeout_ms=1500)
                if search_input is not None:
                    await search_input.fill(target, timeout=2000)
                    await asyncio.sleep(0.3)

            option = page.get_by_text(target, exact=False).first
            if await option.is_visible():
                await option.click(timeout=2500)
                await asyncio.sleep(0.3)
            else:
                logger.warning("[aipass] Submodel '%s' not found in dropdown", target)
                await page.keyboard.press("Escape")
        except Exception as exc:
            logger.warning("[aipass] Failed to select submodel '%s': %s", target, exc)

    async def _extract_response_text(self, locator: Locator) -> str:
        raw = await locator.inner_text(timeout=3000)
        # Strip trailing UI action labels sometimes appended inside OpenWebUI bubbles
        lines = [line for line in raw.splitlines() if line.strip() not in {"Copy", "Read Aloud", "Regenerate"}]
        return "\n".join(lines).strip()
