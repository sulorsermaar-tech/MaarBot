@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
echo [1/3] Looking for Python...
set "PYEXE="

rem 1) try commands on PATH
py -3 --version >nul 2>nul && set "PYEXE=py -3"
if not defined PYEXE python --version >nul 2>nul && set "PYEXE=python"

rem 2) try common install folders
if not defined PYEXE (
  for /d %%D in ("%LOCALAPPDATA%\Programs\Python\Python3*" "%ProgramFiles%\Python3*" "%LOCALAPPDATA%\Python\pythoncore-3*" "C:\Python3*") do (
    if exist "%%~D\python.exe" set "PYEXE="%%~D\python.exe""
  )
)
if not defined PYEXE if exist "%LOCALAPPDATA%\Python\bin\python.exe" set "PYEXE="%LOCALAPPDATA%\Python\bin\python.exe""

if not defined PYEXE (
  echo.
  echo ERROR: Python not found.
  echo  - Restart the PC once after installing Python, then run install.bat again.
  echo  - If it still fails: run the Python installer again, choose "Modify" or reinstall,
  echo    and tick "Add python.exe to PATH".
  echo.
  pause
  exit /b 1
)
echo Using: !PYEXE!
!PYEXE! --version
echo [2/3] Creating virtual environment...
!PYEXE! -m venv .venv
if not exist .venv\Scripts\python.exe (
  echo ERROR: could not create .venv
  pause
  exit /b 1
)
echo [3/3] Installing libraries (1-3 minutes)...
.venv\Scripts\python -m pip install --upgrade pip
.venv\Scripts\python -m pip install -r requirements.txt
if errorlevel 1 (
  echo ERROR: library install failed. Check your internet and run install.bat again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env
if not exist config.yaml copy config.example.yaml config.yaml
echo.
echo DONE! Edit .env and config.yaml, then double-click run.bat
pause
