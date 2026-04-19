import re

with open('web/static/js/app.js', 'r', encoding='utf-8') as f:
    content = f.read()

# 在全局状态之后，工具函数之前插入组件加载函数
insert_point = content.find('/* ════════════════ 工具函数 ════════════════ */')
if insert_point == -1:
    insert_point = content.find('function $')

component_loader = '''
/* ════════════════ 组件加载 ════════════════ */
async function loadComponent(containerId, componentPath) {
    const container = document.getElementById(containerId);
    if (!container) {
        console.error('容器不存在:', containerId);
        return;
    }
    try {
        const response = await fetch(componentPath);
        if (!response.ok) throw new Error(\`HTTP \${response.status}\`);
        const html = await response.text();
        container.innerHTML = html;
    } catch (err) {
        container.innerHTML = \`<div style="color:var(--red)">加载组件失败: \${err.message}</div>\`;
        console.error(\`加载组件 \${componentPath} 失败:\`, err);
    }
}

async function loadAllComponents() {
    // 加载导航栏
    await loadComponent('nav-container', '/components/nav.html');
    // 加载Tab导航
    await loadComponent('tabnav-container', '/components/tabnav.html');
    // 加载默认Tab（dashboard）
    await loadComponent('tab-content-container', '/components/dashboard.html');
    // 确保全局频道选择器事件绑定
    const globalChannel = document.getElementById('globalChannel');
    if (globalChannel) {
        globalChannel.addEventListener('change', onChannelChange);
    }
}
'''

if insert_point != -1:
    new_content = content[:insert_point] + component_loader + content[insert_point:]
else:
    new_content = component_loader + content

# 修改init函数，先加载组件再初始化
init_pattern = r'\(function init\(\)\{.*?\}\)\(\);'
init_match = re.search(init_pattern, new_content, re.DOTALL)
if init_match:
    init_func = init_match.group(0)
    new_init = '''(function init(){
  // Show loading overlay
  document.body.insertAdjacentHTML('beforeend', '<div id="appLoader" style="position:fixed;inset:0;z-index:99999;background:var(--bg);display:flex;align-items:center;justify-content:center;flex-direction:column;gap:16px"><div class="spinner" style="width:40px;height:40px;border-width:3px"></div><div style="color:var(--text-dim);font-size:14px">正在连接服务器...</div></div>');
  
  loadAllComponents()
    .then(() => loadChannels())
    .then(() => {
      const loader = document.getElementById('appLoader');
      if (loader) loader.remove();
      loadDashboard();
    })
    .catch(err => {
      const loader = document.getElementById('appLoader');
      if (loader) {
        loader.innerHTML = '<div style="text-align:center"><div style="font-size:48px;margin-bottom:16px">\u26A0\uFE0F</div><div style="color:var(--red);font-size:16px;font-weight:600;margin-bottom:8px">无法连接服务器</div><div style="color:var(--text-dim);font-size:13px;max-width:360px">请确认后端已启动：<br><code style="background:var(--card);padding:2px 8px;border-radius:4px">uvicorn web.api:app --reload --port 7860</code></div><button class="btn btn-primary" style="margin-top:16px" onclick="location.reload()">重试</button></div>';
      }
      console.error('Init failed:', err);
    });
})();'''
    new_content = new_content.replace(init_func, new_init)

with open('web/static/js/app.js', 'w', encoding='utf-8') as f:
    f.write(new_content)
print('app.js更新完成')