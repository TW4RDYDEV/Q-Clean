@echo off
setlocal
cd /d "%~dp0"
title Q-Clean - Desktop
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    goto :check
)
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3.12"
    goto :check
)
py -3 --version >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    goto :check
)
python --version >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
    goto :check
)
echo Python 3.12 is recommended. Install from https://www.python.org/downloads/windows/
goto :fail
:check
if not exist ".venv-app\Scripts\python.exe" (
    %PY% -m venv .venv-app
    if errorlevel 1 goto :fail
)
".venv-app\Scripts\python.exe" -c "import webview" >nul 2>&1
if errorlevel 1 (
    echo.
    echo First run: Q-Clean needs the local pywebview runtime.
    echo This downloads the pinned dependency from PyPI into .venv-app.
    choice /C YN /N /M "Install it now? [Y/N] "
    if errorlevel 2 exit /b 0
    ".venv-app\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt
    if errorlevel 1 goto :fail
)
".venv-app\Scripts\python.exe" main.py
if errorlevel 1 goto :fail
exit /b 0
:fail
echo.
echo Q-Clean could not start. Review the message above.
pause
exit /b 1
