# 字体库说明

此目录存放视频字幕渲染所用字体文件。

## 推荐字体（繁体中文）

### NotoSansCJK-Bold（首选）
- 下载：https://github.com/googlefonts/noto-cjk/releases
- 文件名：NotoSansCJK-Bold.ttc 或 NotoSansCJKtc-Bold.otf
- 保存为：`NotoSansCJK-Bold.ttf`

### 思源黑體 Heavy
- 下载：https://github.com/adobe-fonts/source-han-sans
- 適用於繁體中文字幕

## 安装步骤

1. 下载字体文件
2. 保存到此目录，文件名保持与 config.yaml 中的 `font` 字段一致
3. 无需安装到系统，compose_video.py 会直接从此目录读取

## 备注

如果此目录没有对应字体，程序会尝试使用系统字体，
可能导致繁体字符无法正确显示。
