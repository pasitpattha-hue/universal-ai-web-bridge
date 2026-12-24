#![forbid(unsafe_code)]

use std::collections::HashMap;
use std::env;
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::Arc;
use std::time::{Duration, Instant};

use serde::Serialize;
use tokio::sync::Mutex;
use tokio::task::JoinHandle;
use tracing::{info, warn};

use crate::cdp::{CdpBrowser, CdpPage};
use crate::config::Settings;

/// Locate the user's regular Google Chrome binary (non-automated).
pub fn find_system_chrome() -> Option<PathBuf> {
    let mut candidates = Vec::new();
    #[cfg(windows)]
    {
        for var in ["ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"] {
            if let Ok(base) = env::var(var) {
                candidates.push(
                    PathBuf::from(base)
                        .join("Google")
                        .join("Chrome")
                        .join("Application")
                        .join("chrome.exe"),
                );
            }
        }
    }
    #[cfg(target_os = "macos")]
    {
        candidates.push(PathBuf::from(
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ));
    }
    #[cfg(target_os = "linux")]
    {
        candidates.push(PathBuf::from("/usr/bin/google-chrome"));
        candidates.push(PathBuf::from("/usr/bin/chromium"));
    }

    if let Some(found) = candidates.into_iter().find(|p| p.is_file()) {
        return Some(found);
    }

    for name in ["chrome", "google-chrome", "google-chrome-stable"] {
        if let Ok(output) = Command::new(if cfg!(windows) { "where" } else { "which" })
            .arg(name)
            .output()
        {
            if output.status.success() {
                if let Some(line) = String::from_utf8_lossy(&output.stdout).lines().next() {
                    let p = PathBuf::from(line.trim());
                    if p.is_file() {
                        return Some(p);
                    }
                }
            }
        }
    }
    None
}

/// Build standard Chrome launch command with persistent profile (zero automation flags).
pub fn build_setup_chrome_cmd(chrome_exe: &Path, profile_dir: &Path, urls: &[String]) -> Command {
    let mut cmd = Command::new(chrome_exe);
    cmd.arg(format!("--user-data-dir={}", profile_dir.display()))
        .arg("--window-size=1280,800")
        .arg("--no-first-run")
        .arg("--no-default-browser-check");
    for u in urls {
        cmd.arg(u);
    }
    cmd
}

#[derive(Debug, Clone, Serialize)]
pub struct OpenTabInfo {
    pub url: String,
    pub idle_seconds: f64,
    pub open_seconds: f64,
    pub busy: bool,
}

#[derive(Debug, Clone, Serialize)]
pub struct BrowserStatus {
    pub running: bool,
    pub mode: String,
    pub profile_dir: String,
    pub idle_timeout_seconds: u64,
    pub open_tab_count: usize,
    pub open_tabs: HashMap<String, OpenTabInfo>,
}

pub struct TabEntry {
    pub page: Arc<CdpPage>,
    pub opened_at: Instant,
    pub last_used: Instant,
}

/// Manages a single persistent Chrome CDP browser with lazy tabs and idle reaping.
pub struct BrowserManager {
    settings: Settings,
    browser: Mutex<Option<Arc<CdpBrowser>>>,
    tabs: Mutex<HashMap<String, TabEntry>>,
    locks: Mutex<HashMap<String, Arc<Mutex<()>>>>,
    reaper_handle: Mutex<Option<JoinHandle<()>>>,
    running: std::sync::atomic::AtomicBool,
}

impl BrowserManager {
    pub fn new(settings: Settings) -> Arc<Self> {
        Arc::new(Self {
            settings,
            browser: Mutex::new(None),
            tabs: Mutex::new(HashMap::new()),
            locks: Mutex::new(HashMap::new()),
            reaper_handle: Mutex::new(None),
            running: std::sync::atomic::AtomicBool::new(false),
        })
    }

    pub fn is_running(&self) -> bool {
        self.running.load(std::sync::atomic::Ordering::Relaxed)
    }

    pub fn mode(&self) -> &str {
        &self.settings.browser_mode
    }

    pub async fn start(self: &Arc<Self>, enable_reaper: bool) -> Result<(), String> {
        if self.is_running() {
            return Ok(());
        }
        let chrome_exe = find_system_chrome()
            .ok_or_else(|| "Google Chrome not found on this machine".to_string())?;
        let browser = CdpBrowser::launch(
            &chrome_exe,
            &self.settings.profile_path(),
            &self.settings.browser_mode,
        )
        .await?;
        *self.browser.lock().await = Some(Arc::new(browser));
        self.running
            .store(true, std::sync::atomic::Ordering::Relaxed);

        if enable_reaper && self.settings.idle_timeout_seconds > 0 {
            let mgr = Arc::clone(self);
            let interval_secs = self.settings.idle_check_interval_seconds.max(5);
            let handle = tokio::spawn(async move {
                let mut ticker = tokio::time::interval(Duration::from_secs(interval_secs));
                ticker.tick().await;
                loop {
                    ticker.tick().await;
                    if !mgr.is_running() {
                        break;
                    }
                    let closed = mgr.reap_idle_tabs(Instant::now()).await;
                    if !closed.is_empty() {
                        info!("Reaped idle tabs: {}", closed.join(", "));
                    }
                }
            });
            *self.reaper_handle.lock().await = Some(handle);
        }
        Ok(())
    }

