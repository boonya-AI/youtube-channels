@echo off
REM YouTube Channels Web 启动脚本
REM uvicorn.exe 实际路径：Python39\Lib\site-packages\bin\uvicorn.exe

set PY39=C:\Users\Administrator\AppData\Local\Programs\Python\Python39
set UVICORN=%PY39%\Lib\site-packages\bin\uvicorn.exe

if not exist "%UVICORN%" (
    echo [ERROR] 找不到 uvicorn: %UVICORN%
    echo 尝试用 python -m uvicorn 方式启动...
    set UVICORN=%PY39%\python.exe -m uvicorn
)

cd /d "%~dp0"
echo [OK] Python 3.9: %PY39%
echo [OK] 启动地址: http://localhost:7860
echo.
echo 按 Ctrl+C 停止服务
echo.

if exist "%PY39%\Lib\site-packages\bin\uvicorn.exe" (
    "%PY39%\Lib\site-packages\bin\uvicorn.exe" web.api:app --port 7860 --reload
) else (
    "%PY39%\python.exe" -m uvicorn web.api:app --port 7860 --reload
)
pause
