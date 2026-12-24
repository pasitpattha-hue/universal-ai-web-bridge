<div align="center">

# 🌐 Universal Free AI Web Bridge v2.0 *(Pure Rust Edition)*

**เปลี่ยนหน้าเว็บ AI แชทฟรี 16+ เจ้า (ไทย · จีน · สากล) ให้กลายเป็น Local OpenAI API ส่วนตัว**
**`#![forbid(unsafe_code)]` · Axum + Tokio + Pure-Rust CDP · Native WebView2 + 3-Color System Tray · 0 บาท**

[![Rust](https://img.shields.io/badge/Rust-1.85%2B%20Pure%20Safe-orange?logo=rust&logoColor=white)](https://www.rust-lang.org/)
[![Axum](https://img.shields.io/badge/Axum-0.8-24292e)](https://github.com/tokio-rs/axum)
[![OpenAI Compatible](https://img.shields.io/badge/API-OpenAI%20Compatible-412991?logo=openai&logoColor=white)](http://127.0.0.1:8000/v1/models)
[![Providers](https://img.shields.io/badge/Free%20Platforms-16%2B%20Built--in-green)](#รองรับ-16-แพลตฟอร์มเริ่มต้น)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

`http://127.0.0.1:8000/v1/chat/completions`

[จุดเด่น v2.0](#-จุดเด่น-v20-pure-rust) •
[ตัวอย่างหน้าจอจริง](#-ตัวอย่างหน้าจอจริง-screenshots) •
[เริ่มต้นใช้งาน](#-เริ่มต้นใช้งาน) •
[เพิ่มเว็บใหม่แค่ชื่อ+ลิ้งค์](#-เพิ่มเว็บ-ai-ใหม่แค่ชื่อ--ลิ้งค์) •
[Cherry Studio](#-เชื่อมต่อ-cherry-studio)

</div>

---

## ⚡ จุดเด่น v2.0 (Pure Rust)

- **🦀 Pure Safe Rust (`#![forbid(unsafe_code)]`)**: เขียนใหม่ทั้งระบบด้วย Rust + `tokio` + `axum` + pure-Rust Chrome DevTools Protocol (`tokio-tungstenite` + `reqwest`) — ไม่ต้องมี Python / Node / Playwright runtime ตอนใช้งานจริง
- **🖥️ Native WebView2 + Silent System Tray (`universal-ai-web-bridge-tray.exe`)**: ไร้หน้าต่าง CMD ดำ (`windows_subsystem = "windows"`), กดปิด (`X`) ย่อลง System Tray อัตโนมัติ, แจ้งเตือน 3 สีแบบสด:
  - 🔵 **สีน้ำเงิน** — พร้อมใช้งาน (`ready`)
  - 🟢 **สีเขียว** — กำลังทำงาน / ตรวจ Login / ตอบแชท (`working`)
  - 🔴 **สีแดง** — พบ Error หรือ Session หลุด / ต้องล็อกอินใหม่ (`error`)
- **🔍 ตรวจ Login ทุกเว็บ + เด้ง Chrome ให้อัตโนมัติ**: ปุ่ม **`🔍 ตรวจ Login ทุกเว็บ`** (ทั้งในหน้า WebView และ System Tray) และ `POST /v1/auth/check` จะสแกนเว็บที่ต้องล็อกอินทั้งหมด หากเว็บไหนหลุดจะเด้ง **Google Chrome ปกติ** (ไม่ติด Automation block) ขึ้นมาให้ล็อกอินใหม่ทันที
- **➕ เพิ่มเว็บใหม่แค่ 2 ช่อง (ชื่อเว็บ + ลิ้งค์ URL)**: ระบบสร้าง `Model ID` อัตโนมัติ ใส่ default CSS Selectors ให้ และ **Hot-Reload** เข้า API ทันทีโดยไม่ต้องรีสตาร์ท
- **🔄 Smart Auto-Fallback (`model: "auto"`)**: สลับเจ้าถัดไปให้อัตโนมัติเมื่อติด Rate Limit, Session หลุด, Error หรือพบหน้ายืนยันตัวตน/CAPTCHA (ไม่แก้หรือข้าม CAPTCHA อัตโนมัติ)
- **🧠 Lazy Tab Loading & Idle Reaper**: เปิด **0 แท็บ** ตอนสตาร์ท เปิดเฉพาะเมื่อมีคำขอ และปิดแท็บอัตโนมัติเมื่อว่างเกิน 10 นาที (ปรับได้ใน `.env`)
- **🍒 พร้อมใช้งานกับ Cherry Studio / Cursor / Cline / Roo Code / n8n**: รองรับทั้ง `stream: false` (JSON) และ `stream: true` (SSE), CORS และ Route Aliases (`/v1/models`, `/models`, `/v1/chat/completions`, `/chat/completions`)

---

## 📸 ตัวอย่างหน้าจอจริง (Screenshots)

### 1. OpenAI-Compatible API
![API Showcase](docs/screenshots/api-swagger.png)

### 2. Live `/health` & `/v1/models` Responses
![Live /health and /v1/models](docs/screenshots/health-and-models.png)

### 3. Provider List & Test Results
![Provider List and Tests](docs/screenshots/cli-and-tests.png)

---

## 🌏 รองรับ 16 แพลตฟอร์มเริ่มต้น

| กลุ่ม | Model ID | แพลตฟอร์ม | URL | ต้องล็อกอิน |
| --- | --- | --- | --- | :---: |
| ไทย / Multi | `aipass` | TH-AI Passport / AiPASS | https://de.aipass.net/ | ใช่ |
| ไทย / Multi | `lmarena` | LMArena | https://lmarena.ai/ | ไม่ |
| ไทย / Multi | `duckai` | Duck.ai | https://duck.ai/ | ไม่ |
| ไทย / Multi | `huggingchat` | HuggingChat | https://huggingface.co/chat/ | ใช่ |
| จีน | `qwen` | Qwen Chat | https://chat.qwen.ai/ | ใช่ |
| จีน | `deepseek` | DeepSeek | https://chat.deepseek.com/ | ใช่ |
| จีน | `dola` | Dola AI | https://www.dola.com/ | ใช่ |
| จีน | `kimi` | Kimi | https://www.kimi.com/ | ใช่ |
| จีน | `zai` | Z.ai / Zhipu GLM | https://z.ai/ | ใช่ |
| จีน | `minimax` | MiniMax | https://www.minimax.io/ | ใช่ |
| สากล | `chatgpt` | ChatGPT | https://chatgpt.com/ | ใช่ |
| สากล | `gemini` | Google Gemini | https://gemini.google.com/ | ใช่ |
| สากล | `claude` | Claude | https://claude.ai/ | ใช่ |
| สากล | `grok` | Grok | https://grok.com/ | ใช่ |
| สากล | `mistral` | Mistral Vibe / Le Chat | https://chat.mistral.ai/ | ใช่ |
| สากล | `perplexity` | Perplexity | https://www.perplexity.ai/ | ไม่ |

---

## 🚀 เริ่มต้นใช้งาน

### 1. Build จากซอร์สโค้ด (ถ้าโคลนใหม่)
```powershell
cargo build --release
copy .env.example .env
```
จะได้ไฟล์โปรแกรม 2 ตัวใน `target\release\`:
- `universal-ai-web-bridge-tray.exe` — โหมด Silent System Tray + WebView2 (แนะนำ)
- `universal-ai-web-bridge.exe` — โหมด CLI (`--run`, `--setup`, `--add-provider`, `--check-logins`, `--list`)

### 2. ล็อกอินเว็บ AI ครั้งแรก (เปิด Chrome ปกติ ไม่ติด Google Block)
```powershell
# กลุ่มหลัก
.\start_setup.bat

# หรือทุกเว็บทั้งหมด (รวมเว็บที่เพิ่มใหม่)
.\start_setup_all.bat
```
ล็อกอินครบแล้วให้ **ปิดหน้าต่าง Chrome ของ Setup ให้หมด** เพื่อบันทึก Cookie ลง `browser_profile/`

### 3. เปิดใช้งาน (Silent Tray + WebView2)
```powershell
.\start_tray.bat
# หรือเริ่มแบบซ่อนลง System Tray ทันที
.\start_tray.bat --minimized
```

---

## ➕ เพิ่มเว็บ AI ใหม่ (แค่ชื่อ + ลิ้งค์!)

### วิธีที่ 1: ผ่านหน้า WebView / Dashboard (`http://127.0.0.1:8000/`)
กดปุ่ม **`+ เพิ่มเว็บ AI ใหม่`** → กรอกแค่ **ชื่อเว็บ** กับ **ลิ้งค์ URL หน้าแชท** → กด **บันทึกเว็บใหม่** (ระบบสร้าง ID และ Selectors ให้เอง พร้อมใช้งานทันที!)

### วิธีที่ 2: ผ่าน CLI
```powershell
.\target\release\universal-ai-web-bridge.exe --add-provider
```

### วิธีที่ 3: ผ่าน REST API (`POST /v1/providers`)
```bash
curl -X POST http://127.0.0.1:8000/v1/providers \
  -H "Content-Type: application/json" \
  -d '{"display_name":"Poe AI","url":"https://poe.com/"}'
```

---

## 🔍 ตรวจ Login หลุด & เด้ง Chrome ให้อัตโนมัติ

- **ในหน้า WebView:** กดปุ่ม **`🔍 ตรวจ Login ทุกเว็บ`** ด้านบน
- **ใน System Tray:** คลิกขวาไอคอน → **`🔍 ตรวจ Login ทุกเว็บ (เด้งถ้าหลุด)`**
- **ผ่าน CLI:** `.\target\release\universal-ai-web-bridge.exe --check-logins`
- **ผ่าน API:** `POST http://127.0.0.1:8000/v1/auth/check`

---

## 🍒 เชื่อมต่อ Cherry Studio

ปิด Cherry Studio ให้สนิท แล้วรัน (ใช้ Python stdlib ล้วน ไม่ต้องมี `.venv`):
```powershell
.\setup_cherry.bat
```
หรือตั้งค่าเองในแอปที่รองรับ OpenAI API (Cursor / Cline / Roo Code / Continue / Open WebUI / n8n):
| Setting | Value |
| --- | --- |
| **API Base URL** | `http://127.0.0.1:8000/v1` |
| **API Key** | `local` |
| **Model** | `auto` *(หรือ `aipass`, `deepseek`, `qwen`, `kimi`, `gemini`, `duckai`, ...)* |

---

## 🧪 การตรวจสอบมาตรฐาน Rust (Rust Guild Gates)

```powershell
cargo fmt --check
cargo clippy --all-targets -- -D warnings
cargo test
cargo build --release
```

---

## 🔐 ความปลอดภัย

- Bind เฉพาะ `127.0.0.1` โดยค่าเริ่มต้น
- โฟลเดอร์ `browser_profile/` และ `.env` ถูกกันไว้ใน `.gitignore` แล้ว
- `#![forbid(unsafe_code)]` ทั้งโปรเจกต์
- **ไม่มีระบบแก้หรือข้าม CAPTCHA อัตโนมัติ** — หากพบหน้ายืนยันตัวตน ระบบจะหยุดเว็บนั้น สลับไปตัวถัดไปในโหมด `auto` และเด้งหน้าต่าง Chrome ปกติให้ผู้ใช้ยืนยันด้วยตนเอง

## 📄 License
[MIT License](LICENSE)
