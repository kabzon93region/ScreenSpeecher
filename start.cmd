@echo off
chcp 65001
setlocal enabledelayedexpansion
set "PYTHONUTF8=1"

REM --- Script directory ---
pushd "%~dp0"

REM --- Virtual environment ---
set "VENV_DIR=%~dp0ScreenSpeecherRus"
if not exist "%VENV_DIR%\Scripts\python.exe" (
    echo "Virtual environment not found. Please run Install.cmd first."
    pause
    exit /b 1
)
call "%VENV_DIR%\Scripts\activate"

python -m pip check
python -m pip cache purge

REM --- Start application ---
python ScreenSpeecher.py

popd

REM Wait for key press to close window
REM pause

