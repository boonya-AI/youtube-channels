# 背景音乐库说明

此目录存放视频背景音乐（BGM），供 compose_video.py 随机选取使用。

## 文件格式

支持：MP3 / WAV / OGG

## 音乐风格建议

- 轻松科普风格（好奇、探索感）
- 无版权或 CC BY 授权
- 时长建议：60-300秒（程序会自动循环）
- 音量适中（合成时会按 config.video.bgm.volume 调整，默认 0.08）

## 推荐免版权音乐来源

- YouTube 音频库 (studio.youtube.com)
- Free Music Archive (freemusicarchive.org)
- ccMixter (ccmixter.org)
- Incompetech (incompetech.com) - Kevin MacLeod 作品

## 命名建议

`{风格}_{情绪}_{时长}.mp3`
例如：`science_curious_180s.mp3`
