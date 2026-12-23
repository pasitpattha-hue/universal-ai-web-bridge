"""Adapter registry with dynamic plugin discovery from `adapters/<name>.py`."""

from __future__ import annotations

import importlib
import inspect
import logging

from config import ProviderConfig

from .aipass import AiPassAdapter
from .base import BaseWebAdapter
from .duckai import DuckAIAdapter
from .gemini import GeminiAdapter

logger = logging.getLogger(__name__)

ADAPTER_REGISTRY: dict[str, type[BaseWebAdapter]] = {
    "base": BaseWebAdapter,
    "aipass": AiPassAdapter,
    "duckai": DuckAIAdapter,
    "gemini": GeminiAdapter,
}


def _discover_adapter_class(name: str) -> type[BaseWebAdapter] | None:
    """Dynamically load a custom adapter plugin from `adapters.<name>`."""
    try:
        module = importlib.import_module(f"{__name__}.{name}")
    except ModuleNotFoundError:
        return None
    except Exception as exc:
        logger.warning("Failed to import custom adapter '%s': %s", name, exc)
        return None

    for _, obj in inspect.getmembers(module, inspect.isclass):
        if issubclass(obj, BaseWebAdapter) and obj is not BaseWebAdapter:
            return obj
    return None


def get_adapter(config: ProviderConfig) -> BaseWebAdapter:
    """Instantiate the configured adapter for a provider, defaulting to `BaseWebAdapter`."""
    adapter_name = (config.adapter or "base").strip().lower()
    adapter_cls = ADAPTER_REGISTRY.get(adapter_name)
    if adapter_cls is None:
        discovered = _discover_adapter_class(adapter_name)
        if discovered is not None:
            ADAPTER_REGISTRY[adapter_name] = discovered
            adapter_cls = discovered
        else:
            logger.warning(
                "[%s] Unknown adapter '%s'; falling back to BaseWebAdapter",
                config.id,
                adapter_name,
            )
            adapter_cls = BaseWebAdapter
    return adapter_cls(config)


__all__ = [
    "ADAPTER_REGISTRY",
    "BaseWebAdapter",
    "AiPassAdapter",
    "DuckAIAdapter",
    "GeminiAdapter",
    "get_adapter",
]
