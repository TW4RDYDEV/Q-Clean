@echo off
setlocal
cd /d "%~dp0"
title Q-Clean Windows build
echo.
echo Q-Clean - Windows executable build
echo Creates .venv-build, installs pinned dependencies from PyPI, and runs isolated tests.
echo No cleaner is run and no administrator permissions are required.
echo.
set "PY="
if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" (
    set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    goto :setup
)
py -3.12 --version >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3.12"
    goto :setup
)
py -3 --version >nul 2>&1
if not errorlevel 1 (
    set "PY=py -3"
    goto :setup
)
python --version >nul 2>&1
if not errorlevel 1 (
    set "PY=python"
    goto :setup
)
echo Python 3.12 is recommended. Install from https://www.python.org/downloads/windows/
goto :fail
:setup
%PY% -m venv .venv-build
if errorlevel 1 goto :fail
".venv-build\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements-build.txt
if errorlevel 1 goto :fail
".venv-build\Scripts\python.exe" -m unittest discover -s tests -v
if errorlevel 1 goto :fail
".venv-build\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed --name Q-Clean --icon assets\qclean.ico --version-file tools\version_info.txt --add-data "web:web" --collect-all webview main.py
if errorlevel 1 goto :fail
if not exist "dist\Q-Clean.exe" goto :fail
".venv-build\Scripts\python.exe" tools\package_release.py
if errorlevel 1 goto :fail
echo.
echo Build complete: "%CD%\dist\Q-Clean.exe"
echo The versioned release ZIP and SHA256SUMS.txt are in dist.
echo On the target Windows PC, Microsoft Edge WebView2 Runtime must be available.
echo Test the new version before sharing.
pause
exit /b 0
:fail
echo.
echo Build failed. Review the message above.
pause
exit /b 1
