#![forbid(unsafe_code)]

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::time::{Duration, Instant};

use tao::event::{Event, StartCause, WindowEvent};
use tao::event_loop::{ControlFlow, EventLoopBuilder};
use tao::window::WindowBuilder;
use tracing::{error, info, warn};
use tray_icon::menu::{Menu, MenuEvent, MenuItem, PredefinedMenuItem};
use tray_icon::{Icon, MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use wry::WebViewBuilder;

use crate::api::{build_router, AppState};
use crate::bridge::{BridgeService, CdpExecutor};
use crate::browser::BrowserManager;
use crate::config::{load_providers_config, Settings};

#[derive(Debug)]
enum UserEvent {
    ShowUi,
    StatusTick(String, String),
}

pub fn state_color_rgba(state: &str) -> [u8; 4] {
    match state {
        "working" => [63, 185, 80, 255], // Green
        "error" => [248, 81, 73, 255],   // Red
        _ => [47, 129, 247, 255],        // Blue (ready)
    }
}

pub fn state_label(state: &str) -> &'static str {
    match state {
        "working" => "กำลังทำงาน... (Green)",
        "error" => "พบข้อผิดพลาด / ต้องล็อกอินใหม่ (Red)",
        _ => "พร้อมใช้งาน (Blue)",
    }
}

/// Generate a crisp circular RGBA status icon purely in Rust (no external image deps).
pub fn make_status_icon_rgba(state: &str, size: u32) -> Vec<u8> {
    let mut buf = vec![0u8; (size * size * 4) as usize];
    let color = state_color_rgba(state);
    let bg = [13u8, 17, 23, 255];
    let white = [255u8, 255, 255, 235];
    let cx = (size as f32 - 1.0) / 2.0;
    let cy = cx;
    let outer_r = size as f32 * 0.46;
    let inner_r = size as f32 * 0.40;
    let ring_outer = size as f32 * 0.22;
    let ring_inner = size as f32 * 0.15;

    for y in 0..size {
        for x in 0..size {
            let dx = x as f32 - cx;
            let dy = y as f32 - cy;
            let dist = (dx * dx + dy * dy).sqrt();
            let px = if dist <= ring_outer && dist >= ring_inner {
                white
            } else if dist <= inner_r {
                color
            } else if dist <= outer_r {
                bg
            } else {
                [0, 0, 0, 0]
            };
            let idx = ((y * size + x) * 4) as usize;
            buf[idx..idx + 4].copy_from_slice(&px);
        }
    }
    buf
}

fn build_tray_icon(state: &str) -> Result<Icon, String> {
    let size = 64u32;
    let rgba = make_status_icon_rgba(state, size);
    Icon::from_rgba(rgba, size, size).map_err(|e| e.to_string())
}

fn open_in_browser(url: &str) {
    #[cfg(windows)]
    {
        let _ = std::process::Command::new("cmd")
            .args(["/c", "start", "", url])
            .spawn();
    }
    #[cfg(target_os = "macos")]
    {
        let _ = std::process::Command::new("open").arg(url).spawn();
    }
    #[cfg(target_os = "linux")]
    {
        let _ = std::process::Command::new("xdg-open").arg(url).spawn();
    }
}

fn open_path(path: &std::path::Path) {
    #[cfg(windows)]
    {
        let _ = std::process::Command::new("cmd")
            .args(["/c", "start", "", &path.display().to_string()])
            .spawn();
    }
    #[cfg(not(windows))]
    {
        let _ = open_in_browser(&path.display().to_string());
    }
}

fn wake_existing_instance(base_url: &str) -> bool {
    let client = match reqwest::blocking::Client::builder()
        .timeout(Duration::from_millis(1200))
        .build()
    {
        Ok(c) => c,
        Err(_) => return false,
    };
    client
        .post(format!("{base_url}/v1/ui/show"))
        .send()
        .map(|r| r.status().is_success())
        .unwrap_or(false)
}

