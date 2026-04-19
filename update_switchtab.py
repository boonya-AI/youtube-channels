import re

with open('web/static/js/app.js', 'r', encoding='utf-8') as f:
    content = f.read()

# 找到switchTab函数
pattern = r'function switchTab\(name, btn\)\{.*?\n\}'
match = re.search(pattern, content, re.DOTALL)
if match:
    old_func = match.group(0)
    new_func = '''function switchTab(name, btn){
    // 先隐藏所有tab内容
    document.querySelectorAll('.tab-content').forEach(c=>c.classList.remove('active'));
    // 更新tab按钮状态
    document.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active'));
    // 如果btn未传入，自动查找对应的Tab按钮
    if(!btn){
        const tabMap = {dashboard:0, topics:1, pipeline:2};
        const idx = tabMap[name];
        if(idx !== undefined) btn = document.querySelectorAll('.tab-btn')[idx];
    }
    if(btn) btn.classList.add('active');
    
    // 动态加载对应组件
    const container = document.getElementById('tab-content-container');
    if (!container) return;
    
    const componentMap = {
        dashboard: '/components/dashboard.html',
        topics: '/components/topics.html',
        pipeline: '/components/pipeline.html'
    };
    const path = componentMap[name];
    if (path) {
        fetch(path)
            .then(r => r.text())
            .then(html => {
                container.innerHTML = html;
                // 加载完成后执行该tab特有的初始化
                if(name==='dashboard') loadDashboard();
                if(name==='topics') loadTopics();
                if(name==='pipeline') syncPipelineChannel();
            })
            .catch(err => {
                container.innerHTML = '<div style="color:var(--red)">加载tab失败: ' + err.message + '</div>';
            });
    } else {
        container.innerHTML = '<div style="color:var(--red)">未知tab: ' + name + '</div>';
    }
}'''
    content = content.replace(old_func, new_func)
    print('switchTab函数替换成功')
else:
    print('未找到switchTab函数')

# 还需要修改tabnav.html中的onclick属性，但暂时保留原有onclick（调用switchTab）
# 现在保存文件
with open('web/static/js/app.js', 'w', encoding='utf-8') as f:
    f.write(content)