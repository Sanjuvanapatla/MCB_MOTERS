@echo off
setlocal
cd /d "%~dp0"
where adb.exe >nul 2>&1
if errorlevel 1 (
  echo Install Android SDK Platform Tools and add adb.exe to PATH first.
  pause
  exit /b 1
)
echo Optional browser demo for an isolated development phone only.
echo Production attendance requires a managed phone with debugging restricted.
echo Start the desktop demo first. Connect one trusted Android test phone with USB debugging enabled.
echo This forwards localhost port 8765 from that phone to this computer until you stop the test.
pause
adb.exe -d reverse --no-rebind tcp:8765 tcp:8765
if errorlevel 1 (
  echo Check that exactly one Android phone is connected and authorized.
  pause
  exit /b 1
)
echo Open http://127.0.0.1:8765 in Chrome on the phone.
echo Press a key here when testing is finished to remove the forwarding rule.
pause
adb.exe -d reverse --remove tcp:8765
echo When finished, disable USB debugging on your phone.
pause
