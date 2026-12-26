@echo off
rem Builds dist\PLCScannerIntegration.exe (single file, no console window).
rem The settings in config.json, INCLUDING DATABASE PASSWORDS, are packed into the exe
rem as first-start defaults. Do not publish the exe.
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv || goto :error
)
".venv\Scripts\python.exe" -m pip install -r requirements.txt pyinstaller || goto :error
set "BUILTIN="
if exist config.json (
    ".venv\Scripts\python.exe" -c "from pathlib import Path; from plc_app.config import AppConfig; AppConfig.load().export_builtin(Path('build/builtin/default_config.json'))" || goto :error
    set "BUILTIN=--add-data build\builtin\default_config.json;."
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name PLCScannerIntegration --icon app.ico ^
    --collect-all pythonnet --collect-all clr_loader --collect-binaries snap7 ^
    --specpath . %BUILTIN% --exclude-module tkinter main.py || goto :error
echo.
echo Built: %~dp0dist\PLCScannerIntegration.exe
exit /b 0
:error
echo Build failed.
exit /b 1
