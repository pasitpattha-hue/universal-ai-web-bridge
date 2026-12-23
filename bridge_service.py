"""Core chat routing, per-provider locking, smart fallback, and OpenAI formatting."""

from __future__ import annotations

import json
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from adapters import get_adapter
from adapters.exceptions import (
    ProviderDisabledError,
    ProviderError,
    ProviderNotFoundError,
    ResponseTimeoutError,
    SelectorNotFoundError,
)
from browser_manager import BrowserManager
from config import ProviderConfig, ProvidersConfig, Settings

logger = logging.getLogger(__name__)


@dataclass
class AttemptRecord:
    provider: str
    ok: bool
    code: str | None = None
    error: str | None = None
    duration_ms: int = 0


@dataclass
class BridgeResult:
    provider_id: str
    submodel: str | None
    content: str
    attempts: list[AttemptRecord] = field(default_factory=list)


class BridgeService:
    """Orchestrates provider selection, per-provider locks, and auto-fallback."""

    def __init__(
        self,
        settings: Settings,
        providers_config: ProvidersConfig,
        browser_manager: BrowserManager,
    ) -> None:
        self.settings = settings
        self.providers_config = providers_config
        self.browser_manager = browser_manager

    @staticmethod
    def parse_model(model: str) -> tuple[str, str | None]:
        """Parse `provider` or `provider:submodel` (or `auto`)."""
        raw = (model or "auto").strip()
        if not raw or raw.lower() == "auto":
            return "auto", None
        if ":" in raw:
            provider_id, submodel = raw.split(":", 1)
            return provider_id.strip().lower(), submodel.strip() or None
        return raw.lower(), None

    async def _invoke_provider(
        self,
        provider_cfg: ProviderConfig,
        messages: list[dict[str, Any]],
        submodel: str | None = None,
    ) -> str:
        lock = self.browser_manager.get_lock(provider_cfg.id)
        adapter = get_adapter(provider_cfg)

        async with lock:
            page = await self.browser_manager.acquire_page(provider_cfg.id)
            try:
                reply = await adapter.send_message(
                    page,
                    messages,
                    submodel=submodel,
                    timeout_sec=self.settings.response_timeout_seconds,
                )
                self.browser_manager.touch(provider_cfg.id)
                return reply
            except (SelectorNotFoundError, ResponseTimeoutError):
                # Close broken/stuck tabs so the next request gets a clean reload.
                await self.browser_manager.close_tab(provider_cfg.id)
                raise
            except ProviderError:
                self.browser_manager.touch(provider_cfg.id)
                raise
            except Exception as exc:
                await self.browser_manager.close_tab(provider_cfg.id)
                raise ProviderError(
                    provider_cfg.id,
                    f"Unexpected browser error: {exc}",
                    code="browser_error",
                    http_status=502,
                    retryable=True,
                ) from exc

    async def chat_completion(
        self,
        model: str,
        messages: list[dict[str, Any]],
    ) -> BridgeResult:
        """Route a chat completion request directly or across `fallback_order`."""
        provider_id, submodel = self.parse_model(model)

        if provider_id != "auto":
            cfg = self.providers_config.get_provider(provider_id)
            if cfg is None:
                raise ProviderNotFoundError(
                    provider_id,
                    f"Provider '{provider_id}' not found in providers.json",
                )
            if not cfg.enabled:
                raise ProviderDisabledError(
                    provider_id,
                    f"Provider '{provider_id}' is disabled in providers.json",
                )
            started = time.monotonic()
            content = await self._invoke_provider(cfg, messages, submodel=submodel)
            elapsed = int((time.monotonic() - started) * 1000)
            return BridgeResult(
                provider_id=cfg.id,
                submodel=submodel,
                content=content,
                attempts=[AttemptRecord(provider=cfg.id, ok=True, duration_ms=elapsed)],
            )

        candidates = self.providers_config.get_fallback_providers()
        if not candidates:
            raise ProviderError(
                "auto",
                "No enabled providers available in providers.json",
                code="no_providers_enabled",
                http_status=503,
                retryable=False,
            )

        attempts: list[AttemptRecord] = []
        for cfg in candidates:
            started = time.monotonic()
            try:
                logger.info("[auto] Trying provider '%s' (%s)", cfg.id, cfg.display_name)
                content = await self._invoke_provider(cfg, messages, submodel=None)
                elapsed = int((time.monotonic() - started) * 1000)
                attempts.append(AttemptRecord(provider=cfg.id, ok=True, duration_ms=elapsed))
                return BridgeResult(
                    provider_id=cfg.id,
                    submodel=None,
                    content=content,
                    attempts=attempts,
                )
            except ProviderError as exc:
                elapsed = int((time.monotonic() - started) * 1000)
                attempts.append(
                    AttemptRecord(
                        provider=cfg.id,
                        ok=False,
                        code=exc.code,
                        error=exc.message,
                        duration_ms=elapsed,
                    )
                )
                logger.warning(
                    "[auto] Provider '%s' failed (%s): %s — falling back to next provider",
                    cfg.id,
                    exc.code,
                    exc.message,
                )
                if not exc.retryable and exc.code == "invalid_request":
                    raise
                continue

        summary = "; ".join(f"{a.provider} ({a.code}): {a.error}" for a in attempts)
        raise ProviderError(
            "auto",
            f"All {len(attempts)} fallback providers failed: {summary}",
            code="all_providers_failed",
            http_status=503,
            retryable=False,
        )


def _estimate_tokens(text: str) -> int:
    # Lightweight heuristic token estimate (works offline without tiktoken)
    return max(1, len(text) // 4) if text else 0


def format_openai_response(
    result: BridgeResult,
    requested_model: str,
    messages: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build an OpenAI-compatible `chat.completion` JSON payload."""
    prompt_text = " ".join(str(m.get("content", "")) for m in messages)
    prompt_tokens = _estimate_tokens(prompt_text)
    completion_tokens = _estimate_tokens(result.content)
    model_name = (
        f"{result.provider_id}:{result.submodel}" if result.submodel else result.provider_id
    )
    return {
        "id": f"chatcmpl-{uuid.uuid4().hex[:24]}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": model_name if requested_model == "auto" else requested_model,
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": result.content,
                },
                "finish_reason": "stop",
            }
        ],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
        "bridge": {
            "provider": result.provider_id,
            "requested_model": requested_model,
            "attempts": [
                {
                    "provider": a.provider,
                    "ok": a.ok,
                    "code": a.code,
                    "duration_ms": a.duration_ms,
                }
                for a in result.attempts
            ],
        },
    }


async def format_openai_stream(
    result: BridgeResult,
    requested_model: str,
) -> AsyncIterator[str]:
    """Yield OpenAI-compatible SSE `chat.completion.chunk` events."""
    completion_id = f"chatcmpl-{uuid.uuid4().hex[:24]}"
    created = int(time.time())
    model_name = (
        f"{result.provider_id}:{result.submodel}"
        if (requested_model == "auto" and result.submodel)
        else (result.provider_id if requested_model == "auto" else requested_model)
    )

    first_chunk = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [
            {
                "index": 0,
                "delta": {"role": "assistant", "content": result.content},
                "finish_reason": None,
            }
        ],
    }
    yield f"data: {json.dumps(first_chunk, ensure_ascii=False)}\n\n"

    end_chunk = {
        "id": completion_id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [
            {
                "index": 0,
                "delta": {},
                "finish_reason": "stop",
            }
        ],
    }
    yield f"data: {json.dumps(end_chunk, ensure_ascii=False)}\n\n"
    yield "data: [DONE]\n\n"
