@echo off
title XM20 adapt
cd /d "%~dp0.."
echo Adaptive focus environment: screen warmth and a soundscape follow sustained focus. Pause / Quit in the small window.
echo Uses your focus model, else the shared one, else the band's attention score. Options: --user NAME  --sim  --no-sound  --no-screen  --dry-run  --demo  --reset-screen  --simulate-score  --seconds N
echo.
python xm20.py adapt %*
echo.
pause
