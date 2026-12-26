#![forbid(unsafe_code)]

use std::time::{Duration, Instant};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use tracing::{info, warn};
use url::Url;

use crate::cdp::CdpPage;
use crate::config::ProviderConfig;
use crate::error::ProviderError;

const CHALLENGE_SELECTORS: &[&str] = &[
    "iframe[src*='challenges.cloudflare.com']",
    "iframe[src*='recaptcha']",
    "iframe[src*='hcaptcha']",
    "div.cf-turnstile",
    "#challenge-running",
    "#cf-challenge-running",
];

const CHALLENGE_TEXT_MARKERS: &[&str] = &[
    "verify you are human",
    "checking your browser before accessing",
    "just a moment...",
    "complete the security check",
    "enable javascript and cookies to continue",
];

const FALLBACK_RESPONSE_SELECTOR: &str = "section[data-test-id='model-response'], [data-model-response-turn-id], .qwen-chat-message-assistant .qwen-markdown, .qwen-chat-message-assistant, [data-message-author-role='assistant'], [data-role='assistant'], [data-testid*='assistant'], [class*='assistant'] [class*='markdown'], [class*='assistant'] .prose, model-response, .markdown-prose, .markdown-body, div[class*='markdown'], article .prose";

struct EffectiveSelectors {
    input: String,
    submit: String,
    response: String,
    stop: String,
}

fn prepend_selector(extra: &str, base: &str) -> String {
    let e = extra.trim();
    let b = base.trim();
    if e.is_empty() {
        b.to_string()
    } else if b.is_empty() {
        e.to_string()
    } else {
        format!("{e}, {b}")
    }
}

/// Augment config selectors with up-to-date DOM selectors for well-known platforms
/// without mutating the user's `providers.json`.
fn effective_selectors(cfg: &ProviderConfig) -> EffectiveSelectors {
    let url_lower = cfg.url.to_lowercase();
    let id = cfg.id.as_str();
    let mut input = cfg.input_selector.clone();
    let mut submit = cfg.submit_selector.clone();
    let mut response = cfg.response_selector.clone();
    let stop = cfg.stop_button_selector.clone();

    if id == "gemini" || url_lower.contains("gemini.google.com") {
        response = prepend_selector(
            "section[data-test-id='model-response'], [data-model-response-turn-id], section[aria-label='Gemini']",
            &response,
        );
        submit = prepend_selector("button[aria-label*='Send' i], button.send-button", &submit);
    } else if id == "qwen" || url_lower.contains("chat.qwen.ai") {
        input = prepend_selector("textarea.message-input-textarea", &input);
        submit = prepend_selector(
            "button.send-button[aria-label='Send'], button.send-button, .chat-prompt-send-button button",
            &submit,
        );
        response = prepend_selector(
            ".qwen-chat-message-assistant .qwen-markdown, .response-message-content .qwen-markdown, .qwen-chat-message-assistant",
            &response,
        );
    } else if id == "aipass" || id == "th_ai" || url_lower.contains("de.aipass.net") {
        response = prepend_selector(
            "[data-role='assistant'] .markdown-content, [data-role='assistant']",
            &response,
        );
    }

    EffectiveSelectors {
        input,
        submit,
        response,
        stop,
    }
}

#[derive(Debug, Clone, Deserialize)]
pub struct ChatMessage {
    pub role: String,
    #[serde(default)]
    pub content: Value,
}

