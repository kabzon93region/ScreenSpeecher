@echo off
chcp 65001
setlocal enabledelayedexpansion
set "PYTHONUTF8=1"

REM --- каталог скрипта ---
pushd "%~dp0"

REM --- проверка и установка Python ---
python --version >nul 2>&1
if errorlevel 1 (
    echo Python не найден в системе. Устанавливаем Python 3.10.11...
    
    REM Скачиваем Python 3.10.11
    powershell -Command "& {Invoke-WebRequest -Uri 'https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe' -OutFile 'python-installer.exe'}"
    if errorlevel 1 (
        echo Ошибка скачивания Python
        pause
        exit /b 1
    )
    
    REM Устанавливаем Python
    python-installer.exe /quiet InstallAllUsers=1 PrependPath=1 Include_test=0
    if errorlevel 1 (
        echo Ошибка установки Python
        pause
        exit /b 1
    )
    
    REM Удаляем установщик
    del python-installer.exe
    
    REM Обновляем переменные окружения
    call refreshenv.cmd 2>nul || (
        echo Обновляем PATH вручную...
        set "PATH=%PATH%;C:\Python310;C:\Python310\Scripts"
    )
    
    echo Python 3.10.11 успешно установлен
) else (
    echo Python найден в системе
)

REM --- проверка и установка Git ---
git --version >nul 2>&1
if errorlevel 1 (
    echo Git не найден в системе. Устанавливаем Git...
    
    REM Скачиваем Git
    powershell -Command "& {Invoke-WebRequest -Uri 'https://github.com/git-for-windows/git/releases/download/v2.41.0.windows.1/Git-2.41.0-64-bit.exe' -OutFile 'git-installer.exe'}"
    if errorlevel 1 (
        echo Ошибка скачивания Git
        pause
        exit /b 1
    )
    
    REM Устанавливаем Git
    git-installer.exe /VERYSILENT /NORESTART
    if errorlevel 1 (
        echo Ошибка установки Git
        pause
        exit /b 1
    )
    
    REM Удаляем установщик
    del git-installer.exe
    
    REM Обновляем переменные окружения
    call refreshenv.cmd 2>nul || (
        echo Обновляем PATH вручную...
        set "PATH=%PATH%;C:\Program Files\Git\bin"
    )
    
    echo Git успешно установлен
) else (
    echo Git найден в системе
)

REM --- виртуальное окружение ---
set "VENV_DIR=%~dp0ScreenSpeecherRus"
if not exist "%VENV_DIR%\Scripts\python.exe" (
    python -m venv "%VENV_DIR%"
)
call "%VENV_DIR%\Scripts\activate"

REM --- обновление pip и установка зависимостей ---
python -m pip install --upgrade pip setuptools wheel
python -m pip install --no-cache-dir ^
    -r "%~dp0requirements.txt" ^
    --extra-index-url https://download.pytorch.org/whl/cpu
python -m pip install py-real-esrgan
if errorlevel 1 (
    echo Ошибка установки зависимостей
    pause
    exit /b 1
)

REM Подготовка словаря (скачивание + конвертация)
python fetch_dict.py || (
  echo Подготовка словаря завершилась ошибкой.
  pause
  exit /b 1
)

python -m pip check
python -m pip cache purge

REM --- запуск приложения ---
python ScreenSpeecher.py

popd

REM Ожидание нажатия клавиши для закрытия окна
REM pause
