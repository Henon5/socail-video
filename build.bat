@echo off
setlocal
cd /d "%~dp0"

set VERSION=0.1.0
set ZIP=dist\MediaBee-%VERSION%-win64.zip
set VENV_PY=.venv\Scripts\python.exe

echo === MediaBee build ===
echo.

:: 0. Sanity — Python + repo root check
where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python not found on PATH. Install Python 3.10+ and re-run.
    exit /b 1
)
if not exist "pyproject.toml" (
    echo [ERROR] Run this from the repo root ^(pyproject.toml not found^).
    exit /b 1
)

:: 1. Fetch FFmpeg (one-time, ~80 MB)
if not exist "vendor\ffmpeg\ffmpeg.exe" (
    echo [1/5] Fetching FFmpeg...
    python scripts\fetch_ffmpeg.py
    if errorlevel 1 (
        echo [ERROR] FFmpeg fetch failed.
        echo         Drop ffmpeg.exe + ffprobe.exe into vendor\ffmpeg\ manually, then re-run.
        exit /b 1
    )
) else (
    echo [1/5] FFmpeg already present.
)

:: 2. Create venv
if not exist "%VENV_PY%" (
    echo [2/5] Creating venv...
    python -m venv .venv
    if errorlevel 1 exit /b 1
) else (
    echo [2/5] venv already present.
)

:: 3. Install dependencies into the venv
echo [3/5] Installing dependencies...
"%VENV_PY%" -m pip install --upgrade pip >nul
"%VENV_PY%" -m pip install -e ".[dev]"
if errorlevel 1 exit /b 1
"%VENV_PY%" -m pip install -r requirements-build.txt
if errorlevel 1 exit /b 1

:: 4. Build both EXEs
echo [4/5] Building MediaBee.exe (GUI)...
"%VENV_PY%" -m PyInstaller --clean --noconfirm mediabee_gui.spec
if errorlevel 1 exit /b 1

echo [4/5] Building MediaBee-CLI.exe (CLI)...
"%VENV_PY%" -m PyInstaller --clean --noconfirm mediabee_cli.spec
if errorlevel 1 exit /b 1

:: 5. Zip the shippable folder
if not exist "dist\MediaBee-GUI\MediaBee.exe" (
    echo [ERROR] Missing dist\MediaBee-GUI\MediaBee.exe
    exit /b 1
)

echo [5/5] Zipping...
if exist "%ZIP%" del "%ZIP%"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\MediaBee-GUI' -DestinationPath '%ZIP%' -CompressionLevel Optimal"
if errorlevel 1 exit /b 1

echo.
echo === Done ===
echo   GUI : dist\MediaBee-GUI\MediaBee.exe
echo   CLI : dist\MediaBee-CLI\MediaBee-CLI.exe
echo   ZIP : %ZIP%
for %%F in ("%ZIP%") do echo         (%%~zF bytes)
echo.
echo Hand the zip to the recipient. They extract it and double-click MediaBee.exe.
endlocal
