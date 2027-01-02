@echo off
cd /d "%~dp0"
python -m backend.app %*
if errorlevel 1 pause
