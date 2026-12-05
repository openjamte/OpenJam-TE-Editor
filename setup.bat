@echo off
rem One-time setup for running from source: a Python environment with Pillow and numpy.
rem (Most people should use the packaged OpenJamTE-Editor.exe instead.)
cd /d "%~dp0"
if not exist .venv ( py -3 -m venv .venv || python -m venv .venv )
.venv\Scripts\python.exe -m pip install --quiet pillow numpy
echo Done. Run Editor.bat.
pause
