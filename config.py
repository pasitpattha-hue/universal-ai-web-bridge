"""Configuration loading for Universal Free AI Web Bridge."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

DEFAULT_INPUT_SELECTOR = (
    "textarea, div[contenteditable='true'][role='textbox'], div[contenteditable='true'], input[type='text']"
)
DEFAULT_SUBMIT_SELECTOR = (
    "button[type='submit'], button[aria-label*='Send' i], button[aria-label*='Submit' i]"
)
DEFAULT_RESPONSE_SELECTOR = (
    ".markdown-prose, .prose, div[class*='markdown'], [data-role='assistant'], [data-message-author-role='assistant']"
)
DEFAULT_STOP_SELECTOR = "button[aria-label*='Stop' i], button:has-text('Stop')"

_PROVIDER_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")


def validate_provider_id(provider_id: str) -> str:
    """Validate and normalize a provider model ID."""
    normalized = (provider_id or "").strip().lower()
    if normalized == "auto":
        raise ValueError("Provider ID 'auto' is reserved")
    if not _PROVIDER_ID_RE.match(normalized):
        raise ValueError(
            "Provider ID must be 2-32 chars using lowercase letters, digits, '-' or '_' (e.g. 'poe', 'meta_ai')"
        )
    return normalized


class Settings(BaseModel):
    """Runtime settings sourced from environment variables / `.env`."""

    host: str = Field(default_factory=lambda: os.getenv("HOST", "127.0.0.1"))
    port: int = Field(default_factory=lambda: int(os.getenv("PORT", "8000")))
    browser_mode: str = Field(
        default_factory=lambda: os.getenv("BROWSER_MODE", "offscreen").strip().lower()
    )
    browser_profile_dir: str = Field(
        default_factory=lambda: os.getenv("BROWSER_PROFILE_DIR", "./browser_profile")
    )
    browser_channel: str = Field(
        default_factory=lambda: os.getenv("BROWSER_CHANNEL", "").strip()
    )
    auto_popup_login: bool = Field(
        default_factory=lambda: os.getenv("AUTO_POPUP_LOGIN", "true").strip().lower()
        not in {"0", "false", "no", "off"}
    )
    idle_timeout_seconds: int = Field(
        default_factory=lambda: int(os.getenv("IDLE_TIMEOUT_SECONDS", "600"))
    )
    idle_check_interval_seconds: int = Field(
        default_factory=lambda: int(os.getenv("IDLE_CHECK_INTERVAL_SECONDS", "30"))
    )
    response_timeout_seconds: int = Field(
        default_factory=lambda: int(os.getenv("RESPONSE_TIMEOUT_SECONDS", "120"))
    )
    providers_file: str = Field(
        default_factory=lambda: os.getenv("PROVIDERS_FILE", "providers.json")
    )
    api_key: str = Field(default_factory=lambda: os.getenv("API_KEY", "").strip())
    log_level: str = Field(
        default_factory=lambda: os.getenv("LOG_LEVEL", "INFO").strip().upper()
    )

    @property
    def profile_path(self) -> Path:
        p = Path(self.browser_profile_dir)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()

    @property
    def providers_path(self) -> Path:
        p = Path(self.providers_file)
        return p if p.is_absolute() else (BASE_DIR / p).resolve()


class ProviderConfig(BaseModel):
    """Schema for a single web AI provider entry in `providers.json`."""

    id: str
    display_name: str
    group: str = "other"
    url: str
    enabled: bool = True
    requires_login: bool = True
    adapter: str = "base"
    input_selector: str
    submit_selector: str = ""
    response_selector: str
    stop_button_selector: str = ""
    new_chat_selector: str = ""
    submit_key: str = "Enter"
    response_timeout_sec: int | None = None
    stable_ms: int = 1500
    login_indicators: list[str] = Field(default_factory=list)
    rate_limit_keywords: list[str] = Field(default_factory=list)
    extra: dict[str, Any] = Field(default_factory=dict)


class ProvidersConfig(BaseModel):
    """Top-level configuration stored in `providers.json`."""

    fallback_order: list[str] = Field(default_factory=list)
    setup_defaults: list[str] = Field(default_factory=list)
    providers: dict[str, ProviderConfig] = Field(default_factory=dict)

    def get_provider(self, provider_id: str) -> ProviderConfig | None:
        return self.providers.get(provider_id)

    def get_enabled_providers(self) -> list[ProviderConfig]:
        return [p for p in self.providers.values() if p.enabled]

    def get_fallback_providers(self) -> list[ProviderConfig]:
        """Return enabled providers ordered by `fallback_order`, then any remaining enabled."""
        ordered: list[ProviderConfig] = []
        seen: set[str] = set()
        for pid in self.fallback_order:
            p = self.providers.get(pid)
            if p and p.enabled and pid not in seen:
                ordered.append(p)
                seen.add(pid)
        for pid, p in self.providers.items():
            if p.enabled and pid not in seen:
                ordered.append(p)
                seen.add(pid)
        return ordered


def load_providers_config(path: Path) -> ProvidersConfig:
    """Load and validate `providers.json`, injecting dict keys as `id`."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw_providers = raw.get("providers", {})
    hydrated_providers: dict[str, dict[str, Any]] = {}
    for provider_id, cfg in raw_providers.items():
        entry = dict(cfg)
        entry["id"] = provider_id
        hydrated_providers[provider_id] = entry

    return ProvidersConfig(
        fallback_order=list(raw.get("fallback_order", [])),
        setup_defaults=list(raw.get("setup_defaults", [])),
        providers=hydrated_providers,
    )


