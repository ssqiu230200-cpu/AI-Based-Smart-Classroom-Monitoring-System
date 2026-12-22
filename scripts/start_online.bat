@echo off
rem ============================================================
rem SMART CLASSROOM - put the dashboard ONLINE (secure https link)
rem Needs: ONLINE_MODE = True in config.py, no default passwords,
rem        cloudflared installed (winget install Cloudflare.cloudflared).
rem Shows a link + QR code. The link is new every time.
rem Close this window to go offline (stops the tunnel and the dashboard).
rem The camera video never goes online - only numbers and charts.
rem ============================================================
title Smart Classroom ONLINE - close this window to go offline
cd /d "%~dp0.."

venv\Scripts\python.exe tools\dashboard\start_online.py

echo.
pause
