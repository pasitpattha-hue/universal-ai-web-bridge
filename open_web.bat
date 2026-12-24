@echo off
setlocal
cd /d "%~dp0"

set "EXE=%~dp0target\release\universal-ai-web-bridge-tray.exe"
if not exist "%EXE%" (
    echo [ERROR] Release binary not found: %EXE%
    echo Run: cargo build --release
    pause
    exit /b 1
)

start "" "%EXE%" %*
exit /b 0
