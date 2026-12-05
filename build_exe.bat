@echo off
rem Builds dist\MavericPulse.exe
cd /d "%~dp0"
python -m PyInstaller --noconfirm --clean --onefile --windowed --name MavericPulse --collect-all playwright --hidden-import openpyxl --add-data "web;web" app.py
if errorlevel 1 exit /b 1
echo.
echo Built: %~dp0dist\MavericPulse.exe
