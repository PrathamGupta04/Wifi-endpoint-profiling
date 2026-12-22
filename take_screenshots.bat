@echo off
cd /d "%~dp0"
echo Installing Playwright (only the first time)...
"venv\Scripts\python.exe" -m pip install --quiet playwright
"venv\Scripts\python.exe" take_screenshots.py
pause
