/* ════════════════ 全局状态 ════════════════ */
let currentChannel = '';
let isRunning = false;
let guideStep = 1; // 1=选择频道 2=生成选题 3=执行流水线 4=查看结果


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
    await loadComponent('nav-container', '/static/components/nav.html');
    // 加载Tab导航
    await loadComponent('tabnav-container', '/static/components/tabnav.html');
    // 加载默认Tab（dashboard）
    await loadComponent('tab-content-container', '/static/components/dashboard.html');
    // 确保全局频道选择器事件绑定
    const globalChannel = document.getElementById('globalChannel');
    if (globalChannel) {
        globalChannel.addEventListener('change', onChannelChange);
    }
}
/* ════════════════ 工具函数 ════════════════ */
function $(id){ return document.getElementById(id) }
function toast(msg, type='success'){
  const el = document.createElement('div');
  el.className = `toast toast-${type}`;
  el.textContent = msg;
  $('toasts').appendChild(el);
  setTimeout(()=>{ el.style.opacity='0'; el.style.transition='opacity .3s'; setTimeout(()=>el.remove(),300) }, 4000);
}
function api(path, opts={}){
  return fetch('/api'+path, {headers:{'Content-Type':'application/json'},...opts}).then(async r=>{
    if(!r.ok){
      let detail = r.statusText;
      try{ const j = await r.json(); detail = j.detail||detail; }catch(e){ try{ detail = await r.text(); }catch(e2){} }
      throw new Error(detail);
    }
    try{ return await r.json(); }
    catch(e){ throw new Error('服务器返回了非 JSON 响应'); }
  });
}

/* ════════════════ 操作步骤引导 ════════════════ */
function updateGuide(step){
  guideStep = step;
  for(let i=1;i<=4;i++){
    const el = $('gs'+i);
    el.classList.remove('done','active');
    if(i < step) el.classList.add('done');
    else if(i === step) el.classList.add('active');
  }
  for(let i=1;i<=3;i++){
    const arrow = $('ga'+i);
    arrow.classList.toggle('lit', i < step);
  }
}

/* ════════════════ Tab 切换 ════════════════ */
function switchTab(name, btn){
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
        dashboard: '/static/components/dashboard.html',
        topics: '/static/components/topics.html',
        pipeline: '/static/components/pipeline.html'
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
}

/* ════════════════ 频道管理 ════════════════ */
async function loadChannels(){
  const channels = await api('/channels');
  const gch = $('globalChannel');
  const pch = $('pipelineChannel');
  gch.innerHTML = '<option value="">选择频道...</option>';
  pch.innerHTML = '';
  channels.forEach(ch=>{
    gch.innerHTML += `<option value="${ch.name}">${ch.display_name} (${ch.name})</option>`;
    pch.innerHTML += `<option value="${ch.name}">${ch.display_name}</option>`;
  });
  if(channels.length){
    currentChannel = channels[0].name;
    gch.value = currentChannel;
    pch.value = currentChannel;
    updateGuide(2); // 频道已选，进入步骤2
  }
}
function onChannelChange(){
  currentChannel = $('globalChannel').value;
  $('pipelineChannel').value = currentChannel;
  if(currentChannel) updateGuide(2);
  else updateGuide(1);
  loadDashboard();
}
function syncPipelineChannel(){
  $('pipelineChannel').value = currentChannel;
}

