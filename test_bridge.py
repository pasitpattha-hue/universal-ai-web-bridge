"""Unit and integration tests for Universal Free AI Web Bridge.

Run offline tests:
    pytest -v test_bridge.py

Run live smoke test against a running bridge server:
    python test_bridge.py --live --model duckai
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sqlite3
import sys
import time
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from adapters import AiPassAdapter, BaseWebAdapter, DuckAIAdapter, GeminiAdapter, get_adapter
from adapters.exceptions import (
    ChallengeRequiredError,
    ProviderDisabledError,
    ProviderNotFoundError,
    RateLimitError,
    SessionExpiredError,
)
from api import create_app
from bridge_service import BridgeService
from browser_manager import BrowserManager, TabState
from config import (
    DEFAULT_INPUT_SELECTOR,
    DEFAULT_RESPONSE_SELECTOR,
    ProviderConfig,
    ProvidersConfig,
    Settings,
    add_or_update_provider,
    delete_provider_from_config,
    load_providers_config,
    validate_provider_id,
)
from configure_cherry import PROVIDER_ID as CHERRY_PROVIDER_ID, configure_cherry_db
from main import _build_setup_chrome_cmd

PROJECT_ROOT = Path(__file__).resolve().parent
PROVIDERS_PATH = PROJECT_ROOT / "providers.json"

EXPECTED_PROVIDERS = {
    # Thai / Multi-Model
    "aipass",
    "lmarena",
    "duckai",
    "huggingchat",
    # Chinese AI
    "qwen",
    "deepseek",
    "dola",
    "kimi",
    "zai",
    "minimax",
    # Global AI
    "chatgpt",
    "gemini",
    "claude",
    "grok",
    "mistral",
    "perplexity",
}


def _make_settings(**overrides) -> Settings:
    defaults = {
        "host": "127.0.0.1",
        "port": 8000,
        "browser_mode": "offscreen",
        "browser_profile_dir": "./browser_profile",
        "idle_timeout_seconds": 600,
        "idle_check_interval_seconds": 30,
        "response_timeout_seconds": 30,
        "providers_file": str(PROVIDERS_PATH),
        "api_key": "",
        "log_level": "WARNING",
    }
    defaults.update(overrides)
    return Settings(**defaults)


def _make_fake_browser() -> MagicMock:
    mgr = MagicMock()
    locks: dict[str, asyncio.Lock] = {}

    def get_lock(pid: str) -> asyncio.Lock:
        if pid not in locks:
            locks[pid] = asyncio.Lock()
        return locks[pid]

    mgr.get_lock.side_effect = get_lock
    mgr.acquire_page = AsyncMock(return_value=MagicMock(url="about:blank"))
    mgr.close_tab = AsyncMock(return_value=True)
    mgr.touch = MagicMock()
    mgr.get_status.return_value = {
        "running": True,
        "mode": "offscreen",
        "profile_dir": "test_profile",
        "idle_timeout_seconds": 600,
        "open_tab_count": 0,
        "open_tabs": {},
    }
    return mgr


# ---------------------------------------------------------------------------
# Config & Adapter Registry Tests
# ---------------------------------------------------------------------------


def test_providers_json_contains_all_16_platforms() -> None:
    cfg = load_providers_config(PROVIDERS_PATH)
    assert set(cfg.providers.keys()) == EXPECTED_PROVIDERS
    for pid, p in cfg.providers.items():
        assert p.id == pid
        assert p.url.startswith("https://")
        assert p.input_selector.strip()
        assert p.response_selector.strip()
        assert p.display_name.strip()


def test_adapter_registry_and_generic_fallback() -> None:
    cfg = load_providers_config(PROVIDERS_PATH)
    assert isinstance(get_adapter(cfg.providers["aipass"]), AiPassAdapter)
    assert isinstance(get_adapter(cfg.providers["duckai"]), DuckAIAdapter)
    assert isinstance(get_adapter(cfg.providers["gemini"]), GeminiAdapter)
    assert type(get_adapter(cfg.providers["deepseek"])) is BaseWebAdapter

    custom_cfg = ProviderConfig(
        id="new_site",
        display_name="New Free AI",
        url="https://example.com/",
        adapter="nonexistent_plugin_xyz",
        input_selector="textarea",
        response_selector=".answer",
    )
    assert type(get_adapter(custom_cfg)) is BaseWebAdapter


def test_format_messages_single_and_multiturn() -> None:
    cfg = load_providers_config(PROVIDERS_PATH)
    adapter = get_adapter(cfg.providers["duckai"])

    assert adapter.format_messages([{"role": "user", "content": "สวัสดี"}]) == "สวัสดี"

    multi = adapter.format_messages(
        [
            {"role": "system", "content": "Be concise."},
            {"role": "user", "content": "Hi"},
            {"role": "assistant", "content": "Hello!"},
            {"role": "user", "content": "2+2?"},
        ]
    )
    assert "System instruction:" in multi
    assert "Be concise." in multi
    assert "User: 2+2?" in multi
    assert multi.endswith("Assistant:")


def test_build_setup_chrome_cmd_uses_persistent_profile_without_automation() -> None:
    chrome = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    profile = Path(r"C:\bridge\browser_profile")
    urls = ["https://de.aipass.net/", "https://gemini.google.com/"]
    cmd = _build_setup_chrome_cmd(chrome, profile, urls)
    assert cmd[0] == str(chrome)
    assert f"--user-data-dir={profile}" in cmd
    assert "--window-size=1280,800" in cmd
    assert urls[0] in cmd and urls[1] in cmd
    assert not any("automation" in part.lower() for part in cmd)


def test_parse_model_splits_submodel() -> None:
    assert BridgeService.parse_model("auto") == ("auto", None)
    assert BridgeService.parse_model("aipass") == ("aipass", None)
    assert BridgeService.parse_model("aipass:gpt-4o") == ("aipass", "gpt-4o")
    assert BridgeService.parse_model("GEMINI:2.5-Flash") == ("gemini", "2.5-Flash")


# ---------------------------------------------------------------------------
# API Endpoints Tests
# ---------------------------------------------------------------------------


def test_root_web_ui_returns_html() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with TestClient(app) as client:
        resp = client.get("/")
        assert resp.status_code == 200
        assert "text/html" in resp.headers["content-type"]
        assert "Universal Free AI Web Bridge" in resp.text


def test_desktop_client_route_aliases_and_cors() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()

    class FakeAdapter:
        async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
            return "alias-ok"

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with patch("bridge_service.get_adapter", return_value=FakeAdapter()):
        with TestClient(app) as client:
            for path in ("/models", "/v1/v1/models"):
                r = client.get(path, headers={"Origin": "app://cherry-studio"})
                assert r.status_code == 200
                assert r.headers.get("access-control-allow-origin") == "*"
                assert len(r.json()["data"]) == 17

            for path in ("/chat/completions", "/v1/v1/chat/completions"):
                r = client.post(
                    path,
                    json={"model": "duckai", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert r.status_code == 200
                assert r.json()["choices"][0]["message"]["content"] == "alias-ok"


def test_configure_cherry_db_is_idempotent_with_backup(tmp_path: Path) -> None:
    db_path = tmp_path / "cherrystudio.sqlite"
    con = sqlite3.connect(str(db_path))
    con.executescript(
        """
        CREATE TABLE user_provider (
            provider_id text PRIMARY KEY NOT NULL,
            preset_provider_id text,
            name text NOT NULL,
            logo_key text,
            endpoint_configs text,
            default_chat_endpoint text,
            api_keys text DEFAULT '[]',
            auth_config text,
            provider_settings text,
            is_enabled integer DEFAULT false NOT NULL,
            order_key text NOT NULL,
            created_at integer NOT NULL,
            updated_at integer NOT NULL
        );
        CREATE TABLE user_model (
            id text PRIMARY KEY NOT NULL,
            provider_id text NOT NULL,
            model_id text NOT NULL,
            preset_model_id text,
            name text,
            description text,
            `group` text,
            capabilities text,
            input_modalities text,
            output_modalities text,
            endpoint_types text,
            context_window integer,
            max_input_tokens integer,
            max_output_tokens integer,
            supports_streaming integer,
            reasoning text,
            parameters text,
            pricing text,
            is_enabled integer DEFAULT true NOT NULL,
            is_hidden integer DEFAULT false NOT NULL,
            is_deprecated integer DEFAULT false NOT NULL,
            order_key text NOT NULL,
            notes text,
            created_at integer NOT NULL,
            updated_at integer NOT NULL,
            FOREIGN KEY (provider_id) REFERENCES user_provider(provider_id) ON DELETE cascade,
            CONSTRAINT user_model_custom_config_check CHECK(
                preset_model_id IS NOT NULL OR (name IS NOT NULL AND capabilities IS NOT NULL AND supports_streaming IS NOT NULL)
            )
        );
        INSERT INTO user_provider (provider_id, name, order_key, created_at, updated_at)
        VALUES ('ollama', 'Ollama', 'b0B', 1000, 1000);
        """
    )
    con.commit()
    con.close()

    providers_cfg = load_providers_config(PROVIDERS_PATH)
    res1 = configure_cherry_db(db_path, providers_cfg, base_url="http://127.0.0.1:8000/v1")
    res2 = configure_cherry_db(db_path, providers_cfg, base_url="http://127.0.0.1:8000/v1")
    assert res1["integrity"] == "ok"
    assert res1["model_count"] == 17
    assert res2["order_key"] == "b0C"
    assert (tmp_path / "cherrystudio.sqlite.pre-bridge.bak").is_file()

    con = sqlite3.connect(str(db_path))
    p_count = con.execute("SELECT COUNT(*) FROM user_provider WHERE provider_id = ?", (CHERRY_PROVIDER_ID,)).fetchone()[0]
    m_count = con.execute("SELECT COUNT(*) FROM user_model WHERE provider_id = ? AND is_enabled = 1", (CHERRY_PROVIDER_ID,)).fetchone()[0]
    con.close()
    assert p_count == 1
    assert m_count == 17


def test_provider_validation_and_persistence(tmp_path: Path) -> None:
    cfg_path = tmp_path / "providers.json"
    cfg_path.write_text(PROVIDERS_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    with pytest.raises(ValueError):
        validate_provider_id("auto")
    with pytest.raises(ValueError):
        validate_provider_id("bad id!")
    assert validate_provider_id("  Poe_AI ") == "poe_ai"

    new_p = ProviderConfig(
        id="poe",
        display_name="Poe AI",
        group="global",
        url="https://poe.com/",
        enabled=True,
        requires_login=True,
        input_selector=DEFAULT_INPUT_SELECTOR,
        response_selector=DEFAULT_RESPONSE_SELECTOR,
    )
    updated = add_or_update_provider(cfg_path, new_p, add_to_fallback=True, add_to_setup_defaults=True)
    assert "poe" in updated.providers
    assert "poe" in updated.fallback_order
    assert "poe" in updated.setup_defaults

    after_del = delete_provider_from_config(cfg_path, "poe")
    assert "poe" not in after_del.providers
    assert "poe" not in after_del.fallback_order
    assert "poe" not in after_del.setup_defaults


def test_provider_crud_api_hot_reloads(tmp_path: Path) -> None:
    cfg_path = tmp_path / "providers.json"
    cfg_path.write_text(PROVIDERS_PATH.read_text(encoding="utf-8"), encoding="utf-8")
    settings = _make_settings(providers_file=str(cfg_path))
    fake_browser = _make_fake_browser()

    app = create_app(
        settings=settings,
        providers_config=load_providers_config(cfg_path),
        browser_manager=fake_browser,
    )
    with TestClient(app) as client:
        # 1) Create with blank selectors -> fills smart defaults & hot-reloads /v1/models
        r_create = client.post(
            "/v1/providers",
            json={
                "id": "poe",
                "display_name": "Poe AI",
                "url": "https://poe.com/",
                "group": "global",
                "requires_login": True,
            },
        )
        assert r_create.status_code == 201
        created = r_create.json()["provider"]
        assert created["id"] == "poe"
        assert created["input_selector"] == DEFAULT_INPUT_SELECTOR
        assert created["response_selector"] == DEFAULT_RESPONSE_SELECTOR

        models_after_add = [m["id"] for m in client.get("/v1/models").json()["data"]]
        assert "poe" in models_after_add
        assert "poe" in client.get("/health").json()["enabled_providers"]

        # 2) Patch enabled=False -> immediately removed from /v1/models
        r_patch = client.patch("/v1/providers/poe", json={"enabled": False})
        assert r_patch.status_code == 200
        models_after_disable = [m["id"] for m in client.get("/v1/models").json()["data"]]
        assert "poe" not in models_after_disable

        # 3) Delete -> removes from config and closes open tab
        r_del = client.delete("/v1/providers/poe")
        assert r_del.status_code == 200
        fake_browser.close_tab.assert_awaited_with("poe")
        all_ids = [p["id"] for p in client.get("/v1/providers").json()["providers"]]
        assert "poe" not in all_ids


def test_runtime_state_colors_ready_working_error() -> None:
    settings = _make_settings(auto_popup_login=False)
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()
    fake_browser.is_running = True

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )

    class ExpiredAdapter:
        async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
            raise SessionExpiredError("deepseek", "login required")

    with TestClient(app) as client:
        h0 = client.get("/health").json()
        assert h0["state"] == "ready"

        with patch("bridge_service.get_adapter", return_value=ExpiredAdapter()):
            r = client.post(
                "/v1/chat/completions",
                json={"model": "deepseek", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert r.status_code == 401

        h1 = client.get("/health").json()
        assert h1["state"] == "error"
        assert "deepseek" in h1["runtime"]["needs_login"]

        r_clear = client.post("/v1/auth/clear-error")
        assert r_clear.status_code == 200
        assert r_clear.json()["state"] == "ready"
        assert client.get("/health").json()["state"] == "ready"


def test_relogin_endpoint_triggers_relogin() -> None:
    settings = _make_settings(auto_popup_login=False)
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()
    fake_browser.is_running = True

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    service = app.state.bridge_service
    with patch.object(service, "schedule_relogin", return_value=["deepseek"]) as mock_sched:
        with TestClient(app) as client:
            r = client.post("/v1/auth/relogin/deepseek")
            assert r.status_code == 202
            assert r.json() == {"status": "relogin_started", "providers": ["deepseek"]}
            mock_sched.assert_called_once_with("deepseek", is_auto=False)


def test_tray_icon_generator_colors() -> None:
    from tray_app import make_status_icon

    blue = make_status_icon("ready", size=64).getpixel((32, 10))
    green = make_status_icon("working", size=64).getpixel((32, 10))
    red = make_status_icon("error", size=64).getpixel((32, 10))
    # ready -> Blue dominant, working -> Green dominant, error -> Red dominant
    assert blue[2] > blue[0] and blue[2] > blue[1]
    assert green[1] > green[0] and green[1] > green[2]
    assert red[0] > red[1] and red[0] > red[2]


def test_models_and_health_endpoints() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    providers_cfg.providers["minimax"].enabled = False
    fake_browser = _make_fake_browser()

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with TestClient(app) as client:
        models_resp = client.get("/v1/models")
        assert models_resp.status_code == 200
        model_ids = [m["id"] for m in models_resp.json()["data"]]
        assert "auto" in model_ids
        assert "aipass" in model_ids
        assert "minimax" not in model_ids
        assert len(model_ids) == 16  # 1 auto + 15 enabled

        health_resp = client.get("/health")
        assert health_resp.status_code == 200
        body = health_resp.json()
        assert body["status"] == "ok"
        assert "minimax" in body["disabled_providers"]
        assert body["open_tabs"] == []
        assert body["browser"]["open_tab_count"] == 0


def test_direct_chat_completion_and_submodel() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()
    captured: dict[str, object] = {}

    class FakeAdapter:
        async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
            captured["submodel"] = submodel
            captured["messages"] = messages
            return "สวัสดีจาก AiPASS"

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with patch("bridge_service.get_adapter", return_value=FakeAdapter()):
        with TestClient(app) as client:
            resp = client.post(
                "/v1/chat/completions",
                json={
                    "model": "aipass:typhoon-2",
                    "messages": [{"role": "user", "content": "Hello"}],
                },
            )
            assert resp.status_code == 200
            assert resp.headers["X-Bridge-Provider"] == "aipass"
            data = resp.json()
            assert data["choices"][0]["message"]["content"] == "สวัสดีจาก AiPASS"
            assert data["bridge"]["provider"] == "aipass"
            assert captured["submodel"] == "typhoon-2"


def test_unknown_and_disabled_provider_errors() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    providers_cfg.providers["dola"].enabled = False
    fake_browser = _make_fake_browser()

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with TestClient(app) as client:
        r_unknown = client.post(
            "/v1/chat/completions",
            json={"model": "does-not-exist", "messages": [{"role": "user", "content": "Hi"}]},
        )
        assert r_unknown.status_code == 404
        assert r_unknown.json()["error"]["code"] == "model_not_found"

        r_disabled = client.post(
            "/v1/chat/completions",
            json={"model": "dola", "messages": [{"role": "user", "content": "Hi"}]},
        )
        assert r_disabled.status_code == 400
        assert r_disabled.json()["error"]["code"] == "provider_disabled"


def test_auto_fallback_skips_rate_limit_session_and_challenge() -> None:
    settings = _make_settings()
    providers_cfg = ProvidersConfig(
        fallback_order=["aipass", "deepseek", "qwen", "duckai"],
        providers={
            "aipass": ProviderConfig(
                id="aipass", display_name="AiPASS", url="https://de.aipass.net/",
                input_selector="textarea", response_selector=".resp",
            ),
            "deepseek": ProviderConfig(
                id="deepseek", display_name="DeepSeek", url="https://chat.deepseek.com/",
                input_selector="textarea", response_selector=".resp",
            ),
            "qwen": ProviderConfig(
                id="qwen", display_name="Qwen", url="https://chat.qwen.ai/",
                input_selector="textarea", response_selector=".resp",
            ),
            "duckai": ProviderConfig(
                id="duckai", display_name="Duck.ai", url="https://duck.ai/",
                input_selector="textarea", response_selector=".resp",
            ),
        },
    )
    fake_browser = _make_fake_browser()
    called: list[str] = []

    def fake_get_adapter(cfg: ProviderConfig):
        class StubAdapter:
            async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
                called.append(cfg.id)
                if cfg.id == "aipass":
                    raise RateLimitError("aipass", "429 limit")
                if cfg.id == "deepseek":
                    raise SessionExpiredError("deepseek", "login required")
                if cfg.id == "qwen":
                    raise ChallengeRequiredError("qwen", "captcha gate")
                return "Hello from Duck.ai fallback!"

        return StubAdapter()

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with patch("bridge_service.get_adapter", side_effect=fake_get_adapter):
        with TestClient(app) as client:
            resp = client.post(
                "/v1/chat/completions",
                json={"model": "auto", "messages": [{"role": "user", "content": "test"}]},
            )
            assert resp.status_code == 200
            assert resp.headers["X-Bridge-Provider"] == "duckai"
            data = resp.json()
            assert data["choices"][0]["message"]["content"] == "Hello from Duck.ai fallback!"
            assert data["model"] == "duckai"
            assert called == ["aipass", "deepseek", "qwen", "duckai"]
            assert [a["code"] for a in data["bridge"]["attempts"]] == [
                "rate_limit_exceeded",
                "session_expired",
                "challenge_required",
                None,
            ]


def test_streaming_sse_output_format() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()

    class FakeAdapter:
        async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
            return "Streamed reply"

    app = create_app(
        settings=settings,
        providers_config=providers_cfg,
        browser_manager=fake_browser,
    )
    with patch("bridge_service.get_adapter", return_value=FakeAdapter()):
        with TestClient(app) as client:
            resp = client.post(
                "/v1/chat/completions",
                json={
                    "model": "duckai",
                    "messages": [{"role": "user", "content": "Hi"}],
                    "stream": True,
                },
            )
            assert resp.status_code == 200
            assert "text/event-stream" in resp.headers["content-type"]
            assert resp.headers["X-Bridge-Provider"] == "duckai"
            events = [line for line in resp.text.splitlines() if line.startswith("data: ")]
            assert events[-1] == "data: [DONE]"
            first = json.loads(events[0].removeprefix("data: "))
            assert first["object"] == "chat.completion.chunk"
            assert first["choices"][0]["delta"]["content"] == "Streamed reply"


# ---------------------------------------------------------------------------
# Concurrency & Lazy Tab Lifecycle Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_per_provider_lock_serializes_same_and_parallelizes_different() -> None:
    settings = _make_settings()
    providers_cfg = load_providers_config(PROVIDERS_PATH)
    fake_browser = _make_fake_browser()
    service = BridgeService(settings, providers_cfg, fake_browser)

    same_active = 0
    same_max_concurrent = 0
    diff_active = 0
    diff_max_concurrent = 0

    def fake_get_adapter(cfg: ProviderConfig):
        class TimedAdapter:
            async def send_message(self, page, messages, *, submodel=None, timeout_sec=120):
                nonlocal same_active, same_max_concurrent, diff_active, diff_max_concurrent
                content = messages[0]["content"]
                if content == "same":
                    same_active += 1
                    same_max_concurrent = max(same_max_concurrent, same_active)
                    await asyncio.sleep(0.05)
                    same_active -= 1
                else:
                    diff_active += 1
                    diff_max_concurrent = max(diff_max_concurrent, diff_active)
                    await asyncio.sleep(0.08)
                    diff_active -= 1
                return f"ok:{cfg.id}"

        return TimedAdapter()

    with patch("bridge_service.get_adapter", side_effect=fake_get_adapter):
        await asyncio.gather(
            service.chat_completion("qwen", [{"role": "user", "content": "same"}]),
            service.chat_completion("qwen", [{"role": "user", "content": "same"}]),
        )
        assert same_max_concurrent == 1

        await asyncio.gather(
            service.chat_completion("qwen", [{"role": "user", "content": "diff"}]),
            service.chat_completion("deepseek", [{"role": "user", "content": "diff"}]),
        )
        assert diff_max_concurrent == 2


@pytest.mark.asyncio
async def test_lazy_tab_idle_reaper_closes_expired_unlocked_tabs() -> None:
    settings = _make_settings(idle_timeout_seconds=60)
    mgr = BrowserManager(settings)
    now = time.monotonic()

    idle_page = MagicMock()
    idle_page.is_closed.return_value = False
    idle_page.close = AsyncMock()
    idle_page.url = "https://chat.qwen.ai/"

    active_page = MagicMock()
    active_page.is_closed.return_value = False
    active_page.close = AsyncMock()
    active_page.url = "https://duck.ai/"

    busy_page = MagicMock()
    busy_page.is_closed.return_value = False
    busy_page.close = AsyncMock()
    busy_page.url = "https://de.aipass.net/"

    mgr._tabs["qwen"] = TabState(page=idle_page, opened_at=now - 200, last_used=now - 120)
    mgr._tabs["duckai"] = TabState(page=active_page, opened_at=now - 30, last_used=now - 10)
    mgr._tabs["aipass"] = TabState(page=busy_page, opened_at=now - 200, last_used=now - 120)

    # Lock aipass to simulate an in-flight request
    async with mgr.get_lock("aipass"):
        closed = await mgr.reap_idle_tabs(now=now)

    assert closed == ["qwen"]
    idle_page.close.assert_awaited_once()
    active_page.close.assert_not_awaited()
    busy_page.close.assert_not_awaited()
    assert "qwen" not in mgr._tabs
    assert "duckai" in mgr._tabs
    assert "aipass" in mgr._tabs


# ---------------------------------------------------------------------------
# Optional Live Smoke Test CLI
# ---------------------------------------------------------------------------


def _run_live_test(base_url: str, model: str, prompt: str) -> int:
    print(f"Testing live bridge at {base_url} with model='{model}' ...")
    with httpx.Client(base_url=base_url, timeout=150.0) as client:
        h = client.get("/health")
        print("GET /health ->", h.status_code, h.json().get("open_tabs"))
        m = client.get("/v1/models")
        print("GET /v1/models ->", m.status_code, f"{len(m.json().get('data', []))} models")
        r = client.post(
            "/v1/chat/completions",
            json={"model": model, "messages": [{"role": "user", "content": prompt}]},
        )
        print("POST /v1/chat/completions ->", r.status_code, "provider:", r.headers.get("X-Bridge-Provider"))
        print(json.dumps(r.json(), ensure_ascii=False, indent=2))
        return 0 if r.status_code == 200 else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Test Universal Free AI Web Bridge")
    parser.add_argument("--live", action="store_true", help="Run live HTTP test against running bridge")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Bridge base URL")
    parser.add_argument("--model", default="auto", help="Model ID to test")
    parser.add_argument("--prompt", default="Reply with only: OK", help="Test prompt")
    args = parser.parse_args()

    if args.live:
        raise SystemExit(_run_live_test(args.url, args.model, args.prompt))
    raise SystemExit(pytest.main([__file__, "-v"]))
