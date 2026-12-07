@echo off
chcp 65001 >nul
title Ollama Activity Panel
cd /d "%~dp0"
set "PYTHONIOENCODING=utf-8"
set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=C:\Users\Arash\AppData\Local\Programs\Python\Python310\python.exe"

set "PORT=%~1"
if "%PORT%"=="" set "PORT=8771"

echo ==========================================================
echo   پنل زندهٔ فعالیت اولاما  —  http://127.0.0.1:%PORT%/
echo   این پنجره را باز نگه دار؛ بستنش پنل را متوقف می‌کند
echo ==========================================================
echo.
"%PY%" -u -m supervisor panel --port %PORT%
pause
