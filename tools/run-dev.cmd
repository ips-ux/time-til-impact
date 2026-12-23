@echo off
rem Runs the mod from this source tree with the repo's own .venv (see README, "Run from source").
rem Arguments are passed on, e.g.  run-dev.cmd --demo   or   run-dev.cmd --demo crash --mute
cd /d "%~dp0.."
set PYTHONHOME=
set PYTHONPATH=src
title Time 'Til Impact
".venv\Scripts\python.exe" -m time_til_impact %*
if errorlevel 1 pause
