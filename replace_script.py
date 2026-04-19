import re

with open('web/static/index.html', 'r', encoding='utf-8') as f:
    content = f.read()

# 使用正则表达式匹配<script>标签及其内容
pattern = r'<script>.*?</script>'
new_content = re.sub(pattern, '<script src="/js/app.js"></script>', content, flags=re.DOTALL)

if new_content != content:
    with open('web/static/index.html', 'w', encoding='utf-8') as f:
        f.write(new_content)
    print('替换成功')
else:
    print('未找到匹配的script标签')
    # 尝试另一种模式
    pattern2 = r'<script>\n.*?\n</script>'
    new_content = re.sub(pattern2, '<script src="/js/app.js"></script>', content, flags=re.DOTALL)
    if new_content != content:
        with open('web/static/index.html', 'w', encoding='utf-8') as f:
            f.write(new_content)
        print('替换成功（第二种模式）')
    else:
        print('仍然失败')