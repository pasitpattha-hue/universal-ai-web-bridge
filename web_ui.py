"""Zero-dependency built-in Web Chat & Dashboard UI for Universal Free AI Web Bridge."""

from __future__ import annotations

DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="th">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>Universal Free AI Web Bridge</title>
<style>
  :root {
    --bg: #0d1117;
    --panel: #161b22;
    --panel-alt: #0f141b;
    --border: #30363d;
    --text: #e6edf3;
    --muted: #8b949e;
    --accent: #2f81f7;
    --accent-soft: rgba(47, 129, 247, 0.16);
    --green: #3fb950;
    --green-soft: rgba(63, 185, 80, 0.15);
    --amber: #d29922;
    --red: #f85149;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  html, body { height: 100%; }
  body {
    background: var(--bg);
    color: var(--text);
    font-family: 'Segoe UI', 'Leelawadee UI', system-ui, sans-serif;
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  header {
    background: var(--panel);
    border-bottom: 1px solid var(--border);
    padding: 12px 20px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-shrink: 0;
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }
  .logo {
    width: 34px;
    height: 34px;
    border-radius: 9px;
    background: linear-gradient(135deg, #2f81f7, #8957e5);
    display: grid;
    place-items: center;
    font-size: 18px;
    flex-shrink: 0;
  }
  .brand h1 {
    font-size: 16px;
    font-weight: 700;
    line-height: 1.2;
    white-space: nowrap;
  }
  .brand p {
    font-size: 12px;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .top-actions {
    display: flex;
    align-items: center;
    gap: 8px;
    flex-wrap: wrap;
    justify-content: flex-end;
  }
  .status-pill {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 5px 11px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 600;
    border: 1px solid var(--border);
    background: var(--panel-alt);
    color: var(--muted);
  }
  .status-pill.ok {
    border-color: rgba(63, 185, 80, 0.4);
    background: var(--green-soft);
    color: var(--green);
  }
  .status-pill.err {
    border-color: rgba(248, 81, 73, 0.45);
    background: rgba(248, 81, 73, 0.14);
    color: var(--red);
  }
  .dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: currentColor;
  }
  .link-btn, button.btn {
    border: 1px solid var(--border);
    background: var(--panel-alt);
    color: var(--text);
    border-radius: 7px;
    padding: 6px 11px;
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
    transition: border-color 0.15s, background 0.15s;
    font-family: inherit;
  }
  .link-btn:hover, button.btn:hover {
    border-color: var(--accent);
    background: #1c2430;
  }
  .layout {
    flex: 1;
    display: grid;
    grid-template-columns: 280px 1fr;
    min-height: 0;
  }
  aside {
    background: var(--panel-alt);
    border-right: 1px solid var(--border);
    display: flex;
    flex-direction: column;
    min-height: 0;
  }
  .aside-scroll {
    flex: 1;
    overflow-y: auto;
    padding: 14px;
  }
  .section-label {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--muted);
    margin: 14px 4px 6px;
  }
  .section-label:first-child { margin-top: 2px; }
  .model-item {
    width: 100%;
    text-align: left;
    border: 1px solid transparent;
    background: transparent;
    color: var(--text);
    padding: 8px 10px;
    border-radius: 8px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
    margin-bottom: 3px;
    font-family: inherit;
    font-size: 13px;
    transition: background 0.12s, border-color 0.12s;
  }
  .model-item:hover { background: rgba(255, 255, 255, 0.04); }
  .model-item.active {
    background: var(--accent-soft);
    border-color: rgba(47, 129, 247, 0.55);
  }
  .model-name { font-weight: 600; display: block; }
  .model-sub {
    font-size: 11px;
    color: var(--muted);
    display: block;
    font-family: 'Cascadia Code', 'Consolas', monospace;
  }
  .badges { display: flex; gap: 4px; align-items: center; flex-shrink: 0; }
  .tag {
    font-size: 10px;
    padding: 2px 6px;
    border-radius: 999px;
    border: 1px solid var(--border);
    color: var(--muted);
  }
  .tag.open {
    color: var(--green);
    border-color: rgba(63, 185, 80, 0.45);
    background: var(--green-soft);
  }
  .tag.free {
    color: #79c0ff;
    border-color: rgba(121, 192, 255, 0.35);
  }
  .tag.login {
    color: var(--amber);
    border-color: rgba(210, 153, 34, 0.35);
  }
  .aside-footer {
    border-top: 1px solid var(--border);
    padding: 12px 14px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    background: var(--panel);
  }
  .submodel-input {
    width: 100%;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 7px;
    padding: 7px 10px;
    font-size: 12px;
    font-family: 'Cascadia Code', 'Consolas', monospace;
  }
  .submodel-input:focus {
    outline: none;
    border-color: var(--accent);
  }
  main {
    display: flex;
    flex-direction: column;
    min-height: 0;
    background: var(--bg);
  }
  .chat-header {
    padding: 10px 20px;
    border-bottom: 1px solid var(--border);
    background: rgba(22, 27, 34, 0.55);
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-size: 13px;
  }
  .active-model-badge {
    font-family: 'Cascadia Code', 'Consolas', monospace;
    color: #79c0ff;
    font-weight: 700;
  }
  .messages {
    flex: 1;
    overflow-y: auto;
    padding: 20px;
    display: flex;
    flex-direction: column;
    gap: 14px;
  }
  .empty {
    margin: auto;
    max-width: 520px;
    text-align: center;
    color: var(--muted);
    padding: 28px;
    border: 1px dashed var(--border);
    border-radius: 14px;
    background: rgba(22, 27, 34, 0.45);
  }
  .empty h2 { color: var(--text); font-size: 18px; margin-bottom: 8px; }
  .empty p { font-size: 13px; line-height: 1.6; }
  .quick-prompts {
    margin-top: 14px;
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    justify-content: center;
  }
  .msg {
    max-width: 82%;
    padding: 12px 15px;
    border-radius: 12px;
    line-height: 1.6;
    font-size: 14px;
    white-space: pre-wrap;
    word-break: break-word;
    border: 1px solid var(--border);
  }
  .msg.user {
    align-self: flex-end;
    background: #1f3557;
    border-color: rgba(47, 129, 247, 0.45);
  }
  .msg.assistant {
    align-self: flex-start;
    background: var(--panel);
  }
  .msg.error {
    align-self: flex-start;
    background: rgba(248, 81, 73, 0.12);
    border-color: rgba(248, 81, 73, 0.45);
    color: #ffb4ae;
  }
  .msg-meta {
    margin-top: 8px;
    padding-top: 6px;
    border-top: 1px solid rgba(255, 255, 255, 0.08);
    font-size: 11px;
    color: var(--muted);
    font-family: 'Cascadia Code', 'Consolas', monospace;
    display: flex;
    gap: 10px;
    flex-wrap: wrap;
  }
  .msg-meta .answered { color: var(--green); font-weight: 600; }
  .composer {
    border-top: 1px solid var(--border);
    background: var(--panel);
    padding: 14px 20px;
    display: flex;
    gap: 10px;
    align-items: flex-end;
  }
  .composer textarea {
    flex: 1;
    min-height: 48px;
    max-height: 160px;
    resize: none;
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    font-size: 14px;
    font-family: inherit;
    line-height: 1.5;
  }
  .composer textarea:focus {
    outline: none;
    border-color: var(--accent);
  }
  .send-btn {
    background: var(--accent);
    color: #fff;
    border: none;
    border-radius: 10px;
    padding: 0 20px;
    height: 48px;
    font-size: 14px;
    font-weight: 700;
    cursor: pointer;
    font-family: inherit;
    flex-shrink: 0;
  }
  .send-btn:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }
  .hint {
    font-size: 11px;
    color: var(--muted);
    padding: 0 20px 10px;
    background: var(--panel);
  }
  @media (max-width: 820px) {
    .layout { grid-template-columns: 1fr; }
    aside { display: none; }
    .msg { max-width: 94%; }
  }
</style>
</head>
<body>
  <header>
    <div class="brand">
      <div class="logo">🌐</div>
      <div>
        <h1>Universal Free AI Web Bridge</h1>
        <p>Local OpenAI-compatible bridge · 127.0.0.1:8000</p>
      </div>
    </div>
    <div class="top-actions">
      <span id="statusPill" class="status-pill"><span class="dot"></span>กำลังตรวจสอบ...</span>
      <button id="refreshBtn" class="btn" type="button">รีเฟรชสถานะ</button>
      <a class="link-btn" href="/docs" target="_blank" rel="noopener">Swagger /docs</a>
      <a class="link-btn" href="/v1/models" target="_blank" rel="noopener">/v1/models</a>
      <a class="link-btn" href="/health" target="_blank" rel="noopener">/health</a>
    </div>
  </header>

  <div class="layout">
    <aside>
      <div class="aside-scroll" id="modelList">
        <div class="section-label">กำลังโหลดโมเดล...</div>
      </div>
      <div class="aside-footer">
        <label for="submodelInput" style="font-size:11px;color:var(--muted);">Sub-model (ไม่บังคับ เช่น <code>typhoon-2</code>)</label>
        <input id="submodelInput" class="submodel-input" type="text" placeholder="เช่น typhoon-2 หรือ 2.5-Flash" />
        <button id="clearBtn" class="btn" type="button">ล้างประวัติแชท</button>
      </div>
    </aside>

    <main>
      <div class="chat-header">
        <div>กำลังใช้งาน: <span id="activeModelLabel" class="active-model-badge">auto</span></div>
        <div id="tabInfo" style="font-size:12px;color:var(--muted);">Lazy tabs: 0</div>
      </div>
      <div id="messages" class="messages">
        <div class="empty" id="emptyState">
          <h2>พร้อมใช้งานแล้ว!</h2>
          <p>เลือกแพลตฟอร์มทางซ้าย หรือใช้ <b>auto</b> เพื่อสลับเจ้าอัตโนมัติเมื่อติด Rate Limit หรือ Session หลุด<br />(ถ้ายังไม่ได้ล็อกอิน สามารถเลือก <b>duckai</b> ทดสอบได้ทันที)</p>
          <div class="quick-prompts">
            <button class="btn quick-btn" type="button" data-prompt="สวัสดี ช่วยแนะนำตัวสั้นๆ เป็นภาษาไทย">สวัสดี ทดสอบระบบ</button>
            <button class="btn quick-btn" type="button" data-prompt="สรุปข้อดีของ FastAPI เป็นข้อๆ 3 ข้อ">สรุปข้อดี FastAPI</button>
            <button class="btn quick-btn" type="button" data-model="duckai" data-prompt="Reply with OK and say hi in Thai">ลองยิง Duck.ai (ไม่ต้องล็อกอิน)</button>
          </div>
        </div>
      </div>
      <div class="composer">
        <textarea id="promptInput" rows="1" placeholder="พิมพ์ข้อความที่นี่... (Enter เพื่อส่ง, Shift+Enter เพื่อขึ้นบรรทัดใหม่)"></textarea>
        <button id="sendBtn" class="send-btn" type="button">ส่ง</button>
      </div>
      <div class="hint">Base URL สำหรับ Cursor / Cline / Roo Code / n8n: <code>http://127.0.0.1:8000/v1</code> · API Key: <code>local</code></div>
    </main>
  </div>

<script>
(() => {
  const GROUP_LABELS = {
    thai_multi: 'ไทย / Multi-Model',
    chinese: 'จีน (Chinese AI)',
    global: 'สากล (Global AI)',
    other: 'อื่นๆ',
  };

  let selectedModel = 'auto';
  let openTabs = new Set();
  let conversation = [];
  let isSending = false;

  const statusPill = document.getElementById('statusPill');
  const tabInfo = document.getElementById('tabInfo');
  const modelList = document.getElementById('modelList');
  const activeModelLabel = document.getElementById('activeModelLabel');
  const submodelInput = document.getElementById('submodelInput');
  const messagesEl = document.getElementById('messages');
  const emptyState = document.getElementById('emptyState');
  const promptInput = document.getElementById('promptInput');
  const sendBtn = document.getElementById('sendBtn');

  function effectiveModel() {
    const sub = submodelInput.value.trim();
    if (selectedModel !== 'auto' && sub) return `${selectedModel}:${sub}`;
    return selectedModel;
  }

  function updateHeaderModel() {
    activeModelLabel.textContent = effectiveModel();
    document.querySelectorAll('.model-item').forEach((el) => {
      el.classList.toggle('active', el.dataset.modelId === selectedModel);
    });
  }

  function renderModels(models) {
    modelList.innerHTML = '';
    const autoItem = models.find((m) => m.id === 'auto');
    if (autoItem) {
      const lbl = document.createElement('div');
      lbl.className = 'section-label';
      lbl.textContent = 'แนะนำ';
      modelList.appendChild(lbl);
      modelList.appendChild(makeModelButton(autoItem, 'Auto-Fallback อัจฉริยะ'));
    }

    const groups = {};
    models.filter((m) => m.id !== 'auto').forEach((m) => {
      const g = m.owned_by || 'other';
      if (!groups[g]) groups[g] = [];
      groups[g].push(m);
    });

    ['thai_multi', 'chinese', 'global', 'other'].forEach((g) => {
      const items = groups[g];
      if (!items || !items.length) return;
      const lbl = document.createElement('div');
      lbl.className = 'section-label';
      lbl.textContent = GROUP_LABELS[g] || g;
      modelList.appendChild(lbl);
      items.forEach((m) => modelList.appendChild(makeModelButton(m, m.description || m.id)));
    });
    updateHeaderModel();
  }

  function makeModelButton(m, displayName) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'model-item' + (m.id === selectedModel ? ' active' : '');
    btn.dataset.modelId = m.id;

    const left = document.createElement('div');
    const name = document.createElement('span');
    name.className = 'model-name';
    name.textContent = displayName;
    const sub = document.createElement('span');
    sub.className = 'model-sub';
    sub.textContent = m.id;
    left.appendChild(name);
    left.appendChild(sub);

    const badges = document.createElement('div');
    badges.className = 'badges';
    if (openTabs.has(m.id)) {
      const t = document.createElement('span');
      t.className = 'tag open';
      t.textContent = 'open';
      badges.appendChild(t);
    }
    if (m.id !== 'auto') {
      const t = document.createElement('span');
      t.className = m.requires_login ? 'tag login' : 'tag free';
      t.textContent = m.requires_login ? 'login' : 'no-login';
      badges.appendChild(t);
    }

    btn.appendChild(left);
    btn.appendChild(badges);
    btn.addEventListener('click', () => {
      selectedModel = m.id;
      updateHeaderModel();
    });
    return btn;
  }

  async function refreshStatusAndModels() {
    try {
      const [hRes, mRes] = await Promise.all([fetch('/health'), fetch('/v1/models')]);
      const health = await hRes.json();
      const modelsData = await mRes.json();
      const tabCount = health?.browser?.open_tab_count ?? 0;
      const mode = health?.browser?.mode ?? 'unknown';
      openTabs = new Set(health?.open_tabs || []);
      statusPill.className = 'status-pill ok';
      statusPill.innerHTML = `<span class="dot"></span>ออนไลน์ · ${mode} · ${tabCount} แท็บ`;
      tabInfo.textContent = tabCount > 0
        ? `แท็บที่เปิดอยู่: ${Array.from(openTabs).join(', ')}`
        : 'Lazy tabs: 0 (ประหยัด RAM)';
      renderModels(modelsData.data || []);
    } catch (err) {
      statusPill.className = 'status-pill err';
      statusPill.innerHTML = '<span class="dot"></span>เชื่อมต่อไม่ได้';
    }
  }

  function appendMessage(role, text, meta) {
    if (emptyState && emptyState.parentElement) emptyState.remove();
    const div = document.createElement('div');
    div.className = `msg ${role}`;
    div.textContent = text;
    if (meta) {
      const metaEl = document.createElement('div');
      metaEl.className = 'msg-meta';
      metaEl.innerHTML = meta;
      div.appendChild(metaEl);
    }
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return div;
  }

  async function sendMessage(overrideText) {
    if (isSending) return;
    const text = (overrideText ?? promptInput.value).trim();
    if (!text) return;

    isSending = true;
    sendBtn.disabled = true;
    promptInput.value = '';
    promptInput.style.height = '48px';

    const model = effectiveModel();
    conversation.push({ role: 'user', content: text });
    appendMessage('user', text);

    const pending = appendMessage('assistant', `กำลังรอคำตอบจาก ${model}...`);
    const started = performance.now();

    try {
      const res = await fetch('/v1/chat/completions', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ model, messages: conversation }),
      });
      const elapsedSec = ((performance.now() - started) / 1000).toFixed(1);
      const data = await res.json();
      pending.remove();

      if (!res.ok) {
        const errMsg = data?.error?.message || JSON.stringify(data);
        appendMessage('error', `เกิดข้อผิดพลาด (${res.status}): ${errMsg}`);
        conversation.pop();
      } else {
        const reply = data?.choices?.[0]?.message?.content || '';
        const provider = data?.bridge?.provider || res.headers.get('X-Bridge-Provider') || model;
        const attempts = (data?.bridge?.attempts || []).filter((a) => !a.ok).map((a) => `${a.provider}:${a.code}`);
        conversation.push({ role: 'assistant', content: reply });
        let meta = `<span class="answered">✓ ${provider}</span><span>${elapsedSec}s</span>`;
        if (attempts.length) meta += `<span>fallback from ${attempts.join(', ')}</span>`;
        appendMessage('assistant', reply, meta);
      }
      refreshStatusAndModels();
    } catch (err) {
      pending.remove();
      conversation.pop();
      appendMessage('error', `เชื่อมต่อเซิร์ฟเวอร์ล้มเหลว: ${err.message}`);
    } finally {
      isSending = false;
      sendBtn.disabled = false;
      promptInput.focus();
    }
  }

  document.getElementById('refreshBtn').addEventListener('click', refreshStatusAndModels);
  document.getElementById('clearBtn').addEventListener('click', () => {
    conversation = [];
    messagesEl.innerHTML = '';
    if (emptyState) messagesEl.appendChild(emptyState);
  });
  submodelInput.addEventListener('input', updateHeaderModel);
  sendBtn.addEventListener('click', () => sendMessage());
  promptInput.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
  promptInput.addEventListener('input', () => {
    promptInput.style.height = '48px';
    promptInput.style.height = Math.min(promptInput.scrollHeight, 160) + 'px';
  });
  document.querySelectorAll('.quick-btn').forEach((btn) => {
    btn.addEventListener('click', () => {
      if (btn.dataset.model) {
        selectedModel = btn.dataset.model;
        updateHeaderModel();
      }
      sendMessage(btn.dataset.prompt);
    });
  });

  refreshStatusAndModels();
})();
</script>
</body>
</html>
"""