def save_providers_config(path: Path, cfg: ProvidersConfig) -> None:
    """Atomically write `ProvidersConfig` back to `providers.json`."""
    serialized_providers: dict[str, dict[str, Any]] = {}
    for provider_id, provider in cfg.providers.items():
        data = provider.model_dump(exclude={"id"})
        serialized_providers[provider_id] = data

    payload = {
        "fallback_order": list(cfg.fallback_order),
        "setup_defaults": list(cfg.setup_defaults),
        "providers": serialized_providers,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_path, path)


def add_or_update_provider(
    path: Path,
    provider: ProviderConfig,
    *,
    add_to_fallback: bool = True,
    add_to_setup_defaults: bool = True,
) -> ProvidersConfig:
    """Persist a new or updated provider to `providers.json` and return refreshed config."""
    pid = validate_provider_id(provider.id)
    provider = provider.model_copy(update={"id": pid})
    cfg = load_providers_config(path)
    cfg.providers[pid] = provider

    if add_to_fallback and pid not in cfg.fallback_order:
        cfg.fallback_order.append(pid)
    elif not add_to_fallback and pid in cfg.fallback_order:
        cfg.fallback_order = [x for x in cfg.fallback_order if x != pid]

    if add_to_setup_defaults and pid not in cfg.setup_defaults:
        cfg.setup_defaults.append(pid)
    elif not add_to_setup_defaults and pid in cfg.setup_defaults:
        cfg.setup_defaults = [x for x in cfg.setup_defaults if x != pid]

    save_providers_config(path, cfg)
    return cfg


def update_provider_fields(
    path: Path,
    provider_id: str,
    updates: dict[str, Any],
) -> ProvidersConfig:
    """Patch fields of an existing provider in `providers.json`."""
    pid = provider_id.strip().lower()
    cfg = load_providers_config(path)
    if pid not in cfg.providers:
        raise KeyError(pid)
    clean_updates = {k: v for k, v in updates.items() if v is not None and k != "id"}
    cfg.providers[pid] = cfg.providers[pid].model_copy(update=clean_updates)
    save_providers_config(path, cfg)
    return cfg


def delete_provider_from_config(path: Path, provider_id: str) -> ProvidersConfig:
    """Remove a provider from `providers.json`, `fallback_order`, and `setup_defaults`."""
    pid = provider_id.strip().lower()
    cfg = load_providers_config(path)
    if pid not in cfg.providers:
        raise KeyError(pid)
    cfg.providers.pop(pid, None)
    cfg.fallback_order = [x for x in cfg.fallback_order if x != pid]
    cfg.setup_defaults = [x for x in cfg.setup_defaults if x != pid]
    save_providers_config(path, cfg)
    return cfg
