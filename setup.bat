@echo off
rem One-time setup: Python environment, Pillow, and the gameplay indexes.
cd /d "%~dp0"
if not exist config.json (
  copy config.example.json config.json >nul
  echo Edit config.json: set game_root and openjam_tools, then run setup.bat again.
  notepad config.json
  exit /b 1
)
if not exist .venv ( py -3 -m venv .venv || python -m venv .venv )
.venv\Scripts\python.exe -m pip install --quiet pillow
.venv\Scripts\python.exe -I build_indexes.py
pause
