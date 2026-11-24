@echo off
"%~dp0.venv\Scripts\python.exe" -I "%~dp0editor\player_editor.py"
if errorlevel 1 pause
