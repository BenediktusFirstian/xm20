@echo off
title XM20 focus
cd /d "%~dp0.."
echo Live focus level. Asks for your name, then uses your focus model, else the shared one, else the band's attention score. Options: --user NAME  --sim
echo.
python xm20.py focus %*
echo.
pause
