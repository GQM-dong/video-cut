@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "PY=python"
py -3.13 -V >nul 2>&1 && set "PY=py -3.13"
py -3.12 -V >nul 2>&1 && set "PY=py -3.12"
%PY% -B -X utf8 ai_setup.py --setup
if errorlevel 1 (
    echo Setup failed. See README.md for Python 3.12 x64, FFmpeg and GPU driver requirements.
    popd
    pause
    exit /b 1
)
echo Setup passed. Double-click start-windows.cmd to open the local editor.
popd
pause
