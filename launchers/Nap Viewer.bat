@echo off
title XM20 nap viewer
cd /d "%~dp0.."
echo Nap viewer: the band's signal as it comes in, and what the ezscore-f sleep scorer says about it.
echo No ticks, no alarm, nothing saved. The scorer takes about a minute to load. Esc closes. Options: --sim
echo.
python xm20.py nap_viewer %*
echo.
pause
