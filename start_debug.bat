@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    call "%~dp0start.bat"
    exit /b 0
)

".venv\Scripts\python.exe" "%~dp0main.py"
if errorlevel 1 pause
