@echo off
REM ============================================================
REM youtube-channels 环境初始化（v1.0）
REM 用途：全新环境一条命令装好项目依赖
REM 用法：双击本文件，或命令行执行 bootstrap.bat
REM ============================================================

cd /d "%~dp0"

echo ============================================================
echo  youtube-channels 环境初始化
echo ============================================================
echo.

REM 1. 探测 Python（优先 pyenv 3.10，其次 PATH 中的 python）
set PY=
if exist "%USERPROFILE%\.pyenv\pyenv-win\versions\3.10.0\python.exe" (
    set PY=%USERPROFILE%\.pyenv\pyenv-win\versions\3.10.0\python.exe
    echo [OK] 使用 pyenv Python 3.10
) else (
    where python >nul 2>&1
    if %ERRORLEVEL%==0 (
        set PY=python
        echo [OK] 使用 PATH 中的 python
    )
)

if "%PY%"=="" (
    echo [ERROR] 未找到 Python，请先安装 Python 3.10 或使用 pyenv 安装：
    echo   pyenv install 3.10.0
    echo   pyenv local 3.10.0
    pause
    exit /b 1
)

REM 2. 创建虚拟环境
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] 创建虚拟环境 .venv ...
    "%PY%" -m venv .venv
    if %ERRORLEVEL% NEQ 0 (
        echo [ERROR] 创建虚拟环境失败
        pause
        exit /b 1
    )
) else (
    echo [1/3] 虚拟环境 .venv 已存在，跳过
)

REM 3. 升级 pip 并安装依赖
echo [2/3] 安装依赖（首次可能需要几分钟）...
.venv\Scripts\python.exe -m pip install --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if %ERRORLEVEL% NEQ 0 (
    echo [ERROR] 依赖安装失败，请检查网络后重试
    pause
    exit /b 1
)

REM 4. 环境自检
echo [3/3] 运行环境自检 ...
.venv\Scripts\python.exe scripts\check_env.py
if %ERRORLEVEL% NEQ 0 (
    echo [WARN] 自检未通过，请查看上方输出
)

echo.
echo ============================================================
echo  初始化完成！
echo.
echo  启动 Web 界面：start_web.bat
echo  运行流水线：  .venv\Scripts\python.exe pipeline\run_daily.py --channel science-life
echo ============================================================
pause
