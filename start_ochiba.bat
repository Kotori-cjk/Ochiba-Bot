@echo off
setlocal
chcp 65001 > nul
if not defined OCHIBA_PYTHON_DIR set "OCHIBA_PYTHON_DIR=%~dp0..\envs\spica"
if exist "%~dp0.venv\Scripts\python.exe" if not exist "%OCHIBA_PYTHON_DIR%\python.exe" set "OCHIBA_PYTHON_DIR=%~dp0.venv\Scripts"
set "OCHIBA_PYTHON=python.exe"
if exist "%OCHIBA_PYTHON_DIR%\python.exe" set "OCHIBA_PYTHON=%OCHIBA_PYTHON_DIR%\python.exe"
"%OCHIBA_PYTHON%" -B -X utf8 "%~dp0ochiba.py" %*
exit /b %errorlevel%
