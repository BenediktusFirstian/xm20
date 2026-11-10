@echo off
title XM20 adapt
cd /d "%~dp0.."
echo Adaptive focus environment (dry run: prints the screen / sound changes it would make).
echo Uses your focus model, else your baseline. Options: --user NAME  --sim  --simulate-score  --seconds N
echo.
python xm20.py adapt %*
echo.
pause
