@echo off
setlocal
cd /d "%~dp0"

set VENV_PY=.venv\Scripts\python.exe

echo === Live Director build ===
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH. Install Python 3.10+ and re-run.
    exit /b 1
)

if not exist "%VENV_PY%" (
    echo Creating venv...
    python -m venv .venv
    if errorlevel 1 exit /b 1
)

echo Installing dependencies...
"%VENV_PY%" -m pip install --upgrade pip >nul
"%VENV_PY%" -m pip install -r requirements.txt "pyinstaller==6.22.3"
if errorlevel 1 exit /b 1

echo Building LiveDirector.exe...
"%VENV_PY%" -m PyInstaller --clean --noconfirm --onefile --windowed --name LiveDirector app.py
if errorlevel 1 exit /b 1

if not exist "dist\LiveDirector.exe" (
    echo [ERROR] Missing dist\LiveDirector.exe
    exit /b 1
)

echo.
echo === Done ===
echo   dist\LiveDirector.exe
for %%F in ("dist\LiveDirector.exe") do echo         (%%~F bytes)
echo.
echo Copy LiveDirector.exe anywhere and double-click it. OBS Studio must be installed on the PC.
endlocal
