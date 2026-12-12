@echo off
REM YouTube Channels Web 启动脚本（v1.1）
REM 优先使用项目专属 .venv；若尚未创建，回退到已装依赖的系统 Python39

cd /d "%~dp0"

set "PY=.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe"

if not exist "%PY%" (
    echo [ERROR] 找不到可用的 Python，无法启动
    echo    tried: .venv\Scripts\python.exe
    echo    tried: C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe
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
