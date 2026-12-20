@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Sprite Workbench

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py"
if "%PYCMD%"=="" where python >nul 2>nul && set "PYCMD=python"
if "%PYCMD%"=="" (
    echo [ERROR] Python 3.10+ not found. Please install Python and check Add Python to PATH.
    pause
    exit /b 1
)

%PYCMD% -c "import PIL, numpy, cv2" >nul 2>nul
if errorlevel 1 (
    echo [INFO] Installing image dependencies for first run...
    call "%~dp0安装依赖_首次运行.bat"
)

echo Starting Sprite Workbench...
%PYCMD% "%~dp0server.py" --open
pause
