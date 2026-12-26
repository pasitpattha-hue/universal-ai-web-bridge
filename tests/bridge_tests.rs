#![forbid(unsafe_code)]

use std::collections::HashMap;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicUsize, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use axum::body::Body;
use axum::http::{Request, StatusCode};
use http_body_util::BodyExt;
use serde_json::{json, Value};
use tempfile::TempDir;
use tokio::sync::Mutex;
use tower::ServiceExt;

use universal_ai_web_bridge::adapter::{format_messages, ChatMessage, LoginCheckStatus};
use universal_ai_web_bridge::api::{build_router, AppState};
use universal_ai_web_bridge::bridge::{parse_model, BoxFuture, BridgeService, ProviderExecutor};
use universal_ai_web_bridge::browser::{build_setup_chrome_cmd, BrowserManager, BrowserStatus};
use universal_ai_web_bridge::config::{
    add_or_update_provider, delete_provider_from_config, derive_provider_id, load_providers_config,
    validate_provider_id, ProviderConfig, ProvidersConfig, Settings, DEFAULT_INPUT_SELECTOR,
    DEFAULT_RESPONSE_SELECTOR,
};
use universal_ai_web_bridge::error::ProviderError;
use universal_ai_web_bridge::tray::make_status_icon_rgba;

type FakeHandler = Arc<
    dyn Fn(&ProviderConfig, &[ChatMessage], Option<&str>) -> Result<String, ProviderError>
        + Send
        + Sync,
>;

struct FakeExecutor {
    handler: FakeHandler,
    closed_tabs: Mutex<Vec<String>>,
    running: AtomicBool,
}

impl FakeExecutor {
    fn new(handler: FakeHandler) -> Arc<Self> {
        Arc::new(Self {
            handler,
            closed_tabs: Mutex::new(Vec::new()),
            running: AtomicBool::new(true),
        })
    }
}

impl ProviderExecutor for FakeExecutor {
    fn execute<'a>(
        &'a self,
        cfg: &'a ProviderConfig,
        messages: &'a [ChatMessage],
        submodel: Option<&'a str>,
        _timeout_secs: u64,
    ) -> BoxFuture<'a, Result<String, ProviderError>> {
        Box::pin(async move { (self.handler)(cfg, messages, submodel) })
    }

    fn close_tab<'a>(&'a self, provider_id: &'a str) -> BoxFuture<'a, ()> {
        let pid = provider_id.to_string();
        Box::pin(async move {
            self.closed_tabs.lock().await.push(pid);
        })
    }

    fn check_login<'a>(&'a self, cfg: &'a ProviderConfig) -> BoxFuture<'a, LoginCheckStatus> {
        let pid = cfg.id.clone();
        let name = cfg.display_name.clone();
        let url = cfg.url.clone();
        Box::pin(async move {
            let (status, detail) = if pid == "deepseek" {
                (
                    "needs_login".to_string(),
                    "Login button visible".to_string(),
                )
            } else if pid == "chatgpt" {
                (
                    "challenge".to_string(),
                    "Human verification / CAPTCHA detected".to_string(),
                )
            } else {
                ("ok".to_string(), "Chat input ready".to_string())
            };
            LoginCheckStatus {
                provider: pid,
                display_name: name,
                url,
                status,
                detail,
            }
        })
    }

    fn is_browser_running(&self) -> bool {
        self.running.load(Ordering::Relaxed)
    }

    fn browser_status<'a>(&'a self) -> BoxFuture<'a, BrowserStatus> {
        let running = self.is_browser_running();
        Box::pin(async move {
            BrowserStatus {
                running,
                mode: "headless".to_string(),
                profile_dir: "test_profile".to_string(),
                idle_timeout_seconds: 600,
                open_tab_count: 0,
                open_tabs: HashMap::new(),
            }
        })
    }

    fn stop_browser<'a>(&'a self) -> BoxFuture<'a, ()> {
        Box::pin(async move {
            self.running.store(false, Ordering::Relaxed);
        })
    }

    fn start_browser<'a>(&'a self) -> BoxFuture<'a, Result<(), String>> {
        Box::pin(async move {
            self.running.store(true, Ordering::Relaxed);
            Ok(())
        })
    }
}

fn project_providers_path() -> PathBuf {
    PathBuf::from(env!("CARGO_MANIFEST_DIR")).join("providers.json")
}

