import re

with open('web/static/js/app.js', 'r', encoding='utf-8') as f:
    content = f.read()

# 更新loadAllComponents中的路径
content = content.replace(
    "'/components/nav.html'",
    "'/static/components/nav.html'"
)
content = content.replace(
    "'/components/tabnav.html'",
    "'/static/components/tabnav.html'"
)
content = content.replace(
    "'/components/dashboard.html'",
    "'/static/components/dashboard.html'"
)

# 更新switchTab中的componentMap
pattern = r"const componentMap = \{.*?\}"
new_map = '''const componentMap = {
        dashboard: '/static/components/dashboard.html',
        topics: '/static/components/topics.html',
        pipeline: '/static/components/pipeline.html'
    }'''
content = re.sub(pattern, new_map, content, flags=re.DOTALL)

with open('web/static/js/app.js', 'w', encoding='utf-8') as f:
    f.write(content)
print('路径更新完成')