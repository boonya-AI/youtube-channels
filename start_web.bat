@echo off
REM YouTube Channels Web 启动脚本（v1.0）
REM 统一使用项目专属 .venv，不再依赖硬编码的 Python 路径

cd /d "%~dp0"

set PY=.venv\Scripts\python.exe

if not exist "%PY%" (
    echo [ERROR] 找不到项目虚拟环境: %PY%
    echo.
    echo 请先运行 bootstrap 初始化环境：
    echo   bootstrap.bat
    echo.
    pause
    exit /b 1
)

echo [OK] Python: %PY%
"%PY%" --version
echo [OK] 启动地址: http://localhost:7860
echo.
echo 按 Ctrl+C 停止服务
echo.

"%PY%" -m uvicorn web.api:app --host 127.0.0.1 --port 7860 --reload
pause