/* ════════════════ Dashboard ════════════════ */
async function loadDashboard(){
  if(!currentChannel) return;
  try{
    const [stats, config] = await Promise.all([
      api('/channels/'+currentChannel+'/stats'),
      api('/channels/'+currentChannel+'/config')
    ]);
    // 状态卡片（不可点击，无手型）
    const statusEmojis = {pending:'⏳',scripting:'📝',producing:'🎬',scheduled:'📅',published:'✅',archived:'📦'};
    const statusColors = {pending:'#F59E0B',scripting:'#6366F1',producing:'#3B82F6',scheduled:'#A855F7',published:'#22C55E',archived:'#64748B'};
    let cardsHtml = '';
    for(const [s,e] of Object.entries(statusEmojis)){
      const c = stats.status_counts[s]||0;
      cardsHtml += `<div class="glass glass-glow" style="padding:16px;text-align:center">
        <div style="font-size:28px">${e}</div>
        <div style="font-size:28px;font-weight:700;color:${statusColors[s]};margin:4px 0">${c}</div>
        <div style="font-size:12px;color:var(--text-dim)">${s}</div>
      </div>`;
    }
    $('statsCards').innerHTML = cardsHtml;

    // 频道配置
    const ch = config.channel||{};
    const ai = config.ai||{};
    const tts = config.tts||{};
    $('channelConfig').innerHTML = `
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px">
        <div><span style="color:var(--text-dim)">频道名：</span>${ch.name||'-'}</div>
        <div><span style="color:var(--text-dim)">赛道：</span>${ch.niche||'-'}</div>
        <div><span style="color:var(--text-dim)">语言：</span>${ch.language||'-'}</div>
        <div><span style="color:var(--text-dim)">发布频率：</span>${(config.content||{}).upload_frequency||'-'}</div>
        <div><span style="color:var(--text-dim)">AI 模型：</span>${ai.model||'-'}</div>
        <div><span style="color:var(--text-dim)">TTS：</span>${tts.provider||'-'} / ${tts.voice_id||'-'}</div>
      </div>`;

    // 热门选题（可点击行，使用 .clickable 类）
    if(stats.top_pending.length){
      $('topPending').innerHTML = '<table><thead><tr><th>ID</th><th>选题</th><th>潜力</th></tr></thead><tbody>'+
        stats.top_pending.map(t=>`<tr class="clickable" onclick="$('detailTopicId').value='${t.id}';switchTab('topics');showTopicDetail()">
          <td style="color:var(--primary-light)">${t.id}</td><td>${t.topic||''}</td>
          <td><span style="color:${t.estimated_virality>=8?'var(--green)':t.estimated_virality>=6?'var(--yellow)':'var(--red)'};font-weight:700">${t.estimated_virality||0}</span></td>
        </tr>`).join('')+'</tbody></table>';
    } else {
      $('topPending').innerHTML = '<div style="color:var(--text-dim);padding:20px;text-align:center">暂无 pending 选题，去生成一些吧！</div>';
    }
  } catch(e){
    toast('加载总览失败：'+e.message, 'error');
  }
}

/* ════════════════ 选题管理 ════════════════ */
async function loadTopics(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  const status = $('statusFilter').value;
  try{
    const topics = await api('/channels/'+currentChannel+'/topics?status='+status);
    if(!topics.length){
      $('topicsBody').innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-dim);padding:40px">暂无选题</td></tr>';
      return;
    }
    // 可点击行使用 .clickable 类
    $('topicsBody').innerHTML = topics.map(t=>{
      const v = t.estimated_virality||0;
      const vColor = v>=8?'var(--green)':v>=6?'var(--yellow)':'var(--red)';
      return `<tr class="clickable" onclick="$('detailTopicId').value='${t.id}';showTopicDetail()">
        <td style="color:var(--primary-light);font-weight:600">${t.id}</td>
        <td>${t.topic||''}</td>
        <td style="color:var(--text-dim)">${t.category||''}</td>
        <td><span style="color:${vColor};font-weight:700">${v}</span></td>
        <td><span class="status-badge s-${t.status||''}">${t.status||''}</span></td>
        <td style="color:var(--text-dim)">${t.created_at||''}</td>
      </tr>`;
    }).join('');
    // 有选题说明步骤2已完成
    if(guideStep < 3) updateGuide(3);
  } catch(e){ toast('加载选题失败：'+e.message,'error'); }
}

async function generateTopics(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  const count = parseInt($('topicCount').value)||30;
  const btn = $('btnGenTopics');
  btn.disabled = true; btn.textContent = '⏳ 生成中...';
  $('topicLog').style.display = 'block';
  $('topicLog').textContent = `🔹 开始为频道 [${currentChannel}] 生成 ${count} 个选题...\n`;
  try{
    const result = await api('/channels/'+currentChannel+'/topics/generate', {
      method:'POST', body:JSON.stringify({count})
    });
    $('topicLog').textContent += `✅ 已生成 ${result.count} 个选题\n`;
    result.topics.forEach((t,i)=>{
      const v = t.estimated_virality||0;
      $('topicLog').textContent += `  ${i+1}. [${v}/10] ${t.topic} — ${t.category||''}\n`;
    });
    toast(`成功生成 ${result.count} 个选题！`,'success');
    updateGuide(3); // 选题已生成，进入步骤3
    loadTopics();
  } catch(e){
    $('topicLog').textContent += `❌ ${e.message}\n`;
    toast(e.message,'error');
  }
  btn.disabled = false; btn.textContent = '🚀 生成选题';
}

