#![forbid(unsafe_code)]

use std::collections::{BTreeMap, HashMap, HashSet};
use std::future::Future;
use std::pin::Pin;
use std::sync::Arc;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use serde::Serialize;
use serde_json::{json, Value};
use tokio::sync::{Mutex, RwLock};
use tracing::{error, info, warn};
use uuid::Uuid;

use crate::adapter::{self, ChatMessage, LoginCheckStatus};
use crate::browser::{build_setup_chrome_cmd, find_system_chrome, BrowserManager, BrowserStatus};
use crate::config::{ProviderConfig, ProvidersConfig, Settings};
use crate::error::ProviderError;

pub type BoxFuture<'a, T> = Pin<Box<dyn Future<Output = T> + Send + 'a>>;

/// Abstraction over executing a single provider request (mockable in unit tests).
pub trait ProviderExecutor: Send + Sync {
    fn execute<'a>(
        &'a self,
        cfg: &'a ProviderConfig,
        messages: &'a [ChatMessage],
        submodel: Option<&'a str>,
        timeout_secs: u64,
    ) -> BoxFuture<'a, Result<String, ProviderError>>;

    fn close_tab<'a>(&'a self, provider_id: &'a str) -> BoxFuture<'a, ()>;
    fn check_login<'a>(&'a self, cfg: &'a ProviderConfig) -> BoxFuture<'a, LoginCheckStatus>;
    fn is_browser_running(&self) -> bool;
    fn browser_status<'a>(&'a self) -> BoxFuture<'a, BrowserStatus>;
    fn stop_browser<'a>(&'a self) -> BoxFuture<'a, ()>;
    fn start_browser<'a>(&'a self) -> BoxFuture<'a, Result<(), String>>;
}

/// Real CDP-backed executor delegating to `BrowserManager` + `adapter::send_message`.
pub struct CdpExecutor {
    pub browser: Arc<BrowserManager>,
}

impl ProviderExecutor for CdpExecutor {
    fn execute<'a>(
        &'a self,
        cfg: &'a ProviderConfig,
        messages: &'a [ChatMessage],
        submodel: Option<&'a str>,
        timeout_secs: u64,
    ) -> BoxFuture<'a, Result<String, ProviderError>> {
        Box::pin(async move {
            let lock = self.browser.get_lock(&cfg.id).await;
            let _guard = lock.lock().await;
            let page =
                self.browser
                    .acquire_page(&cfg.id)
                    .await
                    .map_err(|e| ProviderError::Browser {
                        provider: cfg.id.clone(),
                        message: e,
                    })?;

            match adapter::send_message(&page, cfg, messages, submodel, timeout_secs).await {
                Ok(reply) => {
                    self.browser.touch(&cfg.id).await;
                    Ok(reply)
                }
                Err(err) => {
                    if err.should_close_tab() {
                        self.browser.close_tab(&cfg.id).await;
                    } else {
                        self.browser.touch(&cfg.id).await;
                    }
                    Err(err)
                }
            }
        })
    }

    fn close_tab<'a>(&'a self, provider_id: &'a str) -> BoxFuture<'a, ()> {
        Box::pin(async move {
            self.browser.close_tab(provider_id).await;
        })
    }

    fn check_login<'a>(&'a self, cfg: &'a ProviderConfig) -> BoxFuture<'a, LoginCheckStatus> {
        Box::pin(async move {
            let lock = self.browser.get_lock(&cfg.id).await;
            let _guard = lock.lock().await;
            let page = match self.browser.acquire_page(&cfg.id).await {
                Ok(p) => p,
                Err(e) => {
                    return LoginCheckStatus {
                        provider: cfg.id.clone(),
                        display_name: cfg.display_name.clone(),
                        url: cfg.url.clone(),
                        status: "error".to_string(),
                        detail: e,
                    };
                }
            };
            let result = adapter::check_login(&page, cfg).await;
            // Close tab right after checking so RAM stays low
            self.browser.close_tab(&cfg.id).await;
            result
        })
    }

    fn is_browser_running(&self) -> bool {
        self.browser.is_running()
    }

    fn browser_status<'a>(&'a self) -> BoxFuture<'a, BrowserStatus> {
        Box::pin(async move { self.browser.get_status().await })
    }

    fn stop_browser<'a>(&'a self) -> BoxFuture<'a, ()> {
        Box::pin(async move { self.browser.stop().await })
    }

    fn start_browser<'a>(&'a self) -> BoxFuture<'a, Result<(), String>> {
        Box::pin(async move { self.browser.start(true).await })
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct AttemptRecord {
    pub provider: String,
    pub ok: bool,
    pub code: Option<String>,
    pub error: Option<String>,
    pub duration_ms: u128,
}

