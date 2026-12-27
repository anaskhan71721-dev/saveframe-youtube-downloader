@echo off
title SaveFrame - YouTube Video Downloader
cd /d "%~dp0"

if not exist ".venv" (
    echo Creating Python virtual environment...
    python -m venv .venv
)

call ".venv\Scripts\activate.bat"
echo Installing/updating dependencies...
pip install -q -r requirements.txt

where ffmpeg >nul 2>&1
if errorlevel 1 (
    echo [NOTE] ffmpeg not found. Install it for 1080p/4K merging and MP3:
    echo        winget install Gyan.FFmpeg
    echo.
)

echo.
echo Starting SaveFrame server...
echo   PC:    http://127.0.0.1:8000
echo   Phone: http://YOUR-PC-IP:8000 (same Wi-Fi)
echo.
start "" http://127.0.0.1:8000
uvicorn server:app --host 0.0.0.0 --port 8000
pause
