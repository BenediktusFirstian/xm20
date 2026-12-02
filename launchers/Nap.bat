@echo off
title XM20 nap recorder
cd /d "%~dp0.."
echo Nap recorder: a quiet tick every 20 to 30 s, press any key when you hear it. Alarm after 25 minutes.
echo Afterwards it shows the recorded signal. To look at saved naps only: Nap.bat --show
echo Recording needs the band. Options: --minutes 40  --user NAME  --live  --show
echo.
python xm20.py nap %*
