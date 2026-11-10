@echo off
title XM20 focus drone
cd /d "%~dp0.."
echo Focus to climb, relax to sink. Type your name, Enter take off, 1/2/3 difficulty, U change pilot, K keyboard demo, P pause, Esc quit.
echo.
python xm20.py drone %*
echo.
pause
