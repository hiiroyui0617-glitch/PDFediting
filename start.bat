@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3 -m venv .venv
    if errorlevel 1 goto fail
)
if not exist ".venv\.installed-v04" (
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    if errorlevel 1 goto fail
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 goto fail
    echo OK> ".venv\.installed-v04"
)
".venv\Scripts\python.exe" workspace_app.py %*
if errorlevel 1 goto fail
exit /b 0
:fail
echo Setup or execution failed. Install Python 3.11 or 3.12 from python.org and retry.
pause
exit /b 1
