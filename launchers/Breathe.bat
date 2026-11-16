@echo off
title XM20 breathing break
cd /d "%~dp0.."
echo A paced breathing break: breathe in as the dot grows, out as it shrinks. Six breaths a minute, 4 minutes.
echo No band needed. Options: --minutes 3  --rate 5.5
echo.
python xm20.py breathe %*
