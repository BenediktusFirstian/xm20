@echo off
title XM20 hub
cd /d "%~dp0.."
echo Shares the band with every XM20 app. Leave this window open; Ctrl+C stops it.
echo.
python xm20.py hub %*
echo.
pause
