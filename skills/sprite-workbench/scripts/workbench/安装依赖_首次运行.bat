@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 精灵表一键工作台 - 首次安装依赖

echo ============================================================
echo   精灵表一键工作台 · 首次依赖安装
echo ============================================================
echo.

where py >nul 2>nul
if %errorlevel%==0 (
    set PYCMD=py
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set PYCMD=python
    ) else (
        echo [错误] 未检测到 Python，请先安装 Python 3.10 及以上版本！
        echo 下载地址：https://www.python.org/downloads/ （安装时勾选 Add Python to PATH）
        pause
        exit /b 1
    )
)

echo 使用 Python 命令：%PYCMD%
if not exist "%~dp0workspace\.pip_cache" mkdir "%~dp0workspace\.pip_cache"
echo 正在安装图像处理依赖（pillow / numpy / opencv-python）...
%PYCMD% -m pip install -r "%~dp0requirements.txt" --cache-dir "%~dp0workspace\.pip_cache" -i https://pypi.tuna.tsinghua.edu.cn/simple

if %errorlevel%==0 (
    echo.
    echo [成功] 全部依赖安装完成！以后直接双击「启动工作台.bat」即可使用。
) else (
    echo.
    echo [提示] 清华源失败，尝试默认源重试...
    %PYCMD% -m pip install -r "%~dp0requirements.txt" --cache-dir "%~dp0workspace\.pip_cache"
)
echo.
pause
