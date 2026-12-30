@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ============================================
echo   Zpevnik - Windows Spoustec
echo ============================================
echo.

:: Find Python 3
where py >nul 2>nul
if %errorlevel%==0 (
    set "PY_CMD=py -3"
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set "PY_CMD=python"
    ) else (
        echo [CHYBA] Python 3 nebyl nalezen!
        echo Nainstalujte Python 3.10+ z https://www.python.org/downloads/
        echo (pri instalaci zaskrtnete "Add Python to PATH").
        pause
        exit /b 1
    )
)

:: Create virtual environment on first run
if not exist ".venv\Scripts\python.exe" (
    echo [1/2] Vytvarim virtualni prostredi (.venv)...
    %PY_CMD% -m venv .venv
    if errorlevel 1 (
        echo [CHYBA] Nepodarilo se vytvorit .venv.
        pause
        exit /b 1
    )
    echo [2/2] Instaluji potrebne knihovny (prvni spusteni muze chvili trvat)...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [CHYBA] Instalace knihoven selhala.
        pause
        exit /b 1
    )
)

:: Launch GUI silently via pythonw if available
if exist ".venv\Scripts\pythonw.exe" (
    start "" ".venv\Scripts\pythonw.exe" "%~dp0main.py"
) else (
    ".venv\Scripts\python.exe" "%~dp0main.py"
)
exit /b 0
