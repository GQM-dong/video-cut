@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONNOUSERSITE=1"
set "VENV=%USERPROFILE%\.venv\video-cut-ai"
if not exist "%VENV%\.ready" (
    echo Run setup-windows.cmd first.
    pause
    exit /b 1
)
if "%~1"=="" (
    "%VENV%\Scripts\python.exe" -B -X utf8 "%~dp0fancam.py" --edit --device cuda
) else (
    "%VENV%\Scripts\python.exe" -B -X utf8 "%~dp0fancam.py" %*
)
if errorlevel 1 (
    pause
    exit /b 1
)
