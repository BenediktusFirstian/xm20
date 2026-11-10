@echo off
title XM20 focus
cd /d "%~dp0.."
echo Live focus level for the current user. Options: --user NAME  --sim
echo.
python xm20.py focus %*
echo.
pause
