# YouTube OAuth2 凭据说明

请将 Google Cloud Console 的 OAuth2 客户端凭据 JSON 文件
保存为此目录下的 `credentials.json`。

## 获取步骤

1. 访问 https://console.cloud.google.com/
2. 创建项目或选择现有项目
3. 启用 YouTube Data API v3
4. 创建 OAuth2 客户端 ID（类型: 桌面应用程序）
5. 下载 JSON 文件，重命名为 `credentials.json`

## 注意事项

- `credentials.json` 和 `token.json` 均已加入 .gitignore
- 请勿将这些文件提交到 Git 仓库
- 首次运行 upload.py 时会打开浏览器进行授权
- 授权完成后 token.json 会自动生成，后续运行不需要再次授权