#[derive(Debug, Clone)]
pub struct BridgeResult {
    pub provider_id: String,
    pub submodel: Option<String>,
    pub content: String,
    pub attempts: Vec<AttemptRecord>,
}

#[derive(Debug, Clone, Serialize)]
pub struct LoginNeededEntry {
    pub provider: String,
    pub display_name: String,
    pub url: String,
    pub code: String,
    pub message: String,
    pub at: u64,
}

#[derive(Debug, Clone, Serialize)]
pub struct ErrorEntry {
    pub provider: String,
    pub code: String,
    pub message: String,
    pub at: u64,
}

#[derive(Debug, Clone, Serialize)]
pub struct RuntimeSnapshot {
    pub state: String,
    pub active_requests: usize,
    pub active_providers: Vec<String>,
    pub relogin_in_progress: Option<String>,
    pub last_error: Option<ErrorEntry>,
    pub needs_login: BTreeMap<String, LoginNeededEntry>,
}

#[derive(Default)]
struct RuntimeInner {
    active_requests: usize,
    active_providers: HashSet<String>,
    relogin_in_progress: Option<String>,
    last_error: Option<ErrorEntry>,
    needs_login: BTreeMap<String, LoginNeededEntry>,
    last_auto_popup: HashMap<String, Instant>,
}

fn now_unix() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

pub fn parse_model(model: &str) -> (String, Option<String>) {
    let raw = model.trim();
    if raw.is_empty() || raw.eq_ignore_ascii_case("auto") {
        return ("auto".to_string(), None);
    }
    if let Some((pid, sub)) = raw.split_once(':') {
        let sub_trimmed = sub.trim();
        let submodel = (!sub_trimmed.is_empty()).then(|| sub_trimmed.to_string());
        (pid.trim().to_lowercase(), submodel)
    } else {
        (raw.to_lowercase(), None)
    }
}

pub struct BridgeService {
    pub settings: Settings,
    pub providers: RwLock<ProvidersConfig>,
    pub executor: Arc<dyn ProviderExecutor>,
    runtime: Mutex<RuntimeInner>,
    relogin_lock: Mutex<()>,
}

impl BridgeService {
    pub fn new(
        settings: Settings,
        providers: ProvidersConfig,
        executor: Arc<dyn ProviderExecutor>,
    ) -> Arc<Self> {
        Arc::new(Self {
            settings,
            providers: RwLock::new(providers),
            executor,
            runtime: Mutex::new(RuntimeInner::default()),
            relogin_lock: Mutex::new(()),
        })
    }

    pub async fn set_providers(&self, new_cfg: ProvidersConfig) {
        *self.providers.write().await = new_cfg;
    }

    pub async fn get_providers(&self) -> ProvidersConfig {
        self.providers.read().await.clone()
    }

    pub async fn get_runtime_state(&self) -> RuntimeSnapshot {
        let rt = self.runtime.lock().await;
        let state = if rt.active_requests > 0 || rt.relogin_in_progress.is_some() {
            "working"
        } else if rt.last_error.is_some()
            || !rt.needs_login.is_empty()
            || !self.executor.is_browser_running()
        {
            "error"
        } else {
            "ready"
        };
        let mut active_providers: Vec<String> = rt.active_providers.iter().cloned().collect();
        active_providers.sort();
        RuntimeSnapshot {
            state: state.to_string(),
            active_requests: rt.active_requests,
            active_providers,
            relogin_in_progress: rt.relogin_in_progress.clone(),
            last_error: rt.last_error.clone(),
            needs_login: rt.needs_login.clone(),
        }
    }

    pub async fn clear_error(&self) {
        let mut rt = self.runtime.lock().await;
        rt.last_error = None;
        rt.needs_login.clear();
    }

