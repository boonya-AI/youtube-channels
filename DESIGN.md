---
version: alpha
name: 视频发布管理平台 · 设计系统
description: "参考 VoltAgent/awesome-design-md 中 linear.app 的 DESIGN.md。近黑画布 (#010102)、四级表面阶梯、发丝级边框、单一薰衣草蓝强调色 (#5e6ad2)，高信息密度的深色后台。无渐变、无玻璃态、无发光、无装饰性 emoji。适用于 AI 编码代理读取后生成风格一致的界面。"

colors:
  primary: "#5e6ad2"          # 单一强调色：品牌标、主按钮、焦点环、链接
  primary-hover: "#828fff"
  primary-focus: "#5e69d1"
  on-primary: "#ffffff"

  canvas: "#010102"           # 页面底色（近纯黑，带微弱蓝调）
  surface-1: "#0f1011"        # 顶栏、侧栏、输入框底
  surface-2: "#141516"        # 卡片、面板
  surface-3: "#18191a"        # hover / 提升态
  surface-4: "#191a1b"        # 最深提升表面

  hairline: "#23252a"
  hairline-strong: "#34343a"
  hairline-tertiary: "#3e3e44"

  ink: "#f7f8f8"              # 主文字 / 标题
  ink-muted: "#d0d6e0"        # 次要信息
  ink-subtle: "#8a8f98"       # 三级文字
  ink-tertiary: "#62666d"     # 禁用 / 脚注

  semantic-success: "#27a644"
  semantic-error: "#f85149"   # 后台功能性状态色，仅用于状态与校验，不作装饰
  semantic-warn: "#d29922"

typography:
  display:    "SF Pro Display, -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
  text:       "SF Pro Display, -apple-system, BlinkMacSystemFont, 'Segoe UI', 'PingFang SC', 'Microsoft YaHei', sans-serif"
  mono:       "ui-monospace, 'SFMono-Regular', 'Cascadia Code', 'Fira Code', Consolas, monospace"
  module-title: { fontSize: 18px, fontWeight: 600, lineHeight: 1.25, letterSpacing: -0.4px }
  panel-title:  { fontSize: 13px, fontWeight: 600, lineHeight: 1.30, letterSpacing: -0.2px }
  body:         { fontSize: 13px, fontWeight: 400, lineHeight: 1.50, letterSpacing: -0.05px }
  caption:      { fontSize: 11px, fontWeight: 400, lineHeight: 1.40, letterSpacing: 0 }
  button:       { fontSize: 12.5px, fontWeight: 500, lineHeight: 1.20, letterSpacing: 0 }
  numeric:      { fontVariantNumeric: tabular-nums }

spacing:
  base: 4px
  xxs: 4px
  xs: 8px
  sm: 12px
  md: 16px
  lg: 24px
  xl: 32px
  xxl: 48px

rounded:
  xs: 4px      # 徽章、chip
  sm: 6px      # 内联标签、小控件
  md: 8px      # 按钮、输入框
  lg: 12px     # 卡片、面板
  xl: 16px     # 大型容器
  pill: 9999px # 状态药丸（仅状态用）

components:
  button-primary:   { background: "#5e6ad2", text: "#ffffff", padding: "8px 14px", radius: "8px" }
  button-secondary: { background: "#0f1011", text: "#f7f8f8", border: "1px solid #23252a", padding: "8px 14px", radius: "8px" }
  card:             { background: "#141516", border: "1px solid #23252a", radius: "12px", padding: "18px 20px" }
  input:            { background: "#0f1011", border: "1px solid #23252a", radius: "8px", padding: "8px 12px" }
  nav:              { background: "#0f1011", borderBottom: "1px solid #23252a", height: "56px" }
  sidebar:          { background: "#0f1011", borderRight: "1px solid #23252a", width: "214px" }
  modal-scrim:      { background: "rgba(0,0,0,.7)" }   # 实色遮罩，不用 blur
  focus-ring:       { outline: "2px solid rgba(94,105,209,.5)", outlineOffset: "2px" }
---

## 1. Visual Theme & Atmosphere

