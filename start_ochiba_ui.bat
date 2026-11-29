@echo off
setlocal EnableExtensions
chcp 65001 > nul
cd /d "%~dp0"

:resolve_env
set "OCHIBA_PY_CLI="
set "OCHIBA_PY_GUI="
if defined OCHIBA_PYTHON_DIR if exist "%OCHIBA_PYTHON_DIR%\python.exe" (
    set "OCHIBA_PY_CLI=%OCHIBA_PYTHON_DIR%\python.exe"
    if exist "%OCHIBA_PYTHON_DIR%\pythonw.exe" set "OCHIBA_PY_GUI=%OCHIBA_PYTHON_DIR%\pythonw.exe"
)
if not defined OCHIBA_PY_CLI if exist "%~dp0.venv\Scripts\python.exe" (
    set "OCHIBA_PY_CLI=%~dp0.venv\Scripts\python.exe"
    if exist "%~dp0.venv\Scripts\pythonw.exe" set "OCHIBA_PY_GUI=%~dp0.venv\Scripts\pythonw.exe"
)
if not defined OCHIBA_PY_CLI if exist "%~dp0..\envs\spica\python.exe" (
    set "OCHIBA_PY_CLI=%~dp0..\envs\spica\python.exe"
    if exist "%~dp0..\envs\spica\pythonw.exe" set "OCHIBA_PY_GUI=%~dp0..\envs\spica\pythonw.exe"
)
if not defined OCHIBA_PY_CLI (
    where python.exe >nul 2>nul && set "OCHIBA_PY_CLI=python.exe"
    where pythonw.exe >nul 2>nul && set "OCHIBA_PY_GUI=pythonw.exe"
)

set "NEED_SETUP="
set "SPICA_CANDIDATE=%~dp0..\Spica\spica"
if defined OCHIBA_SPICA_ROOT set "SPICA_CANDIDATE=%OCHIBA_SPICA_ROOT%\spica"
if not exist "%SPICA_CANDIDATE%" (
    echo [提示] 未找到 Spica 运行时目录。
    set "NEED_SETUP=1"
)
if not defined OCHIBA_PY_CLI (
    echo [提示] 未找到 Python 运行环境。
    set "NEED_SETUP=1"
) else (
    "%OCHIBA_PY_CLI%" -c "import PySide6, openai, httpx, pydantic, yaml, dotenv, numpy" >nul 2>nul
    if errorlevel 1 (
        echo [提示] 缺少运行所需的 Python 依赖。
        set "NEED_SETUP=1"
    )
)

if defined NEED_SETUP (
    choice /C YN /M "是否立即运行安装向导自动部署环境"
    if errorlevel 2 exit /b 1
    powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
    if errorlevel 1 (
        pause
        exit /b 1
    )
    goto resolve_env
)

if not defined OCHIBA_PY_GUI set "OCHIBA_PY_GUI=%OCHIBA_PY_CLI%"
start "" /b "%OCHIBA_PY_GUI%" -B -X utf8 "%~dp0overlay.py" %*
exit /b 0
