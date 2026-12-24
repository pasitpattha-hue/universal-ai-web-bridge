#![forbid(unsafe_code)]

use std::io::{self, Write};
use std::sync::Arc;

use anyhow::Result;
use clap::Parser;
use tracing::info;

use universal_ai_web_bridge::api::{build_router, AppState};
use universal_ai_web_bridge::bridge::{BridgeService, CdpExecutor};
use universal_ai_web_bridge::browser::{
    build_setup_chrome_cmd, find_system_chrome, BrowserManager,
};
use universal_ai_web_bridge::config::{
    add_or_update_provider, derive_provider_id, load_providers_config, validate_provider_id,
    ProviderConfig, ProvidersConfig, Settings, DEFAULT_INPUT_SELECTOR, DEFAULT_RESPONSE_SELECTOR,
    DEFAULT_STOP_SELECTOR, DEFAULT_SUBMIT_SELECTOR,
};
use universal_ai_web_bridge::tray::run_tray_app;

#[derive(Debug, Parser)]
#[command(
    name = "universal-ai-web-bridge",
    about = "Universal Free AI Web Bridge (Pure Rust OpenAI-compatible local API)"
)]
struct Cli {
    /// Run the OpenAI-compatible HTTP server
    #[arg(long)]
    run: bool,

    /// Run silent System Tray + native WebView UI
    #[arg(long)]
    tray: bool,

    /// Start minimized to System Tray (with --tray)
    #[arg(long)]
    minimized: bool,

    /// Open regular Chrome to log in and save cookies (optional provider IDs)
    #[arg(long, num_args = 0..)]
    setup: Option<Vec<String>>,

    /// With --setup: open ALL enabled providers
    #[arg(long)]
    all: bool,

    /// Add a new free AI website into providers.json
    #[arg(long)]
    add_provider: bool,

    /// List all configured providers and fallback order
    #[arg(long)]
    list: bool,

    /// Check saved login sessions and pop up Chrome for expired sites
    #[arg(long)]
    check_logins: bool,

    /// With --add-provider: provider model ID
    #[arg(long)]
    id: Option<String>,
    /// With --add-provider: display name
    #[arg(long)]
    name: Option<String>,
    /// With --add-provider: chat URL
    #[arg(long)]
    url: Option<String>,
    /// With --add-provider: group name
    #[arg(long)]
    group: Option<String>,
    /// With --add-provider: site requires no login
    #[arg(long)]
    no_login: bool,
    /// With --add-provider: open Chrome right after adding
    #[arg(long)]
    open_setup: bool,

    /// Override browser mode to headless (--headless=new)
    #[arg(long)]
    headless: bool,
    /// Override browser mode to offscreen (-32000,-32000)
    #[arg(long)]
    offscreen: bool,
    /// Override browser mode to visible
    #[arg(long)]
    visible: bool,

    #[arg(long)]
    host: Option<String>,
    #[arg(long)]
    port: Option<u16>,
}

fn print_providers(cfg: &ProvidersConfig) {
    println!(
        "{:<13} {:<8} {:<7} {:<9} {:<12} URL",
        "ID", "ENABLED", "LOGIN", "ADAPTER", "GROUP"
    );
    println!("{}", "-".repeat(92));
    for p in cfg.providers.values() {
        println!(
            "{:<13} {:<8} {:<7} {:<9} {:<12} {}",
            p.id,
            if p.enabled { "yes" } else { "no" },
            if p.requires_login { "yes" } else { "no" },
            p.adapter,
            p.group,
            p.url
        );
    }
    let fb: Vec<&str> = cfg
        .get_fallback_providers()
        .into_iter()
        .map(|p| p.id.as_str())
        .collect();
    println!("\nFallback order: {}", fb.join(" -> "));
}