async function showTopicDetail(){
  const tid = $('detailTopicId').value.trim().padStart(3,'0');
  if(!currentChannel||!tid){ toast('请输入选题 ID','warning'); return; }
  try{
    const t = await api('/channels/'+currentChannel+'/topics/'+tid);
    $('topicDetail').innerHTML = `
      <div style="margin-bottom:12px"><span style="font-size:18px;font-weight:700">${t.topic||''}</span>
        <span class="status-badge s-${t.status||''}" style="margin-left:8px">${t.status||''}</span></div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:6px;font-size:13px">
        <div><span style="color:var(--text-dim)">ID：</span>${t.id}</div>
        <div><span style="color:var(--text-dim)">分类：</span>${t.category||'-'}</div>
        <div><span style="color:var(--text-dim)">潜力：</span><span style="color:var(--green);font-weight:700">${t.estimated_virality||0}/10</span></div>
        <div><span style="color:var(--text-dim)">创建：</span>${t.created_at||'-'}</div>
        <div><span style="color:var(--text-dim)">视频 ID：</span>${t.video_id||'-'}</div>
        <div><span style="color:var(--text-dim)">播放量：</span>${(t.views||0).toLocaleString()}</div>
      </div>
      <div style="margin-top:12px"><span style="color:var(--text-dim)">🎯 钩子开头</span><div style="margin-top:4px;font-style:italic">${t.hook||'-'}</div></div>
      <div style="margin-top:8px"><span style="color:var(--text-dim)">🔑 关键词：</span>${(t.keywords||[]).join(', ')||'-'}</div>
      <div style="margin-top:8px"><span style="color:var(--text-dim)">📝 要点：</span><ul style="margin-top:4px;padding-left:16px">${(t.key_points||[]).map(p=>'<li>'+p+'</li>').join('')}</ul></div>`;
  } catch(e){ $('topicDetail').innerHTML = `<span style="color:var(--red)">❌ ${e.message}</span>`; }
}

async function changeTopicStatus(){
  const tid = $('changeTopicId').value.trim().padStart(3,'0');
  const status = $('newStatus').value;
  if(!currentChannel||!tid){ toast('请输入选题 ID','warning'); return; }
  try{
    await api('/channels/'+currentChannel+'/topics/'+tid, {
      method:'PATCH', body:JSON.stringify({status})
    });
    $('changeResult').innerHTML = '<span style="color:var(--green)">✅ 状态已更新</span>';
    toast('选题 '+tid+' 状态已更新为 '+status,'success');
    loadTopics();
  } catch(e){
    $('changeResult').innerHTML = `<span style="color:var(--red)">❌ ${e.message}</span>`;
    toast(e.message,'error');
  }
}

/* ════════════════ 流水线 SSE ════════════════ */
const STEP_MAP = {topics:1,script:2,audio:3,video:4,upload:5,analytics:6};
let currentStepNum = 0;

function highlightStep(step){
  document.querySelectorAll('.step-card').forEach(c=>{ c.classList.remove('active-step','done-step'); });
  if(step){
    const num = typeof step==='string'? STEP_MAP[step]:step;
    currentStepNum = num;
    const card = document.querySelector(`.step-card[data-step="${num}"]`);
    if(card) card.classList.add('active-step');
    // 已完成的步骤标记绿色
    for(let i=1;i<num;i++){
      const prev = document.querySelector(`.step-card[data-step="${i}"]`);
      if(prev) prev.classList.add('done-step');
    }
  }
}
function clearStepHighlight(){
  document.querySelectorAll('.step-card').forEach(c=>{ c.classList.remove('active-step','done-step'); });
  currentStepNum = 0;
}
function appendLog(text){
  const box = $('pipelineLog');
  if(box.textContent==='等待操作...') box.textContent='';
  box.textContent += text + '\n';
  box.scrollTop = box.scrollHeight;
}
function clearLog(){
  $('pipelineLog').textContent = '等待操作...';
}

