@echo off
title XM20 viewer
cd /d "%~dp0.."
echo All-in-one dashboard. Close the window to stop. Options: --sim  --no-log  --seconds N
echo.
python xm20.py viewer %*
echo.
pause
