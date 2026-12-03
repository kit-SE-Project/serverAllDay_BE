@echo off
chcp 65001 >nul
setlocal
title Server AllDay - Worker Connection and Rental Recovery
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
".local\windows-dev\python\Scripts\python.exe" -u -B "tools\windows\source_recovery.py" %*
set "alldayExitCode=%errorlevel%"
if /i "%~1"=="--check" exit /b %alldayExitCode%
echo.
pause
exit /b %alldayExitCode%
