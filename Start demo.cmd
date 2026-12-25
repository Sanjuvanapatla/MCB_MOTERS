@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Preparing an isolated Python 3.13 environment...
  py -3.13 -m venv .venv
  if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -c "import fastapi, uvicorn, PIL, argon2, cryptography, cv2, numpy, tzdata" >nul 2>&1
if errorlevel 1 (
  ".venv\Scripts\python.exe" -m pip install --only-binary=:all: -r requirements.txt
  if errorlevel 1 goto :failed
)
".venv\Scripts\python.exe" -m shiftpin.models
if errorlevel 1 goto :failed
if /i "%~1"=="--laptop" (
  ".venv\Scripts\python.exe" laptop.py --open
  if errorlevel 1 goto :failed
  exit /b 0
)
".venv\Scripts\python.exe" -c "import json,urllib.request; print(json.load(urllib.request.urlopen('http://127.0.0.1:8765/api/state',timeout=2))['mode'])" 2>nul | findstr /x demo >nul
if not errorlevel 1 (
  start "" "http://127.0.0.1:8765"
  exit /b 0
)
echo Keep this window open. Press Ctrl+C to stop the local demo.
".venv\Scripts\python.exe" manage.py serve --mode demo --open
if errorlevel 1 goto :failed
exit /b 0
:failed
echo ShiftPin could not start. Check the message above and the setup guide in README.md.
pause
exit /b 1