/// Convert OpenAI-style chat messages into a clean web prompt string.
pub fn format_messages(
    provider_id: &str,
    messages: &[ChatMessage],
) -> Result<String, ProviderError> {
    let cleaned: Vec<(String, String)> = messages
        .iter()
        .filter_map(|m| {
            let role = m.role.trim().to_lowercase();
            let content = match &m.content {
                Value::String(s) => s.trim().to_string(),
                Value::Array(parts) => parts
                    .iter()
                    .filter_map(|p| {
                        let ty = p.get("type").and_then(|v| v.as_str()).unwrap_or("");
                        if ty == "text" {
                            p.get("text").and_then(|v| v.as_str()).map(str::to_string)
                        } else {
                            None
                        }
                    })
                    .collect::<Vec<_>>()
                    .join("\n")
                    .trim()
                    .to_string(),
                Value::Null => String::new(),
                other => other.to_string().trim().to_string(),
            };
            (!content.is_empty()).then_some((role, content))
        })
        .collect();

    if cleaned.is_empty() {
        return Err(ProviderError::InvalidRequest {
            provider: provider_id.to_string(),
            message: "Request contains no non-empty message content".to_string(),
        });
    }

    if cleaned.len() == 1 && cleaned[0].0 == "user" {
        return Ok(cleaned[0].1.clone());
    }

    let system_parts: Vec<&str> = cleaned
        .iter()
        .filter(|(r, _)| r == "system")
        .map(|(_, c)| c.as_str())
        .collect();
    let convo_parts: Vec<(&str, &str)> = cleaned
        .iter()
        .filter(|(r, _)| r != "system")
        .map(|(r, c)| (r.as_str(), c.as_str()))
        .collect();

    if convo_parts.len() == 1 && convo_parts[0].0 == "user" && !system_parts.is_empty() {
        return Ok(format!(
            "System instruction:\n{}\n\nUser:\n{}",
            system_parts.join("\n"),
            convo_parts[0].1
        ));
    }

    let mut lines = Vec::new();
    if !system_parts.is_empty() {
        lines.push("System instruction:".to_string());
        lines.extend(system_parts.iter().map(|s| (*s).to_string()));
        lines.push(String::new());
    }
    for (role, content) in convo_parts {
        let label = match role {
            "user" => "User",
            "assistant" => "Assistant",
            "tool" => "Tool",
            other => other,
        };
        lines.push(format!("{label}: {content}"));
    }
    lines.push("Assistant:".to_string());
    Ok(lines.join("\n").trim().to_string())
}

/// Shared JS helper that supports Playwright-style comma-separated CSS selectors, `:has-text('...')`, and open Shadow DOM traversal.
const JS_QUERY_HELPER: &str = r#"
function __uawbQueryAllDeep(root, selector) {
  const seen = new Set();
  const out = [];
  const stack = [root];
  while (stack.length) {
    const cur = stack.pop();
    if (!cur || !cur.querySelectorAll) continue;
    try {
      for (const el of cur.querySelectorAll(selector)) {
        if (!seen.has(el)) {
          seen.add(el);
          out.push(el);
        }
      }
    } catch (_) {}
    try {
      for (const el of cur.querySelectorAll('*')) {
        if (el.shadowRoot) stack.push(el.shadowRoot);
      }
    } catch (_) {}
  }
  return out;
}
function __uawbFindAll(selectorList) {
  const out = [];
  const seen = new Set();
  if (!selectorList) return out;
  const parts = selectorList.split(',').map(s => s.trim()).filter(Boolean);
  for (const part of parts) {
    const ht = part.match(/^(.*):has-text\(['"](.*)['"]\)\s*$/i);
    if (ht) {
      const base = (ht[1] || '*').trim() || '*';
      const needle = ht[2].toLowerCase();
      for (const el of __uawbQueryAllDeep(document, base)) {
        if (!seen.has(el) && (el.innerText || el.textContent || '').toLowerCase().includes(needle)) {
          seen.add(el);
          out.push(el);
        }
      }
    } else {
      for (const el of __uawbQueryAllDeep(document, part)) {
        if (!seen.has(el)) {
          seen.add(el);
          out.push(el);
        }
      }
    }
  }
  return out;
}
function __uawbIsVisible(el) {
  if (!el) return false;
  const rect = el.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return false;
  const st = window.getComputedStyle(el);
  return st.visibility !== 'hidden' && st.display !== 'none' && st.opacity !== '0';
}
function __uawbFirstVisible(selectorList) {
  for (const el of __uawbFindAll(selectorList)) {
    if (__uawbIsVisible(el)) return el;
  }
  return null;
}
function __uawbIsUserOrSidebar(el) {
  if (!el || !el.closest) return false;
  return Boolean(el.closest("[data-role='user'], [data-message-author-role='user'], [data-testid='user-message'], [data-testid*='user-message'], [data-testid='ChatsList'], [data-testid='duckai-sidebar'], [data-is-user='true'], .chat-user, .user-message, .qwen-chat-message-user, aside, nav, [role='navigation']"));
}
function __uawbFindResponses(selectorList) {
  return __uawbFindAll(selectorList).filter(el => !__uawbIsUserOrSidebar(el));
}
function __uawbIsExplicitAssistant(el) {
  if (!el || !el.closest) return false;
  return Boolean(el.closest("[data-role='assistant'], [data-message-author-role='assistant'], section[data-test-id='model-response'], [data-model-response-turn-id], .qwen-chat-message-assistant, [data-testid*='assistant']"));
}
"#;

fn same_origin(current_url: &str, target_url: &str) -> bool {
    let (Ok(cur), Ok(tgt)) = (Url::parse(current_url), Url::parse(target_url)) else {
        return false;
    };
    cur.scheme() == tgt.scheme()
        && cur.host_str().map(|h| h.to_lowercase()) == tgt.host_str().map(|h| h.to_lowercase())
}

fn clean_response_text(adapter_name: &str, provider_id: &str, raw: &str) -> String {
    let trimmed = raw.trim();
    if adapter_name == "aipass" || provider_id == "aipass" || provider_id == "th_ai" {
        return trimmed
            .lines()
            .filter(|l| {
                let t = l.trim();
                !matches!(
                    t,
                    "Copy"
                        | "Copy message"
                        | "Like"
                        | "Dislike"
                        | "Refresh"
                        | "Read Aloud"
                        | "Regenerate"
                        | "Edit"
                        | "Bookmark"
                ) && !t.starts_with("เลือกอัตโนมัติ:")
            })
            .collect::<Vec<_>>()
            .join("\n")
            .trim()
            .to_string();
    }
    match adapter_name {
        "gemini" => trimmed
            .strip_prefix("Gemini said\n")
            .or_else(|| trimmed.strip_prefix("Gemini said"))
            .unwrap_or(trimmed)
            .trim()
            .to_string(),
        _ => trimmed.to_string(),
    }
}

async fn detect_challenge(page: &CdpPage) -> bool {
    let sels = serde_json::to_string(CHALLENGE_SELECTORS).unwrap_or_else(|_| "[]".to_string());
    let markers =
        serde_json::to_string(CHALLENGE_TEXT_MARKERS).unwrap_or_else(|_| "[]".to_string());
    let js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const sels = {sels};
          for (const s of sels) {{
            if (__uawbFirstVisible(s)) return true;
          }}
          const hay = ((document.title || '') + ' ' + ((document.body?.innerText || '').slice(0, 2000))).toLowerCase();
          return {markers}.some(m => hay.includes(m));
        }})()"#
    );
    page.eval_bool(&js).await
}

