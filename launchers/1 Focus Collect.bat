@echo off
title XM20 focus collect
cd /d "%~dp0.."
echo Calibration: type your name, then 4 + 4 focus / relax blocks of 30 s, then your focus model is trained (about 5 min).
echo Eyes on the dot throughout. Options: --blocks 8  --block-s 45  --task letters (or typing, subtract)  --sim
echo.
python xm20.py collect %*
echo.
pause