    /// Check login session health for enabled login-required (or specified) providers.
    /// Automatically pops up regular Chrome only for actually logged-out sites (`needs_login`)
    /// when `auto_popup` is true (never auto-popping for headless Cloudflare challenges so working
    /// sites stay online).
    pub async fn check_logins(
        self: &Arc<Self>,
        provider_ids: Option<Vec<String>>,
        auto_popup: bool,
    ) -> Value {
        {
            let rt = self.runtime.lock().await;
            if rt.relogin_in_progress.is_some() || !self.executor.is_browser_running() {
                return json!({
                    "status": "busy",
                    "relogin_in_progress": rt.relogin_in_progress.clone(),
                    "checked": 0,
                    "ok": [],
                    "needs_login": [],
                    "challenge": [],
                    "relogin_triggered": [],
                    "results": [],
                });
            }
        }

        let targets: Vec<ProviderConfig> = {
            let pcfg = self.providers.read().await;
            match provider_ids {
                Some(ids) if !ids.is_empty() => ids
                    .into_iter()
                    .filter_map(|id| pcfg.get_provider(&id).cloned())
                    .collect(),
                _ => pcfg
                    .get_enabled_providers()
                    .into_iter()
                    .filter(|p| p.requires_login)
                    .cloned()
                    .collect(),
            }
        };

        {
            let mut rt = self.runtime.lock().await;
            rt.active_requests += 1;
            rt.active_providers.insert("login-check".to_string());
        }

        let mut results = Vec::new();
        let mut ok_list = Vec::new();
        let mut needs_login_list = Vec::new();
        let mut challenge_list = Vec::new();

        for cfg in &targets {
            let st = self.executor.check_login(cfg).await;
            if st.status == "ok" {
                ok_list.push(cfg.id.clone());
                let mut rt = self.runtime.lock().await;
                rt.needs_login.remove(&cfg.id);
                if rt.needs_login.is_empty() {
                    rt.last_error = None;
                }
            } else if st.status == "needs_login" {
                needs_login_list.push(cfg.id.clone());
                let err = ProviderError::SessionExpired {
                    provider: cfg.id.clone(),
                    message: st.detail.clone(),
                };
                self.record_login_needed(cfg, &err).await;
            } else if st.status == "challenge" {
                challenge_list.push(cfg.id.clone());
                let err = ProviderError::ChallengeRequired {
                    provider: cfg.id.clone(),
                    message: st.detail.clone(),
                };
                self.record_login_needed(cfg, &err).await;
            }
            results.push(st);
        }

        {
            let mut rt = self.runtime.lock().await;
            rt.active_requests = rt.active_requests.saturating_sub(1);
            rt.active_providers.remove("login-check");
        }

        let relogin_triggered = if auto_popup && !needs_login_list.is_empty() {
            self.schedule_relogin_ids(needs_login_list.clone(), false)
                .await
        } else {
            Vec::new()
        };

        json!({
            "status": "ok",
            "checked": results.len(),
            "ok": ok_list,
            "needs_login": needs_login_list,
            "challenge": challenge_list,
            "relogin_triggered": relogin_triggered,
            "results": results,
        })
    }

    async fn record_login_needed(&self, cfg: &ProviderConfig, err: &ProviderError) {
        let mut rt = self.runtime.lock().await;
        let at = now_unix();
        rt.needs_login.insert(
            cfg.id.clone(),
            LoginNeededEntry {
                provider: cfg.id.clone(),
                display_name: cfg.display_name.clone(),
                url: cfg.url.clone(),
                code: err.code().to_string(),
                message: err.message().to_string(),
                at,
            },
        );
        rt.last_error = Some(ErrorEntry {
            provider: cfg.id.clone(),
            code: err.code().to_string(),
            message: err.message().to_string(),
            at,
        });
    }

    async fn record_error(&self, provider_id: &str, err: &ProviderError) {
        let mut rt = self.runtime.lock().await;
        rt.last_error = Some(ErrorEntry {
            provider: provider_id.to_string(),
            code: err.code().to_string(),
            message: err.message().to_string(),
            at: now_unix(),
        });
    }