async fn detect_login_required(page: &CdpPage, cfg: &ProviderConfig) -> bool {
    if !cfg.requires_login || cfg.login_indicators.is_empty() {
        return false;
    }
    let sels = serde_json::to_string(&cfg.login_indicators).unwrap_or_else(|_| "[]".to_string());
    let js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          return {sels}.some(s => Boolean(__uawbFirstVisible(s)));
        }})()"#
    );
    page.eval_bool(&js).await
}

async fn detect_rate_limit(page: &CdpPage, cfg: &ProviderConfig) -> Option<String> {
    if cfg.rate_limit_keywords.is_empty() {
        return None;
    }
    let kws: Vec<String> = cfg
        .rate_limit_keywords
        .iter()
        .map(|k| k.to_lowercase())
        .collect();
    let kws_json = serde_json::to_string(&kws).unwrap_or_else(|_| "[]".to_string());
    let js = format!(
        r#"(() => {{
          const hay = (document.body?.innerText || '').slice(-4000).toLowerCase();
          return {kws_json}.find(k => hay.includes(k)) || '';
        }})()"#
    );
    page.eval_string(&js).await.ok().filter(|s| !s.is_empty())
}

async fn dismiss_optional_dialogs(page: &CdpPage, cfg: &ProviderConfig) {
    let Some(Value::Array(items)) = cfg.extra.get("dismiss_selectors") else {
        return;
    };
    let sels: Vec<&str> = items.iter().filter_map(|v| v.as_str()).collect();
    if sels.is_empty() {
        return;
    }
    let sels_json = serde_json::to_string(&sels).unwrap_or_else(|_| "[]".to_string());
    let js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          let clicked = 0;
          for (const s of {sels_json}) {{
            const btn = __uawbFirstVisible(s);
            if (btn) {{ btn.click(); clicked++; }}
          }}
          return clicked;
        }})()"#
    );
    let _ = page.eval_value(&js).await;
}