pub fn run_tray_app(settings: Settings, minimized: bool) -> anyhow::Result<()> {
    let log_dir = settings.base_dir.join("logs");
    let _ = std::fs::create_dir_all(&log_dir);
    let log_file = log_dir.join("bridge.log");
    let base_url = format!("http://{}:{}", settings.host, settings.port);

    if wake_existing_instance(&base_url) {
        info!("Existing bridge instance found at {base_url}; woke its window.");
        return Ok(());
    }

    let providers_cfg = load_providers_config(&settings.providers_path())?;
    let event_loop = EventLoopBuilder::<UserEvent>::with_user_event().build();
    let proxy = event_loop.create_proxy();

    let browser = BrowserManager::new(settings.clone());
    let executor = Arc::new(CdpExecutor {
        browser: Arc::clone(&browser),
    });
    let service = BridgeService::new(settings.clone(), providers_cfg, executor);
    let quitting = Arc::new(AtomicBool::new(false));
    let (shutdown_tx, shutdown_rx) = tokio::sync::oneshot::channel::<()>();

    // Start Tokio + Axum + Chrome CDP server thread
    let server_settings = settings.clone();
    let server_service = Arc::clone(&service);
    let server_browser = Arc::clone(&browser);
    let show_proxy = proxy.clone();
    let server_thread = std::thread::spawn(move || {
        let rt = match tokio::runtime::Runtime::new() {
            Ok(r) => r,
            Err(e) => {
                error!("Failed to create Tokio runtime: {e}");
                return;
            }
        };
        rt.block_on(async move {
            if let Err(e) = server_browser.start(true).await {
                error!("Failed to start browser manager: {e}");
            }
            let app = build_router(AppState {
                service: Arc::clone(&server_service),
                on_show_ui: Some(Arc::new(move || {
                    let _ = show_proxy.send_event(UserEvent::ShowUi);
                })),
            });
            let addr = format!("{}:{}", server_settings.host, server_settings.port);
            match tokio::net::TcpListener::bind(&addr).await {
                Ok(listener) => {
                    info!("Universal AI Web Bridge listening on http://{addr}");
                    let _ = axum::serve(listener, app)
                        .with_graceful_shutdown(async {
                            let _ = shutdown_rx.await;
                        })
                        .await;
                }
                Err(e) => error!("Failed to bind {addr}: {e}"),
            }
            server_browser.stop().await;
        });
    });

    // Wait briefly until server answers /health
    let deadline = Instant::now() + Duration::from_secs(20);
    let http = reqwest::blocking::Client::builder()
        .timeout(Duration::from_secs(2))
        .build()?;
    let mut initial_state = "error".to_string();
    while Instant::now() < deadline {
        if let Ok(r) = http.get(format!("{base_url}/health")).send() {
            if r.status().is_success() {
                initial_state = "ready".to_string();
                break;
            }
        }
        std::thread::sleep(Duration::from_millis(250));
    }

    // Build System Tray menu
    let menu = Menu::new();
    let item_open = MenuItem::new("เปิดหน้าต่าง AI Bridge (WebView)", true, None);
    let item_status = MenuItem::new(
        format!("สถานะ: {}", state_label(&initial_state)),
        false,
        None,
    );
    let item_check = MenuItem::new("🔍 ตรวจ Login ทุกเว็บ (เด้งถ้าหลุด)", true, None);
    let item_relogin = MenuItem::new("🔐 ล็อกอินใหม่ (Chrome)", true, None);
    let item_browser = MenuItem::new("เปิดใน Browser ภายนอก", true, None);
    let item_docs = MenuItem::new("เปิด Swagger /docs", true, None);
    let item_log = MenuItem::new("เปิดไฟล์ Log", true, None);
    let item_quit = MenuItem::new("ออกจากโปรแกรม (Quit)", true, None);

    let _ = menu.append(&item_open);
    let _ = menu.append(&item_status);
    let _ = menu.append(&PredefinedMenuItem::separator());
    let _ = menu.append(&item_check);
    let _ = menu.append(&item_relogin);
    let _ = menu.append(&item_browser);
    let _ = menu.append(&item_docs);
    let _ = menu.append(&item_log);
    let _ = menu.append(&PredefinedMenuItem::separator());
    let _ = menu.append(&item_quit);

    let tray_icon = TrayIconBuilder::new()
        .with_menu(Box::new(menu))
        .with_tooltip(format!(
            "Universal AI Web Bridge — {}",
            state_label(&initial_state)
        ))
        .with_icon(build_tray_icon(&initial_state).map_err(anyhow::Error::msg)?)
        .build()
        .map_err(|e| anyhow::anyhow!("Failed to build tray icon: {e}"))?;

    // Native WebView2 window (hides to tray on close X)
    let window = WindowBuilder::new()
        .with_title("Universal Free AI Web Bridge")
        .with_inner_size(tao::dpi::LogicalSize::new(1240.0, 820.0))
        .with_min_inner_size(tao::dpi::LogicalSize::new(760.0, 520.0))
        .with_visible(!minimized)
        .build(&event_loop)
        .map_err(|e| anyhow::anyhow!("Failed to create window: {e}"))?;

    let _webview = match WebViewBuilder::new()
        .with_url(format!("{base_url}/"))
        .build(&window)
    {
        Ok(wv) => Some(wv),
        Err(e) => {
            warn!("WebView2 init failed ({e}); opening dashboard in default browser instead");
            if !minimized {
                open_in_browser(&format!("{base_url}/"));
            }
            None
        }
    };

    // Background status polling thread -> live 3-color tray icon updates
    let mon_proxy = proxy.clone();
    let mon_quit = Arc::clone(&quitting);
    let mon_url = format!("{base_url}/health");
    std::thread::spawn(move || {
        let client = reqwest::blocking::Client::builder()
            .timeout(Duration::from_secs(2))
            .build()
            .ok();
        let mut last = String::new();
        while !mon_quit.load(Ordering::Relaxed) {
            let state = if let Some(ref c) = client {
                c.get(&mon_url)
                    .send()
                    .ok()
                    .and_then(|r| r.json::<serde_json::Value>().ok())
                    .and_then(|v| v.get("state").and_then(|s| s.as_str()).map(str::to_string))
                    .unwrap_or_else(|| "error".to_string())
            } else {
                "error".to_string()
            };
            if state != last {
                last = state.clone();
                let label = state_label(&state).to_string();
                let _ = mon_proxy.send_event(UserEvent::StatusTick(state, label));
            }
            std::thread::sleep(Duration::from_millis(500));
        }
    });

    let open_id = item_open.id().clone();
    let check_id = item_check.id().clone();
    let relogin_id = item_relogin.id().clone();
    let browser_id = item_browser.id().clone();
    let docs_id = item_docs.id().clone();
    let log_id = item_log.id().clone();
    let quit_id = item_quit.id().clone();
    let mut shutdown_tx = Some(shutdown_tx);
    let mut server_thread = Some(server_thread);
    let mut tray_icon = Some(tray_icon);
    let base_url_clone = base_url.clone();

    event_loop.run(move |event, _, control_flow| {
        *control_flow = ControlFlow::WaitUntil(Instant::now() + Duration::from_millis(50));

        if let Ok(menu_event) = MenuEvent::receiver().try_recv() {
            if menu_event.id == open_id {
                window.set_visible(true);
                window.set_focus();
            } else if menu_event.id == check_id {
                let url = format!("{base_url_clone}/v1/auth/check");
                std::thread::spawn(move || {
                    let _ = reqwest::blocking::Client::builder()
                        .timeout(Duration::from_secs(180))
                        .build()
                        .ok()
                        .and_then(|c| {
                            c.post(&url)
                                .json(&serde_json::json!({ "auto_popup": true }))
                                .send()
                                .ok()
                        });
                });
            } else if menu_event.id == relogin_id {
                let url = format!("{base_url_clone}/v1/auth/relogin");
                std::thread::spawn(move || {
                    if let Ok(c) = reqwest::blocking::Client::new().post(&url).send() {
                        let _ = c;
                    }
                });
            } else if menu_event.id == browser_id {
                open_in_browser(&format!("{base_url_clone}/"));
            } else if menu_event.id == docs_id {
                open_in_browser(&format!("{base_url_clone}/docs"));
            } else if menu_event.id == log_id {
                open_path(&log_file);
            } else if menu_event.id == quit_id {
                quitting.store(true, Ordering::Relaxed);
                if let Some(tx) = shutdown_tx.take() {
                    let _ = tx.send(());
                }
                let _ = tray_icon.take();
                if let Some(th) = server_thread.take() {
                    let _ = th.join();
                }
                *control_flow = ControlFlow::Exit;
            }
        }

        if let Ok(TrayIconEvent::Click {
            button: MouseButton::Left,
            button_state: MouseButtonState::Up,
            ..
        }) = TrayIconEvent::receiver().try_recv()
        {
            window.set_visible(true);
            window.set_focus();
        }

        match event {
            Event::NewEvents(StartCause::Init) => {}
            Event::UserEvent(UserEvent::ShowUi) => {
                window.set_visible(true);
                window.set_focus();
            }
            Event::UserEvent(UserEvent::StatusTick(state, label)) => {
                if let Some(ref icon) = tray_icon {
                    if let Ok(new_icon) = build_tray_icon(&state) {
                        let _ = icon.set_icon(Some(new_icon));
                    }
                    let _ = icon.set_tooltip(Some(format!("Universal AI Web Bridge — {label}")));
                }
                item_status.set_text(format!("สถานะ: {label}"));
            }
            Event::WindowEvent {
                event: WindowEvent::CloseRequested,
                ..
            } => {
                if quitting.load(Ordering::Relaxed) {
                    *control_flow = ControlFlow::Exit;
                } else {
                    // Hide to System Tray instead of quitting
                    window.set_visible(false);
                }
            }
            _ => {}
        }
    });
}
