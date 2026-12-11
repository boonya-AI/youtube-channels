# YouTube Channels Web 启动手册

> 更新：2026-12-11（v1.0）
> 适用环境：Windows / Python 3.10 / 项目专属虚拟环境 `.venv`
> **不再依赖任何硬编码的 Python 路径**

---

## 一、环境确认（首次必做）

```bat
:: 1. 一键初始化（建 venv + 装依赖 + 自检），只需一次
bootstrap.bat

:: 2. 自检应看到 [PASS]
.venv\Scripts\python.exe scripts\check_env.py
```

自检通过即可。所有后续命令都用 `.venv\Scripts\python.exe`，不再需要关心系统装了哪个 Python。

---

## 二、启动方式（二选一）

### 方式一：双击 bat 脚本（最简单）

双击项目根目录的 `start_web.bat`。成功后终端显示：

```
[OK] Python: .venv\Scripts\python.exe
Python 3.10.0
[OK] 启动地址: http://localhost:7860
INFO:     Uvicorn running on http://127.0.0.1:7860
```

### 方式二：命令行（调试用）

```bat
cd /d E:\AI\python\youtube-channels
.venv\Scripts\python.exe -m uvicorn web.api:app --port 7860 --reload
```

> `--reload`：改代码后自动重启，调试时建议加上。

---

## 三、验证启动成功

1. **终端**：出现 `Application startup complete` 和 `Uvicorn running on http://127.0.0.1:7860`。
2. **浏览器**：打开 http://localhost:7860
3. **页面内容**：

| 区域 | 应看到 |
|---|---|
| 顶部导航 | 「YouTube Channels」+ 频道下拉框 |
| 总览 Tab | 状态卡片 |
| Pipeline Tab | 7 个步骤卡片 |
| 底部 | 状态灯 |

4. **API 直连（可选）**：http://localhost:7860/api/channels 应返回 JSON。

---

## 四、常见问题排查

### ❌ `No module named uvicorn` / `No module named fastapi`

**原因**：用了系统 Python，没装依赖。

**解决**：统一走项目 venv，先跑 `bootstrap.bat`，再用 `.venv\Scripts\python.exe` 启动。

### ❌ 浏览器只有背景色，没页面内容

**原因**：`app.js` 语法错误导致 JS 不执行。

**排查**：F12 → Console 看红色报错；检查 `web/static/js/app.js` 和 `web/static/components/` 有无 `\U0....` 这类 Python 风格转义。

### ❌ 端口 7860 被占用

```bat
netstat -ano | findstr :7860
taskkill /PID <PID> /F
:: 或换端口
.venv\Scripts\python.exe -m uvicorn web.api:app --port 7861
```

### ❌ FFmpeg 相关报错

项目用 `imageio-ffmpeg` 内置 FFmpeg，无需系统安装。运行 `scripts\check_env.py` 检查。

---

## 五、停止服务

在启动终端按 **Ctrl + C**。

---

## 六、快速参考

| 操作 | 命令 |
|---|---|
| 初始化环境 | `bootstrap.bat` |
| 环境自检 | `.venv\Scripts\python.exe scripts\check_env.py` |
| 启动（bat） | 双击 `start_web.bat` |
| 启动（CMD） | `.venv\Scripts\python.exe -m uvicorn web.api:app --port 7860 --reload` |
| 验证 | 浏览器打开 http://localhost:7860 |
| API 文档 | http://localhost:7860/docs |
