@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\pythonw.exe" (
    echo [ERROR] .venv\Scripts\pythonw.exe not found.
    pause
    exit /b 1
)

start "" ".venv\Scripts\pythonw.exe" "tray_app.py" %*
exit /b 0
