@echo off
chcp 65001
setlocal enabledelayedexpansion
set "PYTHONUTF8=1"

REM --- Script directory ---
pushd "%~dp0"

REM --- Check and install Python ---
python --version >nul 2>&1
if errorlevel 1 (
    echo "Python not found. Installing Python 3.10.11..."
    
    REM Download Python 3.10.11
    powershell -Command "& {Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe' -OutFile 'python-installer.exe'}"
    if errorlevel 1 (
        echo "Error downloading Python"
        pause
        exit /b 1
    )
    if not exist "python-installer.exe" (
        echo "Error: Python installer not downloaded or accessible."
        pause
        exit /b 1
    )
    
    REM Install Python
    powershell -Command "Start-Process -FilePath '.\python-installer.exe' -ArgumentList '/quiet InstallAllUsers=1 PrependPath=1 Include_test=0' -Wait -NoNewWindow"
    if errorlevel 1 (
        echo "Error installing Python"
        pause
        exit /b 1
    )
    
    REM Delete installer
    del python-installer.exe
    
    REM Update environment variables
    call refreshenv.cmd 2>nul || (
        echo "Manually updating PATH..."
        set "PATH=%PATH%;C:\Python310;C:\Python310\Scripts"
    )
    
    echo "Python 3.10.11 installed successfully."
) else (
    echo "Python found in system."
)

REM --- Check and install Git ---
git --version >nul 2>&1
if errorlevel 1 (
    echo "Git not found. Installing Git..."
    
    REM Download Git
    powershell -Command "& {Invoke-WebRequest -Uri 'https://github.com/git-for-windows/git/releases/download/v2.41.0.windows.1/Git-2.41.0-64-bit.exe' -OutFile 'git-installer.exe'}"
    if errorlevel 1 (
        echo "Error downloading Git"
        pause
        exit /b 1
    )
    if not exist "git-installer.exe" (
        echo "Error: Git installer not downloaded or accessible."
        pause
        exit /b 1
    )
    
    REM Install Git
    powershell -Command "Start-Process -FilePath '.\git-installer.exe' -ArgumentList '/VERYSILENT /NORESTART' -Wait -NoNewWindow"
    if errorlevel 1 (
        echo "Error installing Git"
        pause
        exit /b 1
    )
    
    REM Delete installer
    del git-installer.exe
    
    REM Update environment variables
    call refreshenv.cmd 2>nul || (
        echo "Manually updating PATH..."
        set "PATH=%PATH%;C:\Program Files\Git\bin"
    )
    
    echo "Git installed successfully."
) else (
    echo "Git found in system."
)

REM --- Virtual environment ---
set "VENV_DIR=%~dp0ScreenSpeecherRus"
if not exist "%VENV_DIR%\Scripts\python.exe" (
    python -m venv "%VENV_DIR%"
)
call "%VENV_DIR%\Scripts\activate"

REM --- Update pip and install dependencies ---
python -m pip install --upgrade pip setuptools wheel
python -m pip install --no-cache-dir ^
    -r "%~dp0requirements.txt" ^
    --extra-index-url https://download.pytorch.org/whl/cpu
python -m pip install py-real-esrgan
if errorlevel 1 (
    echo "Error installing dependencies"
    pause
    exit /b 1
)

REM Prepare dictionary (download + convert)
python fetch_dict.py || (
  echo "Dictionary preparation failed."
  pause
  exit /b 1
)

python -m pip check
python -m pip cache purge

REM --- Start application ---
python ScreenSpeecher.py

popd

REM Wait for key press to close window
REM pause