近黑画布上的**软件工艺感**：密、技术、安静。页面底色是 `#010102`（不是纯黑），层级完全靠四级表面阶梯与 1px 发丝边框表达，**不用投影堆叠**、不用渐变、不用玻璃态、不用发光。全站只有一个彩色强调色 `#5e6ad2`（薰衣草蓝），只出现在品牌标、主按钮、焦点环、链接与选中态；其余一律中性灰。

这是**后台/管理界面**，不是营销页：信息密度优先，卡片是承载数据的容器，不做留白表演。标题与数值用负字距与等宽数字，中文回退到系统黑体。禁止 emoji 作为图标，统一使用 1.5–2px 描边的 SVG 线性图标（Feather 风格），激活态可换填充。

## 2. Color Palette & Roles

| 角色 | 值 | 用途 |
|---|---|---|
| canvas | `#010102` | 页面底色，锚点表面 |
| surface-1 | `#0f1011` | 顶栏、侧栏、输入底、次级按钮 |
| surface-2 | `#141516` | 卡片、面板默认 |
| surface-3 | `#18191a` | hover、提升、选中 |
| surface-4 | `#191a1b` | 最深提升表面 |
| hairline | `#23252a` | 卡片边框、分隔线 |
| hairline-strong | `#34343a` | 输入焦点、强边框 |
| ink | `#f7f8f8` | 标题、正文 |
| ink-muted | `#d0d6e0` | 次要信息 |
| ink-subtle | `#8a8f98` | 三级文字、表头 |
| ink-tertiary | `#62666d` | 禁用、脚注（仅作弱化，不承载关键可读性） |
| primary | `#5e6ad2` | 唯一强调色 |
| semantic-success | `#27a644` | 成功状态 |
| semantic-error / warn | `#f85149` / `#d29922` | 后台功能性状态与校验，不作装饰 |

**规则**：一个视图只出现一个强调色；次要操作保持中性；状态不能只靠颜色，必须配文字或图标；标题保持中性色，品牌色留给链接与动作。

## 3. Typography Rules

- 字体：Linear Display/Text 的回退栈 `SF Pro Display, -apple-system, … , PingFang SC, Microsoft YaHei`；代码、ID、命令、日志、数值用 mono 栈。
- 层级：模块标题 18/600/1.25/-0.4px；面板标题 13/600/1.30/-0.2px；正文 13/400/1.5/-0.05px；说明 11/400/1.4；按钮 12.5/500/1.2。
- 标题用 `text-wrap: balance`，正文用 `text-wrap: pretty`；标题行高收紧到 1.2 左右，大字号负字距更明显。
- **数字一律 `font-variant-numeric: tabular-nums`**（表格、指标卡、统计值），保证纵向对齐。
- 标签用 sentence case，不用全大写；全站不用 emoji 装饰。
- 次要文字要有足够对比度，关键说明不用 `ink-tertiary`。

## 4. Component Stylings

- **按钮**：主按钮 `#5e6ad2` + 白字；次按钮 `surface-1` + `hairline` 边框；ghost 透明；危险/成功为描边变体。统一 `8px 14px`、`radius 8px`。`:active` 给 `scale(.96)` 的按压反馈；`:focus-visible` 给 2px 焦点环；禁用 `opacity .45`。
- **卡片/面板**：`surface-2` + 1px `hairline` + `radius 12px` + `18px 20px` 内边距；hover 只变边框到 `hairline-strong`，不抬升、不加阴影。
- **输入**：`surface-1` + `hairline`，`8px 12px`，`radius 8px`；聚焦保留表面，只加 2px 焦点环（50% 不透明度）。**每个字段必须有可见 label**，placeholder 不能替代 label；校验错误贴近对应字段显示。
- **导航**：顶栏 `surface-1`、56px 高、底边框；侧栏 214px、右边框；菜单项激活态用 `primary` 的低透明填充 + 边框，不用色块铺满。
- **表格**：表头 `ink-subtle` 11.5px，行分隔用 hairline，hover 换 `surface-3`；数字等宽。
- **状态徽章**：`radius 4px`、点 + 文字，语义色低透明背景；绝不只靠颜色。
- **弹窗**：实色遮罩 `rgba(0,0,0,.7)`，**不用 backdrop-filter blur**；容器 `surface-2` + hairline + `radius 12px`；破坏性操作必须先确认。
- **Toast**：右上角，左侧 3px 语义色条，短距离滑入，`ease-out`。
- **空状态**：给**一个明确动作**（按钮），不要只放一句说明。