fn run_setup(
    settings: &Settings,
    cfg: &ProvidersConfig,
    selected: &[String],
    all: bool,
) -> Result<()> {
    let targets: Vec<&ProviderConfig> = if all {
        cfg.get_enabled_providers()
    } else if !selected.is_empty() {
        let mut list = Vec::new();
        for pid in selected {
            let p = cfg
                .get_provider(pid)
                .ok_or_else(|| anyhow::anyhow!("Unknown provider: {pid}"))?;
            list.push(p);
        }
        list
    } else {
        cfg.setup_defaults
            .iter()
            .filter_map(|id| cfg.providers.get(id))
            .collect()
    };

    if targets.is_empty() {
        anyhow::bail!("No providers selected for setup.");
    }
    let chrome = find_system_chrome()
        .ok_or_else(|| anyhow::anyhow!("Google Chrome not found on this machine"))?;
    let profile = settings.profile_path();
    std::fs::create_dir_all(&profile)?;
    let urls: Vec<String> = targets.iter().map(|p| p.url.clone()).collect();

    println!("{}", "=".repeat(70));
    println!("Universal Free AI Web Bridge — Setup Mode (Regular Chrome)");
    println!("Profile folder : {}", profile.display());
    println!(
        "Opening {} provider(s): {}",
        targets.len(),
        targets
            .iter()
            .map(|p| p.id.as_str())
            .collect::<Vec<_>>()
            .join(", ")
    );
    println!("{}", "=".repeat(70));
    println!("1) ล็อกอินและยืนยันตัวตนตามปกติได้ทุกเว็บ รวมถึง Google Sign-In / Gemini / AiPASS");
    println!("2) เมื่อล็อกอินครบแล้ว ให้ปิดหน้าต่าง Chrome นี้ให้หมดเพื่อบันทึก Cookies ลง browser_profile");
    println!();

    let mut child = build_setup_chrome_cmd(&chrome, &profile, &urls).spawn()?;
    let _ = child.wait()?;
    println!("Session saved to: {}", profile.display());
    Ok(())
}

fn prompt_line(label: &str) -> Result<String> {
    print!("{label}");
    io::stdout().flush()?;
    let mut s = String::new();
    io::stdin().read_line(&mut s)?;
    Ok(s.trim().to_string())
}

