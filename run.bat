@echo off
cd /d "%~dp0"
set PYTHONUTF8=1
title Maar AI Admin
if not exist .venv\Scripts\python.exe (
  echo Bot is not installed yet. Run install.bat first.
  pause
  exit /b 1
)
echo Checking libraries...
.venv\Scripts\python -m pip install -q --disable-pip-version-check -r requirements.txt
:loop
.venv\Scripts\python -m bot
echo Bot stopped. Restarting in 10 seconds (Ctrl+C to quit)...
timeout /t 10
goto loop
