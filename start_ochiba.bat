@echo off
setlocal
chcp 65001 > nul
cd /d "%~dp0"

set "OCHIBA_PYTHON="
if defined OCHIBA_PYTHON_DIR if exist "%OCHIBA_PYTHON_DIR%\python.exe" set "OCHIBA_PYTHON=%OCHIBA_PYTHON_DIR%\python.exe"
if not defined OCHIBA_PYTHON if exist "%~dp0.venv\Scripts\python.exe" set "OCHIBA_PYTHON=%~dp0.venv\Scripts\python.exe"
if not defined OCHIBA_PYTHON if exist "%~dp0..\envs\spica\python.exe" set "OCHIBA_PYTHON=%~dp0..\envs\spica\python.exe"
if not defined OCHIBA_PYTHON where python.exe >nul 2>nul && set "OCHIBA_PYTHON=python.exe"

if not defined OCHIBA_PYTHON (
    echo 未找到可用 Python 环境，请先运行 setup.bat 完成部署。
    exit /b 1
)
"%OCHIBA_PYTHON%" -B -X utf8 "%~dp0ochiba.py" %*
exit /b %errorlevel%
