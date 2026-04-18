---
name: fix-layout-responsive
overview: 修复浏览器中页面布局错乱、无样式的问题，核心是加 min-width 约束 + 响应式修复，让页面在真实浏览器中和预览一致
todos:
  - id: add-layout-css
    content: 在 style 块末尾追加布局保护 CSS 规则（min-width、.layout、.grid-6、.grid-2、.grid-21）
    status: completed
  - id: replace-inline-styles
    content: 将 HTML 中 9 处内联布局 style 替换为 CSS 类
    status: completed
    dependencies:
      - add-layout-css
  - id: validate-browser
    content: 用 Playwright 截图验证 Chrome 和 Firefox 渲染效果
    status: completed
    dependencies:
      - replace-inline-styles
---

## 用户需求

浏览器（Chrome + Firefox）打开页面效果与 IDE 预览不一致：布局错位、元素挤在一起、看起来像没有样式。

## 问题诊断

完整读取 `index.html`（652行）后确认：CSS 语法正确、`:root` 正确、大括号平衡，问题不在 CSS 语法。

**根本原因：页面完全没有最小宽度约束，所有布局靠内联 `style="..."` 实现。**

- `grid-template-columns: repeat(6,1fr)` 在窄视口会压缩到每列极窄，内容挤压
- `grid-template-columns: 1fr 1fr` 双栏在窄窗口错位
- `max-width: 1280px; margin: auto` 容器没有 `min-width`，在小于 1280px 窗口自动收缩
- 预览工具（Electron/WebView）通常以固定宽视口渲染，不会触发这些问题
- 页面不是"没有样式"，而是"在浏览器窗口下布局塌陷"

## 核心修复

1. 给 `html`/`body` 加 `min-width` 防止布局塌陷
2. 提取重复的内联布局样式为 CSS 类
3. 关键 grid 布局添加 `min-width` 保护

## 修改文件

- `web/static/index.html` — 唯一需要修改的文件

## 技术方案

### 方案：在 CSS 中添加布局保护规则 + 提取内联样式为 CSS 类

**策略：** 不是做完整的响应式重构（工作量太大），而是用最小改动确保浏览器打开时不塌陷。

#### 1. CSS 块末尾追加布局保护规则

```css
/* ─── 布局保护 ─── */
html, body { min-width: 960px; overflow-x: auto; }
.layout { max-width: 1280px; margin: 0 auto; padding: 0 24px; }
.grid-6 { display: grid; grid-template-columns: repeat(6, 1fr); gap: 12px; }
.grid-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }
.grid-21 { display: grid; grid-template-columns: 2fr 1fr; gap: 16px; }
```

#### 2. 替换 HTML 中的内联布局 style 为 CSS 类

| 位置 | 原内联 style | 替换为 |
| --- | --- | --- |
| 导航内容容器 (L90) | `max-width:1280px;margin:auto;display:flex;...` | `class="layout" style="display:flex;..."` |
| Tab 导航容器 (L108) | `max-width:1280px;margin:auto;padding:0 24px` | `class="layout"` |
| Dashboard 容器 (L117) | `max-width:1280px;margin:auto;padding:24px` | `class="layout" style="padding:24px"` |
| 状态卡片 (L154) | `display:grid;grid-template-columns:repeat(6,1fr);gap:12px` | `class="grid-6"` |
| 双栏配置 (L156) | `display:grid;grid-template-columns:1fr 1fr;gap:16px` | `class="grid-2"` |
| Topics 容器 (L169) | `max-width:1280px;margin:auto;padding:24px` | `class="layout" style="padding:24px"` |
| 选题详情双栏 (L196) | `display:grid;grid-template-columns:2fr 1fr;gap:16px` | `class="grid-21"` |
| Pipeline 容器 (L223) | `max-width:1280px;margin:auto;padding:24px` | `class="layout" style="padding:24px"` |
| 步骤卡片 (L242) | `display:grid;grid-template-columns:repeat(6,1fr);gap:10px` | `class="grid-6" style="gap:10px"` |


#### 3. 关键效果

- 浏览器窗口 < 960px 时出现横向滚动条，而不是布局塌陷
- 页面内容始终以 960px~1280px 宽度居中显示
- 预览效果与浏览器效果一致

## 实现注意事项

- 不改动任何 JS 逻辑、API 调用、功能代码
- 只改 CSS 规则和 HTML 内联 style → CSS 类的替换
- 保持单文件架构不变
- 修改后需要重启服务器并 `Ctrl+Shift+R` 强制刷新验证