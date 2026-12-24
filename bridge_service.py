"""Core chat routing, per-provider locking, smart fallback, and OpenAI formatting."""

from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

from adapters import get_adapter
from adapters.exceptions import (
    ChallengeRequiredError,
    ProviderDisabledError,
    ProviderError,
    ProviderNotFoundError,
    ResponseTimeoutError,
    SelectorNotFoundError,
    SessionExpiredError,
)
from browser_manager import BrowserManager, build_setup_chrome_cmd, find_system_chrome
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
        self.active_requests: int = 0
        self.active_providers: set[str] = set()
        self.relogin_in_progress: str | None = None
        self.last_error: dict[str, Any] | None = None
        self.needs_login: dict[str, dict[str, Any]] = {}
        self._relogin_lock = asyncio.Lock()
        self._last_auto_popup: dict[str, float] = {}
        self._bg_tasks: set[asyncio.Task[Any]] = set()

    def get_runtime_state(self) -> dict[str, Any]:
        """Return live state used by System Tray colors (ready=blue, working=green, error=red)."""
        if self.active_requests > 0 or self.relogin_in_progress is not None:
            state = "working"
        elif self.last_error is not None or self.needs_login or not self.browser_manager.is_running:
            state = "error"
        else:
            state = "ready"
        return {
            "state": state,
            "active_requests": self.active_requests,
            "active_providers": sorted(self.active_providers),
            "relogin_in_progress": self.relogin_in_progress,
            "last_error": self.last_error,
            "needs_login": dict(self.needs_login),
        }

    def clear_error(self) -> None:
        """Reset recorded errors and login-needed alerts."""
        self.last_error = None
        self.needs_login.clear()

    def _record_login_needed(self, cfg: ProviderConfig, exc: ProviderError) -> None:
        entry = {
            "provider": cfg.id,
            "display_name": cfg.display_name,
            "url": cfg.url,
            "code": exc.code,
            "message": exc.message,
            "at": int(time.time()),
        }
        self.needs_login[cfg.id] = entry
        self.last_error = entry

    def _record_error(self, provider_id: str, exc: ProviderError) -> None:
        self.last_error = {
            "provider": provider_id,
            "code": exc.code,
            "message": exc.message,
            "at": int(time.time()),
        }

    def _resolve_relogin_targets(self, provider_id: str | None = None) -> list[ProviderConfig]:
        if provider_id:
            cfg = self.providers_config.get_provider(provider_id.strip().lower())
            return [cfg] if cfg else []
        if self.needs_login:
            targets = [
                self.providers_config.providers[pid]
                for pid in list(self.needs_login.keys())
                if pid in self.providers_config.providers
            ]
            if targets:
                return targets
        defaults = self.providers_config.setup_defaults or list(self.providers_config.providers.keys())[:6]
        return [
            self.providers_config.providers[pid]
            for pid in defaults
            if pid in self.providers_config.providers
        ]

    def schedule_relogin(self, provider_id: str | None = None, *, is_auto: bool = False) -> list[str]:
        """Schedule regular Chrome popup for login on a background asyncio task."""
        targets = self._resolve_relogin_targets(provider_id)
        if not targets:
            return []
        key = provider_id or "all"
        if is_auto:
            now = time.monotonic()
            last = self._last_auto_popup.get(key, 0.0)
            if self.relogin_in_progress is not None or (now - last) < 60.0:
                return []
            self._last_auto_popup[key] = now

        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return []

        task = loop.create_task(self.trigger_relogin(provider_id))
        self._bg_tasks.add(task)
        task.add_done_callback(self._bg_tasks.discard)
        return [t.id for t in targets]

    async def trigger_relogin(self, provider_id: str | None = None) -> dict[str, Any]:
        """Release browser_profile, open regular Chrome for login, then restart headless bridge."""
        targets = self._resolve_relogin_targets(provider_id)
        if not targets:
            return {"status": "no_targets", "providers": []}

        chrome_exe = find_system_chrome()
        if chrome_exe is None:
            msg = "Google Chrome not found on this machine; cannot open non-automated login window."
            self.last_error = {"provider": provider_id or "all", "code": "chrome_not_found", "message": msg, "at": int(time.time())}
            return {"status": "error", "message": msg}

        async with self._relogin_lock:
            target_ids = [t.id for t in targets]
            self.relogin_in_progress = ", ".join(target_ids)
            logger.info("[relogin] Opening regular Chrome for: %s", self.relogin_in_progress)
            try:
                await self.browser_manager.stop()
                self.settings.profile_path.mkdir(parents=True, exist_ok=True)
                urls = [t.url for t in targets]
                cmd = build_setup_chrome_cmd(chrome_exe, self.settings.profile_path, urls)
                proc = subprocess.Popen(cmd)
                await asyncio.to_thread(proc.wait)
                for tid in target_ids:
                    self.needs_login.pop(tid, None)
                if not self.needs_login:
                    self.last_error = None
            except Exception as exc:
                logger.error("[relogin] Error during relogin flow: %s", exc)
                self.last_error = {
                    "provider": self.relogin_in_progress,
                    "code": "relogin_error",
                    "message": str(exc),
                    "at": int(time.time()),
                }
            finally:
                try:
                    await self.browser_manager.start(
                        mode=self.settings.browser_mode,
                        enable_reaper=True,
                    )
                except Exception as exc:
                    logger.error("[relogin] Failed to restart browser manager: %s", exc)
                    self.last_error = {
                        "provider": "browser",
                        "code": "browser_restart_failed",
                        "message": str(exc),
                        "at": int(time.time()),
                    }
                self.relogin_in_progress = None
            return {"status": "completed", "providers": target_ids}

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
        self.active_requests += 1
        self.active_providers.add(provider_id)
        try:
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
                try:
                    content = await self._invoke_provider(cfg, messages, submodel=submodel)
                except (SessionExpiredError, ChallengeRequiredError) as exc:
                    self._record_login_needed(cfg, exc)
                    if self.settings.auto_popup_login:
                        self.schedule_relogin(cfg.id, is_auto=True)
                    raise
                except ProviderError as exc:
                    self._record_error(cfg.id, exc)
                    raise
                elapsed = int((time.monotonic() - started) * 1000)
                self.needs_login.pop(cfg.id, None)
                if self.last_error and self.last_error.get("provider") == cfg.id:
                    self.last_error = None
                return BridgeResult(
                    provider_id=cfg.id,
                    submodel=submodel,
                    content=content,
                    attempts=[AttemptRecord(provider=cfg.id, ok=True, duration_ms=elapsed)],
                )

            candidates = self.providers_config.get_fallback_providers()
            if not candidates:
                err = ProviderError(
                    "auto",
                    "No enabled providers available in providers.json",
                    code="no_providers_enabled",
                    http_status=503,
                    retryable=False,
                )
                self._record_error("auto", err)
                raise err

            attempts: list[AttemptRecord] = []
            for cfg in candidates:
                started = time.monotonic()
                try:
                    logger.info("[auto] Trying provider '%s' (%s)", cfg.id, cfg.display_name)
                    content = await self._invoke_provider(cfg, messages, submodel=None)
                    elapsed = int((time.monotonic() - started) * 1000)
                    attempts.append(AttemptRecord(provider=cfg.id, ok=True, duration_ms=elapsed))
                    self.needs_login.pop(cfg.id, None)
                    if not self.needs_login:
                        self.last_error = None
                    return BridgeResult(
                        provider_id=cfg.id,
                        submodel=None,
                        content=content,
                        attempts=attempts,
                    )
                except (SessionExpiredError, ChallengeRequiredError) as exc:
                    elapsed = int((time.monotonic() - started) * 1000)
                    self._record_login_needed(cfg, exc)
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
                        "[auto] Provider '%s' needs login/verification (%s): %s — falling back",
                        cfg.id,
                        exc.code,
                        exc.message,
                    )
                    continue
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
                        self._record_error(cfg.id, exc)
                        raise
                    continue

            summary = "; ".join(f"{a.provider} ({a.code}): {a.error}" for a in attempts)
            all_err = ProviderError(
                "auto",
                f"All {len(attempts)} fallback providers failed: {summary}",
                code="all_providers_failed",
                http_status=503,
                retryable=False,
            )
            self._record_error("auto", all_err)
            if self.settings.auto_popup_login and self.needs_login:
                self.schedule_relogin(None, is_auto=True)
            raise all_err
        finally:
            self.active_requests = max(0, self.active_requests - 1)
            self.active_providers.discard(provider_id)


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
