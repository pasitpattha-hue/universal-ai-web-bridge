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
  .status-pill.ready {
    border-color: rgba(47, 129, 247, 0.5);
    background: var(--accent-soft);
    color: #79c0ff;
  }
  .status-pill.working, .status-pill.ok {
    border-color: rgba(63, 185, 80, 0.45);
    background: var(--green-soft);
    color: var(--green);
  }
  .status-pill.error, .status-pill.err {
    border-color: rgba(248, 81, 73, 0.5);
    background: rgba(248, 81, 73, 0.16);
    color: var(--red);
  }
  .alert-bar {
    display: none;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 20px;
    background: rgba(248, 81, 73, 0.14);
    border-bottom: 1px solid rgba(248, 81, 73, 0.4);
    color: #ffd0cc;
    font-size: 13px;
    flex-shrink: 0;
  }
  .alert-bar.open { display: flex; }
  .alert-bar-actions { display: flex; gap: 8px; flex-shrink: 0; }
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
  .btn.primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
  }
  .btn.primary:hover {
    background: #1f6feb;
    border-color: #1f6feb;
  }
  .btn.danger {
    color: var(--red);
    border-color: rgba(248, 81, 73, 0.45);
  }
  .btn.danger:hover {
    background: rgba(248, 81, 73, 0.14);
    border-color: var(--red);
  }
  .modal-backdrop {
    position: fixed;
    inset: 0;
    background: rgba(1, 4, 9, 0.72);
    display: none;
    align-items: center;
    justify-content: center;
    padding: 20px;
    z-index: 50;
  }
  .modal-backdrop.open { display: flex; }
  .modal {
    width: 100%;
    max-width: 560px;
    max-height: 90vh;
    overflow-y: auto;
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 20px;
    box-shadow: 0 24px 60px rgba(0,0,0,0.6);
  }
  .modal h2 {
    font-size: 16px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
  }
  .form-row {
    margin-bottom: 12px;
    display: flex;
    flex-direction: column;
    gap: 5px;
  }
  .form-row label { font-size: 12px; color: var(--muted); }
  .form-row input, .form-row select {
    background: var(--bg);
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 11px;
    font-size: 13px;
    font-family: inherit;
  }
  .form-row input:focus, .form-row select:focus {
    outline: none;
    border-color: var(--accent);
  }
  .form-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 10px;
  }
  .check-row {
    display: flex;
    gap: 8px;
    align-items: center;
    font-size: 12.5px;
    color: var(--text);
    margin-bottom: 6px;
  }
  details.adv {
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 12px;
    margin: 10px 0 14px;
    background: var(--panel-alt);
  }
  details.adv summary {
    font-size: 12px;
    color: var(--muted);
    cursor: pointer;
    user-select: none;
  }
  details.adv[open] summary { margin-bottom: 10px; color: var(--text); }
  .modal-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 12px;
  }
  .notice {
    border-radius: 8px;
    padding: 10px 12px;
    font-size: 12.5px;
    line-height: 1.5;
    margin-bottom: 12px;
    border: 1px solid var(--border);
    background: var(--panel-alt);
  }
  .notice.ok {
    border-color: rgba(63, 185, 80, 0.45);
    background: var(--green-soft);
    color: #b7f2c2;
  }
  .notice.err {
    border-color: rgba(248, 81, 73, 0.45);
    background: rgba(248, 81, 73, 0.14);
    color: #ffb4ae;
  }
  .provider-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 10px;
    border: 1px solid var(--border);
    border-radius: 9px;
    background: var(--panel-alt);
    margin-bottom: 8px;
  }
  .provider-row-info { min-width: 0; flex: 1; }
  .provider-row-info strong { font-size: 13px; display: block; }
  .provider-row-info span {
    font-size: 11px;
    color: var(--muted);
    font-family: 'Cascadia Code', 'Consolas', monospace;
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  @media (max-width: 820px) {
    .layout { grid-template-columns: 1fr; }
    aside { display: none; }
    .msg { max-width: 94%; }
    .form-grid { grid-template-columns: 1fr; }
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
      <button id="openAddTopBtn" class="btn primary" type="button">+ เพิ่มเว็บ AI ใหม่</button>
      <span id="statusPill" class="status-pill"><span class="dot"></span>กำลังตรวจสอบ...</span>
      <button id="refreshBtn" class="btn" type="button">รีเฟรชสถานะ</button>
      <a class="link-btn" href="/docs" target="_blank" rel="noopener">Swagger /docs</a>
      <a class="link-btn" href="/v1/models" target="_blank" rel="noopener">/v1/models</a>
      <a class="link-btn" href="/health" target="_blank" rel="noopener">/health</a>
    </div>
  </header>

  <div id="alertBar" class="alert-bar">
    <span id="alertText">พบปัญหาการเชื่อมต่อหรือ Login หลุด</span>
    <div class="alert-bar-actions">
      <button id="reloginAlertBtn" class="btn primary" type="button">🔐 เปิด Chrome ล็อกอินใหม่</button>
      <button id="clearAlertBtn" class="btn" type="button">ล้างแจ้งเตือน</button>
    </div>
  </div>

  <div class="layout">
    <aside>
      <div class="aside-scroll" id="modelList">
        <div class="section-label">กำลังโหลดโมเดล...</div>
      </div>
      <div class="aside-footer">
        <button id="openAddBtn" class="btn primary" type="button">+ เพิ่มเว็บ AI ใหม่</button>
        <button id="openManageBtn" class="btn" type="button">จัดการเว็บทั้งหมด</button>
        <label for="submodelInput" style="font-size:11px;color:var(--muted);margin-top:4px;">Sub-model (ไม่บังคับ เช่น <code>typhoon-2</code>)</label>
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

  <!-- Modal: Add New AI Website -->
  <div id="addModal" class="modal-backdrop" role="dialog" aria-modal="true">
    <div class="modal">
      <h2>
        <span>+ เพิ่มหน้าเว็บ AI ฟรีใหม่</span>
        <button id="closeAddBtn" class="btn" type="button">ปิด</button>
      </h2>
      <div id="addNotice" class="notice" style="display:none;"></div>
      <form id="addProviderForm">
        <div class="form-grid">
          <div class="form-row">
            <label for="pId">Model ID (อังกฤษพิมพ์เล็ก ไม่มีเว้นวรรค)*</label>
            <input id="pId" required placeholder="เช่น poe, coze, metaai" pattern="[a-zA-Z0-9][a-zA-Z0-9_-]{1,31}" />
          </div>
          <div class="form-row">
            <label for="pGroup">กลุ่ม</label>
            <select id="pGroup">
              <option value="thai_multi">ไทย / Multi-Model</option>
              <option value="chinese">จีน (Chinese AI)</option>
              <option value="global">สากล (Global AI)</option>
              <option value="other" selected>อื่นๆ</option>
            </select>
          </div>
        </div>
        <div class="form-row">
          <label for="pName">ชื่อเว็บแสดงผล*</label>
          <input id="pName" required placeholder="เช่น Poe AI" />
        </div>
        <div class="form-row">
          <label for="pUrl">URL หน้าแชท*</label>
          <input id="pUrl" type="url" required placeholder="https://poe.com/" />
        </div>
        <label class="check-row"><input id="pLogin" type="checkbox" checked /> เว็บนี้ต้องล็อกอิน (requires_login)</label>
        <label class="check-row"><input id="pFallback" type="checkbox" checked /> เพิ่มเข้า Auto-Fallback อัตโนมัติ</label>
        <label class="check-row"><input id="pSetupDef" type="checkbox" checked /> เปิดอัตโนมัติตอนรัน Setup ล็อกอิน (start_setup.bat)</label>

        <details class="adv">
          <summary>ตั้งค่า CSS Selectors ขั้นสูง (ไม่บังคับ — เว้นว่างใช้ค่าอัตโนมัติได้)</summary>
          <div class="form-row">
            <label for="pInputSel">Input Selector</label>
            <input id="pInputSel" placeholder="เว้นว่าง = ตรวจจับ textarea / contenteditable อัตโนมัติ" />
          </div>
          <div class="form-row">
            <label for="pSubmitSel">Submit Button Selector</label>
            <input id="pSubmitSel" placeholder="เว้นว่าง = ตรวจจับปุ่ม Send อัตโนมัติ" />
          </div>
          <div class="form-row">
            <label for="pRespSel">Response Selector</label>
            <input id="pRespSel" placeholder="เว้นว่าง = ตรวจจับ markdown / prose อัตโนมัติ" />
          </div>
          <div class="form-row">
            <label for="pStopSel">Stop Button Selector</label>
            <input id="pStopSel" placeholder="เว้นว่าง = ตรวจจับปุ่ม Stop อัตโนมัติ" />
          </div>
        </details>

        <div class="modal-actions">
          <button id="cancelAddBtn" class="btn" type="button">ยกเลิก</button>
          <button id="saveAddBtn" class="btn primary" type="submit">บันทึกเว็บใหม่</button>
        </div>
      </form>
    </div>
  </div>

  <!-- Modal: Manage Providers -->
  <div id="manageModal" class="modal-backdrop" role="dialog" aria-modal="true">
    <div class="modal" style="max-width:640px;">
      <h2>
        <span>จัดการหน้าเว็บ AI ทั้งหมด</span>
        <button id="closeManageBtn" class="btn" type="button">ปิด</button>
      </h2>
      <div class="notice">
        หลังเพิ่มเว็บใหม่ หากต้องล็อกอินให้ปิด Bridge แล้วเปิด <code>start_setup.bat &lt;model_id&gt;</code> (หรือ <code>start_setup_all.bat</code> เพื่อเปิดล็อกอินทุกเว็บทีเดียว) · ซิงก์เข้า Cherry Studio ด้วย <code>setup_cherry.bat</code>
      </div>
      <div id="manageList">กำลังโหลด...</div>
    </div>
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

  let lastErrorProvider = null;
  const alertBar = document.getElementById('alertBar');
  const alertText = document.getElementById('alertText');

  async function refreshStatusAndModels() {
    try {
      const [hRes, mRes] = await Promise.all([fetch('/health'), fetch('/v1/models')]);
      const health = await hRes.json();
      const modelsData = await mRes.json();
      const tabCount = health?.browser?.open_tab_count ?? 0;
      const mode = health?.browser?.mode ?? 'unknown';
      const runtime = health?.runtime || {};
      const state = health?.state || runtime.state || 'ready';
      openTabs = new Set(health?.open_tabs || []);

      if (state === 'working') {
        statusPill.className = 'status-pill working';
        const activeLabel = runtime.relogin_in_progress
          ? `กำลังเปิด Chrome ล็อกอิน (${runtime.relogin_in_progress})`
          : `กำลังทำงาน (${(runtime.active_providers || []).join(', ') || '...'})`;
        statusPill.innerHTML = `<span class="dot"></span>${activeLabel}`;
      } else if (state === 'error') {
        statusPill.className = 'status-pill error';
        statusPill.innerHTML = `<span class="dot"></span>พบข้อผิดพลาด / ต้องล็อกอินใหม่`;
      } else {
        statusPill.className = 'status-pill ready';
        statusPill.innerHTML = `<span class="dot"></span>พร้อมใช้งาน · ${mode} · ${tabCount} แท็บ`;
      }

      const needsLogin = runtime.needs_login || {};
      const loginIds = Object.keys(needsLogin);
      if (loginIds.length > 0) {
        lastErrorProvider = loginIds[0];
        alertText.textContent = `Session หลุดหรือต้องยืนยันตัวตน: ${loginIds.join(', ')} — กดปุ่มเพื่อเปิด Chrome ล็อกอินใหม่`;
        alertBar.classList.add('open');
      } else if (runtime.last_error) {
        lastErrorProvider = null;
        alertText.textContent = `Error [${runtime.last_error.provider}]: ${runtime.last_error.message}`;
        alertBar.classList.add('open');
      } else {
        lastErrorProvider = null;
        alertBar.classList.remove('open');
      }

      tabInfo.textContent = tabCount > 0
        ? `แท็บที่เปิดอยู่: ${Array.from(openTabs).join(', ')}`
        : 'Lazy tabs: 0 (ประหยัด RAM)';
      renderModels(modelsData.data || []);
    } catch (err) {
      statusPill.className = 'status-pill error';
      statusPill.innerHTML = '<span class="dot"></span>เชื่อมต่อไม่ได้';
    }
  }

  document.getElementById('reloginAlertBtn').addEventListener('click', async () => {
    const endpoint = lastErrorProvider
      ? `/v1/auth/relogin/${encodeURIComponent(lastErrorProvider)}`
      : '/v1/auth/relogin';
    await fetch(endpoint, { method: 'POST' });
    setTimeout(refreshStatusAndModels, 400);
  });

  document.getElementById('clearAlertBtn').addEventListener('click', async () => {
    await fetch('/v1/auth/clear-error', { method: 'POST' });
    refreshStatusAndModels();
  });

  setInterval(refreshStatusAndModels, 3000);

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

  // --- Add & Manage Providers Modals ---
  const addModal = document.getElementById('addModal');
  const manageModal = document.getElementById('manageModal');
  const addNotice = document.getElementById('addNotice');
  const addForm = document.getElementById('addProviderForm');
  const manageList = document.getElementById('manageList');

  function openAddModal() {
    addNotice.style.display = 'none';
    addModal.classList.add('open');
    document.getElementById('pId').focus();
  }
  function closeAddModal() { addModal.classList.remove('open'); }
  function closeManageModal() { manageModal.classList.remove('open'); }

  document.getElementById('openAddBtn').addEventListener('click', openAddModal);
  document.getElementById('openAddTopBtn').addEventListener('click', openAddModal);
  document.getElementById('closeAddBtn').addEventListener('click', closeAddModal);
  document.getElementById('cancelAddBtn').addEventListener('click', closeAddModal);
  document.getElementById('closeManageBtn').addEventListener('click', closeManageModal);
  addModal.addEventListener('click', (e) => { if (e.target === addModal) closeAddModal(); });
  manageModal.addEventListener('click', (e) => { if (e.target === manageModal) closeManageModal(); });

  addForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    const saveBtn = document.getElementById('saveAddBtn');
    saveBtn.disabled = true;
    addNotice.style.display = 'none';
    const payload = {
      id: document.getElementById('pId').value.trim().toLowerCase(),
      display_name: document.getElementById('pName').value.trim(),
      url: document.getElementById('pUrl').value.trim(),
      group: document.getElementById('pGroup').value,
      requires_login: document.getElementById('pLogin').checked,
      add_to_fallback: document.getElementById('pFallback').checked,
      add_to_setup_defaults: document.getElementById('pSetupDef').checked,
      input_selector: document.getElementById('pInputSel').value.trim(),
      submit_selector: document.getElementById('pSubmitSel').value.trim(),
      response_selector: document.getElementById('pRespSel').value.trim(),
      stop_button_selector: document.getElementById('pStopSel').value.trim(),
    };
    try {
      const res = await fetch('/v1/providers', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        addNotice.className = 'notice err';
        addNotice.textContent = data?.detail || 'เพิ่มเว็บไม่สำเร็จ';
        addNotice.style.display = 'block';
        return;
      }
      const pid = data.provider.id;
      addNotice.className = 'notice ok';
      addNotice.innerHTML =
        `เพิ่ม <b>${pid}</b> เรียบร้อยแล้วและพร้อมแสดงในรายการทันที!<br />` +
        `• หากต้องล็อกอิน: ปิด Bridge แล้วรัน <code>start_setup.bat ${pid}</code> (หรือ <code>start_setup_all.bat</code>)<br />` +
        `• หากใช้ Cherry Studio: ปิด Cherry แล้วรัน <code>setup_cherry.bat</code> เพื่อซิงก์โมเดลใหม่เข้าไปครับ`;
      addNotice.style.display = 'block';
      selectedModel = pid;
      addForm.reset();
      document.getElementById('pLogin').checked = true;
      document.getElementById('pFallback').checked = true;
      document.getElementById('pSetupDef').checked = true;
      await refreshStatusAndModels();
    } catch (err) {
      addNotice.className = 'notice err';
      addNotice.textContent = `เกิดข้อผิดพลาด: ${err.message}`;
      addNotice.style.display = 'block';
    } finally {
      saveBtn.disabled = false;
    }
  });

  async function loadManageList() {
    manageList.textContent = 'กำลังโหลด...';
    try {
      const res = await fetch('/v1/providers');
      const data = await res.json();
      const providers = data.providers || [];
      manageList.innerHTML = '';
      if (!providers.length) {
        manageList.textContent = 'ยังไม่มีเว็บในรายการ';
        return;
      }
      providers.forEach((p) => {
        const row = document.createElement('div');
        row.className = 'provider-row';

        const info = document.createElement('div');
        info.className = 'provider-row-info';
        const title = document.createElement('strong');
        title.textContent = `${p.display_name} (${p.id})`;
        const url = document.createElement('span');
        url.textContent = `${p.enabled ? 'ENABLED' : 'DISABLED'} · ${p.requires_login ? 'login' : 'no-login'} · ${p.url}`;
        info.appendChild(title);
        info.appendChild(url);

        const actions = document.createElement('div');
        actions.className = 'badges';
        const toggleBtn = document.createElement('button');
        toggleBtn.type = 'button';
        toggleBtn.className = 'btn';
        toggleBtn.textContent = p.enabled ? 'ปิดใช้งาน' : 'เปิดใช้งาน';
        toggleBtn.addEventListener('click', async () => {
          await fetch(`/v1/providers/${encodeURIComponent(p.id)}`, {
            method: 'PATCH',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: !p.enabled }),
          });
          await Promise.all([loadManageList(), refreshStatusAndModels()]);
        });

        const delBtn = document.createElement('button');
        delBtn.type = 'button';
        delBtn.className = 'btn danger';
        delBtn.textContent = 'ลบ';
        delBtn.addEventListener('click', async () => {
          if (!confirm(`ลบ '${p.display_name}' (${p.id}) ออกจาก providers.json หรือไม่?`)) return;
          await fetch(`/v1/providers/${encodeURIComponent(p.id)}`, { method: 'DELETE' });
          if (selectedModel === p.id) selectedModel = 'auto';
          await Promise.all([loadManageList(), refreshStatusAndModels()]);
        });

        actions.appendChild(toggleBtn);
        actions.appendChild(delBtn);
        row.appendChild(info);
        row.appendChild(actions);
        manageList.appendChild(row);
      });
    } catch (err) {
      manageList.textContent = `โหลดไม่สำเร็จ: ${err.message}`;
    }
  }

  document.getElementById('openManageBtn').addEventListener('click', () => {
    manageModal.classList.add('open');
    loadManageList();
  });

  refreshStatusAndModels();
})();
</script>
</body>
</html>
"""
