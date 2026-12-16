@echo off
rem Starts PLC Scanner Integration. First run creates the virtual environment.
cd /d "%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
    echo Setting up Python environment, please wait...
    python -m venv .venv || goto :error
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt || goto :error
)
start "" ".venv\Scripts\pythonw.exe" main.py
exit /b 0
:error
echo Setup failed. Make sure Python 3.10+ is installed and on PATH.
pause
