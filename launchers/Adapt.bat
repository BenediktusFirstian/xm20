@echo off
title XM20 adapt
cd /d "%~dp0.."
echo Adaptive focus environment: plays a soundscape that changes with sustained focus (screen: dry run for now).
echo Uses your focus model, else your baseline. Options: --user NAME  --sim  --no-sound  --dry-run  --sound-test  --simulate-score  --seconds N
echo.
python xm20.py adapt %*
echo.
pause
