---
name: fix-html-interaction-broken
overview: 修复页面交互完全无反应的问题：CSS致命错误（:::root）、switchTab隐式event、初始化无错误处理、无Loading状态等
todos:
  - id: fix-css-and-interactions
    content: 修复 index.html：CSS语法错误 + switchTab event + api健壮性 + 初始化错误处理 + Loading状态
    status: completed
---

## 用户需求

页面打开后没有反应，不符合真实HTML页面交互体验

## 核心问题

1. CSS致命语法错误导致所有样式失效——页面视觉上"没反应"
2. Tab切换依赖隐式event变量，部分浏览器报错
3. API错误处理不完善，非JSON响应会导致JS崩溃
4. 初始化无错误处理，后端未启动时页面空白无提示
5. 无Loading状态反馈，用户不知道系统在工作

## 修改文件

`web/static/index.html` — 所有修改集中在这一个文件

## 修复方案

### 1. CSS致命错误（最高优先级）

- 第10行 `:::root{...}` → `:root{...}`，三个冒号改为一个
- 这是所有问题的根因：CSS变量全失效导致整个页面无样式

### 2. switchTab() 隐式event修复

- `switchTab(name)` → `switchTab(name, btn)`
- 3个Tab按钮的onclick改为 `onclick="switchTab('dashboard', this)"`
- 函数内部用 `btn` 参数代替 `event.target`

### 3. api() 函数健壮性

- `r.json()` 加 try/catch，解析失败时 fallback 到 `r.text()`
- 非 JSON 响应返回有意义的错误信息而非抛异常

### 4. 初始化错误处理 + Loading状态

- `loadChannels().then(...)` 加 `.catch()` 显示连接错误Toast
- 页面初始显示Loading spinner（频道加载完成后移除）
- 后端未连接时显示明确的"无法连接服务器"提示