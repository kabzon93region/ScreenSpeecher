@echo off
chcp 65001 >nul
setlocal
set "PYTHONUTF8=1"

pushd "%~dp0"

set "VENV_PY=%LOCALAPPDATA%\ScreenSpeecher\ScreenSpeecherRus\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo Virtual environment not found. Please run Install.cmd first.
    echo.
    pause
    popd
    exit /b 1
)

"%VENV_PY%" ScreenSpeecher.py
set "RC=%ERRORLEVEL%"

if not "%RC%"=="0" (
    echo.
    echo Application exited with code %RC%.
    echo.
    pause
)

popd
exit /b %RC%
