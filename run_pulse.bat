@echo off
REM ---------------------------------------------------------------
REM  PULSE - launch the desktop application on Windows 10 / 11.
REM  Creates a local virtual environment on first run.
REM ---------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment...
    py -3 -m venv .venv || goto :error
    echo Installing dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)

".venv\Scripts\python.exe" -m pulse %*
goto :eof

:error
echo.
echo Setup failed. Check that Python 3.11 or newer is installed and on PATH.
exit /b 1
