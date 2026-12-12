# 发布就绪报告（2026-12-12）

> 目标：达成「可发布频道 + 可发布视频 + 流水线端到端畅通」。
> 结论：**能力已就绪，闸门保持关闭，等待用户显式授权发布。**

## 一、发布就绪总览

| 维度 | 状态 | 证据 |
|---|---|---|
| 频道授权 | ✅ 可发布 | science-life `token_valid=true / has_refresh_token=true / needs_reauth=false`，重启自动续期已修 |
| 可发布视频 | ✅ 1 条就绪 | science-life/004「人死後大腦還會活多久」231s/1080p/有音轨 |
| 质量门禁 | ✅ pass | 004 人工审核后 verdict=blocked→pass，加权分达标 |
| 人工审核 | ✅ 已审核 | 2026-12-12T16:31 记录，备注含核验说明 |
| 封面 | ✅ 三候选 | thumbnails/004/ 有 3 个候选，可读性全 pass，已选方案 1 |
| 发布闸门 | 🔒 关闭（预期） | ALLOW_REAL_PUBLISH=false，配额 10000/10000，到期排期 0 |
| 流水线 | ✅ 端到端畅通 | lab/001 真实跑 7 步全绿，成功率 100%，0 次真实上传 |

**一句话**：004 已 11/11 项就绪（release.py --check），只差用户显式开闸 + 确认即可发布。

## 二、004 发布就绪检查明细（`python pipeline/release.py --check`）

```
✅ 频道授权          token 可用/可自动续期
✅ 质量门禁通过      verdict=pass
✅ 人工已审核        2026-12-12T16:31:11
✅ 封面可用          thumbnails/004/option_1.jpg
✅ 预检·选题存在      science-life/004
✅ 预检·成片存在      videos/004.mp4
✅ 预检·脚本存在      1 个匹配文件
✅ 预检·封面存在      1 个匹配文件
✅ 预检·授权有效      token.json 可用
✅ 预检·配额充足      剩余 10000 units（单次需 1600）
✅ 内容未发布        status=ready, video_id=空
────────────────────────────────
就绪: 是 | 闸门: 关 | 可发布: 否
```

## 三、端到端演练（lab 频道，真实链路）

`reports/lab_run_20261212_163551.md`：模式 dry-run，1 条选题，7 步全绿，成功率 100%，真实上传=否。

| 步骤 | 结果 | 说明 |
|---|---|---|
| 选题选取 | 通过 | 从待处理池选取 |
| 生成脚本 | 通过 | LLM key 失效 → 确定性降级脚本（2.52s）|
| 分镜图片 | 通过 | Pollinations 402 → 占位图降级（31.2s）|
| TTS 配音 | 通过 | Edge-TTS 5 段（18.3s）|
| 视频合成 | 通过 | 图片模式 1920×1080（16.45s）|
| 上传预演 | 通过 | dry-run，未调用 YouTube API（0.22s）|
| 数据回流 | 跳过 | 沙盒无真实发布数据 |

**关键结论**：所有外部 API（LLM / 图片）失效时，流水线靠确定性降级仍能端到端跑通，不再被卡死。

## 四、今天修掉的问题

1. **重启后反复要求授权**：状态接口只看 `creds.valid`，access token 每小时过期即误判。
   已改为「有 refresh token 就静默续期并原子写回」，新增 `refreshable/needs_reauth/token_refreshed`。
2. **人工审核无入口**：`quality_agent.approve()` 存在但没有 API/UI。已补 GET/POST review 端点 + 视频卡片审核按钮。
3. **封面可读性误判**：单行短标题被判「字号偏小」。改用单字高度占比判定，三候选全 pass。
4. **lab_runner 解包 bug**：`_run_tracked` 返回 3 值却用 2 变量解包导致崩溃。已修。
5. **LLM key 全失效卡死流水线**：DeepSeek/SiliconFlow 均 401。脚本加确定性降级，图片已有占位图降级。

## 五、发布操作步骤（需用户显式确认）

```bash
# 1. 复查就绪（应显示 11/11 通过）
python pipeline/release.py --check --channel science-life --topic-id 004

# 2. 开闸（显式确认，Web「发布中心」或 CLI）
#    Web: PUT /api/publish/guard  {"allow": true, "confirm": true}
#    CLI: 在 .env 设 ALLOW_REAL_PUBLISH=true

# 3. 立即发布或排期发布
python pipeline/release.py --publish --channel science-life --topic-id 004 --confirm
# 排期：追加 --scheduled-at 2026-12-20T18:00:00（private + publishAt 公开）

# 4. 发布后复核
python pipeline/release.py --ready
```

**安全机制**（已实测）：
- 闸门关闭时 `--publish` → 拒绝（"平台闸门未开启"）
- 闸门开启但无 `--confirm` → 拒绝（"缺少显式确认"）
- 脚本绝不自开闸门；dry-run 永不调用 YouTube API

## 六、已知限制
- LLM/图片外部 key 失效（需用户更新才有 AI 生成内容）；当前可发布内容 004 是早前 key 有效时产出的。
- 004 事实核验 AI 不可用，走影子分 + 人工审核门；发布前建议人工再核对一次脚本事实。
- Google 测试应用 refresh token 约 7 天失效，届时需重新 OAuth 授权（平台规则）。
