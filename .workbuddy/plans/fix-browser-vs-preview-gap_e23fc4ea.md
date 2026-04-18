---
name: fix-browser-vs-preview-gap
overview: 修复浏览器打开效果与预览不一致的问题：Google Fonts 国内加载失败导致 fallback 字体难看、backdrop-filter 兼容性、缓存问题等
todos:
  - id: replace-google-fonts
    content: 移除 Google Fonts，替换为跨平台系统字体栈
    status: completed
  - id: add-webkit-prefix
    content: backdrop-filter 添加 -webkit- 前缀兼容
    status: completed
  - id: add-cache-control
    content: "FastAPI 静态文件添加 Cache-Control: no-cache 头"
    status: completed
  - id: validate-chrome
    content: 启动服务器在 Chrome 中验证效果
    status: completed
    dependencies:
      - replace-google-fonts
      - add-webkit-prefix
      - add-cache-control
---

## 用户需求

预览（IDE 内置预览）效果很专业，但 Chrome 浏览器打开看到的效果不一样，差异明显

## 核心问题

1. **Google Fonts 在国内无法加载**（主因）— 页面指定 `font-family: 'Noto Sans TC', sans-serif`，但 `fonts.googleapis.com` 在国内直连超时，30s 后 fallback 到系统 sans-serif（微软雅黑），字重/行高差异导致整体"变丑"
2. **backdrop-filter 缺少 -webkit- 前缀** — 部分 Chrome 版本需要 `-webkit-backdrop-filter`
3. **浏览器缓存旧版本** — 修改了文件但 Chrome 可能缓存了之前 `::root` 错误的版本
4. **Google Fonts 阻塞渲染** — 3 个外部请求（preconnect x2 + 字体文件）在国内网络下拖慢首屏加载

## 修复目标

- 零外部字体依赖，秒加载
- 视觉效果在 Chrome 中与预览一致
- 防缓存机制

## Tech Stack

- 纯 HTML + CSS + Vanilla JS（无框架，现有架构不变）
- FastAPI 后端不变

## Implementation Approach

采用系统字体栈方案，彻底移除 Google Fonts 依赖。原因：

- 国内环境 Google Fonts 直连不通，即使用国内镜像也有延迟
- 系统字体栈零网络请求，秒加载
- Windows 有微软雅黑、macOS 有苹方，都是高质量中文字体
- 预览工具（Electron/Chromium）能加载 Noto Sans TC 是因为走代理或有缓存

## Implementation Notes

- 修改 `web/static/index.html` 第 7-9 行（移除 Google Fonts）和第 13 行（替换 font-family）
- `.glass` 和 `.toast` 的 `backdrop-filter` 加 `-webkit-` 前缀
- 在页面 head 添加 meta 版本号，CSS 文件无独立文件所以通过 HTML 注释标记版本
- 在 FastAPI 后端给静态文件响应加 `Cache-Control: no-cache` 头，防止开发期间缓存问题

## Directory Structure

```
web/static/index.html  # [MODIFY] 移除 Google Fonts，替换为系统字体栈，加 -webkit- 前缀
web/api.py             # [MODIFY] 静态文件挂载加 Cache-Control 头
```