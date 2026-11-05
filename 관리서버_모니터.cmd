@echo off
chcp 65001 >nul
title Server AllDay - Operator Monitor
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
"%~dp0.local\windows-dev\python\Scripts\python.exe" -B "%~dp0tools\windows\operator_monitor.py" %*
if errorlevel 1 pause
