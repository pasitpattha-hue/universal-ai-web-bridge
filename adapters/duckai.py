"""Custom adapter for Duck.ai (zero-login multi-model chat)."""

from __future__ import annotations

import asyncio
import logging

from playwright.async_api import Locator, Page

from .base import BaseWebAdapter

logger = logging.getLogger(__name__)


class DuckAIAdapter(BaseWebAdapter):
    """Handles Duck.ai onboarding/terms dismissal and optional model switching."""

    async def ensure_ready(self, page: Page) -> Locator:
        input_loc = await super().ensure_ready(page)
        await self._dismiss_optional_dialogs(page)
        return input_loc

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
            logger.warning("[duckai] Failed to select submodel '%s': %s", submodel, exc)
