@echo off
cd /d "%~dp0"
echo Open http://127.0.0.1:8780/
python app.py --port 8780
if errorlevel 1 pause
