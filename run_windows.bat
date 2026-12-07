@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "PROJECT_ROOT=%CD%"
set "PYTHONPATH=%PROJECT_ROOT%"
title 1688AI Startup Check

echo [1/6] Checking Python...
where py >nul 2>nul
if errorlevel 1 (
  echo ERROR: Python Launcher not found. Install Python 3.11+ and enable the Python Launcher.
  echo Download: https://www.python.org/downloads/windows/
  pause
  exit /b 1
)
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,11) else 1)"
if errorlevel 1 (
  echo ERROR: Python 3.11 or newer is required.
  py -0p
  pause
  exit /b 1
)

echo [2/6] Creating or checking virtual environment...
if not exist ".venv\Scripts\python.exe" py -3 -m venv .venv
if errorlevel 1 goto :fail
set "PYTHON=%PROJECT_ROOT%\.venv\Scripts\python.exe"
if not exist "%PYTHON%" goto :fail

echo [3/6] Checking Python dependencies and project imports...
"%PYTHON%" -c "import flask, playwright, openpyxl; import server.app" >nul 2>nul
if errorlevel 1 (
  echo Installing or repairing dependencies...
  "%PYTHON%" -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
  "%PYTHON%" -c "import flask, playwright, openpyxl; import server.app"
  if errorlevel 1 goto :fail
) else (
  echo Dependencies and server imports are ready.
)

echo [4/6] Checking Playwright Chromium...
for /f "delims=" %%P in ('"%PYTHON%" -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); print(p.chromium.executable_path); p.stop()"') do set "CHROMIUM_EXE=%%P"
if not defined CHROMIUM_EXE goto :fail
if not exist "%CHROMIUM_EXE%" (
  echo Installing Chromium for Playwright...
  "%PYTHON%" -m playwright install chromium
  if errorlevel 1 goto :fail
) else (
  echo Chromium is already installed; skipping download.
)

if not exist data mkdir data
if errorlevel 1 goto :fail

echo [5/6] Checking local service port 8765...
powershell -NoProfile -Command "$c=New-Object Net.Sockets.TcpClient; try {$c.Connect('127.0.0.1',8765); exit 0} catch {exit 1} finally {$c.Dispose()}"
if not errorlevel 1 (
  powershell -NoProfile -Command "try {$r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 3 http://127.0.0.1:8765/api/health; $d=$r.Content|ConvertFrom-Json; if($r.StatusCode -eq 200 -and $d.appVersion -eq '1.9-dev'){exit 0}} catch {}; exit 1"
  if not errorlevel 1 (
    echo An 1688AI service is already running at http://127.0.0.1:8765
    start "" http://127.0.0.1:8765
    exit /b 0
  )
  echo ERROR: Port 8765 is occupied by another program.
  echo Close that program or change PORT in your environment before starting 1688AI.
  pause
  exit /b 2
)

echo [6/6] Starting local service...
echo Project root: %PROJECT_ROOT%
echo Python: %PYTHON%
rem Explicitly set both the child working directory and Python module search path.
start "1688AI Server - keep this window open" /D "%PROJECT_ROOT%" cmd.exe /d /k ""%PYTHON%" -u -m server.app"
set "READY=0"
for /l %%I in (1,1,25) do (
  powershell -NoProfile -Command "try {$r=Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 http://127.0.0.1:8765/api/health; $d=$r.Content|ConvertFrom-Json; if($r.StatusCode -eq 200 -and $d.appVersion -eq '1.9-dev'){exit 0}} catch {}; exit 1"
  if not errorlevel 1 set "READY=1"
  if "!READY!"=="1" goto :ready
  timeout /t 1 /nobreak >nul
)
echo ERROR: Service did not become ready within 25 seconds.
echo Check the separate 1688AI Server window for the Python error.
echo Confirm that .venv, server\app.py and requirements.txt are present.
pause
exit /b 3

:ready
echo 1688AI is ready: http://127.0.0.1:8765
start "" http://127.0.0.1:8765
echo Keep the 1688AI Server window open while using the application.
exit /b 0

:fail
echo ERROR: Startup preparation failed. Read the error above.
pause
exit /b 1
