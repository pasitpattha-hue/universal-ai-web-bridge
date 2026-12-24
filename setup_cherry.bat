@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Please create it and install requirements.txt first.
    pause
    exit /b 1
)

".venv\Scripts\python.exe" configure_cherry.py %*
pause
