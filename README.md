<div align="center">

# 🌐 Universal Free AI Web Bridge

**เปลี่ยนหน้าเว็บ AI แชทฟรี 16 เจ้า (ไทย · จีน · สากล) ให้กลายเป็น Local OpenAI API ส่วนตัว**
**0 บาท · 1 Endpoint · Auto-Fallback อัจฉริยะ · ประหยัด RAM**

[![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Playwright](https://img.shields.io/badge/Playwright-Chromium-2EAD33?logo=playwright&logoColor=white)](https://playwright.dev/)
[![OpenAI Compatible](https://img.shields.io/badge/API-OpenAI%20Compatible-412991?logo=openai&logoColor=white)](http://127.0.0.1:8000/v1/models)
[![Providers](https://img.shields.io/badge/Free%20Platforms-16%20Built--in-orange)](#รองรับ-16-แพลตฟอร์มเริ่มต้น)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

`http://127.0.0.1:8000/v1/chat/completions`

[เริ่มต้นใช้งานใน 3 นาที](#-เริ่มต้นใช้งานใน-3-นาที) •
[ตัวอย่างหน้าจอจริง](#-ตัวอย่างหน้าจอจริง-screenshots) •
[ฟีเจอร์เด่น](#-ฟีเจอร์เด่น) •
[แพลตฟอร์มที่รองรับ](#-รองรับ-16-แพลตฟอร์มเริ่มต้น) •
[เชื่อมต่อเครื่องมือต่างๆ](#-เชื่อมต่อกับเครื่องมือที่คุณใช้อยู่แล้ว) •
[เพิ่มเว็บใหม่](#-เพิ่มเว็บ-ai-ใหม่ด้วยตัวเอง)

</div>

---

## 💡 ทำไมต้องใช้ Universal Free AI Web Bridge?

| ปัญหาเดิมที่คุณเจอทุกวัน | เมื่อใช้ Universal Free AI Web Bridge |
| --- | --- |
| จ่ายค่า API รายเดือนแพงขึ้นเรื่อยๆ ทั้งที่หน้าเว็บเปิดให้แชทฟรี | **0 บาท** — เชื่อมตรงกับเว็บแชทฟรีผ่าน Persistent Session ของคุณเอง |
| ต้องสลับเปิดแท็บไปมา 10–16 เว็บ คัดลอกคำถาม–คำตอบทีละหน้า | **1 Endpoint** — เรียกทุกเจ้าผ่าน OpenAI API มาตรฐาน (`http://127.0.0.1:8000/v1`) |
| เจอ Rate Limit / เว็บล่ม / Session หลุด แล้ว Workflow สะดุด | **Smart Auto-Fallback (`model: "auto"`)** — สลับไปเจ้าถัดไปให้อัตโนมัติทันที |
| เปิดทุกเว็บค้างไว้พร้อมกันแล้ว Chrome กิน RAM พัง | **Lazy Tab Loading + Idle Timeout** — เปิดแท็บเฉพาะตอนถูกเรียก และปิดเองเมื่อว่างเกิน 10 นาที |
| Hardcode DOM ทุกเว็บ พอเว็บอัปเดต UI ก็พังทั้งโปรเจกต์ | **Config-Driven (`providers.json`) + Plugin (`adapters/`)** — แก้ JSON หรือส่องด้วย `--inspect` จบใน 1 นาที |

---

## 📸 ตัวอย่างหน้าจอจริง (Screenshots)

### 1. OpenAI-Compatible API Docs (Live FastAPI Swagger UI)
![Universal Free AI Web Bridge Swagger UI](docs/screenshots/api-swagger.png)
*หน้า `/docs` จริงของ FastAPI แสดง `GET /health`, `GET /v1/models` และ Schema ของ `POST /v1/chat/completions` (`model: "auto"`, `messages`, `stream`)*

### 2. Live `/health` & `/v1/models` Responses
![Live /health and /v1/models JSON Responses](docs/screenshots/health-and-models.png)
*ผลตอบกลับจริงจากเซิร์ฟเวอร์: เปิด Lazy Tab (`open_tab_count: 0` ตอนสตาร์ท), รองรับ `auto` + 16 แพลตฟอร์มครบทุกกลุ่ม และพร้อมทำงานทันที*

### 3. CLI (`--list`) & Automated Test Suite (`pytest`)
![CLI --list and pytest Results](docs/screenshots/cli-and-tests.png)
*ตารางรายชื่อแพลตฟอร์มทั้ง 16 เจ้า + `fallback_order` จาก `python main.py --list` และผลทดสอบ `pytest` ผ่านครบ **11 / 11***

---

## ✨ ฟีเจอร์เด่น

- **🧩 Config-Driven 100% (`providers.json`)**: เพิ่ม เปิด/ปิด หรือสลับลำดับความสำคัญของเว็บ AI ฟรีได้ทันทีโดยไม่ต้องแตะโค้ดหลัก
- **🔌 Custom Adapter Plugin (`adapters/`)**: รองรับเว็บที่ DOM ซับซ้อนหรือมีการกดเลือกโมเดลย่อย (เช่น `aipass`, `duckai`, `gemini`) และสร้างไฟล์ `adapters/<ชื่อเว็บ>.py` เพิ่มได้เอง ระบบโหลดอัตโนมัติ
- **🔄 Smart Auto-Fallback**: ส่ง `model: "auto"` แล้วปล่อยให้บริดจ์ไล่ยิงตาม `fallback_order` — เจอ Rate Limit, Session หลุด, Error หรือหน้ายืนยันตัวตน/CAPTCHA จะสลับไปเจ้าถัดไปให้ทันทีพร้อมบันทึกประวัติการพยายามไว้ในฟิลด์ `bridge.attempts`
- **🧠 Lazy Tab Loading & RAM Saver**: ตอนสตาร์ทเปิด **0 แท็บ** เปิดเฉพาะแท็บของ `model` ที่มีคำขอเข้ามา และปิดแท็บอัตโนมัติเมื่อไม่ได้ใช้งานเกิน `IDLE_TIMEOUT_SECONDS` (ค่าเริ่มต้น 600 วินาที / 10 นาที)
- **🍪 Persistent Browser Profile (ไม่ใช่ Incognito)**: เก็บ Cookie และ Session ถาวรใน `./browser_profile` ล็อกอินครั้งเดียวใช้ยาวๆ (รองรับ `de.aipass.net` และเว็บที่ต้องล็อกอิน)
- **👻 3 โหมดหน้าต่างเบราว์เซอร์**: ค่าเริ่มต้น `offscreen` (ซ่อนไว้นอกจอ รักษาความเสถียรของ Session), `headless` (`--headless=new`), และ `visible` (เปิดดูตอนดีบัก)
- **🔒 Per-Provider `asyncio.Lock`**: ป้องกันข้อความชนกันเมื่อยิงคำขอซ้อนเข้าเว็บเดียวกัน แต่ยังยิงต่าง Provider พร้อมกันแบบขนานได้
- **⚡ Streaming SSE Ready**: รองรับทั้ง `stream: false` (JSON) และ `stream: true` (`text/event-stream` + `data: [DONE]`)
- **🔎 Built-in Selector Inspector (`--inspect`)**: เปิด Playwright Inspector เพื่อชี้หา CSS Selector ใหม่ได้ทันทีเมื่อหน้าเว็บเปลี่ยน UI
- **🛡️ Local-First Security**: Bind เฉพาะ `127.0.0.1`, รองรับ optional Bearer `API_KEY`, และกัน `browser_profile/` กับ `.env` ออกจาก Git ใน `.gitignore` แล้ว

---

## 🏗️ สถาปัตยกรรมระบบ

```mermaid
flowchart LR
    Client["Client Apps<br/>(OpenAI SDK / Cursor / Cline / n8n / curl)"]
    API["FastAPI Server<br/>127.0.0.1:8000<br/>/v1/chat/completions · /v1/models · /health"]
    Service["BridgeService<br/>Smart Auto-Fallback &<br/>Per-Provider asyncio.Lock"]
    Adapters["Adapter Layer<br/>providers.json + BaseWebAdapter<br/>+ Custom Plugins (aipass, duckai, gemini)"]
    Browser["BrowserManager<br/>Persistent Profile (./browser_profile)<br/>Lazy Tabs + 10-min Idle Reaper"]
    Sites["16 Free AI Web Platforms<br/>(ไทย · จีน · สากล)"]

    Client -->|"OpenAI JSON / SSE"| API
    API --> Service
    Service --> Adapters
    Service --> Browser
    Adapters --> Browser
    Browser --> Sites
```

---

## 🌏 รองรับ 16 แพลตฟอร์มเริ่มต้น

### 🇹🇭 กลุ่มไทย / Multi-Model
| Model ID | ชื่อแพลตฟอร์ม | URL | ต้องล็อกอิน | Adapter |
| --- | --- | --- | :---: | --- |
| `aipass` | **TH-AI Passport / AiPASS** | https://de.aipass.net/ | ใช่ | `aipass` |
| `lmarena` | **LMArena** | https://lmarena.ai/ | ไม่ | `base` |
| `duckai` | **Duck.ai** *(ใช้งานได้ทันทีไม่ต้องล็อกอิน)* | https://duck.ai/ | ไม่ | `duckai` |
| `huggingchat` | **HuggingChat** | https://huggingface.co/chat/ | ใช่ | `base` |

### 🇨🇳 กลุ่มสายจีน (Chinese AI)
| Model ID | ชื่อแพลตฟอร์ม | URL | ต้องล็อกอิน | Adapter |
| --- | --- | --- | :---: | --- |
| `qwen` | **Qwen Chat** | https://chat.qwen.ai/ | ใช่ | `base` |
| `deepseek` | **DeepSeek** | https://chat.deepseek.com/ | ใช่ | `base` |
| `dola` | **Dola AI** | https://www.dola.com/ | ใช่ | `base` |
| `kimi` | **Kimi** | https://www.kimi.com/ | ใช่ | `base` |
| `zai` | **Z.ai / Zhipu GLM** | https://z.ai/ | ใช่ | `base` |
| `minimax` | **MiniMax** | https://www.minimax.io/ | ใช่ | `base` |

### 🌐 กลุ่มสายสากล (Global AI)
| Model ID | ชื่อแพลตฟอร์ม | URL | ต้องล็อกอิน | Adapter |
| --- | --- | --- | :---: | --- |
| `chatgpt` | **ChatGPT** | https://chatgpt.com/ | ใช่ | `base` |
| `gemini` | **Google Gemini** | https://gemini.google.com/ | ใช่ | `gemini` |
| `claude` | **Claude** | https://claude.ai/ | ใช่ | `base` |
| `grok` | **Grok** | https://grok.com/ | ใช่ | `base` |
| `mistral` | **Mistral Vibe / Le Chat** | https://chat.mistral.ai/ | ใช่ | `base` |
| `perplexity` | **Perplexity** | https://www.perplexity.ai/ | ไม่ | `base` |

> ลำดับ Auto-Fallback เริ่มต้น: `aipass → deepseek → qwen → kimi → gemini → duckai → chatgpt → claude → grok → mistral → perplexity → dola → zai → minimax → lmarena → huggingchat` (ปรับแก้ได้ใน `providers.json`)

---

## 🚀 เริ่มต้นใช้งานใน 3 นาที

### สิ่งที่ต้องมี
- Windows 10/11 (หรือ macOS/Linux ก็รันผ่าน Python ได้)
- Python **3.11+**

### ติดตั้ง (3 คำสั่งบน PowerShell)
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env
```

> หากโคลนบนเครื่องใหม่ที่มีสคริปต์แล้ว สามารถรันไฟล์ `start_setup.bat` และ `start_bridge.bat` ได้ทันที

---

## 📖 คู่มือการใช้งานฉบับสมบูรณ์

### ขั้นที่ 1 — ล็อกอินและบันทึก Session (`--setup`)
เปิดหน้าต่าง Chrome จริงขนาด `1280x800` เพื่อให้คุณล็อกอินและยืนยันตัวตนด้วยตนเอง (Session จะถูกเก็บใน `./browser_profile`)

```powershell
# เปิดกลุ่มหลักเริ่มต้น (aipass, deepseek, qwen, kimi, gemini, duckai)
.\.venv\Scripts\python.exe main.py --setup

# หรือเลือกเฉพาะเว็บที่ต้องการ
.\.venv\Scripts\python.exe main.py --setup aipass deepseek qwen

# หรือเปิดทุกเว็บที่เปิดใช้งานอยู่พร้อมกัน
.\.venv\Scripts\python.exe main.py --setup --all

# หรือดับเบิลคลิก Windows Batch
.\start_setup.bat aipass deepseek
```

> **สำคัญ:** หลังล็อกอินครบแล้ว ให้กลับมาที่หน้าต่าง Terminal แล้วกด **`Enter`** เพื่อให้ระบบปิดเบราว์เซอร์อย่างปลอดภัยและบันทึก Cookie ลงดิสก์ครบถ้วน

### ขั้นที่ 2 — เปิดใช้งาน API Bridge (`--run`)

```powershell
# โหมดเริ่มต้น: offscreen (ซ่อนหน้าต่างไว้นอกจอ, Viewport 1920x1080)
.\.venv\Scripts\python.exe main.py --run

# โหมด headless (--headless=new)
.\.venv\Scripts\python.exe main.py --run --headless

# โหมด visible (แสดงหน้าต่าง Chrome เพื่อดูการทำงาน/ดีบัก)
.\.venv\Scripts\python.exe main.py --run --visible

# เปลี่ยนพอร์ตชั่วคราว
.\.venv\Scripts\python.exe main.py --run --port 8080
```

#### เปิดแบบ Silent System Tray + WebView (แนะนำ ✨)

```powershell
# เปิดแบบไร้หน้าต่าง CMD + มีหน้าต่าง WebView + ย่อไป System Tray ได้
.\start_tray.bat

# หรือเริ่มแบบซ่อนลง System Tray ทันที
.\start_tray.bat --minimized

# หรือเปิดแบบมีหน้าต่าง Console ปกติ (สำหรับดู log สด / ดีบัก)
.\start_bridge.bat
```

**สีสถานะบน System Tray (มุมขวาล่าง):**
- 🔵 **สีน้ำเงิน** — พร้อมใช้งาน (`ready`)
- 🟢 **สีเขียว** — กำลังทำงาน / กำลังประมวลผลคำขอหรือล็อกอิน (`working`)
- 🔴 **สีแดง** — พบ Error หรือ Session หลุด / ต้องล็อกอินใหม่ (`error`)

**ระบบ Auto Re-Login (ไม่แว่บ Chrome เบื้องหลัง):**
- แนะนำตั้ง `BROWSER_MODE=headless` ใน `.env` เพื่อไม่ให้หน้าต่าง Chrome แว่บบน Taskbar
- หากเว็บใด Session หลุดหรือเจอหน้ายืนยันตัวตน ระบบจะเปลี่ยนไอคอนเป็น 🔴 สีแดง, แจ้งเตือนผ่าน System Tray + แถบแดงในหน้า WebView และสามารถเด้ง **Chrome ปกติ** ขึ้นมาให้ล็อกอินใหม่ได้ทันที (`AUTO_POPUP_LOGIN=true` หรือกดปุ่ม **🔐 เปิด Chrome ล็อกอินใหม่**)
- ปิดหน้าต่าง WebView (`X`) จะซ่อนลง System Tray — หากต้องการปิดโปรแกรมจริงให้คลิกขวาไอคอน → **ออกจากโปรแกรม (Quit)**
- Log ทั้งหมดถูกบันทึกไว้ที่ `logs/bridge.log`

### หน้าเว็บแชทในตัว (Built-in Web UI)
เมื่อเปิด `http://127.0.0.1:8000/` (หรือดับเบิลคลิก `open_web.bat`) จะมีหน้า Dashboard + Chat UI ครบในตัว ไม่ต้องลง Frontend เพิ่ม:
- แสดงสถานะเซิร์ฟเวอร์ โหมดเบราว์เซอร์ และจำนวนแท็บที่เปิดอยู่แบบสดจาก `/health`
- เลือก `auto` หรือแพลตฟอร์มทั้ง 16 เจ้าได้จากแถบด้านซ้าย พร้อมระบุ `submodel` เสริมได้
- แสดงป้ายว่าคำตอบจริงมาจาก Provider ใด เวลาที่ใช้ และกรณีที่เกิด Fallback

### ขั้นที่ 3 — ตรวจสอบรายชื่อ Provider และสถานะระบบ

```powershell
# แสดงตาราง Provider ทั้งหมด + ลำดับ fallback_order
.\.venv\Scripts\python.exe main.py --list

# ตรวจสุขภาพเซิร์ฟเวอร์และแท็บที่เปิดอยู่
curl http://127.0.0.1:8000/health

# ดูรายการโมเดลที่เปิดใช้งาน + auto
curl http://127.0.0.1:8000/v1/models
```

### ขั้นที่ 4 — อัปเดต CSS Selector เมื่อหน้าเว็บเปลี่ยน UI (`--inspect`)

```powershell
.\.venv\Scripts\python.exe main.py --inspect deepseek
```
ระบบจะแสดง Selector ปัจจุบันและเปิด **Playwright Inspector** ให้คุณกด **Pick locator** ชี้กล่องพิมพ์ ปุ่มส่ง และกล่องคำตอบ แล้วนำไปวางทับใน `providers.json` ได้ทันที

---

## 🔌 เชื่อมต่อกับเครื่องมือที่คุณใช้อยู่แล้ว

### Python (`openai` SDK)
```python
from openai import OpenAI

client = OpenAI(
    base_url="http://127.0.0.1:8000/v1",
    api_key="local",  # ใส่อะไรก็ได้ถ้าไม่ได้ตั้ง API_KEY ใน .env
)

# 1) โหมด Auto-Fallback (แนะนำ)
resp = client.chat.completions.create(
    model="auto",
    messages=[{"role": "user", "content": "สรุปข้อดีของ FastAPI เป็นภาษาไทย 3 ข้อ"}],
)
print(resp.choices[0].message.content)

# 2) ระบุ Provider หรือ Sub-model โดยตรง (รูปแบบ provider:submodel)
resp2 = client.chat.completions.create(
    model="aipass:typhoon-2",
    messages=[{"role": "user", "content": "สวัสดีครับ"}],
)
print(resp2.choices[0].message.content)

# 3) โหมด Streaming SSE
stream = client.chat.completions.create(
    model="duckai",
    messages=[{"role": "user", "content": "เขียน Haiku สั้นๆ เกี่ยวกับโค้ด"}],
    stream=True,
)
for chunk in stream:
    delta = chunk.choices[0].delta.content
    if delta:
        print(delta, end="", flush=True)
```

### Windows PowerShell (`Invoke-RestMethod`)
```powershell
$body = @{
  model = "auto"
  messages = @(@{ role = "user"; content = "สวัสดี ตอบสั้นๆ ว่า OK" })
} | ConvertTo-Json -Depth 4

Invoke-RestMethod -Uri "http://127.0.0.1:8000/v1/chat/completions" `
  -Method Post -ContentType "application/json" -Body $body
```

### `curl`
```bash
curl http://127.0.0.1:8000/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model":"auto","messages":[{"role":"user","content":"สวัสดีครับ"}]}'
```

### Plug-and-Play กับ AI Clients ยอดนิยม
ใช้ค่าเดียวกันได้กับ **Cursor**, **Cline**, **Roo Code**, **Continue**, **Open WebUI**, **n8n** และทุกแอปที่รองรับ OpenAI-Compatible Endpoint:

| Setting | Value |
| --- | --- |
| **API Base URL** | `http://127.0.0.1:8000/v1` |
| **API Key** | `local` *(หรือค่า `API_KEY` ที่คุณตั้งใน `.env`)* |
| **Model Name** | `auto` *(หรือ `aipass`, `deepseek`, `qwen`, `kimi`, `gemini`, `duckai`, ...)* |

### 🍒 ติดตั้งเข้า Cherry Studio ในคำสั่งเดียว
ปิด Cherry Studio ก่อน แล้วรัน:
```powershell
.\.venv\Scripts\python.exe configure_cherry.py
```
สคริปต์จะสำรองฐานข้อมูล (`cherrystudio.sqlite.pre-bridge.bak`) แล้วเพิ่ม Provider **Universal Free AI Web Bridge** พร้อมโมเดลครบทั้ง 17 รายการ (`auto` + 16 แพลตฟอร์ม) ให้อัตโนมัติ (รันซ้ำได้ทุกครั้งที่เพิ่มเว็บใหม่ใน `providers.json`)

---

## ⚙️ การตั้งค่า `.env`

| ตัวแปร | ค่าเริ่มต้น | คำอธิบาย |
| --- | --- | --- |
| `HOST` | `127.0.0.1` | IP ที่ผูกเซิร์ฟเวอร์ (แนะนำให้คง `127.0.0.1` เพื่อความปลอดภัย) |
| `PORT` | `8000` | พอร์ตของ API Server |
| `BROWSER_MODE` | `offscreen` | `offscreen` \| `headless` \| `visible` |
| `BROWSER_PROFILE_DIR` | `./browser_profile` | โฟลเดอร์เก็บ Session/Cookies แบบถาวร |
| `BROWSER_CHANNEL` | *(ว่าง)* | ว่าง = Playwright Chromium, หรือใส่ `chrome` เพื่อใช้ Google Chrome ในเครื่อง |
| `IDLE_TIMEOUT_SECONDS` | `600` | เวลาว่าง (วินาที) ก่อนปิดแท็บอัตโนมัติ (600 = 10 นาที) |
| `IDLE_CHECK_INTERVAL_SECONDS` | `30` | ความถี่ในการตรวจสอบแท็บที่ว่าง |
| `RESPONSE_TIMEOUT_SECONDS` | `120` | เวลารอคำตอบสูงสุดต่อ Request (วินาที) |
| `PROVIDERS_FILE` | `providers.json` | ไฟล์ตั้งค่า Provider |
| `API_KEY` | *(ว่าง)* | ถ้าใส่ค่า จะบังคับตรวจ `Authorization: Bearer <API_KEY>` |
| `LOG_LEVEL` | `INFO` | `DEBUG` \| `INFO` \| `WARNING` \| `ERROR` |

---

## 🧩 เพิ่มเว็บ AI ใหม่ด้วยตัวเอง

### วิธีที่ 1: กดเพิ่มผ่านหน้าเว็บ UI (ง่ายที่สุด ✨)
1. เปิดหน้า Dashboard ที่ `http://127.0.0.1:8000/` (หรือ **`Universal AI Web Bridge.lnk`**)
2. กดปุ่ม **`+ เพิ่มเว็บ AI ใหม่`**
3. กรอก `Model ID`, `ชื่อเว็บ`, `URL หน้าแชท` (เว้นช่อง CSS Selectors ว่างไว้ได้เลย ระบบจะใส่ค่าอัตโนมัติให้)
4. กด **บันทึกเว็บใหม่** — จะขึ้นในรายการทันทีโดยไม่ต้องรีสตาร์ทเซิร์ฟเวอร์ และสามารถกด **`จัดการเว็บทั้งหมด`** เพื่อเปิด/ปิดหรือลบได้

### วิธีที่ 2: เพิ่มผ่าน CLI (`--add-provider`)
```powershell
.\.venv\Scripts\python.exe main.py --add-provider
```
ระบบจะถามข้อมูลทีละข้อและถามต่อว่าต้องการเปิด Chrome เพื่อล็อกอินเว็บใหม่ทันทีหรือไม่

### วิธีที่ 3: เพิ่มผ่าน REST API (`POST /v1/providers`)
รองรับ `GET /v1/providers`, `POST /v1/providers`, `PATCH /v1/providers/{id}`, `DELETE /v1/providers/{id}` และ `POST /v1/providers/reload` (Hot-reload ทันที)

> **ล็อกอินทุกเว็บทีเดียว:** ดับเบิลคลิก **`start_setup_all.bat`** เพื่อเปิดทุกเว็บที่เปิดใช้งานอยู่ (16 เว็บเริ่มต้น + เว็บที่คุณเพิ่มใหม่) พร้อมกันใน Chrome หน้าเดียว · เมื่อเพิ่มเว็บใหม่แล้วให้ปิด Cherry Studio และรัน **`setup_cherry.bat`** เพื่อซิงก์โมเดลใหม่เข้าไปครับ

### วิธีที่ 4: แก้แค่ `providers.json` (ไม่แตะโค้ด)
```json
"my_ai": {
  "display_name": "My Free AI",
  "group": "other",
  "url": "https://my-free-ai.example/",
  "enabled": true,
  "requires_login": false,
  "adapter": "base",
  "input_selector": "textarea",
  "submit_selector": "button[type='submit']",
  "response_selector": ".assistant-message",
  "stop_button_selector": "button[aria-label='Stop']",
  "submit_key": "Enter",
  "stable_ms": 1500
}
```
เพิ่ม `"my_ai"` ลงใน `fallback_order` หากต้องการให้โหมด `auto` ลองใช้เว็บนี้ด้วย

### วิธีที่ 2: เขียน Custom Adapter Plugin (สำหรับ DOM ซับซ้อน)
สร้างไฟล์ `adapters/my_ai.py`:
```python
from .base import BaseWebAdapter

class MyAIAdapter(BaseWebAdapter):
    async def select_model(self, page, submodel):
        # เขียน logic กดเลือกโมเดลเฉพาะเว็บที่นี่
        pass
```
แล้วตั้ง `"adapter": "my_ai"` ใน `providers.json` — ระบบจะค้นหาและโหลดให้อัตโนมัติ

---

## 🧪 การทดสอบ

```powershell
# ทดสอบ Unit & Integration Tests แบบ Offline (ไม่เปิดเว็บจริง)
.\.venv\Scripts\python.exe -m pytest -v test_bridge.py

# ทดสอบยิงจริงไปยังเซิร์ฟเวอร์ที่รันอยู่
.\.venv\Scripts\python.exe test_bridge.py --live --model duckai --prompt "Reply with OK"
```

---

## ❓ คำถามที่พบบ่อย / การแก้ปัญหา (FAQ)

- **Google Sign-In ขึ้น "This browser or app may not be secure" / "Couldn't sign you in"?**
  Google บล็อกการล็อกอินจากเบราว์เซอร์ที่รันภายใต้ Automation (Playwright) ดังนั้นโหมด `--setup` (`start_setup.bat`) จึงถูกออกแบบให้เปิด **Google Chrome ปกติของเครื่อง** พร้อม `--user-data-dir=./browser_profile` โดยตรงเพื่อให้ล็อกอิน Google / Gemini / AiPASS ได้ตามปกติ — เมื่อล็อกอินเสร็จแล้วให้ **ปิดหน้าต่าง Chrome ของ Setup ให้หมด** เพื่อให้ Cookie ถูกบันทึกลงดิสก์ครบถ้วนก่อนเปิด `start_bridge.bat`
- **เปิด `--setup` กับ `--run` พร้อมกันได้ไหม?**
  ไม่ได้ครับ เพราะ Chromium ล็อกโฟลเดอร์ `browser_profile/` ให้ใช้ได้ทีละโปรเซส — ให้ปิด `--run` ก่อนรัน `--setup` เมื่อบันทึก Session เสร็จแล้วค่อยเปิด `--run` ใหม่
- **เจอหน้า CAPTCHA / Verify you are human ทำอย่างไร?**
  โปรเจกต์นี้ **ไม่มีระบบแก้หรือข้าม CAPTCHA อัตโนมัติ** — ในโหมด `auto` ระบบจะข้ามไปใช้ Provider ถัดไปทันที หรือหากต้องการใช้งานเว็บนั้นให้รัน `python main.py --setup <provider>` แล้วล็อกอิน/ยืนยันตัวตนด้วยตนเอง
- **เว็บใดเว็บหนึ่งตอบช้าหรือหาช่องพิมพ์ไม่เจอ (`selector_not_found`)?**
  หน้าเว็บอาจอัปเดต UI ให้รัน `python main.py --inspect <provider>` เพื่อเก็บ Selector ใหม่แล้วอัปเดตใน `providers.json`
- **โหมด `offscreen` ต่างจาก `headless` อย่างไร?**
  `offscreen` เปิดหน้าต่าง Chrome จริงไว้นอกจอ (`-32000,-32000`) ทำให้การเรนเดอร์และ Session ใกล้เคียงการใช้งานจริงมากที่สุด ส่วน `headless` (`--headless=new`) ใช้ทรัพยากรน้อยลงในกรณีที่ไม่ต้องมีหน้าต่างจริง

---

## 🔐 ความปลอดภัย & ข้อจำกัดความรับผิดชอบ

- **Local-only by default**: Bind เฉพาะ `127.0.0.1` ไม่เปิดออกอินเทอร์เน็ตโดยอัตโนมัติ
- **ห้ามแชร์ `browser_profile/` หรือ `.env`**: ทั้งคู่ถูกใส่ไว้ใน `.gitignore` แล้วเพราะมี Cookie/Session และ Token ส่วนตัว
- **การใช้งานตามข้อกำหนดแพลตฟอร์ม**: โปรเจกต์นี้จัดทำขึ้นเพื่อการทดลองและใช้งานส่วนตัวบนเครื่องตนเอง ผู้ใช้ควรปฏิบัติตามข้อกำหนดการใช้งาน (Terms of Service) ของแต่ละแพลตฟอร์มและหลีกเลี่ยงการส่งคำขอถี่เกินไป

---

## 📄 License

เผยแพร่ภายใต้สัญญาอนุญาต [MIT License](LICENSE)