fn test_settings(providers_file: PathBuf) -> Settings {
    Settings {
        host: "127.0.0.1".to_string(),
        port: 8000,
        browser_mode: "headless".to_string(),
        browser_profile_dir: "./browser_profile".to_string(),
        browser_channel: "chrome".to_string(),
        auto_popup_login: false,
        idle_timeout_seconds: 600,
        idle_check_interval_seconds: 30,
        response_timeout_seconds: 30,
        providers_file: providers_file.display().to_string(),
        api_key: String::new(),
        log_level: "WARN".to_string(),
        base_dir: PathBuf::from(env!("CARGO_MANIFEST_DIR")),
    }
}

async fn read_json(resp: axum::response::Response) -> Value {
    let bytes = resp.into_body().collect().await.unwrap().to_bytes();
    serde_json::from_slice(&bytes).unwrap()
}

#[test]
fn test_providers_json_has_all_16_platforms() {
    let cfg = load_providers_config(&project_providers_path()).unwrap();
    let expected = [
        "aipass",
        "lmarena",
        "duckai",
        "huggingchat",
        "qwen",
        "deepseek",
        "dola",
        "kimi",
        "zai",
        "minimax",
        "chatgpt",
        "gemini",
        "claude",
        "grok",
        "mistral",
        "perplexity",
    ];
    assert!(cfg.providers.len() >= 16);
    for id in expected {
        let p = cfg.get_provider(id).unwrap();
        assert_eq!(p.id, id);
        assert!(p.url.starts_with("https://"));
        assert!(!p.input_selector.is_empty());
        assert!(!p.response_selector.is_empty());
    }
}

#[test]
fn test_parse_model_and_format_messages() {
    assert_eq!(parse_model("auto"), ("auto".to_string(), None));
    assert_eq!(
        parse_model("aipass:typhoon-2"),
        ("aipass".to_string(), Some("typhoon-2".to_string()))
    );
    assert_eq!(
        parse_model("GEMINI:2.5-Flash"),
        ("gemini".to_string(), Some("2.5-Flash".to_string()))
    );

    let single = vec![ChatMessage {
        role: "user".into(),
        content: json!("สวัสดี"),
    }];
    assert_eq!(format_messages("duckai", &single).unwrap(), "สวัสดี");

    let multi = vec![
        ChatMessage {
            role: "system".into(),
            content: json!("Be concise."),
        },
        ChatMessage {
            role: "user".into(),
            content: json!("Hi"),
        },
        ChatMessage {
            role: "assistant".into(),
            content: json!("Hello!"),
        },
        ChatMessage {
            role: "user".into(),
            content: json!("2+2?"),
        },
    ];
    let out = format_messages("duckai", &multi).unwrap();
    assert!(out.contains("System instruction:"));
    assert!(out.contains("User: 2+2?"));
    assert!(out.ends_with("Assistant:"));
}

#[test]
fn test_setup_chrome_cmd_no_automation_flags() {
    let chrome = PathBuf::from(r"C:\Program Files\Google\Chrome\Application\chrome.exe");
    let profile = PathBuf::from(r"C:\bridge\browser_profile");
    let urls = vec![
        "https://de.aipass.net/".to_string(),
        "https://gemini.google.com/".to_string(),
    ];
    let cmd = build_setup_chrome_cmd(&chrome, &profile, &urls);
    let args: Vec<String> = cmd
        .get_args()
        .map(|a| a.to_string_lossy().to_string())
        .collect();
    assert!(args.iter().any(|a| a.starts_with("--user-data-dir=")));
    assert!(args.contains(&"--window-size=1280,800".to_string()));
    assert!(args.contains(&urls[0]));
    assert!(args.contains(&urls[1]));
    assert!(!args.iter().any(|a| a.to_lowercase().contains("automation")));
}

#[test]
fn test_tray_icon_rgba_colors() {
    let get_px = |state: &str| {
        let buf = make_status_icon_rgba(state, 64);
        assert_eq!(buf.len(), 64 * 64 * 4);
        let idx = ((10 * 64) + 32) * 4;
        [buf[idx], buf[idx + 1], buf[idx + 2], buf[idx + 3]]
    };
    let blue = get_px("ready");
    let green = get_px("working");
    let red = get_px("error");
    assert!(blue[2] > blue[0] && blue[2] > blue[1]);
    assert!(green[1] > green[0] && green[1] > green[2]);
    assert!(red[0] > red[1] && red[0] > red[2]);
}