## 5. Layout Principles

- 基数 4px；刻度 4 / 8 / 12 / 16 / 24 / 32 / 48。
- 内容最大宽度 1440px，左右 28px 页边距；侧栏固定 214px。
- 卡片内 18–24px 内边距，面板之间 12–16px 间隙；分组优先用**间距**而非分隔线。
- 相邻带边框控件之间留约 12px；全宽按钮不贴边，留在页边距内。
- 网格：6 列步骤卡、2 列等宽、2:1 双栏；`html, body` 设 `min-width: 960px` 防窄窗塌陷。
- 长标题用 `line-clamp`/`truncate`；技术字符串允许换行或滚动。

## 6. Depth & Elevation

| 级别 | 处理 | 用途 |
|---|---|---|
| 0 | 无边框无阴影 | 正文、纯文本区 |
| 1 | surface-2 + 1px hairline | 默认卡片、面板 |
| 2 | surface-3 + hairline-strong | featured / hover |
| 3 | surface-4 | 下拉、浮层 |
| 4 | 2px `primary-focus` 50% 焦点环 | 键盘焦点 |

**深度靠表面阶梯 + 发丝边框，不靠投影。** 禁止大气渐变、聚光卡片、发光主按钮。浮层（toast/modal）可用极轻的黑色阴影表达层级，但要克制。

## 7. Do's and Don'ts

**Do**
- 保留 `#010102` 作为锚点画布；四级表面阶梯逐级使用，不跳级。
- 薰衣草蓝只用于：品牌标、主按钮、焦点环、链接强调、选中态。
- 标题 600 / 正文 400 搭配，标题负字距；数字等宽。
- 可见焦点环、`prefers-reduced-motion` 降级、状态配文字。
- 首屏入场可用 `ease-out`；高频交互（Tab 切换）保持即时无动画。

**Don't**
- 不做浅色版；不用强调色铺卡片或区块背景。
- 不引入第二个彩色强调色（营销色）；语义色仅用于功能状态。
- 不加渐变、玻璃态模糊、发光阴影、emoji 图标。
- 不把 CTA 做成药丸圆角；不用纯黑 `#000000` 当画布。
- 不用 scale(0) 入场；不用 spring 做反馈（用 ease-out）。

## 8. Responsive Behavior

- 桌面优先：`< 960px` 触发横向滚动而非布局塌陷。
- 侧栏固定不折叠；主区 `min-width: 0` 自适应。
- 带边框控件点击区不小于 32px（桌面后台），移动端触控目标 44px。
- 表格用 `.table-wrap` 横向滚动；滚动列表可给边缘渐隐提示。
- 尊重 `prefers-reduced-motion`：关闭全部过渡与关键帧动画。

## 9. Agent Prompt Guide

**快速色参考**：画布 `#010102` · 表面 `#0f1011 / #141516 / #18191a / #191a1b` · 边框 `#23252a / #34343a` · 文字 `#f7f8f8 / #d0d6e0 / #8a8f98 / #62666d` · 强调 `#5e6ad2`（hover `#828fff`，focus `#5e69d1`）· 成功 `#27a644`。

**即用提示**
- 「按 DESIGN.md 新增一个数据面板：surface-2 卡片、12px 圆角、hairline 边框、表头 ink-subtle、数值 tabular-nums。」
- 「按 DESIGN.md 补一个空状态：一句说明 + 一个主按钮动作，不要 emoji。」
- 「按 DESIGN.md 审查这段 CSS：检查是否有渐变、发光、第二强调色、纯黑画布、药丸 CTA。」

**实现位置**：`web/static/css/style.css`（token 在 `:root`）、`web/static/index.html`（入口）、`web/static/components/`（组件）、`web/static/js/app.js`（动态渲染）。修改后递增 `index.html` 中 `?v=` 版本号使缓存失效。