async fn try_select_submodel(page: &CdpPage, cfg: &ProviderConfig, submodel: &str) {
    let Some(model_sel) = cfg.extra.get("model_selector").and_then(|v| v.as_str()) else {
        return;
    };
    let sel_json = serde_json::to_string(model_sel).unwrap_or_else(|_| "\"\"".to_string());
    let target_json = serde_json::to_string(submodel).unwrap_or_else(|_| "\"\"".to_string());
    let search_sel = cfg
        .extra
        .get("model_search_selector")
        .and_then(|v| v.as_str())
        .unwrap_or("");
    let search_json = serde_json::to_string(search_sel).unwrap_or_else(|_| "\"\"".to_string());

    let click_btn_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const btn = __uawbFirstVisible({sel_json});
          if (!btn) return false;
          if ((btn.innerText || '').toLowerCase().includes({target_json}.toLowerCase())) return 'already';
          btn.click();
          return true;
        }})()"#
    );
    let res = page.eval_value(&click_btn_js).await.unwrap_or(Value::Null);
    if res == Value::String("already".to_string()) || res != Value::Bool(true) {
        return;
    }
    tokio::time::sleep(Duration::from_millis(350)).await;

    if !search_sel.is_empty() {
        let fill_search_js = format!(
            r#"(() => {{
              {JS_QUERY_HELPER}
              const inp = __uawbFirstVisible({search_json});
              if (!inp) return false;
              inp.focus();
              inp.value = {target_json};
              inp.dispatchEvent(new Event('input', {{ bubbles: true }}));
              return true;
            }})()"#
        );
        let _ = page.eval_value(&fill_search_js).await;
        tokio::time::sleep(Duration::from_millis(300)).await;
    }

    let pick_js = format!(
        r#"(() => {{
          const needle = {target_json}.toLowerCase();
          for (const el of document.querySelectorAll('button, [role="option"], li, div[tabindex]')) {{
            const txt = (el.innerText || '').trim().toLowerCase();
            if (txt && txt.includes(needle) && el.offsetParent !== null) {{
              el.click();
              return true;
            }}
          }}
          return false;
        }})()"#
    );
    if !page.eval_bool(&pick_js).await {
        warn!(
            "[{}] Submodel '{submodel}' not found in selector dropdown",
            cfg.id
        );
        let _ = page.press_key("Escape", false).await;
    }
}

#[derive(Debug, Clone, Serialize)]
pub struct LoginCheckStatus {
    pub provider: String,
    pub display_name: String,
    pub url: String,
    pub status: String, // "ok" | "needs_login" | "challenge" | "error"
    pub detail: String,
}

/// Open a provider page briefly and report whether its saved session is logged in.
pub async fn check_login(page: &CdpPage, cfg: &ProviderConfig) -> LoginCheckStatus {
    let mk = |status: &str, detail: String| LoginCheckStatus {
        provider: cfg.id.clone(),
        display_name: cfg.display_name.clone(),
        url: cfg.url.clone(),
        status: status.to_string(),
        detail,
    };

    let cur_url = page.current_url().await;
    if !same_origin(&cur_url, &cfg.url) {
        info!("[check-login:{}] Navigating to {}", cfg.id, cfg.url);
        if let Err(err) = page.navigate(&cfg.id, &cfg.url).await {
            return mk("error", err.message().to_string());
        }
    }

    if detect_challenge(page).await {
        return mk(
            "challenge",
            "Human verification / CAPTCHA detected".to_string(),
        );
    }
    dismiss_optional_dialogs(page, cfg).await;

    let inp_json =
        serde_json::to_string(&cfg.input_selector).unwrap_or_else(|_| "\"\"".to_string());
    let deadline = Instant::now() + Duration::from_secs(7);
    let mut input_ready = false;
    while Instant::now() < deadline {
        let js = format!(
            r#"(() => {{ {JS_QUERY_HELPER} return Boolean(__uawbFirstVisible({inp_json})); }})()"#
        );
        if page.eval_bool(&js).await {
            input_ready = true;
            break;
        }
        tokio::time::sleep(Duration::from_millis(300)).await;
    }

    if detect_challenge(page).await {
        return mk(
            "challenge",
            "Human verification / CAPTCHA detected".to_string(),
        );
    }
    if detect_login_required(page, cfg).await {
        return mk(
            "needs_login",
            "Login prompt / sign-in button visible".to_string(),
        );
    }
    if input_ready {
        return mk("ok", "Chat input ready".to_string());
    }
    mk(
        "needs_login",
        "Chat input not visible (may need login or updated selector)".to_string(),
    )
}