    async fn resolve_relogin_targets(&self, provider_id: Option<&str>) -> Vec<ProviderConfig> {
        let pcfg = self.providers.read().await;
        if let Some(pid) = provider_id {
            return pcfg.get_provider(pid).cloned().into_iter().collect();
        }
        let need_ids: Vec<String> = self
            .runtime
            .lock()
            .await
            .needs_login
            .keys()
            .cloned()
            .collect();
        if !need_ids.is_empty() {
            let targets: Vec<ProviderConfig> = need_ids
                .iter()
                .filter_map(|id| pcfg.providers.get(id).cloned())
                .collect();
            if !targets.is_empty() {
                return targets;
            }
        }
        pcfg.setup_defaults
            .iter()
            .filter_map(|id| pcfg.providers.get(id).cloned())
            .collect()
    }

    pub async fn schedule_relogin(
        self: &Arc<Self>,
        provider_id: Option<String>,
        is_auto: bool,
    ) -> Vec<String> {
        let targets = self.resolve_relogin_targets(provider_id.as_deref()).await;
        if targets.is_empty() {
            return Vec::new();
        }
        let target_ids: Vec<String> = targets.iter().map(|t| t.id.clone()).collect();
        self.schedule_relogin_ids(target_ids, is_auto).await
    }

    pub async fn schedule_relogin_ids(
        self: &Arc<Self>,
        provider_ids: Vec<String>,
        is_auto: bool,
    ) -> Vec<String> {
        if provider_ids.is_empty() {
            return Vec::new();
        }
        let key = if provider_ids.len() == 1 {
            provider_ids[0].clone()
        } else {
            "all".to_string()
        };
        if is_auto {
            let mut rt = self.runtime.lock().await;
            if rt.relogin_in_progress.is_some() {
                return Vec::new();
            }
            if let Some(last) = rt.last_auto_popup.get(&key) {
                if last.elapsed().as_secs() < 60 {
                    return Vec::new();
                }
            }
            rt.last_auto_popup.insert(key, Instant::now());
        }

        let ret_ids = provider_ids.clone();
        let svc = Arc::clone(self);
        tokio::spawn(async move {
            let _ = svc.trigger_relogin_ids(&provider_ids).await;
        });
        ret_ids
    }

    pub async fn trigger_relogin(&self, provider_id: Option<&str>) -> Value {
        let targets = self.resolve_relogin_targets(provider_id).await;
        self.trigger_relogin_targets(targets, provider_id.unwrap_or("all"))
            .await
    }

    pub async fn trigger_relogin_ids(&self, provider_ids: &[String]) -> Value {
        let targets: Vec<ProviderConfig> = {
            let pcfg = self.providers.read().await;
            provider_ids
                .iter()
                .filter_map(|id| pcfg.get_provider(id).cloned())
                .collect()
        };
        self.trigger_relogin_targets(targets, "all").await
    }

    async fn trigger_relogin_targets(
        &self,
        targets: Vec<ProviderConfig>,
        fallback_label: &str,
    ) -> Value {
        if targets.is_empty() {
            return json!({ "status": "no_targets", "providers": [] });
        }
        let Some(chrome_exe) = find_system_chrome() else {
            let msg = "Google Chrome not found on this machine".to_string();
            self.runtime.lock().await.last_error = Some(ErrorEntry {
                provider: fallback_label.to_string(),
                code: "chrome_not_found".to_string(),
                message: msg.clone(),
                at: now_unix(),
            });
            return json!({ "status": "error", "message": msg });
        };

        let _relogin_guard = self.relogin_lock.lock().await;
        let ids: Vec<String> = targets.iter().map(|t| t.id.clone()).collect();
        let urls: Vec<String> = targets.iter().map(|t| t.url.clone()).collect();
        let label = ids.join(", ");
        self.runtime.lock().await.relogin_in_progress = Some(label.clone());

        // Wait briefly for in-flight requests to finish before stopping CDP browser
        let drain_deadline = Instant::now() + std::time::Duration::from_secs(15);
        while Instant::now() < drain_deadline {
            if self.runtime.lock().await.active_requests == 0 {
                break;
            }
            tokio::time::sleep(std::time::Duration::from_millis(250)).await;
        }

        info!("[relogin] Opening regular Chrome for: {label}");

        self.executor.stop_browser().await;
        let profile = self.settings.profile_path();
        let _ = std::fs::create_dir_all(&profile);

        let wait_res = tokio::task::spawn_blocking(move || {
            let mut cmd = build_setup_chrome_cmd(&chrome_exe, &profile, &urls);
            let mut child = cmd.spawn().map_err(|e| e.to_string())?;
            child.wait().map_err(|e| e.to_string())
        })
        .await;

        match wait_res {
            Ok(Ok(_)) => {
                let mut rt = self.runtime.lock().await;
                for id in &ids {
                    rt.needs_login.remove(id);
                }
                if rt.needs_login.is_empty() {
                    rt.last_error = None;
                }
            }
            Ok(Err(e)) => {
                error!("[relogin] Chrome wait failed: {e}");
                self.runtime.lock().await.last_error = Some(ErrorEntry {
                    provider: label.clone(),
                    code: "relogin_error".to_string(),
                    message: e,
                    at: now_unix(),
                });
            }
            Err(e) => {
                error!("[relogin] Task join failed: {e}");
            }
        }

        if let Err(e) = self.executor.start_browser().await {
            error!("[relogin] Failed to restart browser: {e}");
            self.runtime.lock().await.last_error = Some(ErrorEntry {
                provider: "browser".to_string(),
                code: "browser_restart_failed".to_string(),
                message: e,
                at: now_unix(),
            });
        }
        self.runtime.lock().await.relogin_in_progress = None;
        json!({ "status": "completed", "providers": ids })
    }

