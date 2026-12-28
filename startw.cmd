@echo off
setlocal
set "PYTHONUTF8=1"

set "VENV_PYW=%LOCALAPPDATA%\ScreenSpeecher\ScreenSpeecherRus\Scripts\pythonw.exe"
if not exist "%VENV_PYW%" (
    echo Windowless Python environment not found. Please run Install.cmd first.
    echo.
    pause
    exit /b 1
)

pushd "%~dp0"
start "" "%VENV_PYW%" "%~dp0ScreenSpeecher.py"
set "RC=%ERRORLEVEL%"
popd
exit /b %RC%
