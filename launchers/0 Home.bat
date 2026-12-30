@echo off
title XM20
cd /d "%~dp0.."
echo The XM20 home window: holds the band and starts every app. Closing it closes the apps it started.
echo Options: --sim (no band, made-up signal)
echo.
python xm20app.py %*
echo.
pause
