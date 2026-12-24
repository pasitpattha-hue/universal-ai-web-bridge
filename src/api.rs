#![forbid(unsafe_code)]

use std::convert::Infallible;
use std::sync::Arc;
use std::time::{SystemTime, UNIX_EPOCH};

use axum::extract::{Path, State};
use axum::http::{header, HeaderMap, HeaderValue, StatusCode};
use axum::response::sse::{Event, Sse};
use axum::response::{Html, IntoResponse, Response};
use axum::routing::{delete, get, post};
use axum::{Json, Router};
use serde::Deserialize;
use serde_json::{json, Value};
use tower_http::cors::{Any, CorsLayer};

use crate::adapter::ChatMessage;
use crate::bridge::{format_openai_response, format_openai_sse_events, BridgeService};
use crate::config::{
    add_or_update_provider, delete_provider_from_config, derive_provider_id, load_providers_config,
    update_provider_fields, validate_provider_id, ProviderConfig, ProviderPatch,
    DEFAULT_INPUT_SELECTOR, DEFAULT_RESPONSE_SELECTOR, DEFAULT_STOP_SELECTOR,
    DEFAULT_SUBMIT_SELECTOR,
};
use crate::error::ProviderError;
use crate::web_ui::DASHBOARD_HTML;

pub type ShowUiCallback = Arc<dyn Fn() + Send + Sync>;

#[derive(Clone)]
pub struct AppState {
    pub service: Arc<BridgeService>,
    pub on_show_ui: Option<ShowUiCallback>,
}

fn check_auth(state: &AppState, headers: &HeaderMap) -> Result<(), Response> {
    let key = state.service.settings.api_key.trim();
    if key.is_empty() {
        return Ok(());
    }
    let expected = format!("Bearer {key}");
    let actual = headers
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .unwrap_or("");
    if actual != expected {
        return Err((
            StatusCode::UNAUTHORIZED,
            Json(json!({
                "error": {
                    "message": "Invalid or missing API key",
                    "type": "authentication_error",
                    "code": "invalid_api_key",
                }
            })),
        )
            .into_response());
    }
    Ok(())
}

fn error_response(err: ProviderError) -> Response {
    (
        err.http_status(),
        Json(json!({
            "error": {
                "message": err.message(),
                "type": err.code(),
                "code": err.code(),
                "provider": err.provider(),
            }
        })),
    )
        .into_response()
}

pub fn build_router(state: AppState) -> Router {
    let cors = CorsLayer::new()
        .allow_origin(Any)
        .allow_methods(Any)
        .allow_headers(Any);

    Router::new()
        .route("/", get(web_dashboard))
        .route("/health", get(health))
        .route("/v1/models", get(list_models))
        .route("/models", get(list_models))
        .route("/v1/v1/models", get(list_models))
        .route("/v1/chat/completions", post(chat_completions))
        .route("/chat/completions", post(chat_completions))
        .route("/v1/v1/chat/completions", post(chat_completions))
        .route("/v1/providers", get(list_providers).post(create_provider))
        .route("/v1/providers/reload", post(reload_providers))
        .route(
            "/v1/providers/{provider_id}",
            delete(remove_provider).patch(patch_provider),
        )
        .route("/v1/auth/relogin", post(relogin_all))
        .route("/v1/auth/relogin/{provider_id}", post(relogin_provider))
        .route("/v1/auth/check", post(check_logins))
        .route("/v1/auth/clear-error", post(clear_error))
        .route("/v1/ui/show", post(show_ui))
        .layer(cors)
        .with_state(state)
}

async fn web_dashboard() -> Html<&'static str> {
    Html(DASHBOARD_HTML)
}

