@echo off
setlocal
pushd "%~dp0"
py -3.10 --version >nul 2>&1
if errorlevel 1 (
    echo Install Python 3.10 x64 from python.org with Tk support, then try again.
    popd
    exit /b 1
)
if not exist ".venv\Scripts\python.exe" (
    py -3.10 -m venv .venv
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
exit /b 1