#[test]
fn test_derive_provider_id_from_name_or_url() {
    assert_eq!(derive_provider_id("Poe AI", "https://poe.com/"), "poe_ai");
    assert_eq!(
        derive_provider_id("แชทบอทไทย", "https://chat.example-ai.com/"),
        "example_ai"
    );
    assert_eq!(derive_provider_id("auto", "https://www.mybot.io/"), "mybot");
}

#[test]
fn test_provider_validation_and_persistence() {
    let dir = TempDir::new().unwrap();
    let cfg_path = dir.path().join("providers.json");
    std::fs::copy(project_providers_path(), &cfg_path).unwrap();

    assert!(validate_provider_id("auto").is_err());
    assert!(validate_provider_id("bad id!").is_err());
    assert_eq!(validate_provider_id("  Poe_AI ").unwrap(), "poe_ai");

    let new_p = ProviderConfig {
        id: "poe".into(),
        display_name: "Poe AI".into(),
        group: "global".into(),
        url: "https://poe.com/".into(),
        enabled: true,
        requires_login: true,
        adapter: "base".into(),
        input_selector: DEFAULT_INPUT_SELECTOR.into(),
        submit_selector: String::new(),
        response_selector: DEFAULT_RESPONSE_SELECTOR.into(),
        stop_button_selector: String::new(),
        new_chat_selector: String::new(),
        submit_key: "Enter".into(),
        response_timeout_sec: None,
        stable_ms: 1500,
        login_indicators: vec![],
        rate_limit_keywords: vec![],
        extra: Default::default(),
    };
    let added = add_or_update_provider(&cfg_path, new_p, true, true).unwrap();
    assert!(added.providers.contains_key("poe"));
    assert!(added.fallback_order.contains(&"poe".to_string()));
    assert!(added.setup_defaults.contains(&"poe".to_string()));

    let deleted = delete_provider_from_config(&cfg_path, "poe")
        .unwrap()
        .unwrap();
    assert!(!deleted.providers.contains_key("poe"));
    assert!(!deleted.fallback_order.contains(&"poe".to_string()));
}

