@echo off
rem Starts Time 'Til Impact with the Python in this folder. Options are passed on, e.g. --demo
title Time 'Til Impact
"%~dp0runtime\python.exe" -E -s -P -B "%~dp0start.py" %*
if errorlevel 1 pause
