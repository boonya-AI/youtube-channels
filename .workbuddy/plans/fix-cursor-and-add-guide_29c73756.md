---
name: fix-cursor-and-add-guide
overview: 修复光标手型泛滥问题+添加操作步骤引导说明
design:
  architecture:
    framework: html
  fontSystem:
    fontFamily: system-ui
    heading:
      size: 24px
      weight: 700
    subheading:
      size: 18px
      weight: 600
    body:
      size: 14px
      weight: 400
  colorSystem:
    primary:
      - "#6366F1"
      - "#818CF8"
      - "#4F46E5"
    background:
      - "#0F0F1A"
      - "#1A1A2E"
      - "#16213E"
    text:
      - "#E2E8F0"
      - "#94A3B8"
      - "#64748B"
    functional:
      - "#22C55E"
      - "#EF4444"
      - "#F59E0B"
      - "#3B82F6"
todos:
  - id: fix-cursor-and-guide
    content: 修复 index.html 光标问题 + 添加操作步骤引导条
    status: completed
---

## 用户需求

1. 页面光标全是手型(pointer)，只有可操作元素才应显示手型
2. 添加操作步骤引导说明，让用户知道如何使用系统

## 核心功能

- 修复光标：不可点击元素使用默认光标，仅按钮、链接、可点击行使用手型
- 操作引导：在 Dashboard 页面顶部添加步骤引导卡片，说明完整操作流程（选择频道 -> 生成/查看选题 -> 执行流水线 -> 查看日志）

## Tech Stack

- 仅修改 `web/static/index.html`，纯前端 CSS + HTML + JS 修改
- 无新增依赖，无新增文件

## Implementation Approach

### 光标修复策略

1. **全局添加 `cursor:default`**：在 `body` 和 `.glass` 上显式设置 `cursor:default`，防止继承异常
2. **移除不可点击元素的 `glass-hover`**：Dashboard 状态统计卡片（6个数字卡）不可点击，移除 `glass-hover` 类
3. **步骤卡片 `.step-card`**：不可点击（仅展示进度），设 `cursor:default`
4. **保留手型的元素**：

- `.btn` — 按钮（已有 cursor:pointer）
- `.tab-btn` — Tab 按钮（已有 cursor:pointer）
- `select` / `input` — 表单控件（浏览器默认就有正确光标）
- 可点击表格行（热门选题/选题列表）— 保留 cursor:pointer，并加 hover 视觉提示

5. **新增 `.glass-glow` 类**：替代 `.glass-hover`，只做发光效果不加 cursor:pointer，用于不可点击但需 hover 视觉反馈的卡片
6. **新增 `.clickable` 类**：统一可点击行的样式，cursor:pointer + hover 变色

### 操作引导设计

在 Dashboard Tab 页顶部（状态卡片之上）添加一个水平步骤引导条：

- 4 个步骤节点，用箭头/线连接：选择频道 -> 生成选题 -> 执行流水线 -> 查看结果
- 每个步骤有编号、简短说明、对应操作提示
- 当用户完成某步骤时（如已选频道），对应节点变亮/变绿
- 整体使用 `.glass` 玻璃态风格，简洁不占太多空间

## Directory Structure

```
d:\code\youtube-channels\
├── web/
│   └── static/
│       └── index.html    # [MODIFY] 修复光标 + 添加操作引导步骤条
```

## 设计风格

延续现有深色科技感 Dashboard 风格，操作引导条使用玻璃态卡片 + 渐变步骤节点。

## 页面改动

### Dashboard 顶部新增：操作步骤引导条

- 水平排列 4 个步骤节点，节点间用虚线/渐变线连接
- 每个节点：圆形编号 + 标题 + 副标题说明
- 当前激活步骤高亮（主色渐变），未完成步骤暗淡
- 步骤 1: 选择频道 - 右上角选择你要操作的频道
- 步骤 2: 生成选题 - 在「选题管理」中 AI 生成选题
- 步骤 3: 执行流水线 - 在「流水线」中执行各步骤
- 步骤 4: 查看结果 - 实时日志输出与结果追踪

### 光标修复

- 全局默认 cursor:default
- 只有按钮、可点击行、Tab 按钮保持 cursor:pointer
- 状态统计卡片、步骤卡片、普通面板移除手型