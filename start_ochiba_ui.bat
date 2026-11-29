@echo off
setlocal
cd /d "%~dp0"
if not defined OCHIBA_PYTHON_DIR set "OCHIBA_PYTHON_DIR=%~dp0..\envs\spica"
if exist "%~dp0.venv\Scripts\pythonw.exe" if not exist "%OCHIBA_PYTHON_DIR%\pythonw.exe" set "OCHIBA_PYTHON_DIR=%~dp0.venv\Scripts"
set "OCHIBA_PYTHON=pythonw.exe"
if exist "%OCHIBA_PYTHON_DIR%\pythonw.exe" set "OCHIBA_PYTHON=%OCHIBA_PYTHON_DIR%\pythonw.exe"
start "" /b "%OCHIBA_PYTHON%" -B -X utf8 "%~dp0overlay.py" %*