#[tokio::test]
async fn test_root_ui_models_health_and_aliases() {
    let cfg = load_providers_config(&project_providers_path()).unwrap();
    let expected_model_count = cfg.get_enabled_providers().len() + 1;
    let exec = FakeExecutor::new(Arc::new(|_, _, _| Ok("ok-reply".into())));
    let service = BridgeService::new(test_settings(project_providers_path()), cfg, exec);
    let app = build_router(AppState {
        service,
        on_show_ui: None,
    });

    let html_resp = app
        .clone()
        .oneshot(Request::get("/").body(Body::empty()).unwrap())
        .await
        .unwrap();
    assert_eq!(html_resp.status(), StatusCode::OK);
    let html_bytes = html_resp.into_body().collect().await.unwrap().to_bytes();
    assert!(String::from_utf8_lossy(&html_bytes).contains("Universal Free AI Web Bridge"));

    for path in ["/v1/models", "/models", "/v1/v1/models"] {
        let resp = app
            .clone()
            .oneshot(
                Request::get(path)
                    .header("Origin", "app://cherry-studio")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap();
        assert_eq!(resp.status(), StatusCode::OK);
        assert_eq!(
            resp.headers().get("access-control-allow-origin").unwrap(),
            "*"
        );
        let j = read_json(resp).await;
        assert_eq!(j["data"].as_array().unwrap().len(), expected_model_count);
    }

    let h = read_json(
        app.oneshot(Request::get("/health").body(Body::empty()).unwrap())
            .await
            .unwrap(),
    )
    .await;
    assert_eq!(h["status"], "ok");
    assert_eq!(h["state"], "ready");
    assert_eq!(h["browser"]["open_tab_count"], 0);
}

#[tokio::test]
async fn test_auto_fallback_and_streaming_sse() {
    let mut cfg = ProvidersConfig {
        fallback_order: vec![
            "aipass".into(),
            "deepseek".into(),
            "qwen".into(),
            "duckai".into(),
        ],
        ..Default::default()
    };
    for (id, url) in [
        ("aipass", "https://de.aipass.net/"),
        ("deepseek", "https://chat.deepseek.com/"),
        ("qwen", "https://chat.qwen.ai/"),
        ("duckai", "https://duck.ai/"),
    ] {
        cfg.providers.insert(
            id.into(),
            ProviderConfig {
                id: id.into(),
                display_name: id.into(),
                group: "test".into(),
                url: url.into(),
                enabled: true,
                requires_login: false,
                adapter: "base".into(),
                input_selector: "textarea".into(),
                submit_selector: String::new(),
                response_selector: ".resp".into(),
                stop_button_selector: String::new(),
                new_chat_selector: String::new(),
                submit_key: "Enter".into(),
                response_timeout_sec: None,
                stable_ms: 500,
                login_indicators: vec![],
                rate_limit_keywords: vec![],
                extra: Default::default(),
            },
        );
    }

    let called = Arc::new(Mutex::new(Vec::<String>::new()));
    let called_clone = Arc::clone(&called);
    let exec = FakeExecutor::new(Arc::new(move |p, _, _| {
        let mut c = called_clone.try_lock().unwrap();
        c.push(p.id.clone());
        match p.id.as_str() {
            "aipass" => Err(ProviderError::RateLimit {
                provider: "aipass".into(),
                message: "429".into(),
            }),
            "deepseek" => Err(ProviderError::SessionExpired {
                provider: "deepseek".into(),
                message: "expired".into(),
            }),
            "qwen" => Err(ProviderError::ChallengeRequired {
                provider: "qwen".into(),
                message: "captcha".into(),
            }),
            _ => Ok("Hello from Duck.ai fallback!".into()),
        }
    }));

    let service = BridgeService::new(test_settings(project_providers_path()), cfg, exec);
    let app = build_router(AppState {
        service,
        on_show_ui: None,
    });

    let body = json!({ "model": "auto", "messages": [{ "role": "user", "content": "test" }] });
    let resp = app
        .clone()
        .oneshot(
            Request::post("/v1/chat/completions")
                .header("content-type", "application/json")
                .body(Body::from(body.to_string()))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(resp.status(), StatusCode::OK);
    assert_eq!(resp.headers().get("X-Bridge-Provider").unwrap(), "duckai");
    let j = read_json(resp).await;
    assert_eq!(
        j["choices"][0]["message"]["content"],
        "Hello from Duck.ai fallback!"
    );
    assert_eq!(
        *called.lock().await,
        vec!["aipass", "deepseek", "qwen", "duckai"]
    );

    // Verify SSE streaming
    let sse_body = json!({ "model": "duckai", "messages": [{ "role": "user", "content": "hi" }], "stream": true });
    let sse_resp = app
        .oneshot(
            Request::post("/v1/chat/completions")
                .header("content-type", "application/json")
                .body(Body::from(sse_body.to_string()))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(sse_resp.status(), StatusCode::OK);
    let text = String::from_utf8_lossy(&sse_resp.into_body().collect().await.unwrap().to_bytes())
        .to_string();
    assert!(text.contains("chat.completion.chunk"));
    assert!(text.contains("[DONE]"));
}

#[tokio::test]
async fn test_provider_crud_api_and_runtime_error_state() {
    let dir = TempDir::new().unwrap();
    let cfg_path = dir.path().join("providers.json");
    std::fs::copy(project_providers_path(), &cfg_path).unwrap();
    let cfg = load_providers_config(&cfg_path).unwrap();

    let exec = FakeExecutor::new(Arc::new(|p, _, _| {
        if p.id == "deepseek" {
            Err(ProviderError::SessionExpired {
                provider: "deepseek".into(),
                message: "login required".into(),
            })
        } else {
            Ok("ok".into())
        }
    }));
    let exec_ref = Arc::clone(&exec);
    let service = BridgeService::new(test_settings(cfg_path), cfg, exec);
    let app = build_router(AppState {
        service,
        on_show_ui: None,
    });

    // 1) POST /v1/providers with ONLY display_name + url (auto-derives ID & hot-reloads)
    let create_resp = app
        .clone()
        .oneshot(
            Request::post("/v1/providers")
                .header("content-type", "application/json")
                .body(Body::from(
                    json!({"display_name":"Poe AI","url":"https://poe.com/"}).to_string(),
                ))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(create_resp.status(), StatusCode::CREATED);
    let created_json = read_json(create_resp).await;
    assert_eq!(created_json["provider"]["id"], "poe_ai");
    let models = read_json(
        app.clone()
            .oneshot(Request::get("/v1/models").body(Body::empty()).unwrap())
            .await
            .unwrap(),
    )
    .await;
    assert!(models["data"]
        .as_array()
        .unwrap()
        .iter()
        .any(|m| m["id"] == "poe_ai"));

    // 2) PATCH disable
    let patch_resp = app
        .clone()
        .oneshot(
            Request::patch("/v1/providers/poe_ai")
                .header("content-type", "application/json")
                .body(Body::from(json!({"enabled":false}).to_string()))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(patch_resp.status(), StatusCode::OK);

    // 3) DELETE closes tab
    let del_resp = app
        .clone()
        .oneshot(
            Request::delete("/v1/providers/poe_ai")
                .body(Body::empty())
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(del_resp.status(), StatusCode::OK);
    assert!(exec_ref
        .closed_tabs
        .lock()
        .await
        .contains(&"poe_ai".to_string()));

    // 4) POST /v1/auth/check separates ok, needs_login, and challenge cleanly
    let chk = read_json(
        app.clone()
            .oneshot(
                Request::post("/v1/auth/check")
                    .header("content-type", "application/json")
                    .body(Body::from(
                        json!({"providers":["aipass","deepseek","chatgpt"],"auto_popup":false})
                            .to_string(),
                    ))
                    .unwrap(),
            )
            .await
            .unwrap(),
    )
    .await;
    assert_eq!(chk["status"], "ok");
    assert_eq!(chk["checked"], 3);
    assert_eq!(chk["ok"], json!(["aipass"]));
    assert_eq!(chk["needs_login"], json!(["deepseek"]));
    assert_eq!(chk["challenge"], json!(["chatgpt"]));

    // 4) Runtime state flips to error on SessionExpired and back to ready after clear-error
    let err_resp = app
        .clone()
        .oneshot(
            Request::post("/v1/chat/completions")
                .header("content-type", "application/json")
                .body(Body::from(
                    json!({"model":"deepseek","messages":[{"role":"user","content":"hi"}]})
                        .to_string(),
                ))
                .unwrap(),
        )
        .await
        .unwrap();
    assert_eq!(err_resp.status(), StatusCode::UNAUTHORIZED);
    let h1 = read_json(
        app.clone()
            .oneshot(Request::get("/health").body(Body::empty()).unwrap())
            .await
            .unwrap(),
    )
    .await;
    assert_eq!(h1["state"], "error");
    assert!(h1["runtime"]["needs_login"].get("deepseek").is_some());

    let clear = read_json(
        app.clone()
            .oneshot(
                Request::post("/v1/auth/clear-error")
                    .body(Body::empty())
                    .unwrap(),
            )
            .await
            .unwrap(),
    )
    .await;
    assert_eq!(clear["state"], "ready");
}

#[tokio::test]
async fn test_per_provider_lock_and_idle_reaper() {
    let settings = Settings {
        idle_timeout_seconds: 60,
        ..test_settings(project_providers_path())
    };
    let mgr = BrowserManager::new(settings);

    let l1 = mgr.get_lock("qwen").await;
    let l2 = mgr.get_lock("qwen").await;
    let l3 = mgr.get_lock("deepseek").await;
    assert!(Arc::ptr_eq(&l1, &l2));
    assert!(!Arc::ptr_eq(&l1, &l3));

    let active = Arc::new(AtomicUsize::new(0));
    let max_active = Arc::new(AtomicUsize::new(0));
    let mut handles = Vec::new();
    for _ in 0..2 {
        let lock = mgr.get_lock("qwen").await;
        let a = Arc::clone(&active);
        let m = Arc::clone(&max_active);
        handles.push(tokio::spawn(async move {
            let _g = lock.lock().await;
            let cur = a.fetch_add(1, Ordering::SeqCst) + 1;
            m.fetch_max(cur, Ordering::SeqCst);
            tokio::time::sleep(Duration::from_millis(30)).await;
            a.fetch_sub(1, Ordering::SeqCst);
        }));
    }
    for h in handles {
        h.await.unwrap();
    }
    assert_eq!(max_active.load(Ordering::SeqCst), 1);

    // No open tabs initially -> reaper returns empty
    assert!(mgr.reap_idle_tabs(Instant::now()).await.is_empty());
}