async fn health(State(state): State<AppState>) -> Json<Value> {
    let pcfg = state.service.get_providers().await;
    let enabled: Vec<String> = pcfg
        .get_enabled_providers()
        .into_iter()
        .map(|p| p.id.clone())
        .collect();
    let disabled: Vec<String> = pcfg
        .providers
        .values()
        .filter(|p| !p.enabled)
        .map(|p| p.id.clone())
        .collect();
    let fallback: Vec<String> = pcfg
        .get_fallback_providers()
        .into_iter()
        .map(|p| p.id.clone())
        .collect();
    let browser = state.service.executor.browser_status().await;
    let open_tabs: Vec<String> = browser.open_tabs.keys().cloned().collect();
    let runtime = state.service.get_runtime_state().await;

    Json(json!({
        "status": "ok",
        "state": runtime.state,
        "runtime": runtime,
        "host": state.service.settings.host,
        "port": state.service.settings.port,
        "browser": browser,
        "enabled_providers": enabled,
        "disabled_providers": disabled,
        "fallback_order": fallback,
        "open_tabs": open_tabs,
    }))
}

async fn list_models(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let created = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0);
    let pcfg = state.service.get_providers().await;
    let fallback_ids: Vec<String> = pcfg
        .get_fallback_providers()
        .into_iter()
        .map(|p| p.id.clone())
        .collect();

    let mut data = vec![json!({
        "id": "auto",
        "object": "model",
        "created": created,
        "owned_by": "universal-ai-web-bridge",
        "description": format!("Auto fallback: {}", fallback_ids.join(" -> ")),
    })];
    for p in pcfg.get_enabled_providers() {
        data.push(json!({
            "id": p.id,
            "object": "model",
            "created": created,
            "owned_by": p.group,
            "description": p.display_name,
            "url": p.url,
            "requires_login": p.requires_login,
            "adapter": p.adapter,
        }));
    }
    Json(json!({ "object": "list", "data": data })).into_response()
}

#[derive(Debug, Deserialize)]
struct ChatCompletionRequest {
    #[serde(default = "default_auto")]
    model: String,
    messages: Vec<ChatMessage>,
    #[serde(default)]
    stream: bool,
}

fn default_auto() -> String {
    "auto".to_string()
}

async fn chat_completions(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(payload): Json<ChatCompletionRequest>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    if payload.messages.is_empty() {
        return error_response(ProviderError::InvalidRequest {
            provider: payload.model,
            message: "messages must not be empty".to_string(),
        });
    }

    let result = match state
        .service
        .chat_completion(&payload.model, &payload.messages)
        .await
    {
        Ok(r) => r,
        Err(err) => return error_response(err),
    };

    let provider_header = HeaderValue::from_str(&result.provider_id)
        .unwrap_or_else(|_| HeaderValue::from_static("auto"));

    if payload.stream {
        let events = format_openai_sse_events(&result, &payload.model);
        let stream = async_stream::stream! {
            for ev in events {
                let raw = ev.strip_prefix("data: ").unwrap_or(&ev).trim().to_string();
                yield Ok::<Event, Infallible>(Event::default().data(raw));
            }
        };
        let mut resp = Sse::new(stream).into_response();
        resp.headers_mut()
            .insert("X-Bridge-Provider", provider_header);
        return resp;
    }

    let body = format_openai_response(&result, &payload.model, &payload.messages);
    let mut resp = Json(body).into_response();
    resp.headers_mut()
        .insert("X-Bridge-Provider", provider_header);
    resp
}

async fn list_providers(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let pcfg = state.service.get_providers().await;
    let providers: Vec<ProviderConfig> = pcfg.providers.values().cloned().collect();
    Json(json!({
        "providers": providers,
        "fallback_order": pcfg.fallback_order,
        "setup_defaults": pcfg.setup_defaults,
    }))
    .into_response()
}

#[derive(Debug, Deserialize)]
struct ProviderCreateRequest {
    #[serde(default)]
    id: Option<String>,
    display_name: String,
    url: String,
    #[serde(default = "default_other")]
    group: String,
    #[serde(default = "default_true")]
    requires_login: bool,
    #[serde(default = "default_true")]
    enabled: bool,
    #[serde(default = "default_base")]
    adapter: String,
    #[serde(default)]
    input_selector: String,
    #[serde(default)]
    submit_selector: String,
    #[serde(default)]
    response_selector: String,
    #[serde(default)]
    stop_button_selector: String,
    #[serde(default = "default_true")]
    add_to_fallback: bool,
    #[serde(default = "default_true")]
    add_to_setup_defaults: bool,
}

