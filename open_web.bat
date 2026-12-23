@echo off
setlocal
cd /d "%~dp0"

set "BRIDGE_URL=http://127.0.0.1:8000/"
set "HEALTH_URL=http://127.0.0.1:8000/health"

if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found. Please create it and install requirements.txt first.
    pause
    exit /b 1
)

powershell -NoProfile -Command "try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if errorlevel 1 (
    echo Starting Universal Free AI Web Bridge in background...
    start "Universal Free AI Web Bridge" /min cmd /c "%~dp0start_bridge.bat"
    powershell -NoProfile -Command "$deadline = (Get-Date).AddSeconds(30); while ((Get-Date) -lt $deadline) { try { $r = Invoke-WebRequest -UseBasicParsing -Uri '%HEALTH_URL%' -TimeoutSec 2; if ($r.StatusCode -eq 200) { exit 0 } } catch {}; Start-Sleep -Milliseconds 500 }; exit 1" >nul 2>&1
)

start "" "%BRIDGE_URL%"
exit /b 0
