@echo off
setlocal

echo === MediaBee build ===

if not exist "vendor\ffmpeg\ffmpeg.exe" (
    echo FFmpeg missing. Fetching…
    python scripts\fetch_ffmpeg.py || (
        echo Fetch failed. Install FFmpeg and drop ffmpeg.exe + ffprobe.exe in vendor\ffmpeg\
        exit /b 1
    )
)

if not exist ".venv" (
    echo Creating venv…
    python -m venv .venv
)
call .venv\Scripts\activate.bat
pip install -e ".[dev]"
pip install -r requirements-build.txt

echo Building GUI…
pyinstaller --clean --noconfirm mediabee_gui.spec
if errorlevel 1 exit /b 1

echo Building CLI…
pyinstaller --clean --noconfirm mediabee_cli.spec
if errorlevel 1 exit /b 1

echo.
echo Build complete:
echo   dist\MediaBee-GUI\MediaBee.exe
echo   dist\MediaBee-CLI\MediaBee-CLI.exe
endlocal
