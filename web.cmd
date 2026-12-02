@echo off
chcp 65001 >nul
title DeepSeek Harness — boot
cd /d "%~dp0"

set "PYTHONIOENCODING=utf-8"
set "PY=python"
where python >nul 2>nul
if errorlevel 1 set "PY=C:\Users\Arash\AppData\Local\Programs\Python\Python310\python.exe"

rem port: optional first argument, default 3080
set "PORT=%~1"
if "%PORT%"=="" set "PORT=3080"

echo ==========================================================
echo   Boot: Ollama + supervisor watchers + browser UI
echo   port: %PORT%
echo   keep this window open; closing it stops everything
echo ==========================================================
echo.

"%PY%" -u -m supervisor boot --port %PORT%
echo.
echo [boot finished]
pause
