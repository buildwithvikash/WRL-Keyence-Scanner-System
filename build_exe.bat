@echo off
rem Builds dist\PLCScannerIntegration.exe (single file, no console window).
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller || goto :error
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name PLCScannerIntegration --icon app.ico ^
    --collect-all pythonnet --collect-all clr_loader --collect-binaries snap7 ^
    --exclude-module tkinter main.py || goto :error
echo.
echo Built: %~dp0dist\PLCScannerIntegration.exe
exit /b 0
:error
echo Build failed.
exit /b 1
