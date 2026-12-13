@echo off
setlocal
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo First run: installing the Python environment...
    call setup.bat
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" app.py
if errorlevel 1 goto failed
popd
exit /b 0
:failed
echo.
echo Could not start. Keep this window open and check the error above.
pause
popd
exit /b 1
