@echo off
title XM20 baseline
cd /d "%~dp0.."
echo Baseline: contact check, 20 s eyes open, 20 s eyes closed (about 1 min).
echo Band on bare forehead skin, phone app closed, no other XM20 app running.
echo.
python xm20.py baseline %*
echo.
pause
