@echo off
title XM20 focus collect1
cd /d "%~dp0.."
echo collect1: type your name, then 3 runs of 6 min of one letter task, with a break between runs (about 22 min).
echo Press SPACE for every letter except X. Now and then a question asks where your attention was just before.
echo Trains the same focus model as collect. Options: --runs 2  --practice  --sim
echo.
python xm20.py collect1 %*
echo.
pause