    pub async fn chat_completion(
        self: &Arc<Self>,
        model: &str,
        messages: &[ChatMessage],
    ) -> Result<BridgeResult, ProviderError> {
        let (provider_id, submodel) = parse_model(model);
        {
            let mut rt = self.runtime.lock().await;
            rt.active_requests += 1;
            rt.active_providers.insert(provider_id.clone());
        }

        let res = self.route_chat(&provider_id, submodel, messages).await;

        {
            let mut rt = self.runtime.lock().await;
            rt.active_requests = rt.active_requests.saturating_sub(1);
            rt.active_providers.remove(&provider_id);
        }
        res
    }

    async fn route_chat(
        self: &Arc<Self>,
        provider_id: &str,
        submodel: Option<String>,
        messages: &[ChatMessage],
    ) -> Result<BridgeResult, ProviderError> {
        if let Some(label) = self.runtime.lock().await.relogin_in_progress.clone() {
            return Err(ProviderError::Browser {
                provider: provider_id.to_string(),
                message: format!(
                    "Re-login Chrome window is open ({label}) — close that Chrome window to resume the Bridge"
                ),
            });
        }
        if provider_id != "auto" {
            let cfg = {
                let pcfg = self.providers.read().await;
                pcfg.get_provider(provider_id).cloned()
            };
            let Some(cfg) = cfg else {
                return Err(ProviderError::ProviderNotFound {
                    provider: provider_id.to_string(),
                    message: format!("Provider '{provider_id}' not found in providers.json"),
                });
            };
            if !cfg.enabled {
                return Err(ProviderError::ProviderDisabled {
                    provider: provider_id.to_string(),
                    message: format!("Provider '{provider_id}' is disabled in providers.json"),
                });
            }

            let started = Instant::now();
            match self
                .executor
                .execute(
                    &cfg,
                    messages,
                    submodel.as_deref(),
                    self.settings.response_timeout_seconds,
                )
                .await
            {
                Ok(content) => {
                    let mut rt = self.runtime.lock().await;
                    rt.needs_login.remove(&cfg.id);
                    if rt
                        .last_error
                        .as_ref()
                        .map(|e| e.provider == cfg.id)
                        .unwrap_or(false)
                    {
                        rt.last_error = None;
                    }
                    Ok(BridgeResult {
                        provider_id: cfg.id.clone(),
                        submodel,
                        content,
                        attempts: vec![AttemptRecord {
                            provider: cfg.id,
                            ok: true,
                            code: None,
                            error: None,
                            duration_ms: started.elapsed().as_millis(),
                        }],
                    })
                }
                Err(err) => {
                    if err.is_login_or_challenge() {
                        self.record_login_needed(&cfg, &err).await;
                        if self.settings.auto_popup_login {
                            let _ = self.schedule_relogin(Some(cfg.id.clone()), true).await;
                        }
                    } else {
                        self.record_error(&cfg.id, &err).await;
                    }
                    Err(err)
                }
            }
        } else {
            let candidates: Vec<ProviderConfig> = {
                let pcfg = self.providers.read().await;
                pcfg.get_fallback_providers().into_iter().cloned().collect()
            };
            if candidates.is_empty() {
                let err = ProviderError::AllProvidersFailed {
                    message: "No enabled providers available in providers.json".to_string(),
                };
                self.record_error("auto", &err).await;
                return Err(err);
            }

            let mut attempts = Vec::new();
            for cfg in candidates {
                let started = Instant::now();
                info!("[auto] Trying provider '{}' ({})", cfg.id, cfg.display_name);
                match self
                    .executor
                    .execute(&cfg, messages, None, self.settings.response_timeout_seconds)
                    .await
                {
                    Ok(content) => {
                        let mut rt = self.runtime.lock().await;
                        rt.needs_login.remove(&cfg.id);
                        if rt.needs_login.is_empty() {
                            rt.last_error = None;
                        }
                        attempts.push(AttemptRecord {
                            provider: cfg.id.clone(),
                            ok: true,
                            code: None,
                            error: None,
                            duration_ms: started.elapsed().as_millis(),
                        });
                        return Ok(BridgeResult {
                            provider_id: cfg.id,
                            submodel: None,
                            content,
                            attempts,
                        });
                    }
                    Err(err) => {
                        if err.is_login_or_challenge() {
                            self.record_login_needed(&cfg, &err).await;
                        }
                        warn!(
                            "[auto] Provider '{}' failed ({}): {} — falling back",
                            cfg.id,
                            err.code(),
                            err.message()
                        );
                        attempts.push(AttemptRecord {
                            provider: cfg.id.clone(),
                            ok: false,
                            code: Some(err.code().to_string()),
                            error: Some(err.message().to_string()),
                            duration_ms: started.elapsed().as_millis(),
                        });
                        if matches!(err, ProviderError::InvalidRequest { .. }) {
                            self.record_error(&cfg.id, &err).await;
                            return Err(err);
                        }
                    }
                }
            }

            let summary = attempts
                .iter()
                .map(|a| {
                    format!(
                        "{} ({}): {}",
                        a.provider,
                        a.code.as_deref().unwrap_or("error"),
                        a.error.as_deref().unwrap_or("")
                    )
                })
                .collect::<Vec<_>>()
                .join("; ");
            let all_err = ProviderError::AllProvidersFailed {
                message: format!(
                    "All {} fallback providers failed: {summary}",
                    attempts.len()
                ),
            };
            self.record_error("auto", &all_err).await;
            if self.settings.auto_popup_login && !self.runtime.lock().await.needs_login.is_empty() {
                let _ = self.schedule_relogin(None, true).await;
            }
            Err(all_err)
        }
    }
}

