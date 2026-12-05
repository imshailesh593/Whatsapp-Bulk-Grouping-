@echo off
cd /d "%~dp0"
python -m pip install pyinstaller playwright openpyxl || exit /b 1
python -m PyInstaller --noconfirm --onefile --windowed --name WhatsAppGroupAdder --collect-all playwright app.py || exit /b 1
echo.
echo Built: %~dp0dist\WhatsAppGroupAdder.exe
