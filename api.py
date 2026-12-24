"""OpenAI-compatible FastAPI server for Universal Free AI Web Bridge."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from adapters.exceptions import ProviderError
from bridge_service import BridgeService, format_openai_response, format_openai_stream
from browser_manager import BrowserManager
from config import (
    DEFAULT_INPUT_SELECTOR,
    DEFAULT_RESPONSE_SELECTOR,
    DEFAULT_STOP_SELECTOR,
    DEFAULT_SUBMIT_SELECTOR,
    ProviderConfig,
    ProvidersConfig,
    Settings,
    add_or_update_provider,
    delete_provider_from_config,
    load_providers_config,
    update_provider_fields,
    validate_provider_id,
)
from web_ui import DASHBOARD_HTML

logger = logging.getLogger(__name__)


class ChatMessage(BaseModel):
    role: str
    content: Any


class ChatCompletionRequest(BaseModel):
    model: str = "auto"
    messages: list[ChatMessage] = Field(min_length=1)
    stream: bool = False
    temperature: float | None = None
    max_tokens: int | None = None


class ProviderCreateRequest(BaseModel):
    id: str
    display_name: str
    url: str
    group: str = "other"
    requires_login: bool = True
    enabled: bool = True
    adapter: str = "base"
    input_selector: str = ""
    submit_selector: str = ""
    response_selector: str = ""
    stop_button_selector: str = ""
    add_to_fallback: bool = True
    add_to_setup_defaults: bool = True


class ProviderUpdateRequest(BaseModel):
    display_name: str | None = None
    url: str | None = None
    group: str | None = None
    enabled: bool | None = None
    requires_login: bool | None = None
    input_selector: str | None = None
    submit_selector: str | None = None
    response_selector: str | None = None
    stop_button_selector: str | None = None


def create_app(
    *,
    settings: Settings | None = None,
    providers_config: ProvidersConfig | None = None,
    browser_manager: BrowserManager | None = None,
    bridge_service: BridgeService | None = None,
    on_show_ui: Callable[[], None] | None = None,
) -> FastAPI:
    """Create the FastAPI app with optional dependency injection for testing."""
    cfg = settings or Settings()
    providers_cfg = providers_config or load_providers_config(cfg.providers_path)
    owns_browser = browser_manager is None and bridge_service is None
    browser_mgr = browser_manager or BrowserManager(cfg)
    service = bridge_service or BridgeService(cfg, providers_cfg, browser_mgr)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        if owns_browser:
            await browser_mgr.start(mode=cfg.browser_mode, enable_reaper=True)
        try:
            yield
        finally:
            if owns_browser:
                await browser_mgr.stop()

    app = FastAPI(
        title="Universal Free AI Web Bridge",
        version="1.0.0",
        description="Local OpenAI-compatible bridge across free web AI chat platforms.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.state.settings = cfg
    app.state.providers_config = providers_cfg
    app.state.browser_manager = browser_mgr
    app.state.bridge_service = service

    async def verify_auth(authorization: str | None = Header(default=None)) -> None:
        if not cfg.api_key:
            return
        expected = f"Bearer {cfg.api_key}"
        if authorization != expected:
            raise HTTPException(
                status_code=401,
                detail={
                    "error": {
                        "message": "Invalid or missing API key",
                        "type": "authentication_error",
                        "code": "invalid_api_key",
                    }
                },
            )

    @app.exception_handler(ProviderError)
    async def handle_provider_error(_: Request, exc: ProviderError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "message": exc.message,
                    "type": exc.code,
                    "code": exc.code,
                    "provider": exc.provider,
                }
            },
        )

    def _current_providers() -> ProvidersConfig:
        return app.state.providers_config

    def _set_providers(new_cfg: ProvidersConfig) -> None:
        app.state.providers_config = new_cfg
        service.providers_config = new_cfg

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def web_dashboard() -> HTMLResponse:
        return HTMLResponse(content=DASHBOARD_HTML)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        pcfg = _current_providers()
        enabled = [p.id for p in pcfg.get_enabled_providers()]
        disabled = [p.id for p in pcfg.providers.values() if not p.enabled]
        fallback = [p.id for p in pcfg.get_fallback_providers()]
        browser_status = browser_mgr.get_status()
        runtime = service.get_runtime_state()
        return {
            "status": "ok",
            "state": runtime["state"],
            "runtime": runtime,
            "host": cfg.host,
            "port": cfg.port,
            "browser": browser_status,
            "enabled_providers": enabled,
            "disabled_providers": disabled,
            "fallback_order": fallback,
            "open_tabs": list(browser_status.get("open_tabs", {}).keys()),
        }

    @app.post("/v1/auth/relogin", status_code=202, dependencies=[Depends(verify_auth)])
    async def trigger_relogin_all() -> dict[str, Any]:
        targets = service.schedule_relogin(None, is_auto=False)
        return {"status": "relogin_started", "providers": targets}

    @app.post("/v1/auth/relogin/{provider_id}", status_code=202, dependencies=[Depends(verify_auth)])
    async def trigger_relogin_provider(provider_id: str) -> dict[str, Any]:
        pid = provider_id.strip().lower()
        if _current_providers().get_provider(pid) is None:
            raise HTTPException(status_code=404, detail=f"Provider '{pid}' not found")
        targets = service.schedule_relogin(pid, is_auto=False)
        return {"status": "relogin_started", "providers": targets}

    @app.post("/v1/auth/clear-error", dependencies=[Depends(verify_auth)])
    async def clear_runtime_error() -> dict[str, Any]:
        service.clear_error()
        return {"status": "ok", "state": service.get_runtime_state()["state"]}

    @app.post("/v1/ui/show", include_in_schema=False)
    async def show_ui_window() -> dict[str, Any]:
        if on_show_ui is not None:
            on_show_ui()
            return {"status": "shown"}
        return {"status": "no_ui_attached"}

    @app.get("/v1/providers", dependencies=[Depends(verify_auth)])
    async def list_providers() -> dict[str, Any]:
        pcfg = _current_providers()
        return {
            "providers": [p.model_dump() for p in pcfg.providers.values()],
            "fallback_order": list(pcfg.fallback_order),
            "setup_defaults": list(pcfg.setup_defaults),
        }

    @app.post("/v1/providers", status_code=201, dependencies=[Depends(verify_auth)])
    async def create_provider(payload: ProviderCreateRequest) -> dict[str, Any]:
        try:
            pid = validate_provider_id(payload.id)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        url = payload.url.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            raise HTTPException(status_code=400, detail="URL must start with http:// or https://")

        display_name = payload.display_name.strip() or pid
        provider = ProviderConfig(
            id=pid,
            display_name=display_name,
            group=(payload.group or "other").strip().lower(),
            url=url,
            enabled=payload.enabled,
            requires_login=payload.requires_login,
            adapter=(payload.adapter or "base").strip().lower(),
            input_selector=payload.input_selector.strip() or DEFAULT_INPUT_SELECTOR,
            submit_selector=payload.submit_selector.strip() or DEFAULT_SUBMIT_SELECTOR,
            response_selector=payload.response_selector.strip() or DEFAULT_RESPONSE_SELECTOR,
            stop_button_selector=payload.stop_button_selector.strip() or DEFAULT_STOP_SELECTOR,
            login_indicators=(
                ["button:has-text('Sign in')", "button:has-text('Log in')", "input[type='password']"]
                if payload.requires_login
                else []
            ),
            rate_limit_keywords=["rate limit", "too many requests", "limit reached", "quota"],
        )
        new_cfg = add_or_update_provider(
            cfg.providers_path,
            provider,
            add_to_fallback=payload.add_to_fallback,
            add_to_setup_defaults=payload.add_to_setup_defaults,
        )
        _set_providers(new_cfg)
        return {"status": "ok", "provider": new_cfg.providers[pid].model_dump()}

    @app.patch("/v1/providers/{provider_id}", dependencies=[Depends(verify_auth)])
    async def patch_provider(provider_id: str, payload: ProviderUpdateRequest) -> dict[str, Any]:
        updates = payload.model_dump(exclude_none=True)
        if "url" in updates and not (
            updates["url"].startswith("http://") or updates["url"].startswith("https://")
        ):
            raise HTTPException(status_code=400, detail="URL must start with http:// or https://")
        try:
            new_cfg = update_provider_fields(cfg.providers_path, provider_id, updates)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Provider '{provider_id}' not found") from exc
        _set_providers(new_cfg)
        pid = provider_id.strip().lower()
        return {"status": "ok", "provider": new_cfg.providers[pid].model_dump()}

    @app.delete("/v1/providers/{provider_id}", dependencies=[Depends(verify_auth)])
    async def remove_provider(provider_id: str) -> dict[str, Any]:
        pid = provider_id.strip().lower()
        try:
            new_cfg = delete_provider_from_config(cfg.providers_path, pid)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Provider '{pid}' not found") from exc
        await browser_mgr.close_tab(pid)
        _set_providers(new_cfg)
        return {"status": "ok", "deleted": pid}

    @app.post("/v1/providers/reload", dependencies=[Depends(verify_auth)])
    async def reload_providers() -> dict[str, Any]:
        new_cfg = load_providers_config(cfg.providers_path)
        _set_providers(new_cfg)
        return {
            "status": "ok",
            "total": len(new_cfg.providers),
            "enabled": len(new_cfg.get_enabled_providers()),
        }

    @app.get("/v1/models", dependencies=[Depends(verify_auth)])
    @app.get("/models", dependencies=[Depends(verify_auth)], include_in_schema=False)
    @app.get("/v1/v1/models", dependencies=[Depends(verify_auth)], include_in_schema=False)
    async def list_models() -> dict[str, Any]:
        pcfg = _current_providers()
        created = int(time.time())
        enabled = pcfg.get_enabled_providers()
        fallback_ids = [p.id for p in pcfg.get_fallback_providers()]
        models: list[dict[str, Any]] = [
            {
                "id": "auto",
                "object": "model",
                "created": created,
                "owned_by": "universal-ai-web-bridge",
                "description": f"Auto fallback: {' -> '.join(fallback_ids)}",
            }
        ]
        for p in enabled:
            models.append(
                {
                    "id": p.id,
                    "object": "model",
                    "created": created,
                    "owned_by": p.group,
                    "description": p.display_name,
                    "url": p.url,
                    "requires_login": p.requires_login,
                    "adapter": p.adapter,
                }
            )
        return {"object": "list", "data": models}

    @app.post("/v1/chat/completions", dependencies=[Depends(verify_auth)])
    @app.post("/chat/completions", dependencies=[Depends(verify_auth)], include_in_schema=False)
    @app.post("/v1/v1/chat/completions", dependencies=[Depends(verify_auth)], include_in_schema=False)
    async def chat_completions(payload: ChatCompletionRequest) -> Any:
        messages = [m.model_dump() for m in payload.messages]
        result = await service.chat_completion(model=payload.model, messages=messages)
        headers = {"X-Bridge-Provider": result.provider_id}

        if payload.stream:
            return StreamingResponse(
                format_openai_stream(result, payload.model),
                media_type="text/event-stream",
                headers={
                    **headers,
                    "Cache-Control": "no-cache",
                    "Connection": "keep-alive",
                },
            )

        body = format_openai_response(result, payload.model, messages)
        return JSONResponse(content=body, headers=headers)

    return app
