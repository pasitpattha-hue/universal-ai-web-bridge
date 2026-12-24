@echo off
setlocal
cd /d "%~dp0"

set "EXE=%~dp0target\release\universal-ai-web-bridge.exe"
if not exist "%EXE%" (
    echo [ERROR] Release binary not found: %EXE%
    echo Run: cargo build --release
    pause
    exit /b 1
)

"%EXE%" --setup --all
pause
