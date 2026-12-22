@echo off
rem Double-click to start DocLens. Keep this window open while you use it.
title DocLens
cd /d "%~dp0"
echo Starting DocLens. The page opens by itself in a few seconds.
".venv\Scripts\python.exe" -m doclens.api --open
echo.
echo DocLens has stopped. You can close this window.
pause
