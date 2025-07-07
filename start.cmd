@echo off
chcp 65001
setlocal enabledelayedexpansion
set "PYTHONUTF8=1"

REM --- каталог скрипта ---
pushd "%~dp0"

REM --- виртуальное окружение ---
set "VENV_DIR=%~dp0ScreenSpeecherRus"
if not exist "%VENV_DIR%\Scripts\python.exe" (
    call ScreenSpeecher.cmd
)
call "%VENV_DIR%\Scripts\activate"

python -m pip check
python -m pip cache purge
python -m pip check

REM --- запуск приложения ---
python ScreenSpeecher.py

popd

REM Ожидание нажатия клавиши для закрытия окна
REM pause

