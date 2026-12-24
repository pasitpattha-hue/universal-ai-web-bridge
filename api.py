"""OpenAI-compatible FastAPI server for Universal Free AI Web Bridge."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from adapters.exceptions import ProviderError
from bridge_service import BridgeService, format_openai_response, format_openai_stream
from browser_manager import BrowserManager
from config import ProvidersConfig, Settings, load_providers_config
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


def create_app(
    *,
    settings: Settings | None = None,
    providers_config: ProvidersConfig | None = None,
    browser_manager: BrowserManager | None = None,
    bridge_service: BridgeService | None = None,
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

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    async def web_dashboard() -> HTMLResponse:
        return HTMLResponse(content=DASHBOARD_HTML)

    @app.get("/health")
    async def health() -> dict[str, Any]:
        enabled = [p.id for p in providers_cfg.get_enabled_providers()]
        disabled = [p.id for p in providers_cfg.providers.values() if not p.enabled]
        fallback = [p.id for p in providers_cfg.get_fallback_providers()]
        browser_status = browser_mgr.get_status()
        return {
            "status": "ok",
            "host": cfg.host,
            "port": cfg.port,
            "browser": browser_status,
            "enabled_providers": enabled,
            "disabled_providers": disabled,
            "fallback_order": fallback,
            "open_tabs": list(browser_status.get("open_tabs", {}).keys()),
        }

    @app.get("/v1/models", dependencies=[Depends(verify_auth)])
    @app.get("/models", dependencies=[Depends(verify_auth)], include_in_schema=False)
    @app.get("/v1/v1/models", dependencies=[Depends(verify_auth)], include_in_schema=False)
    async def list_models() -> dict[str, Any]:
        created = int(time.time())
        enabled = providers_cfg.get_enabled_providers()
        fallback_ids = [p.id for p in providers_cfg.get_fallback_providers()]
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
