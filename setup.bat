@echo off
rem One-time setup for running from source: a Python environment with Pillow.
rem (Most people should use the packaged NBAJamEditor.exe instead.)
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv || python -m venv .venv )
.venv\Scripts\python.exe -m pip install --quiet pillow
echo Done. Run Editor.bat.
pause
