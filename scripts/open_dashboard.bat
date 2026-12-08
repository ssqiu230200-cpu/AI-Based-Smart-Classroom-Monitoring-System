@echo off
rem ============================================================
rem SMART CLASSROOM - open the dashboard (works without Wi-Fi)
rem Double-click this file (or the "Smart Classroom" icon on the Desktop).
rem  - If the dashboard is already running: it just opens it in the browser.
rem  - If not: it starts the server in its own small window, WAITS until the
rem    AI model is loaded (about 1 minute), and only then opens the browser
rem    -> no more "ERR_CONNECTION_REFUSED".
rem localhost (= 127.0.0.1) = this laptop, so no internet or Wi-Fi is needed. The same address as the portable
rem edition, so the browser's saved password fills in on both.
rem ============================================================
title Smart Classroom - opening the dashboard
cd /d "%~dp0.."
set URL=http://localhost:5000

rem 1) Already running? -> just open it
curl -s -o nul --max-time 3 %URL%/login && goto open

rem 2) Start the server in its own minimized window (keep that window open while you work)
echo Starting the Smart Classroom dashboard...
echo Loading the AI model takes about 1 minute on this laptop. Please wait.
start "Smart Classroom server - close this window to stop" /min cmd /k "venv\Scripts\python.exe app.py"

rem 3) Wait until the server answers (check every second - opens up to 2 s sooner - at most 3 minutes)
set /a tries=0
:wait
timeout /t 1 /nobreak >nul
curl -s -o nul --max-time 3 %URL%/login && goto open
set /a tries+=1
if %tries% lss 180 goto wait
echo.
echo The dashboard did not start. Open the window "Smart Classroom server" on the taskbar
echo and read the error message there.
pause
exit /b 1

:open
start "" %URL%
exit /b 0