fn default_other() -> String {
    "other".to_string()
}
fn default_base() -> String {
    "base".to_string()
}
fn default_true() -> bool {
    true
}

async fn create_provider(
    State(state): State<AppState>,
    headers: HeaderMap,
    Json(payload): Json<ProviderCreateRequest>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let url = payload.url.trim().to_string();
    if !(url.starts_with("http://") || url.starts_with("https://")) {
        return (
            StatusCode::BAD_REQUEST,
            Json(json!({ "detail": "URL must start with http:// or https://" })),
        )
            .into_response();
    }
    let raw_id = payload
        .id
        .as_deref()
        .map(str::trim)
        .filter(|s| !s.is_empty())
        .map(str::to_string)
        .unwrap_or_else(|| derive_provider_id(&payload.display_name, &url));
    let pid = match validate_provider_id(&raw_id) {
        Ok(v) => v,
        Err(msg) => {
            return (StatusCode::BAD_REQUEST, Json(json!({ "detail": msg }))).into_response()
        }
    };

    let pick = |s: &str, d: &str| {
        let t = s.trim();
        if t.is_empty() {
            d.to_string()
        } else {
            t.to_string()
        }
    };

    let login_indicators = if payload.requires_login {
        vec![
            "button:has-text('Sign in')".to_string(),
            "button:has-text('Log in')".to_string(),
            "input[type='password']".to_string(),
        ]
    } else {
        Vec::new()
    };

    let provider = ProviderConfig {
        id: pid.clone(),
        display_name: if payload.display_name.trim().is_empty() {
            pid.clone()
        } else {
            payload.display_name.trim().to_string()
        },
        group: payload.group.trim().to_lowercase(),
        url,
        enabled: payload.enabled,
        requires_login: payload.requires_login,
        adapter: payload.adapter.trim().to_lowercase(),
        input_selector: pick(&payload.input_selector, DEFAULT_INPUT_SELECTOR),
        submit_selector: pick(&payload.submit_selector, DEFAULT_SUBMIT_SELECTOR),
        response_selector: pick(&payload.response_selector, DEFAULT_RESPONSE_SELECTOR),
        stop_button_selector: pick(&payload.stop_button_selector, DEFAULT_STOP_SELECTOR),
        new_chat_selector: String::new(),
        submit_key: "Enter".to_string(),
        response_timeout_sec: None,
        stable_ms: 1500,
        login_indicators,
        rate_limit_keywords: vec![
            "rate limit".to_string(),
            "too many requests".to_string(),
            "limit reached".to_string(),
            "quota".to_string(),
        ],
        extra: Default::default(),
    };

    let new_cfg = match add_or_update_provider(
        &state.service.settings.providers_path(),
        provider,
        payload.add_to_fallback,
        payload.add_to_setup_defaults,
    ) {
        Ok(c) => c,
        Err(e) => {
            return (
                StatusCode::INTERNAL_SERVER_ERROR,
                Json(json!({ "detail": e.to_string() })),
            )
                .into_response();
        }
    };
    let saved = new_cfg.providers.get(&pid).cloned();
    state.service.set_providers(new_cfg).await;
    (
        StatusCode::CREATED,
        Json(json!({ "status": "ok", "provider": saved })),
    )
        .into_response()
}

