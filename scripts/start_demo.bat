@echo off
rem ============================================================
rem SMART CLASSROOM - start the dashboard in DEMO mode
rem Double-click this file. Keep this window open while you use
rem the dashboard; close it to stop the server.
rem Demo works only when config.py has DEMO_MODE = True (it is off: real data only).
rem ============================================================
title Smart Classroom server (DEMO) - close this window to stop
cd /d "%~dp0.."

rem Open the browser after 6 seconds (the server needs a moment to start)
start "" /b cmd /c "timeout /t 6 >nul && start http://localhost:5000"

venv\Scripts\python.exe app.py --demo

echo.
echo The server has stopped. Read any error message above.
pause
