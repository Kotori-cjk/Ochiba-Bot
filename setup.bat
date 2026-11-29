@echo off
setlocal
chcp 65001 > nul
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
set "RC=%errorlevel%"
set "ARGS=%*"
if defined ARGS (
    echo %ARGS% | findstr /I /C:"--non-interactive" /C:"-NonInteractive" > nul
    if errorlevel 1 pause
) else (
    pause
)
exit /b %RC%
