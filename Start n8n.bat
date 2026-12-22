@echo off
rem Double-click to start n8n. It checks the inbox folder every 5 minutes and sends the emails.
title n8n for DocLens
cd /d "%~dp0"
echo Starting n8n. When it is ready, open http://127.0.0.1:5678 in your browser.
powershell -NoProfile -ExecutionPolicy Bypass -File "n8n\start.ps1"
echo.
echo n8n has stopped. You can close this window.
pause
