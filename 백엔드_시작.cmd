@echo off
chcp 65001 >nul
setlocal
title Server AllDay - Start Backend
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
echo 메인 DB와 백엔드를 실행합니다.
if not exist ".local\windows-dev\python\Scripts\python.exe" goto missing
".local\windows-dev\python\Scripts\python.exe" -B "tools\windows\main.py" start-backend
set "alldayExitCode=%errorlevel%"
if not "%alldayExitCode%"=="0" goto failed
echo.
echo 실행 완료. 백엔드 상태: http://127.0.0.1:18082/health
goto done
:missing
echo [오류] 실행 환경이 없습니다. tools\windows\setup_tools.py 설치 절차를 확인하세요.
set "alldayExitCode=1"
goto done
:failed
echo.
echo [오류] 백엔드 실행 실패. 위 오류와 .local\windows-main\backend.log를 확인하세요.
:done
echo 이 창을 닫아도 실행된 서버는 계속 동작합니다.
if /i not "%~1"=="--no-pause" pause
exit /b %alldayExitCode%
