@echo off
title XM20 switch
cd /d "%~dp0.."
echo Hold a jaw clench about a second, then let go: Ctrl+Tab. Start Hub first to run it beside another app.
echo.
python xm20.py switch %*
echo.
pause
