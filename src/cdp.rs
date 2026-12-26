#![forbid(unsafe_code)]

use std::net::TcpListener;
use std::path::Path;
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::time::{Duration, Instant};

use futures_util::{SinkExt, StreamExt};
use reqwest::Client;
use serde::Deserialize;
use serde_json::{json, Value};
use tokio::net::TcpStream;
use tokio::sync::Mutex;
use tokio_tungstenite::tungstenite::Message;
use tokio_tungstenite::{connect_async, MaybeTlsStream, WebSocketStream};
use tracing::{debug, info};

use crate::error::ProviderError;

type WsStream = WebSocketStream<MaybeTlsStream<TcpStream>>;

#[derive(Debug, Deserialize)]
struct CdpTarget {
    id: String,
    #[serde(rename = "webSocketDebuggerUrl")]
    ws_url: Option<String>,
}

fn find_free_port() -> Result<u16, String> {
    let listener = TcpListener::bind("127.0.0.1:0").map_err(|e| e.to_string())?;
    listener
        .local_addr()
        .map(|a| a.port())
        .map_err(|e| e.to_string())
}

/// Pure-Rust persistent Chrome DevTools Protocol browser handle.
pub struct CdpBrowser {
    port: u16,
    http: Client,
    child: Mutex<Option<Child>>,
}

impl CdpBrowser {
    pub async fn launch(chrome_exe: &Path, profile_dir: &Path, mode: &str) -> Result<Self, String> {
        std::fs::create_dir_all(profile_dir).map_err(|e| e.to_string())?;
        let port = find_free_port()?;

        let mut cmd = Command::new(chrome_exe);
        cmd.arg(format!("--user-data-dir={}", profile_dir.display()))
            .arg(format!("--remote-debugging-port={port}"))
            .arg("--remote-debugging-address=127.0.0.1")
            .arg("--no-first-run")
            .arg("--no-default-browser-check")
            .arg("--disable-session-crashed-bubble")
            .arg("--disable-dev-shm-usage")
            .arg("--disable-background-timer-throttling")
            .arg("--disable-backgrounding-occluded-windows")
            .arg("--disable-renderer-backgrounding");

        match mode {
            "headless" => {
                cmd.arg("--headless=new").arg("--window-size=1920,1080");
            }
            "visible" | "setup" => {
                cmd.arg("--window-size=1280,800");
            }
            _ => {
                cmd.arg("--window-position=-32000,-32000")
                    .arg("--window-size=1920,1080");
            }
        }
        cmd.arg("about:blank")
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());

        info!(
            "Launching persistent Chrome via CDP (mode={mode}, port={port}, profile={})",
            profile_dir.display()
        );
        let child = cmd
            .spawn()
            .map_err(|e| format!("Failed to spawn Chrome at {}: {e}", chrome_exe.display()))?;

        let http = Client::builder()
            .timeout(Duration::from_secs(10))
            .build()
            .map_err(|e| e.to_string())?;

        let browser = Self {
            port,
            http,
            child: Mutex::new(Some(child)),
        };

        // Wait until CDP /json/version responds
        let version_url = format!("http://127.0.0.1:{port}/json/version");
        let deadline = Instant::now() + Duration::from_secs(20);
        let mut ready = false;
        while Instant::now() < deadline {
            if let Ok(resp) = browser.http.get(&version_url).send().await {
                if resp.status().is_success() {
                    ready = true;
                    break;
                }
            }
            tokio::time::sleep(Duration::from_millis(200)).await;
        }
        if !ready {
            browser.shutdown().await;
            return Err("Chrome CDP endpoint did not become ready within 20s".to_string());
        }

