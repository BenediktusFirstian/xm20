@echo off
title XM20 focus collect
cd /d "%~dp0.."
echo Focus / relax data: 2 + 2 blocks of 30 s, then the focus model is trained (about 2.5 min).
echo Eyes on the dot throughout. Options: --blocks 4  --block-s 45  --task letters (or typing, subtract)  --sim
echo.
python xm20.py collect %*
echo.
pause
