@echo off
chcp 65001 >nul
setlocal EnableExtensions
set "PYTHONUTF8=1"

pushd "%~dp0"

if not exist "%~dp0Install.ps1" (
    echo ERROR: Install.ps1 was not found next to Install.cmd.
    echo.
    pause
    popd
    exit /b 1
)

powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Install.ps1" %*
set "RC=%ERRORLEVEL%"

echo.
if "%RC%"=="0" (
    echo Installation completed successfully.
) else (
    echo Installation FAILED. Exit code: %RC%
    echo See the install log path printed above.
)
echo.
echo Press any key to close this window...
pause >nul

popd
exit /b %RC%
