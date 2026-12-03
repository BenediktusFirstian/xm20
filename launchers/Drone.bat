@echo off
title XM20 focus drone
cd /d "%~dp0.."
echo Watch your focus as a drone's height, with the last minute as a trail. Type a name (empty = shared 'user'), U change person, M change the model that flies it, K keyboard demo, P pause, Esc quit.
echo.
python xm20.py drone %*
echo.
pause
