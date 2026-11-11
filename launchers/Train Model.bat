@echo off
title XM20 train focus model
cd /d "%~dp0.."
echo Retrains the current user's focus model from all saved sessions and prints the report.
echo.
python xm20.py train %*
echo.
pause
