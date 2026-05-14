# YouTube Channels Web 启动手册

> 最后验证：2026-05-14  
> 适用环境：Windows / Python 3.9（路径固定）

---

## 一、环境确认（首次必做）

打开 PowerShell 或 CMD，逐条执行，确认输出与下方一致：

```powershell
# 1. 确认 Python 3.9 存在
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe --version
# ✅ 期望输出：Python 3.9.13

# 2. 确认 uvicorn 可用（通过 -m 方式）
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m uvicorn --version
# ✅ 期望输出：Running uvicorn 0.39.0 with CPython 3.9.13 on Windows

# 3. 确认项目目录
cd /d d:\AI\python\projects\youtube-channels
dir web\api.py
# ✅ 期望输出：看到 api.py 文件
```

---

## 二、启动方式（三选一）

### 方式一：双击 bat 脚本（最简单）

直接双击运行项目根目录下的：

```
d:\AI\python\projects\youtube-channels\start_web.bat
```

成功后会看到：
```
[OK] Python 3.9: C:\Users\Administrator\AppData\Local\Programs\Python\Python39
[OK] 启动地址: http://localhost:7860
INFO:     Uvicorn running on http://127.0.0.1:7860
```

---

### 方式二：CMD 命令（推荐调试用）

```cmd
cd /d d:\AI\python\projects\youtube-channels
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m uvicorn web.api:app --port 7860 --reload
```

> `--reload` 参数：修改代码后自动重启，调试时建议加上。

---

### 方式三：直接调用 uvicorn.exe

```cmd
cd /d d:\AI\python\projects\youtube-channels
"C:\Users\Administrator\AppData\Local\Programs\Python\Python39\Lib\site-packages\bin\uvicorn.exe" web.api:app --port 7860
```

---

## 三、验证启动成功

### ✅ 验证步骤

**第 1 步：看终端输出**

终端必须出现类似内容（缺少任何一行都说明没成功）：
```
INFO:     Started server process [PID]
INFO:     Waiting for application startup.
INFO:     Application startup complete.
INFO:     Uvicorn running on http://127.0.0.1:7860
```

**第 2 步：浏览器访问**

打开浏览器访问：**http://localhost:7860**

**第 3 步：检查页面内容（关键！）**

页面必须能看到以下内容，否则说明 JS/CSS 加载有问题：

| 区域 | 应看到的内容 |
|------|-------------|
| 顶部导航 | 「YouTube Channels」标题 + 频道选择下拉框 |
| 总览 Tab | 状态卡片（选题/脚本/图片/配音/视频/上传/数据）|
| Pipeline Tab | 7 个步骤卡片，每个带图标和「执行」按钮 |
| 底部 | 状态灯（绿色=正常，红色=异常）|

**第 4 步：API 直连验证（可选但推荐）**

浏览器访问：**http://localhost:7860/api/channels**

应返回 JSON 数据（如 `{"channels": [...]}`），不是 404 或空白页。

---

## 四、常见问题排查

### ❌ 问题 1：`python -m uvicorn` 报错"No module named uvicorn"

**原因**：用了 Python 3.14（系统默认），但 uvicorn 只装在 3.9 里。

**解决**：必须用完整路径调用 Python 3.9：
```cmd
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m uvicorn ...
```

---

### ❌ 问题 2：浏览器打开只有背景色，没有页面内容

**原因**：`app.js` 有语法错误，导致 JS 完全不执行。

**排查**：按 `F12` 打开开发者工具 → Console 标签，看是否有红色报错。

**已知修复**：确保 `web/static/js/app.js` 和 `web/static/components/pipeline.html` 中没有 `\U0....` 这种 Python 风格的 Unicode 转义。

---

### ❌ 问题 3：端口 7860 被占用

**报错信息**：`OSError: [WinError 10048] 通常每个套接字地址只允许使用一次`

**解决**：
```cmd
# 查哪个进程占用了 7860
netstat -ano | findstr :7860

# 杀掉该进程（把 PID 换成实际数字）
taskkill /PID <PID> /F

# 或者换一个端口启动
uvicorn web.api:app --port 7861
```

---

### ❌ 问题 4：`ModuleNotFoundError: No module named 'fastapi'`

**原因**：Python 3.9 环境缺少依赖。

**解决**：
```cmd
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m pip install -r requirements.txt
```

---

## 五、停止服务

在启动服务的终端窗口按 **Ctrl + C**，然后输入 `Y` 确认。

---

## 六、快速参考

| 操作 | 命令 |
|------|------|
| 启动（bat 脚本）| 双击 `start_web.bat` |
| 启动（CMD）| `cd /d d:\AI\python\projects\youtube-channels && py39 -m uvicorn web.api:app --port 7860 --reload` |
| 验证 | 浏览器打开 `http://localhost:7860` |
| 停服 | `Ctrl + C` |
| API 文档 | `http://localhost:7860/docs` |

> 💡 **小贴士**：访问 `/docs` 可以看到 FastAPI 自动生成的交互式 API 文档，可以直接在里面测试接口。
