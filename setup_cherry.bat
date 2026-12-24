@echo off
setlocal
cd /d "%~dp0"

python configure_cherry.py %*
pause