async fn patch_provider(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(provider_id): Path<String>,
    Json(patch): Json<ProviderPatch>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    if let Some(ref url) = patch.url {
        if !(url.starts_with("http://") || url.starts_with("https://")) {
            return (
                StatusCode::BAD_REQUEST,
                Json(json!({ "detail": "URL must start with http:// or https://" })),
            )
                .into_response();
        }
    }
    let pid = provider_id.trim().to_lowercase();
    match update_provider_fields(&state.service.settings.providers_path(), &pid, patch) {
        Ok(Some(new_cfg)) => {
            let saved = new_cfg.providers.get(&pid).cloned();
            state.service.set_providers(new_cfg).await;
            Json(json!({ "status": "ok", "provider": saved })).into_response()
        }
        Ok(None) => (
            StatusCode::NOT_FOUND,
            Json(json!({ "detail": format!("Provider '{pid}' not found") })),
        )
            .into_response(),
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "detail": e.to_string() })),
        )
            .into_response(),
    }
}

async fn remove_provider(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(provider_id): Path<String>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let pid = provider_id.trim().to_lowercase();
    match delete_provider_from_config(&state.service.settings.providers_path(), &pid) {
        Ok(Some(new_cfg)) => {
            state.service.executor.close_tab(&pid).await;
            state.service.set_providers(new_cfg).await;
            Json(json!({ "status": "ok", "deleted": pid })).into_response()
        }
        Ok(None) => (
            StatusCode::NOT_FOUND,
            Json(json!({ "detail": format!("Provider '{pid}' not found") })),
        )
            .into_response(),
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "detail": e.to_string() })),
        )
            .into_response(),
    }
}

async fn reload_providers(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    match load_providers_config(&state.service.settings.providers_path()) {
        Ok(new_cfg) => {
            let total = new_cfg.providers.len();
            let enabled = new_cfg.get_enabled_providers().len();
            state.service.set_providers(new_cfg).await;
            Json(json!({ "status": "ok", "total": total, "enabled": enabled })).into_response()
        }
        Err(e) => (
            StatusCode::INTERNAL_SERVER_ERROR,
            Json(json!({ "detail": e.to_string() })),
        )
            .into_response(),
    }
}

async fn relogin_all(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let targets = state.service.schedule_relogin(None, false).await;
    (
        StatusCode::ACCEPTED,
        Json(json!({ "status": "relogin_started", "providers": targets })),
    )
        .into_response()
}

async fn relogin_provider(
    State(state): State<AppState>,
    headers: HeaderMap,
    Path(provider_id): Path<String>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let pid = provider_id.trim().to_lowercase();
    if state
        .service
        .get_providers()
        .await
        .get_provider(&pid)
        .is_none()
    {
        return (
            StatusCode::NOT_FOUND,
            Json(json!({ "detail": format!("Provider '{pid}' not found") })),
        )
            .into_response();
    }
    let targets = state.service.schedule_relogin(Some(pid), false).await;
    (
        StatusCode::ACCEPTED,
        Json(json!({ "status": "relogin_started", "providers": targets })),
    )
        .into_response()
}

#[derive(Debug, Default, Deserialize)]
struct CheckLoginsRequest {
    #[serde(default)]
    providers: Option<Vec<String>>,
    #[serde(default = "default_true")]
    auto_popup: bool,
}

async fn check_logins(
    State(state): State<AppState>,
    headers: HeaderMap,
    payload: Option<Json<CheckLoginsRequest>>,
) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    let req = payload.map(|p| p.0).unwrap_or_default();
    let result = state
        .service
        .check_logins(req.providers, req.auto_popup)
        .await;
    Json(result).into_response()
}

async fn clear_error(State(state): State<AppState>, headers: HeaderMap) -> Response {
    if let Err(resp) = check_auth(&state, &headers) {
        return resp;
    }
    state.service.clear_error().await;
    let st = state.service.get_runtime_state().await;
    Json(json!({ "status": "ok", "state": st.state })).into_response()
}

async fn show_ui(State(state): State<AppState>) -> Json<Value> {
    if let Some(cb) = &state.on_show_ui {
        cb();
        Json(json!({ "status": "shown" }))
    } else {
        Json(json!({ "status": "no_ui_attached" }))
    }
}
