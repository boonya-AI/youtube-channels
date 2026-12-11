# YouTube 频道自动化系统 · 操作手册

> 整理日期：2026-12-11
> 用途：记录系统现状、授权步骤、发布流程、断点续跑与故障排查，防止遗忘。
> 适用频道：`science-life`（繁体中文科普频道）

---

## 目录

1. [当前状态速览](#1-当前状态速览)
2. [系统概览：7 步流水线](#2-系统概览7-步流水线)
3. [环境准备与服务启动](#3-环境准备与服务启动)
4. [YouTube OAuth 授权（核心卡点）](#4-youtube-oauth-授权核心卡点)
5. [一键验证与拉取真实数据](#5-一键验证与拉取真实数据)
6. [发布视频与断点续跑](#6-发布视频与断点续跑)
7. [数据分析：能看什么、看不到什么](#7-数据分析能看什么看不到什么)
8. [常见问题排查](#8-常见问题排查)
9. [代码修复记录（2026-12-10）](#9-代码修复记录2026-12-10)
10. [GitHub 仓库说明](#10-github-仓库说明)
11. [附录：命令速查表](#附录命令速查表)

---

## 1. 当前状态速览

| 项目 | 状态 |
|---|---|
| 选题→脚本→图片→配音→视频（前 5 步） | ✅ 已跑通，001/002/004 三个 MP4 已生成 |
| 第 6 步 上传 / 第 7 步 分析 | ⚠️ 代码就绪，但**一次都没真实跑过** |
| OAuth 凭据 `credentials.json` / `token.json` | ❌ 都不存在（**当前唯一真正的拦路虎**） |
| 数据库 67 个选题 | 65 pending / 1 producing / 1 scheduled / **0 published** |
| Web 服务 | 启动命令见第 3 节（默认未常驻） |
| GitHub | 已提交推送，提交号 `69a0c6a`，**私有仓库** `boonya-AI/youtube-channels` |

**一句话结论**：技术侧的坑已全部填平，现在瓶颈 100% 在授权——去 Google Cloud 下载 `credentials.json`，在网页完成授权，把 001 传上去，把 0 变成 1。

---

## 2. 系统概览：7 步流水线

```
generate_topics.py → generate_script.py → generate_images.py → synthesize_audio.py
→ compose_video.py → upload.py → analytics.py
       ①选题      ②脚本       ③图片        ④配音        ⑤视频      ⑥上传     ⑦分析
```

- 统一编排入口：`pipeline/run_daily.py`，支持分步确认（默认）和 `--yes` 全自动。
- 关键路径：
  - 项目根目录 `ROOT` = `D:\AI\python\projects\youtube-channels`
  - 频道目录 `channels/{channel-name}/`
  - 选题状态流：`pending → scripting → producing → scheduled → published`
  - 脚本格式：Part 1（标题）/ Part 2（脚本）/ Part 3（描述）/ Part 4（标签）
- Web 界面：FastAPI + 原生 HTML，入口 `web/api.py`。
- **界面结构（四大模块）**：左侧菜单为主导航，模块内部用子 Tab 切换。
  - 📺 **频道管理**：频道列表（新建频道、独立凭据/token、授权状态、产物统计）＋ 频道设置（原「设置」页，含 4 个配置分区与 YouTube 授权）
  - 🎞️ **视频管理**：视频列表（选题＋成片＋发布状态统一视图）＋ 选题管理（原选题页）
  - 🧰 **转换工具**：字幕提取 / 音频转文字 / 文字转语音 / 文生图
  - 🚀 **流水线**：7 步自动化生产（选题→脚本→图片→配音→视频→上传→分析）
- 频道隔离：每个频道是 `channels/{name}/` 独立目录，各自持有 `credentials.json` + `token.json`，互不干扰。

---

## 3. 环境准备与服务启动

### 3.1 用对 Python 环境（关键）

系统默认 `python` 是 3.13 且**没装任何依赖**。项目真正的环境是 **Python 3.9**：

```
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe
```

已在该环境安装：FastAPI / uvicorn / edge-tts / imageio-ffmpeg / Google API 三件套
（`google-api-python-client`、`google-auth-oauthlib`、`google-auth-httplib2`）。

> 如需重装 Google 依赖：
> ```
> "C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe" -m pip install google-api-python-client google-auth-oauthlib google-auth-httplib2
> ```

### 3.2 启动 Web 服务

```bash
cd d:\AI\python\projects\youtube-channels
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m uvicorn web.api:app --host 127.0.0.1 --port 7860
```

- 打开 http://127.0.0.1:7860
- API 文档：http://127.0.0.1:7860/docs（33 个路由）
- 确认在线：`curl http://127.0.0.1:7860/api/youtube/status/science-life`

---

## 4. YouTube OAuth 授权（核心卡点）

### 4.1 先搞懂两个文件（少走弯路）

| 文件 | 来源 | 要不要你手动配 |
|---|---|---|
| `credentials.json` | 在 Google Cloud Console 创建 OAuth 客户端后**下载** | ✅ 你要下载并上传 |
| `token.json` | 完成授权后程序**自动生成** | ❌ 不用管 |

**你全程只在 Google Cloud 干一件事：下载 `credentials.json`。** token 是授权时程序自己写的。

### 4.2 第一段：建项目 + 开 API（约 5 分钟）

1. 打开 `console.cloud.google.com`，用**你打算运营频道的那个 Google 账号**登录。
2. 顶部「选择项目」→「新建项目」→ 名称填 `science-life` → 创建。
   ⚠️ 确认右上角项目名已切到你刚建的项目，后面所有配置都挂在这个项目下。
3. 左侧 ☰ →「API 和服务」→「库」，搜并启用**两个** API：
   - `YouTube Data API v3`
   - `YouTube Analytics API` ← 别漏，漏了分析权限会授权失败。

### 4.3 第二段：配置 OAuth 同意屏幕（坑都在这）

4. 「API 和服务 → OAuth 同意屏幕」→ 用户类型选 **外部（External）** → 创建。
5. 填表单：
   - 应用名称：`科學的人生`
   - 用户支持邮箱 / 开发者联系邮箱：都填你自己的 Gmail
   - 范围（Scopes）：**跳过**（授权时会自动带出）
   - **测试用户：点「+ ADD USERS」把你要用的那个 Google 邮箱加进去** ← 不加必报 `403 access_denied`
   - 保存并继续。

### 4.4 第三段：拿 credentials.json

6. 「API 和服务 → 凭据 → + 创建凭据 → OAuth 客户端 ID」
   - 应用类型：**桌面应用程序**（跟代码匹配）
   - 名称随意 → 创建 → 弹窗里点**下载 JSON**。
7. 用记事本打开下载的 JSON，**全选复制全部内容**。

### 4.5 第四段：贴进网页，token 自动生成

8. 先按第 3 节启动服务。
9. 打开 http://127.0.0.1:7860 → 左侧「频道管理」→ 选中频道 → 子 Tab「频道设置」→ YouTube 频道授权 → 粘贴凭据内容 → 「上传凭据」。
10. 点「授权 YouTube 频道」→ 登录 Google → 出现"未验证应用"就点 **高级 → 继续** → 同意授权。
11. 页面显示「授权成功」+ 频道名和 ID → 回设置页应看到：credentials ✅、token ✅、channel_id ✅。

做完第 11 步，告诉我，我帮你跑第 5 节的验证脚本。

---

## 5. 一键验证与拉取真实数据

授权完成后，运行 `pipeline/verify_youtube.py`（已写好，token 验证 + 拉数据一条命令搞定）：

```bash
cd d:\AI\python\projects\youtube-channels
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe pipeline\verify_youtube.py --channel science-life
```

它会做三件事：
1. 检查凭据文件；token 过期会自动刷新并回写。
2. 拉频道数据：订阅数、总观看、视频数。
3. 拉视频数据：播放 / 点赞 / 评论（优先取数据库已发布视频，没有就从频道最近上传兜底）。

> 加 `--mock` 可用虚构数据预览输出样式（演示数字不要当真）：
> `...python.exe pipeline\verify_youtube.py --channel science-life --mock`

> ⚠️ 注意：当前频道 0 条视频、数据库 0 条 published，即使 token 通了也只能从"频道最近上传"兜底——而频道是空的。所以先授权、先发 001，这个脚本才有数据可拉。

---

## 6. 发布视频与断点续跑

### 6.1 发布视频

```bash
# 全自动跑完整条流水线
python pipeline/run_daily.py -c science-life -t 001 -y

# 分步确认模式（每步问 Y/N）
python pipeline/run_daily.py -c science-life -t 001
```

### 6.2 断点续跑（断一环也能安全继续）

流程支持 `--step N` 从第 N 步接着跑：

```bash
# 第 6 步失败/中断后，只重跑上传（已上传会自动跳过，不会重复视频）
python pipeline/run_daily.py -c science-life -t 001 --step 6 -y

# 从第 5 步往下接着跑
python pipeline/run_daily.py -c science-life -t 001 --step 5 -y
```

已修复的三道防线（详见第 9 节）：

1. **上传幂等**：`video_id` 已存在就跳过并返回原链接，绝不重复上传；新增 `--force` 才强制重传。
2. **文件兜底**：Web 前置检查改为"状态记录 **或** 实际产物文件存在即放行"，CLI 和 Web 状态合流。
3. **图片/脚本跳过**：已存在的产物不重复生成，省 API 调用。

### 6.3 两个仍需留意的点（未改，避免过度改动）

- **Step 2 脚本**：`--yes` 模式下脚本已存在会**重新生成覆盖**。如果你手动改过脚本，别用 `--yes` 从第 2 步跑。
- **Step 5 视频合成**：每次重跑都会重新合成覆盖，安全但耗时。

---

## 7. 数据分析：能看什么、看不到什么

### 7.1 已实现（`analytics.py` + Data API）

- 批量拉视频 statistics（每批 50）：播放 / 点赞 / 评论。
- 爆款检测（默认阈值 1 万播放）、每日快照（同日去重）、Markdown 周报（本周增量 / 最佳视频）、播放量回写数据库。
- 支持 mock 数据模式。

### 7.2 Analytics 报表接口（2026-12-11 已接入并真实跑通）

`analytics.py` 和 `verify_youtube.py` 已接入 **YouTube Analytics API `reports().query`**，能拿到：

- ✅ 平均观看时长（`averageViewDuration`，秒）
- ✅ 平均观看百分比（`averageViewPercentage`，即观众平均看完多少）
- ✅ 总观看分钟数（`estimatedMinutesWatched`）

实现细节与踩坑：
- 日期区间用 **2020-01-01 起的长区间** + end 前推 2 天（数据延迟）。短区间（如近 28 天）在稀疏数据下会被 API 判为 `not supported`。
- 报表按 `dimensions=video` + `filters=video==...` 分组查询。
- **拿不到就留空**：API 故障、字段缺失、数据不足时字段为 `None`（显示破折号），绝不报错中断主流程。

### 7.3 仍拿不到的指标（API 能力边界）

- ❌ **点击率（CTR）**：需要 `impressions` 指标，但 YouTube Analytics API 不支持该指标名（实测报 `Unknown identifier (impressions)`），CTR 无从计算，字段恒为空。
- ❌ **留存曲线**：需按 `elapsedVideoTimeRatio` 维度另做单视频查询，尚未实现。

> 说明：CTR 和留存是推荐算法很看重的指标，但 CTR 受 API 限制暂时拿不到；已有的人均观看时长 + 观看比例已足够判断内容质量。

---

## 8. 常见问题排查

| 现象 | 原因与处理 |
|---|---|
| `403 access_denied` | 同意屏幕没加测试用户 → 回 4.3 第 5 步把你的 Google 邮箱加进测试用户 |
| `redirect_uri` 不匹配 | 4.4 要选「桌面应用程序」；若误选「Web 应用」，需加授权重定向 URI `http://localhost:7860/api/youtube/callback` |
| `API not enabled` | 回 4.2 确认 YouTube Data API v3 和 YouTube Analytics API 都启用 |
| 授权窗口没弹出 | 浏览器地址栏右侧允许弹窗，再点一次按钮 |
| Web 前置检查拦住、说"视频未完成" | 已修复（文件兜底）；若仍异常，检查产物文件是否真的在 `channels/science-life/...` 下 |
| 重跑上传怕重复视频 | 已做幂等；不放心就确认 `video_id` 已回写数据库 |

---

## 9. 代码修复记录（2026-12-10）

> 提交号 `69a0c6a`：`fix: 发布链路断点续跑容错与 OAuth scope 统一`

| 文件 | 改动 |
|---|---|
| `pipeline/state.py` | ① 修 `STEP_DEPS` 拼写错误（应为 `STEP_DEFS`，否则查进度 NameError）；② 修 `audio_dir.exists` 少括号；③ 前置检查改为"状态记录 **或** 产物文件存在即放行"，CLI 与 Web 状态合流 |
| `pipeline/upload.py` | ① 上传幂等：已上传跳过、新增 `--force`；② 统一 OAuth scope 为完整 3 个 |
| `pipeline/analytics.py` | 统一 OAuth scope（与 upload / Web 一致，避免共用 token.json 反复失效） |
| `pipeline/verify_youtube.py` | 新增：一键 token 验证 + 数据拉取脚本 |

**为什么统一 scope**：上传脚本原本声明 2 个权限、分析 2 个、Web 3 个，却共用同一个 `token.json`。结果命令行授权完、Web 再授权，token 互相失效。现在三处都声明完整 3 个权限。

> 注：库里 001/002/004 三个 MP4 都在，但状态是 pending/scheduled/producing 而非 published——这是早期视频在状态同步逻辑加入前生成的**历史遗留**，不是代码 bug。合成视频后代码本就会自动置为 `scheduled`。未擅自改数据。

---

## 10. GitHub 仓库说明

- 地址：https://github.com/boonya-AI/youtube-channels
- 分支：`master`；本地 HEAD 与 `origin/master` 一致（推送成功）。
- **仓库是私有的**：匿名访问网页和 API 都返回 404（GitHub 对私有仓库未登录访问就是 404，不是 403）。
  - 看不到时：用 **`boonya-AI` 账号登录** GitHub 再打开；若登录的是别的账号也会 404。
  - 想公开：Settings → General → Danger Zone → Change repository visibility → Public。
- 提交采取"精准提交"：只提交本次会话改的代码，工作区仍有大量历史遗留改动（temp/、test_*.py、debug_*.py 等调试文件）未提交，避免污染仓库。
- `.gitignore` 已挡住 `.env`、`credentials.json`、`token.json` 等敏感文件。

---

## 附录：命令速查表

```bash
# 进入项目
cd d:\AI\python\projects\youtube-channels

# 启动 Web 服务
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe -m uvicorn web.api:app --host 127.0.0.1 --port 7860

# 检查授权状态
curl http://127.0.0.1:7860/api/youtube/status/science-life

# 一键验证 + 拉数据（授权完成后）
C:\Users\Administrator\AppData\Local\Programs\Python\Python39\python.exe pipeline\verify_youtube.py --channel science-life

# 全流程发布
python pipeline/run_daily.py -c science-life -t 001 -y

# 断点续跑（从第 6 步上传开始）
python pipeline/run_daily.py -c science-life -t 001 --step 6 -y

# 强制重传（慎用，会重复上传）
python pipeline\upload.py -c science-life -t 001 --force
```

---

**下一步清单**（照着做）：

- [ ] Google Cloud 建项目、开两个 API、配同意屏幕（加测试用户）、下载 `credentials.json`
- [ ] 启动服务 → 左侧「频道管理」→ 子 Tab「频道设置」→ 上传凭据 → 授权 → 看到三个 ✅
- [ ] 告诉我，我帮你跑 `verify_youtube.py` 拉真实数据
- [ ] 把 001 传上去，0 → 1，再谈点击率和下一条选题