fn estimate_tokens(text: &str) -> usize {
    if text.is_empty() {
        0
    } else {
        (text.chars().count() / 4).max(1)
    }
}

pub fn format_openai_response(
    result: &BridgeResult,
    requested_model: &str,
    messages: &[ChatMessage],
) -> Value {
    let prompt_text: String = messages
        .iter()
        .map(|m| m.content.to_string())
        .collect::<Vec<_>>()
        .join(" ");
    let prompt_tokens = estimate_tokens(&prompt_text);
    let completion_tokens = estimate_tokens(&result.content);
    let model_name = if requested_model == "auto" {
        result.provider_id.clone()
    } else {
        requested_model.to_string()
    };
    let id = format!("chatcmpl-{}", &Uuid::new_v4().simple().to_string()[..24]);

    json!({
        "id": id,
        "object": "chat.completion",
        "created": now_unix(),
        "model": model_name,
        "choices": [{
            "index": 0,
            "message": {
                "role": "assistant",
                "content": result.content,
            },
            "finish_reason": "stop",
        }],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
        "bridge": {
            "provider": result.provider_id,
            "requested_model": requested_model,
            "attempts": result.attempts.iter().map(|a| json!({
                "provider": a.provider,
                "ok": a.ok,
                "code": a.code,
                "duration_ms": a.duration_ms,
            })).collect::<Vec<_>>(),
        },
    })
}

