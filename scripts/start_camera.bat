@echo off
rem ============================================================
rem SMART CLASSROOM - start the dashboard with the REAL camera
rem Double-click this file. Keep this window open while you use
rem the dashboard; close it to stop the server.
rem ============================================================
title Smart Classroom server (CAMERA) - close this window to stop
cd /d "%~dp0.."

rem Loading the AI model takes a bit longer, so open the browser after 15 seconds
start "" /b cmd /c "timeout /t 15 >nul && start http://localhost:5000"

venv\Scripts\python.exe app.py

echo.
echo The server has stopped. Read any error message above.
pause