fn run_add_provider(settings: &Settings, cli: &Cli) -> Result<()> {
    println!("{}", "=".repeat(70));
    println!("เพิ่มหน้าเว็บ AI ฟรีใหม่ (ใส่แค่ชื่อเว็บกับลิ้งค์ URL ได้เลย!)");
    println!("{}", "=".repeat(70));
    let name = match &cli.name {
        Some(v) if !v.trim().is_empty() => v.trim().to_string(),
        _ => prompt_line("1) ชื่อเว็บ (เช่น Poe AI): ")?,
    };
    let url = match &cli.url {
        Some(v) => v.trim().to_string(),
        None => prompt_line("2) ลิ้งค์ URL หน้าแชท (เช่น https://poe.com/): ")?,
    };
    if !(url.starts_with("http://") || url.starts_with("https://")) {
        anyhow::bail!("URL ต้องขึ้นต้นด้วย http:// หรือ https://");
    }
    let raw_id = cli
        .id
        .clone()
        .filter(|s| !s.trim().is_empty())
        .unwrap_or_else(|| derive_provider_id(&name, &url));
    let pid = validate_provider_id(&raw_id).map_err(anyhow::Error::msg)?;
    let display_name = if name.is_empty() { pid.clone() } else { name };
    let group = cli
        .group
        .as_deref()
        .filter(|s| !s.trim().is_empty())
        .unwrap_or("other")
        .to_lowercase();
    let requires_login = !cli.no_login;

    let login_indicators = if requires_login {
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
        display_name: display_name.clone(),
        group,
        url: url.clone(),
        enabled: true,
        requires_login,
        adapter: "base".to_string(),
        input_selector: DEFAULT_INPUT_SELECTOR.to_string(),
        submit_selector: DEFAULT_SUBMIT_SELECTOR.to_string(),
        response_selector: DEFAULT_RESPONSE_SELECTOR.to_string(),
        stop_button_selector: DEFAULT_STOP_SELECTOR.to_string(),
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
    let updated = add_or_update_provider(&settings.providers_path(), provider, true, true)?;
    println!(
        "\nบันทึก '{pid}' ({display_name}) ลงใน {} เรียบร้อยแล้ว!",
        settings.providers_path().display()
    );

    let open_now = if cli.open_setup {
        true
    } else if cli.id.is_some() && cli.url.is_some() {
        false
    } else {
        let ans = prompt_line(&format!(
            "\nต้องการเปิด Chrome เพื่อล็อกอิน '{pid}' ทันทีเลยหรือไม่? (y/N): "
        ))?;
        matches!(ans.to_lowercase().as_str(), "y" | "yes")
    };
    if open_now {
        run_setup(settings, &updated, std::slice::from_ref(&pid), false)?;
    }
    Ok(())
}

fn main() -> Result<()> {
    let cli = Cli::parse();
    let mut settings = Settings::from_env();
    if let Some(h) = cli.host.clone() {
        settings.host = h;
    }
    if let Some(p) = cli.port {
        settings.port = p;
    }
    if cli.headless {
        settings.browser_mode = "headless".to_string();
    } else if cli.offscreen {
        settings.browser_mode = "offscreen".to_string();
    } else if cli.visible {
        settings.browser_mode = "visible".to_string();
    }

    tracing_subscriber::fmt()
        .with_env_filter(
            tracing_subscriber::EnvFilter::try_from_default_env()
                .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new(&settings.log_level)),
        )
        .init();

    let providers_cfg = load_providers_config(&settings.providers_path())?;

    if cli.list {
        print_providers(&providers_cfg);
        return Ok(());
    }
    if cli.check_logins {
        let rt = tokio::runtime::Runtime::new()?;
        return rt.block_on(async move {
            let browser = BrowserManager::new(settings.clone());
            browser
                .start(false)
                .await
                .map_err(|e| anyhow::anyhow!("{e}"))?;
            let executor = Arc::new(CdpExecutor {
                browser: Arc::clone(&browser),
            });
            let service = BridgeService::new(settings, providers_cfg, executor);
            let res = service.check_logins(None, true).await;
            println!("{}", serde_json::to_string_pretty(&res)?);
            browser.stop().await;
            Ok(())
        });
    }
    if cli.tray {
        return run_tray_app(settings, cli.minimized);
    }
    if cli.add_provider {
        return run_add_provider(&settings, &cli);
    }
    if let Some(selected) = cli.setup.as_deref() {
        return run_setup(&settings, &providers_cfg, selected, cli.all);
    }

    // Default / --run: start console HTTP server
    let rt = tokio::runtime::Runtime::new()?;
    rt.block_on(async move {
        let browser = BrowserManager::new(settings.clone());
        browser
            .start(true)
            .await
            .map_err(|e| anyhow::anyhow!("Failed to launch browser: {e}"))?;
        let executor = Arc::new(CdpExecutor {
            browser: Arc::clone(&browser),
        });
        let service = BridgeService::new(settings.clone(), providers_cfg, executor);
        let app = build_router(AppState {
            service,
            on_show_ui: None,
        });
        let addr = format!("{}:{}", settings.host, settings.port);
        println!("{}", "=".repeat(70));
        println!("Universal Free AI Web Bridge (Pure Rust v2.0)");
        println!("Web UI       : http://{addr}/");
        println!("API Endpoint : http://{addr}/v1/chat/completions");
        println!("Models List  : http://{addr}/v1/models");
        println!("Health Check : http://{addr}/health");
        println!("Browser Mode : {}", settings.browser_mode);
        println!("Idle Timeout : {}s", settings.idle_timeout_seconds);
        println!("{}", "=".repeat(70));

        let listener = tokio::net::TcpListener::bind(&addr).await?;
        info!("Listening on http://{addr}");
        axum::serve(listener, app)
            .with_graceful_shutdown(async {
                let _ = tokio::signal::ctrl_c().await;
            })
            .await?;
        browser.stop().await;
        Ok::<(), anyhow::Error>(())
    })
}
