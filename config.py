"""Configuration loading for Universal Free AI Web Bridge."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from pydantic import BaseModel, Field

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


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
