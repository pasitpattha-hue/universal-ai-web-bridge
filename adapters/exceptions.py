"""Typed exceptions raised by web AI adapters and bridge routing."""

from __future__ import annotations


class ProviderError(Exception):
    """Base exception for provider-level failures."""

    def __init__(
        self,
        provider: str,
        message: str,
        *,
        code: str = "provider_error",
        http_status: int = 502,
        retryable: bool = True,
    ) -> None:
        super().__init__(f"[{provider}] {message}")
        self.provider = provider
        self.message = message
        self.code = code
        self.http_status = http_status
        self.retryable = retryable


class SessionExpiredError(ProviderError):
    """Provider requires login or session cookies expired."""

    def __init__(self, provider: str, message: str = "Session expired or login required") -> None:
        super().__init__(
            provider,
            message,
            code="session_expired",
            http_status=401,
            retryable=True,
        )


class RateLimitError(ProviderError):
    """Provider reported rate limit, quota exhaustion, or busy state."""

    def __init__(self, provider: str, message: str = "Rate limit or quota reached") -> None:
        super().__init__(
            provider,
            message,
            code="rate_limit_exceeded",
            http_status=429,
            retryable=True,
        )


class ChallengeRequiredError(ProviderError):
    """Human verification / CAPTCHA gate detected. Never bypassed automatically."""

    def __init__(
        self,
        provider: str,
        message: str = "Human verification / CAPTCHA required; run --setup for this provider",
    ) -> None:
        super().__init__(
            provider,
            message,
            code="challenge_required",
            http_status=503,
            retryable=True,
        )


class SelectorNotFoundError(ProviderError):
    """Expected UI element could not be located (site UI may have changed)."""

    def __init__(
        self,
        provider: str,
        message: str = "Required DOM selector not found; run --inspect to update selectors",
    ) -> None:
        super().__init__(
            provider,
            message,
            code="selector_not_found",
            http_status=502,
            retryable=True,
        )


class ResponseTimeoutError(ProviderError):
    """Timed out waiting for the provider to generate a response."""

    def __init__(self, provider: str, message: str = "Timed out waiting for AI response") -> None:
        super().__init__(
            provider,
            message,
            code="response_timeout",
            http_status=504,
            retryable=True,
        )


class ProviderNotFoundError(ProviderError):
    """Requested provider ID is not defined in providers.json."""

    def __init__(self, provider: str, message: str = "Unknown provider") -> None:
        super().__init__(
            provider,
            message,
            code="model_not_found",
            http_status=404,
            retryable=False,
        )


class ProviderDisabledError(ProviderError):
    """Requested provider exists but has enabled=false in providers.json."""

    def __init__(self, provider: str, message: str = "Provider is disabled in providers.json") -> None:
        super().__init__(
            provider,
            message,
            code="provider_disabled",
            http_status=400,
            retryable=False,
        )