pub fn format_openai_sse_events(result: &BridgeResult, requested_model: &str) -> Vec<String> {
    let id = format!("chatcmpl-{}", &Uuid::new_v4().simple().to_string()[..24]);
    let created = now_unix();
    let model_name = if requested_model == "auto" {
        result.provider_id.clone()
    } else {
        requested_model.to_string()
    };

    let first = json!({
        "id": id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [{
            "index": 0,
            "delta": { "role": "assistant", "content": result.content },
            "finish_reason": Value::Null,
        }],
    });
    let end = json!({
        "id": id,
        "object": "chat.completion.chunk",
        "created": created,
        "model": model_name,
        "choices": [{
            "index": 0,
            "delta": {},
            "finish_reason": "stop",
        }],
    });
    vec![
        format!("data: {first}\n\n"),
        format!("data: {end}\n\n"),
        "data: [DONE]\n\n".to_string(),
    ]
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::path::PathBuf;

    struct DummyExec;

    impl ProviderExecutor for DummyExec {
        fn execute<'a>(
            &'a self,
            _cfg: &'a ProviderConfig,
            _messages: &'a [ChatMessage],
            _submodel: Option<&'a str>,
            _timeout_secs: u64,
        ) -> BoxFuture<'a, Result<String, ProviderError>> {
            Box::pin(async { Ok("ok".to_string()) })
        }

        fn close_tab<'a>(&'a self, _provider_id: &'a str) -> BoxFuture<'a, ()> {
            Box::pin(async {})
        }

        fn check_login<'a>(&'a self, cfg: &'a ProviderConfig) -> BoxFuture<'a, LoginCheckStatus> {
            let pid = cfg.id.clone();
            let name = cfg.display_name.clone();
            let url = cfg.url.clone();
            Box::pin(async move {
                LoginCheckStatus {
                    provider: pid,
                    display_name: name,
                    url,
                    status: "ok".to_string(),
                    detail: "ready".to_string(),
                }
            })
        }

        fn is_browser_running(&self) -> bool {
            false
        }

        fn browser_status<'a>(&'a self) -> BoxFuture<'a, BrowserStatus> {
            Box::pin(async {
                BrowserStatus {
                    running: false,
                    mode: "headless".to_string(),
                    profile_dir: "test".to_string(),
                    idle_timeout_seconds: 600,
                    open_tab_count: 0,
                    open_tabs: HashMap::new(),
                }
            })
        }

        fn stop_browser<'a>(&'a self) -> BoxFuture<'a, ()> {
            Box::pin(async {})
        }

        fn start_browser<'a>(&'a self) -> BoxFuture<'a, Result<(), String>> {
            Box::pin(async { Ok(()) })
        }
    }

    #[tokio::test]
    async fn test_route_chat_reports_relogin_in_progress() {
        let settings = Settings {
            host: "127.0.0.1".to_string(),
            port: 8000,
            browser_mode: "headless".to_string(),
            browser_profile_dir: "./browser_profile".to_string(),
            browser_channel: "chrome".to_string(),
            auto_popup_login: false,
            idle_timeout_seconds: 600,
            idle_check_interval_seconds: 30,
            response_timeout_seconds: 30,
            providers_file: "providers.json".to_string(),
            api_key: String::new(),
            log_level: "WARN".to_string(),
            base_dir: PathBuf::from("."),
        };
        let mut pcfg = ProvidersConfig::default();
        pcfg.providers.insert(
            "qwen".to_string(),
            ProviderConfig {
                id: "qwen".to_string(),
                display_name: "Qwen".to_string(),
                group: "chinese".to_string(),
                url: "https://chat.qwen.ai/".to_string(),
                enabled: true,
                requires_login: true,
                adapter: "base".to_string(),
                input_selector: "textarea".to_string(),
                submit_selector: String::new(),
                response_selector: ".resp".to_string(),
                stop_button_selector: String::new(),
                new_chat_selector: String::new(),
                submit_key: "Enter".to_string(),
                response_timeout_sec: None,
                stable_ms: 500,
                login_indicators: vec![],
                rate_limit_keywords: vec![],
                extra: Default::default(),
            },
        );
        let svc = BridgeService::new(settings, pcfg, Arc::new(DummyExec));
        svc.runtime.lock().await.relogin_in_progress = Some("chatgpt, claude".to_string());

        let msgs = vec![ChatMessage {
            role: "user".to_string(),
            content: json!("hi"),
        }];
        let err = svc.chat_completion("qwen", &msgs).await.unwrap_err();
        assert!(err
            .message()
            .contains("Re-login Chrome window is open (chatgpt, claude)"));

        let chk = svc.check_logins(None, false).await;
        assert_eq!(chk["status"], "busy");
        assert_eq!(chk["relogin_in_progress"], "chatgpt, claude");
    }
}