function startSSE(url, body){
  if(isRunning){ toast('有操作正在执行，请等待完成','warning'); return; }
  isRunning = true;
  $('statusDot').style.background = 'var(--yellow)';
  $('statusDot').style.boxShadow = '0 0 8px var(--yellow)';
  $('btnFullPipeline').disabled = true;

  fetch(url, {
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify(body)
  }).then(response=>{
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';

    function read(){
      reader.read().then(({done,value})=>{
        if(done){ finishSSE(); return; }
        buffer += decoder.decode(value, {stream:true});
        // 解析 SSE 事件
        const parts = buffer.split('\n\n');
        buffer = parts.pop(); // 保留不完整的部分
        for(const part of parts){
          let eventType='', dataStr='';
          for(const line of part.split('\n')){
            if(line.startsWith('event: ')) eventType = line.slice(7);
            if(line.startsWith('data: ')) dataStr = line.slice(6);
          }
          if(!dataStr) continue;
          try{
            const data = JSON.parse(dataStr);
            if(eventType==='log'){
              appendLog(data.text);
            } else if(eventType==='error'){
              const errorTypeMap = {config:'API Key 未配置',network:'网络连接失败',youtube:'YouTube 访问失败',auth:'认证失败',file:'文件不存在',param:'参数错误',pipeline:'Pipeline 执行错误'};
              const prefix = errorTypeMap[data.type]||data.type;
              toast(`${prefix}：${data.message}`,'error');
              appendLog(`\n❌ [${prefix}] ${data.message}`);
            } else if(eventType==='done'){
              if(data.success){
                toast('步骤执行完成 ✓','success');
                // 标记当前步骤完成
                if(currentStepNum){
                  const card = document.querySelector(`.step-card[data-step="${currentStepNum}"]`);
                  if(card){ card.classList.remove('active-step'); card.classList.add('done-step'); }
                }
                updateGuide(4); // 执行完成，进入步骤4
              }
            }
          } catch(e){ /* ignore parse errors */ }
        }
        read();
      });
    }
    read();
  }).catch(e=>{
    toast('连接失败：'+e.message,'error');
    finishSSE();
  });
}

function finishSSE(){
  isRunning = false;
  $('statusDot').style.background = 'var(--green)';
  $('statusDot').style.boxShadow = '0 0 8px var(--green)';
  $('btnFullPipeline').disabled = false;
  setTimeout(clearStepHighlight, 2000);
}

function runStep(step){
  const channel = $('pipelineChannel').value;
  if(!channel){ toast('请先选择频道','warning'); return; }
  highlightStep(step);
  appendLog(`\n▶ 执行步骤: ${step}`);
  startSSE('/api/pipeline/step', {
    channel,
    step,
    topic_id: $('pipelineTopicId').value.trim().padStart(3,'0'),
    schedule: $('pipelineSchedule').checked
  });
}

function runFullPipeline(){
  const channel = $('pipelineChannel').value;
  if(!channel){ toast('请先选择频道','warning'); return; }
  highlightStep('topics');
  appendLog('🚀 开始全流程执行');
  startSSE('/api/pipeline/full', {
    channel,
    topic_id: $('pipelineTopicId').value.trim().padStart(3,'0'),
    schedule: $('pipelineSchedule').checked
  });
}

/* ════════════════ 初始化 ════════════════ */
(function init(){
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
        loader.innerHTML = '<div style="text-align:center"><div style="font-size:48px;margin-bottom:16px">⚠️</div><div style="color:var(--red);font-size:16px;font-weight:600;margin-bottom:8px">无法连接服务器</div><div style="color:var(--text-dim);font-size:13px;max-width:360px">请确认后端已启动：<br><code style="background:var(--card);padding:2px 8px;border-radius:4px">uvicorn web.api:app --reload --port 7860</code></div><button class="btn btn-primary" style="margin-top:16px" onclick="location.reload()">重试</button></div>';
      }
      console.error('Init failed:', err);
    });
})();