/// Config-driven web AI adapter executing via pure-Rust CDP.
pub async fn send_message(
    page: &CdpPage,
    cfg: &ProviderConfig,
    messages: &[ChatMessage],
    submodel: Option<&str>,
    default_timeout_secs: u64,
) -> Result<String, ProviderError> {
    let prompt = format_messages(&cfg.id, messages)?;
    let timeout_secs = cfg.response_timeout_sec.unwrap_or(default_timeout_secs);

    // 1) Navigate if blank or different origin
    let cur_url = page.current_url().await;
    if !same_origin(&cur_url, &cfg.url) {
        info!("[{}] Navigating to {}", cfg.id, cfg.url);
        page.navigate(&cfg.id, &cfg.url).await?;
    }

    // 2) Check CAPTCHA immediately (never bypass)
    if detect_challenge(page).await {
        return Err(ProviderError::ChallengeRequired {
            provider: cfg.id.clone(),
            message: format!(
                "Human verification / CAPTCHA detected on {}. Please log in via Setup Chrome.",
                cfg.url
            ),
        });
    }

    dismiss_optional_dialogs(page, cfg).await;

    // 3) Wait for chat input selector to become visible
    let eff = effective_selectors(cfg);
    let inp_json = serde_json::to_string(&eff.input).unwrap_or_else(|_| "\"\"".to_string());
    let wait_deadline = Instant::now() + Duration::from_secs(10);
    let mut input_ready = false;
    while Instant::now() < wait_deadline {
        let js = format!(
            r#"(() => {{ {JS_QUERY_HELPER} return Boolean(__uawbFirstVisible({inp_json})); }})()"#
        );
        if page.eval_bool(&js).await {
            input_ready = true;
            break;
        }
        tokio::time::sleep(Duration::from_millis(250)).await;
    }

    if !input_ready {
        if detect_challenge(page).await {
            return Err(ProviderError::ChallengeRequired {
                provider: cfg.id.clone(),
                message: format!("Human verification / CAPTCHA detected on {}.", cfg.url),
            });
        }
        if detect_login_required(page, cfg).await {
            return Err(ProviderError::SessionExpired {
                provider: cfg.id.clone(),
                message: format!("Login required or session expired on {}.", cfg.url),
            });
        }
        return Err(ProviderError::SelectorNotFound {
            provider: cfg.id.clone(),
            message: format!("Input selector not visible ({}).", eff.input),
        });
    }

    if detect_login_required(page, cfg).await {
        return Err(ProviderError::SessionExpired {
            provider: cfg.id.clone(),
            message: format!("Login prompt detected on {}.", cfg.url),
        });
    }

    // 4) Optional submodel selection
    if let Some(sub) = submodel.filter(|s| !s.trim().is_empty()) {
        try_select_submodel(page, cfg, sub).await;
    } else if let Some(def) = cfg
        .extra
        .get("default_model")
        .and_then(|v| v.as_str())
        .filter(|s| !s.trim().is_empty())
    {
        try_select_submodel(page, cfg, def).await;
    }

    // 5) Snapshot existing response count & last text (both primary and broad fallback, excluding user/sidebar)
    let resp_json = serde_json::to_string(&eff.response).unwrap_or_else(|_| "\"\"".to_string());
    let fb_resp_json =
        serde_json::to_string(FALLBACK_RESPONSE_SELECTOR).unwrap_or_else(|_| "\"\"".to_string());
    let snap_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const els = __uawbFindResponses({resp_json});
          const last = els.length ? (els[els.length - 1].innerText || '') : '';
          const fbEls = __uawbFindResponses({fb_resp_json});
          const fbLast = fbEls.length ? (fbEls[fbEls.length - 1].innerText || '') : '';
          return {{ count: els.length, last, fbCount: fbEls.length, fbLast }};
        }})()"#
    );
    let snap = page.eval_value(&snap_js).await.unwrap_or(json!({}));
    let initial_count = snap.get("count").and_then(|v| v.as_u64()).unwrap_or(0);
    let prev_last = clean_response_text(
        &cfg.adapter,
        &cfg.id,
        snap.get("last").and_then(|v| v.as_str()).unwrap_or(""),
    );
    let fb_initial_count = snap.get("fbCount").and_then(|v| v.as_u64()).unwrap_or(0);
    let fb_prev_last = clean_response_text(
        &cfg.adapter,
        &cfg.id,
        snap.get("fbLast").and_then(|v| v.as_str()).unwrap_or(""),
    );

    // 6) Focus & fill input via CDP insertText (reliable for React/Vue/Angular/Quill/ProseMirror)
    let focus_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const el = __uawbFirstVisible({inp_json});
          if (!el) return 'missing';
          el.focus();
          el.click();
          const tag = (el.tagName || '').toLowerCase();
          return (tag === 'textarea' || tag === 'input') && !el.isContentEditable ? 'text_input' : 'editable';
        }})()"#
    );
    let mode = page
        .eval_string(&focus_js)
        .await
        .map_err(|e| ProviderError::Browser {
            provider: cfg.id.clone(),
            message: format!("Failed to focus input: {e}"),
        })?;
    if mode == "missing" {
        return Err(ProviderError::SelectorNotFound {
            provider: cfg.id.clone(),
            message: "Chat input disappeared before typing".to_string(),
        });
    }

    let _ = page.select_all_and_delete().await;
    if mode == "text_input" {
        let clear_js = format!(
            r#"(() => {{
              {JS_QUERY_HELPER}
              const el = __uawbFirstVisible({inp_json});
              if (!el) return;
              if ((el.value || '').length > 0) {{
                const tag = (el.tagName || '').toLowerCase();
                const proto = tag === 'textarea' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
                const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
                if (setter) setter.call(el, ''); else el.value = '';
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }}
              el.focus();
            }})()"#
        );
        let _ = page.eval_value(&clear_js).await;
    }

    let lines: Vec<&str> = prompt.split('\n').collect();
    for (idx, line) in lines.iter().enumerate() {
        if !line.is_empty() {
            page.insert_text(line)
                .await
                .map_err(|e| ProviderError::Browser {
                    provider: cfg.id.clone(),
                    message: format!("insertText failed: {e}"),
                })?;
        }
        if idx + 1 < lines.len() {
            let _ = page.press_key("Enter", true).await;
        }
    }

    // Verify input actually received text; fall back to JS prototype setter + InputEvent if empty
    let prompt_json = serde_json::to_string(&prompt).unwrap_or_else(|_| "\"\"".to_string());
    let verify_and_fallback_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const el = __uawbFirstVisible({inp_json});
          if (!el) return 0;
          const readLen = () => (el.value !== undefined && !el.isContentEditable ? el.value : (el.innerText || el.textContent || '')).trim().length;
          let len = readLen();
          if (len === 0) {{
            const tag = (el.tagName || '').toLowerCase();
            if ((tag === 'textarea' || tag === 'input') && !el.isContentEditable) {{
              const proto = tag === 'textarea' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
              const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set;
              if (setter) setter.call(el, {prompt_json}); else el.value = {prompt_json};
              try {{
                el.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'insertText', data: {prompt_json} }}));
              }} catch (_) {{
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }}
              el.dispatchEvent(new Event('change', {{ bubbles: true }}));
            }} else {{
              el.textContent = {prompt_json};
              try {{
                el.dispatchEvent(new InputEvent('input', {{ bubbles: true, inputType: 'insertText', data: {prompt_json} }}));
              }} catch (_) {{
                el.dispatchEvent(new Event('input', {{ bubbles: true }}));
              }}
            }}
            len = readLen();
          }}
          return len;
        }})()"#
    );
    let _ = page.eval_value(&verify_and_fallback_js).await;

    // 7) Submit via enabled button click (poll up to 1.2s), verifying submission; retry real CDP mouse click & Enter
    let sub_json = serde_json::to_string(&eff.submit).unwrap_or_else(|_| "\"\"".to_string());
    let stop_json = serde_json::to_string(&eff.stop).unwrap_or_else(|_| "\"\"".to_string());
    let click_submit_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const btn = __uawbFirstVisible({sub_json});
          if (!btn) return null;
          if (btn.disabled || btn.getAttribute('aria-disabled') === 'true') return null;
          const r = btn.getBoundingClientRect();
          btn.click();
          return {{ x: r.x + r.width / 2, y: r.y + r.height / 2 }};
        }})()"#
    );
    let mut btn_center: Option<(f64, f64)> = None;
    if !eff.submit.trim().is_empty() {
        for _ in 0..6 {
            tokio::time::sleep(Duration::from_millis(200)).await;
            if let Ok(val) = page.eval_value(&click_submit_js).await {
                if let (Some(x), Some(y)) = (
                    val.get("x").and_then(|v| v.as_f64()),
                    val.get("y").and_then(|v| v.as_f64()),
                ) {
                    btn_center = Some((x, y));
                    break;
                }
            }
        }
    }

    let check_submitted_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const el = __uawbFirstVisible({inp_json});
          const len = el ? (el.value !== undefined && !el.isContentEditable ? el.value : (el.innerText || el.textContent || '')).trim().length : 0;
          const stopVis = Boolean({stop_json} && __uawbFirstVisible({stop_json}));
          return {{ inputLen: len, stopVis }};
        }})()"#
    );

    let mut need_enter = btn_center.is_none();
    if let Some((bx, by)) = btn_center {
        tokio::time::sleep(Duration::from_millis(350)).await;
        if let Ok(st) = page.eval_value(&check_submitted_js).await {
            let len = st.get("inputLen").and_then(|v| v.as_u64()).unwrap_or(0);
            let stop_vis = st.get("stopVis").and_then(|v| v.as_bool()).unwrap_or(false);
            if len > 0 && !stop_vis {
                // Retry with a real CDP mouse click for React/AntD handlers
                let _ = page.click_at(bx, by).await;
                tokio::time::sleep(Duration::from_millis(350)).await;
                if let Ok(st2) = page.eval_value(&check_submitted_js).await {
                    let len2 = st2.get("inputLen").and_then(|v| v.as_u64()).unwrap_or(0);
                    let stop_vis2 = st2
                        .get("stopVis")
                        .and_then(|v| v.as_bool())
                        .unwrap_or(false);
                    if len2 > 0 && !stop_vis2 {
                        need_enter = true;
                    }
                }
            }
        }
    }
    if need_enter {
        let refocus_js = format!(
            r#"(() => {{
              {JS_QUERY_HELPER}
              const el = __uawbFirstVisible({inp_json});
              if (el) el.focus();
            }})()"#
        );
        let _ = page.eval_value(&refocus_js).await;
        let _ = page.press_key(&cfg.submit_key, false).await;
    }

    // 8) Poll for response completion & stability (primary selector first, broad fallback after 6s)
    let started_polling = Instant::now();
    let deadline = started_polling + Duration::from_secs(timeout_secs);
    let stable_needed = Duration::from_millis(cfg.stable_ms.max(500));
    let prompt_trimmed = prompt.trim().to_string();
    let poll_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const els = __uawbFindResponses({resp_json});
          const lastEl = els.length ? els[els.length - 1] : null;
          const last = lastEl ? (lastEl.innerText || '') : '';
          const lastExplicit = lastEl ? __uawbIsExplicitAssistant(lastEl) : false;
          const fbEls = __uawbFindResponses({fb_resp_json});
          const fbLastEl = fbEls.length ? fbEls[fbEls.length - 1] : null;
          const fbLast = fbLastEl ? (fbLastEl.innerText || '') : '';
          const fbExplicit = fbLastEl ? __uawbIsExplicitAssistant(fbLastEl) : false;
          const generating = Boolean({stop_json} && __uawbFirstVisible({stop_json}));
          const inp = __uawbFirstVisible({inp_json});
          const inputLen = inp ? (inp.value !== undefined && !inp.isContentEditable ? inp.value : (inp.innerText || inp.textContent || '')).trim().length : 0;
          return {{ count: els.length, last, lastExplicit, fbCount: fbEls.length, fbLast, fbExplicit, generating, inputLen }};
        }})()"#
    );

    let mut last_text = String::new();
    let mut last_change_at = Instant::now();
    let mut poll_count: u64 = 0;

    while Instant::now() < deadline {
        if page.is_closed() {
            return Err(ProviderError::Browser {
                provider: cfg.id.clone(),
                message: "Browser tab closed while waiting for response".to_string(),
            });
        }
        poll_count += 1;
        if poll_count % 8 == 0 {
            if detect_challenge(page).await {
                return Err(ProviderError::ChallengeRequired {
                    provider: cfg.id.clone(),
                    message: format!("CAPTCHA appeared while waiting for {}", cfg.id),
                });
            }
            if last_text.is_empty() {
                if let Some(hit) = detect_rate_limit(page, cfg).await {
                    return Err(ProviderError::RateLimit {
                        provider: cfg.id.clone(),
                        message: format!("Detected rate limit keyword '{hit}' on {}", cfg.id),
                    });
                }
            }
        }

        match page.eval_value(&poll_js).await {
            Ok(state) => {
                let count = state.get("count").and_then(|v| v.as_u64()).unwrap_or(0);
                let fb_count = state.get("fbCount").and_then(|v| v.as_u64()).unwrap_or(0);
                let last_explicit = state
                    .get("lastExplicit")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                let fb_explicit = state
                    .get("fbExplicit")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                let generating = state
                    .get("generating")
                    .and_then(|v| v.as_bool())
                    .unwrap_or(false);
                let input_len = state.get("inputLen").and_then(|v| v.as_u64()).unwrap_or(0);
                let raw = state.get("last").and_then(|v| v.as_str()).unwrap_or("");
                let cleaned = clean_response_text(&cfg.adapter, &cfg.id, raw);

                let not_prompt_echo = last_explicit || cleaned != prompt_trimmed;
                let is_new = ((count > initial_count && !cleaned.is_empty())
                    || (count > 0
                        && count == initial_count
                        && !cleaned.is_empty()
                        && cleaned != prev_last))
                    && not_prompt_echo;

                let mut candidate = if is_new { Some(cleaned) } else { None };

                if candidate.is_none()
                    && started_polling.elapsed() >= Duration::from_secs(6)
                    && input_len == 0
                {
                    let fb_raw = state.get("fbLast").and_then(|v| v.as_str()).unwrap_or("");
                    let fb_cleaned = clean_response_text(&cfg.adapter, &cfg.id, fb_raw);
                    let fb_not_echo = fb_explicit || fb_cleaned != prompt_trimmed;
                    let fb_is_new = ((fb_count > fb_initial_count && !fb_cleaned.is_empty())
                        || (fb_count > 0
                            && fb_count == fb_initial_count
                            && !fb_cleaned.is_empty()))
                        && fb_cleaned != fb_prev_last
                        && fb_not_echo;
                    if fb_is_new {
                        candidate = Some(fb_cleaned);
                    }
                }

                if let Some(text) = candidate {
                    if text != last_text {
                        last_text = text;
                        last_change_at = Instant::now();
                    } else if !generating && last_change_at.elapsed() >= stable_needed {
                        return Ok(last_text);
                    }
                }
            }
            Err(_) if page.is_closed() => {
                return Err(ProviderError::Browser {
                    provider: cfg.id.clone(),
                    message: "Browser tab closed while waiting for response".to_string(),
                });
            }
            Err(_) => {}
        }

        tokio::time::sleep(Duration::from_millis(250)).await;
    }

    if !last_text.is_empty() {
        warn!(
            "[{}] Response hit timeout ({}s); returning partial text ({} chars)",
            cfg.id,
            timeout_secs,
            last_text.len()
        );
        return Ok(last_text);
    }

    if let Some(hit) = detect_rate_limit(page, cfg).await {
        return Err(ProviderError::RateLimit {
            provider: cfg.id.clone(),
            message: format!("Detected rate limit keyword '{hit}' on {}", cfg.id),
        });
    }

    let diag_js = format!(
        r#"(() => {{
          {JS_QUERY_HELPER}
          const inp = __uawbFirstVisible({inp_json});
          const inputLen = inp ? (inp.value !== undefined && !inp.isContentEditable ? inp.value : (inp.innerText || inp.textContent || '')).trim().length : -1;
          const primaryCount = __uawbFindResponses({resp_json}).length;
          const fallbackCount = __uawbFindResponses({fb_resp_json}).length;
          const stopVisible = Boolean({stop_json} && __uawbFirstVisible({stop_json}));
          return {{ url: window.location.href, inputLen, primaryCount, fallbackCount, stopVisible }};
        }})()"#
    );
    if let Ok(diag) = page.eval_value(&diag_js).await {
        warn!(
            "[{}] Response timeout diagnostics: url={}, input_len={}, primary_count={}, fallback_count={}, stop_visible={}",
            cfg.id,
            diag.get("url").and_then(|v| v.as_str()).unwrap_or(""),
            diag.get("inputLen").and_then(|v| v.as_i64()).unwrap_or(-1),
            diag.get("primaryCount").and_then(|v| v.as_u64()).unwrap_or(0),
            diag.get("fallbackCount").and_then(|v| v.as_u64()).unwrap_or(0),
            diag.get("stopVisible").and_then(|v| v.as_bool()).unwrap_or(false),
        );
    }

    Err(ProviderError::ResponseTimeout {
        provider: cfg.id.clone(),
        message: format!(
            "No response received from {} within {}s (selector: {})",
            cfg.id, timeout_secs, eff.response
        ),
    })
}
