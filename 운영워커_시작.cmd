@echo off
chcp 65001 >nul
setlocal
title Server AllDay - Production Workers
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
if not exist ".local\windows-dev\python\Scripts\python.exe" goto missing
".local\windows-dev\python\Scripts\python.exe" -u -B "tools\windows\production_workers.py" %*
set "alldayExitCode=%errorlevel%"
if /i "%~1"=="--once" exit /b %alldayExitCode%
if not "%alldayExitCode%"=="0" pause
exit /b %alldayExitCode%
:missing
echo [오류] BE 폴더의 .local\windows-dev\python 실행 환경이 필요합니다.
pause
exit /b 1
