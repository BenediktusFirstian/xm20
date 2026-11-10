@echo off
title XM20 viewer
cd /d "%~dp0.."
echo Live EEG, brainwave bands and predicted state. Close the window to stop. Options: --sim  --log  --seconds N
echo.
python xm20.py viewer %*
echo.
pause