        Ok(browser)
    }

    pub async fn new_page(&self) -> Result<CdpPage, String> {
        let url = format!("http://127.0.0.1:{}/json/new?about:blank", self.port);
        let resp = self
            .http
            .put(&url)
            .send()
            .await
            .map_err(|e| format!("CDP /json/new failed: {e}"))?;
        let target: CdpTarget = resp
            .json()
            .await
            .map_err(|e| format!("Invalid CDP target JSON: {e}"))?;
        let ws_url = target
            .ws_url
            .ok_or_else(|| "CDP target missing webSocketDebuggerUrl".to_string())?;
        CdpPage::connect(target.id, ws_url).await
    }

    pub async fn close_target(&self, target_id: &str) {
        let url = format!("http://127.0.0.1:{}/json/close/{target_id}", self.port);
        let _ = self.http.get(&url).send().await;
    }

    pub async fn shutdown(&self) {
        let version_url = format!("http://127.0.0.1:{}/json/version", self.port);
        if let Ok(resp) = self.http.get(&version_url).send().await {
            if let Ok(v) = resp.json::<Value>().await {
                if let Some(ws_url) = v.get("webSocketDebuggerUrl").and_then(|x| x.as_str()) {
                    if let Ok((mut ws, _)) = connect_async(ws_url).await {
                        let _ = ws
                            .send(Message::Text(
                                json!({"id": 1, "method": "Browser.close"})
                                    .to_string()
                                    .into(),
                            ))
                            .await;
                        let _ = ws.close(None).await;
                    }
                }
            }
        }

        let deadline = Instant::now() + Duration::from_secs(5);
        while Instant::now() < deadline {
            let exited = {
                let mut guard = self.child.lock().await;
                match guard.as_mut() {
                    Some(c) => matches!(c.try_wait(), Ok(Some(_)) | Err(_)),
                    None => true,
                }
            };
            if exited {
                break;
            }
            tokio::time::sleep(Duration::from_millis(150)).await;
        }

        let mut guard = self.child.lock().await;
        if let Some(mut c) = guard.take() {
            let _ = c.kill();
            let _ = c.wait();
        }
        debug!("CDP browser shut down cleanly");
    }
}

/// Persistent WebSocket connection to a single Chrome tab.
pub struct CdpPage {
    pub target_id: String,
    ws: Mutex<WsStream>,
    next_id: AtomicU64,
    closed: std::sync::atomic::AtomicBool,
}

impl CdpPage {
    async fn connect(target_id: String, ws_url: String) -> Result<Self, String> {
        let (ws, _) = connect_async(&ws_url)
            .await
            .map_err(|e| format!("WebSocket connect failed ({ws_url}): {e}"))?;
        let page = Self {
            target_id,
            ws: Mutex::new(ws),
            next_id: AtomicU64::new(1),
            closed: std::sync::atomic::AtomicBool::new(false),
        };
        let _ = page.send_command("Page.enable", json!({})).await;
        let _ = page.send_command("Runtime.enable", json!({})).await;
        Ok(page)
    }

    pub fn is_closed(&self) -> bool {
        self.closed.load(Ordering::Relaxed)
    }

    pub fn mark_closed(&self) {
        self.closed.store(true, Ordering::Relaxed);
    }

    pub async fn send_command(&self, method: &str, params: Value) -> Result<Value, String> {
        if self.is_closed() {
            return Err("CDP page is closed".to_string());
        }
        let id = self.next_id.fetch_add(1, Ordering::Relaxed);
        let payload = json!({
            "id": id,
            "method": method,
            "params": params,
        });

        let mut ws = self.ws.lock().await;
        if let Err(e) = ws.send(Message::Text(payload.to_string().into())).await {
            self.mark_closed();
            return Err(format!("CDP send failed ({method}): {e}"));
        }

        let deadline = Instant::now() + Duration::from_secs(30);
        loop {
            let remaining = deadline.saturating_duration_since(Instant::now());
            if remaining.is_zero() {
                return Err(format!("CDP command timeout: {method}"));
            }
            let frame = tokio::time::timeout(remaining, ws.next())
                .await
                .map_err(|_| format!("CDP read timeout: {method}"))?;
            let Some(msg) = frame else {
                self.mark_closed();
                return Err("CDP WebSocket closed unexpectedly".to_string());
            };
            let msg = msg.map_err(|e| {
                self.mark_closed();
                format!("CDP read error: {e}")
            })?;
            if let Message::Text(text) = msg {
                let Ok(v) = serde_json::from_str::<Value>(&text) else {
                    continue;
                };
                if v.get("id").and_then(|x| x.as_u64()) == Some(id) {
                    if let Some(err) = v.get("error") {
                        return Err(format!("CDP error ({method}): {err}"));
                    }
                    return Ok(v.get("result").cloned().unwrap_or(Value::Null));
                }
            }
        }
    }

    pub async fn navigate(&self, provider_id: &str, url: &str) -> Result<(), ProviderError> {
        self.send_command("Page.navigate", json!({ "url": url }))
            .await
            .map_err(|e| ProviderError::Navigation {
                provider: provider_id.to_string(),
                message: format!("Failed to load {url}: {e}"),
            })?;
        // Wait briefly for DOMContentLoaded/interactive
        let deadline = Instant::now() + Duration::from_secs(15);
        while Instant::now() < deadline {
            if let Ok(state) = self.eval_string("document.readyState").await {
                if state == "interactive" || state == "complete" {
                    break;
                }
            }
            tokio::time::sleep(Duration::from_millis(200)).await;
        }
        tokio::time::sleep(Duration::from_millis(1200)).await;
        Ok(())
    }

