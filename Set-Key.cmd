@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -I server\vault.py
if errorlevel 1 pause
