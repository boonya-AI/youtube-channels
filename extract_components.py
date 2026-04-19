import re

with open('web/static/index.html', 'r', encoding='utf-8') as f:
    content = f.read()

# 提取导航栏：从<nav class="glass"... 到 </nav>
nav_pattern = r'(<nav class="glass"[^>]*>.*?</nav>)'
nav_match = re.search(nav_pattern, content, re.DOTALL)
if nav_match:
    nav_html = nav_match.group(1)
    with open('web/static/components/nav.html', 'w', encoding='utf-8') as f:
        f.write(nav_html)
    print('提取导航栏成功')

# 提取Tab导航：从<div class="layout">开始，紧跟着的div包含tab按钮
# 找到 <div class="layout"> 后第一个包含tab-btn的div
# 我们直接提取从 <div class="layout"> 到 </div> 结束（但需要精确）
# 先找到 <div class="layout"> 后跟着的 <div style="display:flex;border-bottom:1px solid var(--border)... 直到下一个 </div>
# 简单点：从 '<div class="layout">' 到 '</div>'，但可能有嵌套
# 为了简化，我们手动定位：从 '<div class="layout">' 到 '</div>' 且后面没有紧接着另一个 layout
# 使用非贪婪匹配
tabnav_pattern = r'(<div class="layout">\s*<div style="display:flex;border-bottom:1px solid var\(--border\)[^>]*>.*?</div>\s*</div>)'
tabnav_match = re.search(tabnav_pattern, content, re.DOTALL)
if tabnav_match:
    tabnav_html = tabnav_match.group(1)
    with open('web/static/components/tabnav.html', 'w', encoding='utf-8') as f:
        f.write(tabnav_html)
    print('提取Tab导航成功')

# 提取dashboard tab
dashboard_pattern = r'(<!-- ════════════════ Tab 1: 总览 ════════════════ -->\s*<div id="tab-dashboard"[^>]*>.*?</div>\s*<!-- ════════════════ Tab 2: 选题管理 ════════════════ -->)'
dashboard_match = re.search(dashboard_pattern, content, re.DOTALL)
if dashboard_match:
    dashboard_html = dashboard_match.group(1)
    # 移除末尾的注释
    dashboard_html = dashboard_html.replace('<!-- ════════════════ Tab 2: 选题管理 ════════════════ -->', '').strip()
    with open('web/static/components/dashboard.html', 'w', encoding='utf-8') as f:
        f.write(dashboard_html)
    print('提取dashboard成功')

# 提取topics tab
topics_pattern = r'(<!-- ════════════════ Tab 2: 选题管理 ════════════════ -->\s*<div id="tab-topics"[^>]*>.*?</div>\s*<!-- ════════════════ Tab 3: 流水线 ════════════════ -->)'
topics_match = re.search(topics_pattern, content, re.DOTALL)
if topics_match:
    topics_html = topics_match.group(1)
    topics_html = topics_html.replace('<!-- ════════════════ Tab 3: 流水线 ════════════════ -->', '').strip()
    with open('web/static/components/topics.html', 'w', encoding='utf-8') as f:
        f.write(topics_html)
    print('提取topics成功')

# 提取pipeline tab
pipeline_pattern = r'(<!-- ════════════════ Tab 3: 流水线 ════════════════ -->\s*<div id="tab-pipeline"[^>]*>.*?</div>\s*)'
pipeline_match = re.search(pipeline_pattern, content, re.DOTALL)
if pipeline_match:
    pipeline_html = pipeline_match.group(1)
    with open('web/static/components/pipeline.html', 'w', encoding='utf-8') as f:
        f.write(pipeline_html)
    print('提取pipeline成功')

print('提取完成')