    pub async fn get_lock(&self, provider_id: &str) -> Arc<Mutex<()>> {
        let mut locks = self.locks.lock().await;
        locks
            .entry(provider_id.to_string())
            .or_insert_with(|| Arc::new(Mutex::new(())))
            .clone()
    }

    pub async fn acquire_page(&self, provider_id: &str) -> Result<Arc<CdpPage>, String> {
        let now = Instant::now();
        {
            let mut tabs = self.tabs.lock().await;
            if let Some(entry) = tabs.get_mut(provider_id) {
                if !entry.page.is_closed() {
                    entry.last_used = now;
                    return Ok(Arc::clone(&entry.page));
                }
            }
            tabs.remove(provider_id);
        }

        let browser = self
            .browser
            .lock()
            .await
            .clone()
            .ok_or_else(|| "BrowserManager is not started".to_string())?;
        info!("[{provider_id}] Opening lazy browser tab");
        let page = Arc::new(browser.new_page().await?);
        self.tabs.lock().await.insert(
            provider_id.to_string(),
            TabEntry {
                page: Arc::clone(&page),
                opened_at: now,
                last_used: now,
            },
        );
        Ok(page)
    }

    pub async fn touch(&self, provider_id: &str) {
        if let Some(entry) = self.tabs.lock().await.get_mut(provider_id) {
            entry.last_used = Instant::now();
        }
    }

    pub async fn close_tab(&self, provider_id: &str) -> bool {
        let removed = self.tabs.lock().await.remove(provider_id);
        let Some(entry) = removed else {
            return false;
        };
        entry.page.mark_closed();
        if let Some(browser) = self.browser.lock().await.clone() {
            browser.close_target(&entry.page.target_id).await;
        }
        true
    }

    pub async fn reap_idle_tabs(&self, now: Instant) -> Vec<String> {
        if self.settings.idle_timeout_seconds == 0 {
            return Vec::new();
        }
        let timeout = Duration::from_secs(self.settings.idle_timeout_seconds);
        let locks_snapshot = self.locks.lock().await.clone();

        let to_close: Vec<String> = {
            let tabs = self.tabs.lock().await;
            tabs.iter()
                .filter_map(|(pid, entry)| {
                    let is_busy = locks_snapshot
                        .get(pid)
                        .map(|l| l.try_lock().is_err())
                        .unwrap_or(false);
                    if is_busy {
                        return None;
                    }
                    if entry.page.is_closed()
                        || now.saturating_duration_since(entry.last_used) >= timeout
                    {
                        Some(pid.clone())
                    } else {
                        None
                    }
                })
                .collect()
        };

        for pid in &to_close {
            info!(
                "[{pid}] Closing idle tab (timeout={}s)",
                self.settings.idle_timeout_seconds
            );
            self.close_tab(pid).await;
        }
        to_close
    }

    pub async fn get_status(&self) -> BrowserStatus {
        let now = Instant::now();
        let locks_snapshot = self.locks.lock().await.clone();
        let tabs_snapshot: Vec<(String, String, f64, f64, bool)> = {
            let tabs = self.tabs.lock().await;
            tabs.iter()
                .filter(|(_, e)| !e.page.is_closed())
                .map(|(pid, e)| {
                    let busy = locks_snapshot
                        .get(pid)
                        .map(|l| l.try_lock().is_err())
                        .unwrap_or(false);
                    (
                        pid.clone(),
                        e.page.target_id.clone(),
                        now.saturating_duration_since(e.last_used).as_secs_f64(),
                        now.saturating_duration_since(e.opened_at).as_secs_f64(),
                        busy,
                    )
                })
                .collect()
        };

        let open_tabs: HashMap<String, OpenTabInfo> = tabs_snapshot
            .into_iter()
            .map(|(pid, target_id, idle, open, busy)| {
                (
                    pid,
                    OpenTabInfo {
                        url: format!("cdp://{target_id}"),
                        idle_seconds: (idle * 10.0).round() / 10.0,
                        open_seconds: (open * 10.0).round() / 10.0,
                        busy,
                    },
                )
            })
            .collect();

        BrowserStatus {
            running: self.is_running(),
            mode: self.settings.browser_mode.clone(),
            profile_dir: self.settings.profile_path().display().to_string(),
            idle_timeout_seconds: self.settings.idle_timeout_seconds,
            open_tab_count: open_tabs.len(),
            open_tabs,
        }
    }

    pub async fn stop(&self) {
        self.running
            .store(false, std::sync::atomic::Ordering::Relaxed);
        if let Some(handle) = self.reaper_handle.lock().await.take() {
            handle.abort();
        }
        let pids: Vec<String> = self.tabs.lock().await.keys().cloned().collect();
        for pid in pids {
            self.close_tab(&pid).await;
        }
        if let Some(browser) = self.browser.lock().await.take() {
            browser.shutdown().await;
        } else {
            warn!("BrowserManager::stop called when browser was already stopped");
        }
    }
}
