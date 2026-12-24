#![forbid(unsafe_code)]

use std::collections::BTreeMap;
use std::env;
use std::fs;
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

use anyhow::{Context, Result};
use regex::Regex;
use serde::{Deserialize, Serialize};
use serde_json::Value;

pub const DEFAULT_INPUT_SELECTOR: &str =
    "textarea, div[contenteditable='true'][role='textbox'], div[contenteditable='true'], input[type='text']";
pub const DEFAULT_SUBMIT_SELECTOR: &str =
    "button[type='submit'], button[aria-label*='Send' i], button[aria-label*='Submit' i]";
pub const DEFAULT_RESPONSE_SELECTOR: &str =
    ".markdown-prose, .prose, div[class*='markdown'], [data-role='assistant'], [data-message-author-role='assistant']";
pub const DEFAULT_STOP_SELECTOR: &str = "button[aria-label*='Stop' i], button:has-text('Stop')";

fn default_true() -> bool {
    true
}
fn default_adapter() -> String {
    "base".to_string()
}
fn default_group() -> String {
    "other".to_string()
}
fn default_submit_key() -> String {
    "Enter".to_string()
}
fn default_stable_ms() -> u64 {
    1500
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct Settings {
    pub host: String,
    pub port: u16,
    pub browser_mode: String,
    pub browser_profile_dir: String,
    pub browser_channel: String,
    pub auto_popup_login: bool,
    pub idle_timeout_seconds: u64,
    pub idle_check_interval_seconds: u64,
    pub response_timeout_seconds: u64,
    pub providers_file: String,
    pub api_key: String,
    pub log_level: String,
    #[serde(skip)]
    pub base_dir: PathBuf,
}

impl Settings {
    pub fn from_env() -> Self {
        let base_dir = env::current_dir().unwrap_or_else(|_| PathBuf::from("."));
        let _ = dotenvy::from_path(base_dir.join(".env"));

        let get = |k: &str, d: &str| {
            env::var(k)
                .ok()
                .filter(|v| !v.trim().is_empty())
                .unwrap_or_else(|| d.to_string())
        };
        let get_raw = |k: &str| env::var(k).unwrap_or_default().trim().to_string();

        let auto_popup_login = {
            let v = get("AUTO_POPUP_LOGIN", "true").to_lowercase();
            !matches!(v.as_str(), "0" | "false" | "no" | "off")
        };

        Self {
            host: get("HOST", "127.0.0.1"),
            port: get("PORT", "8000").parse().unwrap_or(8000),
            browser_mode: get("BROWSER_MODE", "offscreen").trim().to_lowercase(),
            browser_profile_dir: get("BROWSER_PROFILE_DIR", "./browser_profile"),
            browser_channel: get_raw("BROWSER_CHANNEL"),
            auto_popup_login,
            idle_timeout_seconds: get("IDLE_TIMEOUT_SECONDS", "600").parse().unwrap_or(600),
            idle_check_interval_seconds: get("IDLE_CHECK_INTERVAL_SECONDS", "30")
                .parse()
                .unwrap_or(30),
            response_timeout_seconds: get("RESPONSE_TIMEOUT_SECONDS", "120")
                .parse()
                .unwrap_or(120),
            providers_file: get("PROVIDERS_FILE", "providers.json"),
            api_key: get_raw("API_KEY"),
            log_level: get("LOG_LEVEL", "INFO").trim().to_uppercase(),
            base_dir,
        }
    }

    pub fn profile_path(&self) -> PathBuf {
        let p = PathBuf::from(&self.browser_profile_dir);
        if p.is_absolute() {
            p
        } else {
            self.base_dir.join(p)
        }
    }

    pub fn providers_path(&self) -> PathBuf {
        let p = PathBuf::from(&self.providers_file);
        if p.is_absolute() {
            p
        } else {
            self.base_dir.join(p)
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ProviderConfig {
    #[serde(default)]
    pub id: String,
    pub display_name: String,
    #[serde(default = "default_group")]
    pub group: String,
    pub url: String,
    #[serde(default = "default_true")]
    pub enabled: bool,
    #[serde(default = "default_true")]
    pub requires_login: bool,
    #[serde(default = "default_adapter")]
    pub adapter: String,
    pub input_selector: String,
    #[serde(default)]
    pub submit_selector: String,
    pub response_selector: String,
    #[serde(default)]
    pub stop_button_selector: String,
    #[serde(default)]
    pub new_chat_selector: String,
    #[serde(default = "default_submit_key")]
    pub submit_key: String,
    #[serde(default)]
    pub response_timeout_sec: Option<u64>,
    #[serde(default = "default_stable_ms")]
    pub stable_ms: u64,
    #[serde(default)]
    pub login_indicators: Vec<String>,
    #[serde(default)]
    pub rate_limit_keywords: Vec<String>,
    #[serde(default)]
    pub extra: BTreeMap<String, Value>,
}

#[derive(Debug, Clone, Serialize, Deserialize, Default)]
pub struct ProvidersConfig {
    #[serde(default)]
    pub fallback_order: Vec<String>,
    #[serde(default)]
    pub setup_defaults: Vec<String>,
    #[serde(default)]
    pub providers: BTreeMap<String, ProviderConfig>,
}

impl ProvidersConfig {
    pub fn get_provider(&self, id: &str) -> Option<&ProviderConfig> {
        self.providers.get(&id.trim().to_lowercase())
    }

    pub fn get_enabled_providers(&self) -> Vec<&ProviderConfig> {
        self.providers.values().filter(|p| p.enabled).collect()
    }

    pub fn get_fallback_providers(&self) -> Vec<&ProviderConfig> {
        let mut out = Vec::new();
        let mut seen = std::collections::HashSet::new();
        for pid in &self.fallback_order {
            if let Some(p) = self.providers.get(pid) {
                if p.enabled && seen.insert(pid.clone()) {
                    out.push(p);
                }
            }
        }
        for (pid, p) in &self.providers {
            if p.enabled && seen.insert(pid.clone()) {
                out.push(p);
            }
        }
        out
    }
}

pub fn validate_provider_id(raw: &str) -> Result<String, String> {
    static RE: OnceLock<Regex> = OnceLock::new();
    let re = RE.get_or_init(|| Regex::new(r"^[a-z0-9][a-z0-9_-]{1,31}$").expect("valid regex"));
    let normalized = raw.trim().to_lowercase();
    if normalized == "auto" {
        return Err("Provider ID 'auto' is reserved".to_string());
    }
    if !re.is_match(&normalized) {
        return Err(
            "Provider ID must be 2-32 chars using lowercase letters, digits, '-' or '_' (e.g. 'poe', 'meta_ai')"
                .to_string(),
        );
    }
    Ok(normalized)
}

/// Automatically derive a safe model ID from a user-provided display name and URL.
pub fn derive_provider_id(display_name: &str, url_str: &str) -> String {
    let slug = |s: &str| -> String {
        let mut out = String::new();
        let mut prev_sep = true;
        for ch in s.chars() {
            if ch.is_ascii_alphanumeric() {
                out.push(ch.to_ascii_lowercase());
                prev_sep = false;
            } else if !prev_sep && out.len() < 28 {
                out.push('_');
                prev_sep = true;
            }
            if out.len() >= 28 {
                break;
            }
        }
        out.trim_matches('_').to_string()
    };

    let from_name = slug(display_name);
    if from_name.len() >= 2 && from_name != "auto" {
        return from_name;
    }

    if let Ok(parsed) = url::Url::parse(url_str) {
        if let Some(host) = parsed.host_str() {
            let mut h = host.to_lowercase();
            for prefix in ["www.", "chat.", "app.", "ai."] {
                if let Some(rest) = h.strip_prefix(prefix) {
                    h = rest.to_string();
                }
            }
            let base = h.split('.').next().unwrap_or(&h);
            let from_host = slug(base);
            if from_host.len() >= 2 && from_host != "auto" {
                return from_host;
            }
        }
    }

    "custom_ai".to_string()
}

pub fn load_providers_config(path: &Path) -> Result<ProvidersConfig> {
    let raw = fs::read_to_string(path)
        .with_context(|| format!("Failed to read providers file: {}", path.display()))?;
    let mut cfg: ProvidersConfig = serde_json::from_str(&raw)
        .with_context(|| format!("Failed to parse providers JSON: {}", path.display()))?;
    for (pid, p) in &mut cfg.providers {
        p.id = pid.clone();
    }
    Ok(cfg)
}

pub fn save_providers_config(path: &Path, cfg: &ProvidersConfig) -> Result<()> {
    #[derive(Serialize)]
    struct DiskProvider<'a> {
        display_name: &'a str,
        group: &'a str,
        url: &'a str,
        enabled: bool,
        requires_login: bool,
        adapter: &'a str,
        input_selector: &'a str,
        submit_selector: &'a str,
        response_selector: &'a str,
        stop_button_selector: &'a str,
        new_chat_selector: &'a str,
        submit_key: &'a str,
        #[serde(skip_serializing_if = "Option::is_none")]
        response_timeout_sec: Option<u64>,
        stable_ms: u64,
        login_indicators: &'a [String],
        rate_limit_keywords: &'a [String],
        extra: &'a BTreeMap<String, Value>,
    }

    #[derive(Serialize)]
    struct DiskConfig<'a> {
        fallback_order: &'a [String],
        setup_defaults: &'a [String],
        providers: BTreeMap<&'a str, DiskProvider<'a>>,
    }

    let providers: BTreeMap<&str, DiskProvider<'_>> = cfg
        .providers
        .iter()
        .map(|(k, p)| {
            (
                k.as_str(),
                DiskProvider {
                    display_name: &p.display_name,
                    group: &p.group,
                    url: &p.url,
                    enabled: p.enabled,
                    requires_login: p.requires_login,
                    adapter: &p.adapter,
                    input_selector: &p.input_selector,
                    submit_selector: &p.submit_selector,
                    response_selector: &p.response_selector,
                    stop_button_selector: &p.stop_button_selector,
                    new_chat_selector: &p.new_chat_selector,
                    submit_key: &p.submit_key,
                    response_timeout_sec: p.response_timeout_sec,
                    stable_ms: p.stable_ms,
                    login_indicators: &p.login_indicators,
                    rate_limit_keywords: &p.rate_limit_keywords,
                    extra: &p.extra,
                },
            )
        })
        .collect();

    let disk = DiskConfig {
        fallback_order: &cfg.fallback_order,
        setup_defaults: &cfg.setup_defaults,
        providers,
    };
    let json = serde_json::to_string_pretty(&disk)? + "\n";
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let tmp = path.with_extension("json.tmp");
    fs::write(&tmp, json)?;
    fs::rename(&tmp, path)?;
    Ok(())
}

pub fn add_or_update_provider(
    path: &Path,
    mut provider: ProviderConfig,
    add_to_fallback: bool,
    add_to_setup_defaults: bool,
) -> Result<ProvidersConfig> {
    let pid = validate_provider_id(&provider.id).map_err(anyhow::Error::msg)?;
    provider.id = pid.clone();
    let mut cfg = load_providers_config(path)?;
    cfg.providers.insert(pid.clone(), provider);

    if add_to_fallback && !cfg.fallback_order.contains(&pid) {
        cfg.fallback_order.push(pid.clone());
    } else if !add_to_fallback {
        cfg.fallback_order.retain(|x| x != &pid);
    }

    if add_to_setup_defaults && !cfg.setup_defaults.contains(&pid) {
        cfg.setup_defaults.push(pid.clone());
    } else if !add_to_setup_defaults {
        cfg.setup_defaults.retain(|x| x != &pid);
    }

    save_providers_config(path, &cfg)?;
    Ok(cfg)
}

#[derive(Debug, Default, Deserialize)]
pub struct ProviderPatch {
    pub display_name: Option<String>,
    pub url: Option<String>,
    pub group: Option<String>,
    pub enabled: Option<bool>,
    pub requires_login: Option<bool>,
    pub input_selector: Option<String>,
    pub submit_selector: Option<String>,
    pub response_selector: Option<String>,
    pub stop_button_selector: Option<String>,
}

pub fn update_provider_fields(
    path: &Path,
    provider_id: &str,
    patch: ProviderPatch,
) -> Result<Option<ProvidersConfig>> {
    let pid = provider_id.trim().to_lowercase();
    let mut cfg = load_providers_config(path)?;
    let Some(entry) = cfg.providers.get_mut(&pid) else {
        return Ok(None);
    };
    if let Some(v) = patch.display_name {
        entry.display_name = v;
    }
    if let Some(v) = patch.url {
        entry.url = v;
    }
    if let Some(v) = patch.group {
        entry.group = v;
    }
    if let Some(v) = patch.enabled {
        entry.enabled = v;
    }
    if let Some(v) = patch.requires_login {
        entry.requires_login = v;
    }
    if let Some(v) = patch.input_selector {
        entry.input_selector = v;
    }
    if let Some(v) = patch.submit_selector {
        entry.submit_selector = v;
    }
    if let Some(v) = patch.response_selector {
        entry.response_selector = v;
    }
    if let Some(v) = patch.stop_button_selector {
        entry.stop_button_selector = v;
    }
    save_providers_config(path, &cfg)?;
    Ok(Some(cfg))
}

pub fn delete_provider_from_config(
    path: &Path,
    provider_id: &str,
) -> Result<Option<ProvidersConfig>> {
    let pid = provider_id.trim().to_lowercase();
    let mut cfg = load_providers_config(path)?;
    if cfg.providers.remove(&pid).is_none() {
        return Ok(None);
    }
    cfg.fallback_order.retain(|x| x != &pid);
    cfg.setup_defaults.retain(|x| x != &pid);
    save_providers_config(path, &cfg)?;
    Ok(Some(cfg))
}
