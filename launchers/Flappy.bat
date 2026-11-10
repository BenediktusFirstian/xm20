@echo off
title XM20 flappy
cd /d "%~dp0.."
echo Clench your jaw to flap. Space works too, +/- sensitivity, B blink-flap, R restart, Esc quit.
echo.
python xm20.py flappy %*
echo.
pause