    pub async fn current_url(&self) -> String {
        self.eval_string("window.location.href")
            .await
            .unwrap_or_default()
    }

    pub async fn eval_value(&self, expression: &str) -> Result<Value, String> {
        let res = self
            .send_command(
                "Runtime.evaluate",
                json!({
                    "expression": expression,
                    "returnByValue": true,
                    "awaitPromise": true,
                }),
            )
            .await?;
        if let Some(exc) = res.get("exceptionDetails") {
            return Err(format!("JS exception: {exc}"));
        }
        Ok(res
            .get("result")
            .and_then(|r| r.get("value"))
            .cloned()
            .unwrap_or(Value::Null))
    }

    pub async fn eval_string(&self, expression: &str) -> Result<String, String> {
        let val = self.eval_value(expression).await?;
        Ok(match val {
            Value::String(s) => s,
            Value::Null => String::new(),
            other => other.to_string(),
        })
    }

    pub async fn eval_bool(&self, expression: &str) -> bool {
        self.eval_value(expression)
            .await
            .ok()
            .and_then(|v| v.as_bool())
            .unwrap_or(false)
    }

    pub async fn insert_text(&self, text: &str) -> Result<(), String> {
        self.send_command("Input.insertText", json!({ "text": text }))
            .await
            .map(|_| ())
    }

    pub async fn click_at(&self, x: f64, y: f64) -> Result<(), String> {
        self.send_command(
            "Input.dispatchMouseEvent",
            json!({
                "type": "mousePressed",
                "x": x,
                "y": y,
                "button": "left",
                "clickCount": 1,
            }),
        )
        .await?;
        self.send_command(
            "Input.dispatchMouseEvent",
            json!({
                "type": "mouseReleased",
                "x": x,
                "y": y,
                "button": "left",
                "clickCount": 1,
            }),
        )
        .await?;
        Ok(())
    }

    pub async fn press_key(&self, key: &str, shift: bool) -> Result<(), String> {
        let modifiers = if shift { 8 } else { 0 };
        if key == "Enter" {
            self.send_command(
                "Input.dispatchKeyEvent",
                json!({
                    "type": "rawKeyDown",
                    "key": "Enter",
                    "code": "Enter",
                    "windowsVirtualKeyCode": 13,
                    "nativeVirtualKeyCode": 13,
                    "modifiers": modifiers,
                    "text": "\r",
                    "unmodifiedText": "\r",
                }),
            )
            .await?;
            self.send_command(
                "Input.dispatchKeyEvent",
                json!({
                    "type": "char",
                    "key": "Enter",
                    "code": "Enter",
                    "windowsVirtualKeyCode": 13,
                    "nativeVirtualKeyCode": 13,
                    "modifiers": modifiers,
                    "text": "\r",
                    "unmodifiedText": "\r",
                }),
            )
            .await?;
            self.send_command(
                "Input.dispatchKeyEvent",
                json!({
                    "type": "keyUp",
                    "key": "Enter",
                    "code": "Enter",
                    "windowsVirtualKeyCode": 13,
                    "nativeVirtualKeyCode": 13,
                    "modifiers": modifiers,
                }),
            )
            .await?;
            return Ok(());
        }

        let (code, vk) = match key {
            "Backspace" => ("Backspace", 8),
            "Escape" => ("Escape", 27),
            "KeyA" => ("KeyA", 65),
            _ => (key, 0),
        };
        self.send_command(
            "Input.dispatchKeyEvent",
            json!({
                "type": "keyDown",
                "key": key,
                "code": code,
                "windowsVirtualKeyCode": vk,
                "nativeVirtualKeyCode": vk,
                "modifiers": modifiers,
            }),
        )
        .await?;
        self.send_command(
            "Input.dispatchKeyEvent",
            json!({
                "type": "keyUp",
                "key": key,
                "code": code,
                "windowsVirtualKeyCode": vk,
                "nativeVirtualKeyCode": vk,
                "modifiers": modifiers,
            }),
        )
        .await?;
        Ok(())
    }

    pub async fn select_all_and_delete(&self) -> Result<(), String> {
        // Ctrl+A then Backspace
        self.send_command(
            "Input.dispatchKeyEvent",
            json!({
                "type": "keyDown",
                "key": "a",
                "code": "KeyA",
                "windowsVirtualKeyCode": 65,
                "modifiers": 2,
            }),
        )
        .await?;
        self.send_command(
            "Input.dispatchKeyEvent",
            json!({
                "type": "keyUp",
                "key": "a",
                "code": "KeyA",
                "windowsVirtualKeyCode": 65,
                "modifiers": 2,
            }),
        )
        .await?;
        self.press_key("Backspace", false).await
    }
}
