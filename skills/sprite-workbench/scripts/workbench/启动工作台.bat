@echo off
chcp 65001 >nul
cd /d "%~dp0"
title 精灵表一键工作台 (Sprite Workbench)

where py >nul 2>nul
if %errorlevel%==0 (
    set PYCMD=py
) else (
    where python >nul 2>nul
    if %errorlevel%==0 (
        set PYCMD=python
    ) else (
        echo [错误] 未检测到 Python，请先安装 Python 3.10+ 并勾选 Add Python to PATH。
        pause
        exit /b 1
    )
)

%PYCMD% -c "import PIL, numpy, cv2" >nul 2>nul
if not %errorlevel%==0 (
    echo [提示] 检测到尚未安装图像处理库，正在自动为你安装（仅首次需要）...
    call "%~dp0安装依赖_首次运行.bat"
)

echo 正在启动本地工作台并自动打开浏览器...
%PYCMD% "%~dp0server.py" --open
pause
