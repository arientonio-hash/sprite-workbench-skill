@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Sprite Workbench - Install Dependencies

set "PYCMD="
where py >nul 2>nul && set "PYCMD=py"
if "%PYCMD%"=="" where python >nul 2>nul && set "PYCMD=python"
if "%PYCMD%"=="" (
    echo [ERROR] Python 3.10+ not found.
    pause
    exit /b 1
)

if not exist "%~dp0workspace\.pip_cache" mkdir "%~dp0workspace\.pip_cache"
%PYCMD% -m pip install -r "%~dp0requirements.txt" --cache-dir "%~dp0workspace\.pip_cache" -i https://pypi.tuna.tsinghua.edu.cn/simple
if errorlevel 1 (
    echo [INFO] Retrying with default PyPI...
    %PYCMD% -m pip install -r "%~dp0requirements.txt" --cache-dir "%~dp0workspace\.pip_cache"
)
pause
