---
name: full-validation-and-fix
overview: 彻底验证前端每个交互功能，启动服务、浏览器测试，确保所有功能可用后再交付
todos:
  - id: fix-switchtab-btn
    content: 修复 switchTab 缺少 btn 参数的 bug（Dashboard 热门选题点击跳转）
    status: completed
  - id: fix-sse-await
    content: 修复 SSE api_run_step 中 run_in_executor 缺少 await 的 bug
    status: completed
  - id: remove-tailwind-cdn
    content: 移除 Tailwind CDN 无用依赖（页面不使用 Tailwind class）
    status: completed
  - id: fix-google-fonts
    content: Google Fonts 添加 preconnect + 国内 fallback 处理
    status: completed
  - id: cleanup-temp-files
    content: 删除残留的 fix_html.py 临时文件
    status: completed
  - id: validate-full-page
    content: 启动服务器验证全部功能点
    status: completed
    dependencies:
      - fix-switchtab-btn
      - fix-sse-await
      - remove-tailwind-cdn
      - fix-google-fonts
      - cleanup-temp-files
---

## 用户需求

把页面彻底跑起来、逐个功能点验证，确保所有交互都能用

## 核心问题

经过代码审查，发现以下残留 bug：

### Bug 1: Dashboard 热门选题点击跳转报错

- 第 394 行 `switchTab('topics')` 没传 `btn` 参数
- `switchTab(name, btn)` 现在需要 `btn`，否则 `btn.classList.add('active')` 报 TypeError
- 影响：点击 Dashboard 热门选题行无法跳转到选题管理

### Bug 2: SSE 单步执行中 `sync_worker` 未等待完成

- 第 303-308 行：`loop.run_in_executor(None, sync_worker)` 没有 `await`
- 导致 SSE 流可能还没产出数据就结束了，前端收到空响应
- 单步执行日志可能丢失

### Bug 3: Tailwind CDN 在国内可能加载超慢/失败

- 第 7 行 `<script src="https://cdn.tailwindcss.com"></script>`
- 国内直连 cdn.tailwindcss.com 很慢甚至不通
- 页面会卡在加载状态，样式也不对（Tailwind 会覆盖部分自定义 CSS）
- 实际上当前页面用的是自定义 CSS 变量体系，并不依赖 Tailwind 的任何 class
- Tailwind CDN 纯属多余依赖

### Bug 4: Google Fonts 国内加载慢

- 第 8 行 Noto Sans TC 从 Google Fonts 加载
- 国内不通，会卡 30 秒以上才 fallback

### Bug 5: `fix_html.py` 残留文件

- 上次修复时创建的临时脚本，应该删除

## 修改文件

- `web/static/index.html` — 修复 4 个 bug
- `fix_html.py` — 删除残留文件

## 修复方案

### Bug 1: switchTab 缺少 btn 参数

- `switchTab('topics')` 改为 `switchTab('topics', document.querySelectorAll('.tab-btn')[1])`
- 或者更健壮的方案：`switchTab` 函数内部加 `btn` 为空时的自动查找逻辑

### Bug 2: SSE run_in_executor 未 await

- 第 308 行加 `await`：`await loop.run_in_executor(None, sync_worker)`

### Bug 3: 移除 Tailwind CDN

- 当前页面零 Tailwind class 使用，完全靠自定义 CSS
- 移除 `<script src="https://cdn.tailwindcss.com"></script>` 减少加载时间和冲突

### Bug 4: Google Fonts 国内 fallback

- 添加 `<link rel="preconnect">` 预连接提示
- 字体加载失败时 fallback 到系统字体（已有 `sans-serif` fallback）

### Bug 5: 删除 fix_html.py