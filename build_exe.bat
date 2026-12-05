@echo off
rem Build dist\OpenJamTE-Editor.exe (needs the .venv from setup.bat).
cd /d "%~dp0"
.venv\Scripts\python.exe -m pip install --quiet pyinstaller
.venv\Scripts\python.exe -m PyInstaller --noconfirm --clean NBAJamEditor.spec
echo.
echo Built dist\OpenJamTE-Editor.exe
pause
