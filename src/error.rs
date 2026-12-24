#![forbid(unsafe_code)]

use axum::http::StatusCode;
use thiserror::Error;

/// Typed domain errors produced by web adapters and bridge routing.
#[derive(Debug, Error, Clone)]
pub enum ProviderError {
    #[error("[{provider}] {message}")]
    SessionExpired { provider: String, message: String },

    #[error("[{provider}] {message}")]
    RateLimit { provider: String, message: String },

    #[error("[{provider}] {message}")]
    ChallengeRequired { provider: String, message: String },

    #[error("[{provider}] {message}")]
    SelectorNotFound { provider: String, message: String },

    #[error("[{provider}] {message}")]
    ResponseTimeout { provider: String, message: String },

    #[error("[{provider}] {message}")]
    ProviderNotFound { provider: String, message: String },

    #[error("[{provider}] {message}")]
    ProviderDisabled { provider: String, message: String },

    #[error("[{provider}] {message}")]
    Navigation { provider: String, message: String },

    #[error("[{provider}] {message}")]
    Browser { provider: String, message: String },

    #[error("[{provider}] {message}")]
    InvalidRequest { provider: String, message: String },

    #[error("[auto] {message}")]
    AllProvidersFailed { message: String },
}

impl ProviderError {
    pub fn provider(&self) -> &str {
        match self {
            Self::SessionExpired { provider, .. }
            | Self::RateLimit { provider, .. }
            | Self::ChallengeRequired { provider, .. }
            | Self::SelectorNotFound { provider, .. }
            | Self::ResponseTimeout { provider, .. }
            | Self::ProviderNotFound { provider, .. }
            | Self::ProviderDisabled { provider, .. }
            | Self::Navigation { provider, .. }
            | Self::Browser { provider, .. }
            | Self::InvalidRequest { provider, .. } => provider.as_str(),
            Self::AllProvidersFailed { .. } => "auto",
        }
    }

    pub fn message(&self) -> &str {
        match self {
            Self::SessionExpired { message, .. }
            | Self::RateLimit { message, .. }
            | Self::ChallengeRequired { message, .. }
            | Self::SelectorNotFound { message, .. }
            | Self::ResponseTimeout { message, .. }
            | Self::ProviderNotFound { message, .. }
            | Self::ProviderDisabled { message, .. }
            | Self::Navigation { message, .. }
            | Self::Browser { message, .. }
            | Self::InvalidRequest { message, .. }
            | Self::AllProvidersFailed { message } => message.as_str(),
        }
    }

    pub fn code(&self) -> &'static str {
        match self {
            Self::SessionExpired { .. } => "session_expired",
            Self::RateLimit { .. } => "rate_limit_exceeded",
            Self::ChallengeRequired { .. } => "challenge_required",
            Self::SelectorNotFound { .. } => "selector_not_found",
            Self::ResponseTimeout { .. } => "response_timeout",
            Self::ProviderNotFound { .. } => "model_not_found",
            Self::ProviderDisabled { .. } => "provider_disabled",
            Self::Navigation { .. } => "navigation_error",
            Self::Browser { .. } => "browser_error",
            Self::InvalidRequest { .. } => "invalid_request",
            Self::AllProvidersFailed { .. } => "all_providers_failed",
        }
    }

    pub fn http_status(&self) -> StatusCode {
        match self {
            Self::SessionExpired { .. } => StatusCode::UNAUTHORIZED,
            Self::RateLimit { .. } => StatusCode::TOO_MANY_REQUESTS,
            Self::ChallengeRequired { .. } | Self::AllProvidersFailed { .. } => {
                StatusCode::SERVICE_UNAVAILABLE
            }
            Self::SelectorNotFound { .. } | Self::Navigation { .. } | Self::Browser { .. } => {
                StatusCode::BAD_GATEWAY
            }
            Self::ResponseTimeout { .. } => StatusCode::GATEWAY_TIMEOUT,
            Self::ProviderNotFound { .. } => StatusCode::NOT_FOUND,
            Self::ProviderDisabled { .. } | Self::InvalidRequest { .. } => StatusCode::BAD_REQUEST,
        }
    }

    pub fn is_login_or_challenge(&self) -> bool {
        matches!(
            self,
            Self::SessionExpired { .. } | Self::ChallengeRequired { .. }
        )
    }

    pub fn should_close_tab(&self) -> bool {
        matches!(
            self,
            Self::SelectorNotFound { .. }
                | Self::ResponseTimeout { .. }
                | Self::Navigation { .. }
                | Self::Browser { .. }
        )
    }
}
