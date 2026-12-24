#![forbid(unsafe_code)]
#![cfg_attr(windows, windows_subsystem = "windows")]

use std::fs::OpenOptions;

use universal_ai_web_bridge::config::Settings;
use universal_ai_web_bridge::tray::run_tray_app;

fn main() {
    let settings = Settings::from_env();
    let log_dir = settings.base_dir.join("logs");
    let _ = std::fs::create_dir_all(&log_dir);
    let log_file = log_dir.join("bridge.log");
    if let Ok(file) = OpenOptions::new().create(true).append(true).open(&log_file) {
        let _ = tracing_subscriber::fmt()
            .with_ansi(false)
            .with_writer(file)
            .with_env_filter(
                tracing_subscriber::EnvFilter::try_from_default_env()
                    .unwrap_or_else(|_| tracing_subscriber::EnvFilter::new(&settings.log_level)),
            )
            .try_init();
    }

    let minimized = std::env::args().any(|a| a == "--minimized");
    if let Err(err) = run_tray_app(settings, minimized) {
        tracing::error!("Tray app failed: {err:#}");
    }
}
