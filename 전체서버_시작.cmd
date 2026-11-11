@echo off
chcp 65001 >nul
setlocal
title Server AllDay - Start All Servers
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
set PYTHONDONTWRITEBYTECODE=1
echo 메인 DB, 백엔드, 관리 서버, 프론트를 순서대로 실행합니다.
if not exist ".local\windows-dev\python\Scripts\python.exe" goto missing
".local\windows-dev\python\Scripts\python.exe" -B "tools\windows\main.py" start
set "alldayExitCode=%errorlevel%"
if not "%alldayExitCode%"=="0" goto failed
echo.
echo 실행 완료. 화면: http://127.0.0.1:3000/
goto done
:missing
echo [오류] 실행 환경이 없습니다. tools\windows\setup_tools.py 설치 절차를 확인하세요.
set "alldayExitCode=1"
goto done
:failed
echo.
echo [오류] 서버 실행 실패. 위 오류와 .local\windows-main 폴더의 로그를 확인하세요.
:done
echo 이 창을 닫아도 실행된 서버는 계속 동작합니다.
if /i not "%~1"=="--no-pause" pause
exit /b %alldayExitCode%
