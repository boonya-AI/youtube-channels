/* ════════════════ 全局状态 ════════════════ */
let currentChannel = '';
let isRunning = false;
let guideStep = 1; // 1=选择频道 2=生成选题 3=执行流水线 4=查看结果
let currentTab = 'dashboard'; // 当前激活的tab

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
    if(!el) continue;
    el.classList.remove('done','active');
    if(i < step) el.classList.add('done');
    else if(i === step) el.classList.add('active');
  }
  for(let i=1;i<=3;i++){
    const arrow = $('ga'+i);
    if(!arrow) continue;
    arrow.classList.toggle('lit', i < step);
  }
}

/* ════════════════ 组件加载 ════════════════ */
async function loadComponent(containerId, componentPath) {
  const container = document.getElementById(containerId);
  if (!container) {
    console.error('容器不存在:', containerId);
    return;
  }
  try {
    const response = await fetch(componentPath);
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const html = await response.text();
    container.innerHTML = html;
  } catch (err) {
    container.innerHTML = `<div style="color:var(--red)">加载组件失败: ${err.message}</div>`;
    console.error(`加载组件 ${componentPath} 失败:`, err);
  }
}

/* ════════════════ Tab 切换 ════════════════ */
async function switchTab(name, btn){
  // 更新tab按钮状态
  document.querySelectorAll('.tab-btn').forEach(b=>b.classList.remove('active'));
  if(!btn){
    const tabMap = {dashboard:0, topics:1, pipeline:2, settings:3, subtitle:4, transcribe:5, tts:6, image:7};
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
    pipeline: '/components/pipeline.html',
    settings: '/components/settings.html',
    subtitle: '/components/subtitle.html',
    transcribe: '/components/transcribe.html',
    tts: '/components/tts.html',
    image: '/components/image.html',
  };
  const path = componentMap[name];
  if (path) {
    try {
      const response = await fetch(path);
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const html = await response.text();
      container.innerHTML = html;
      currentTab = name;
      // 加载完成后执行该tab特有的初始化
      if(name==='dashboard') loadDashboard();
      if(name==='topics') loadTopics();
      if(name==='pipeline') initPipeline();
      if(name==='settings') loadSettings();
      if(name==='subtitle') initSubtitleTab();
      if(name==='transcribe') initTranscribeTab();
      if(name==='tts') initTtsTab();
      if(name==='image') initImageTab();
    } catch (err) {
      container.innerHTML = '<div style="color:var(--red)">加载tab失败: ' + err.message + '</div>';
    }
  } else {
    container.innerHTML = '<div style="color:var(--red)">未知tab: ' + name + '</div>';
  }
}

/* ════════════════ 频道管理 ════════════════ */
async function loadChannels(){
  const channels = await api('/channels');
  const gch = $('globalChannel');
  if(gch){
    gch.innerHTML = '<option value="">选择频道...</option>';
    channels.forEach(ch=>{
      gch.innerHTML += `<option value="${ch.name}">${ch.display_name} (${ch.name})</option>`;
    });
    if(channels.length){
      currentChannel = channels[0].name;
      gch.value = currentChannel;
      updateGuide(2);
    }
  }
  // 如果当前是pipeline tab，同步频道选择器
  const pch = $('pipelineChannel');
  if(pch){
    pch.innerHTML = '';
    channels.forEach(ch=>{
      pch.innerHTML += `<option value="${ch.name}">${ch.display_name}</option>`;
    });
    if(currentChannel) pch.value = currentChannel;
  }
}
function onChannelChange(){
  currentChannel = $('globalChannel').value;
  // 同步pipeline频道选择器（如果存在）
  const pch = $('pipelineChannel');
  if(pch) pch.value = currentChannel;
  if(currentChannel) updateGuide(2);
  else updateGuide(1);
  loadDashboard();
}
function initPipeline(){
  // 同步频道选择器
  const pch = $('pipelineChannel');
  if(pch && currentChannel) pch.value = currentChannel;
}

/* ════════════════ Dashboard ════════════════ */
async function loadDashboard(){
  if(!currentChannel) return;
  try{
    const [stats, config] = await Promise.all([
      api('/channels/'+currentChannel+'/stats'),
      api('/channels/'+currentChannel+'/config')
    ]);
    // 状态卡片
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

    // 热门选题
    if(stats.top_pending.length){
      $('topPending').innerHTML = '<table><thead><tr><th>ID</th><th>选题</th><th>潜力</th></tr></thead><tbody>'+
        stats.top_pending.map(t=>`<tr class="clickable" onclick="jumpToTopicDetail('${t.id}')">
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
async function jumpToTopicDetail(topicId){
  // 切换到 topics tab 并等待组件加载完成，再填入 ID 查看详情
  await switchTab('topics');
  const el = $('detailTopicId');
  if(el){ el.value = topicId; showTopicDetail(); }
}
async function loadTopics(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  const status = $('statusFilter').value;
  try{
    const topics = await api('/channels/'+currentChannel+'/topics?status='+status);
    if(!topics.length){
      $('topicsBody').innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-dim);padding:40px">暂无选题</td></tr>';
      return;
    }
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
    updateGuide(3);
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
  if(!box) return;
  if(box.textContent==='等待操作...') box.textContent='';
  box.textContent += text + '\n';
  box.scrollTop = box.scrollHeight;
}
function clearLog(){
  const box = $('pipelineLog');
  if(box) box.textContent = '等待操作...';
}

function startSSE(url, body){
  if(isRunning){ toast('有操作正在执行，请等待完成','warning'); return; }
  isRunning = true;
  const statusDot = $('statusDot');
  if(statusDot){
    statusDot.style.background = 'var(--yellow)';
    statusDot.style.boxShadow = '0 0 8px var(--yellow)';
  }
  const btnFull = $('btnFullPipeline');
  if(btnFull) btnFull.disabled = true;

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
        const parts = buffer.split('\n\n');
        buffer = parts.pop();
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
                if(currentStepNum){
                  const card = document.querySelector(`.step-card[data-step="${currentStepNum}"]`);
                  if(card){ card.classList.remove('active-step'); card.classList.add('done-step'); }
                }
                updateGuide(4);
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
  const statusDot = $('statusDot');
  if(statusDot){
    statusDot.style.background = 'var(--green)';
    statusDot.style.boxShadow = '0 0 8px var(--green)';
  }
  const btnFull = $('btnFullPipeline');
  if(btnFull) btnFull.disabled = false;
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

/* ════════════════ 设置 ════════════════ */
let settingsData = null;

async function loadSettings(){
  try{
    settingsData = await api('/settings');
    fillSettingsForm(settingsData);
    // 加载 YouTube 授权状态
    if(currentChannel) loadYoutubeStatus();
  } catch(e){
    toast('加载设置失败：'+e.message,'error');
  }
}

function fillSettingsForm(data){
  if(!data) return;
  // LLM
  const llm = data.llm || {};
  $('llmProvider').value = llm.provider || 'anthropic';
  $('llmAnthropicKey').value = llm.anthropic_api_key || '';
  $('llmOpenAIKey').value = llm.openai_api_key || '';
  $('llmOpenAIBaseUrl').value = llm.openai_base_url || '';
  $('llmDeepSeekKey').value = llm.deepseek_api_key || '';
  $('llmDeepSeekBaseUrl').value = llm.deepseek_base_url || '';
  $('llmGoogleKey').value = llm.google_api_key || '';
  $('llmModel').value = llm.model || '';
  onLLMProviderChange();

  // TTS
  const tts = data.tts || {};
  $('ttsProvider').value = tts.provider || 'elevenlabs';
  $('ttsElevenLabsKey').value = tts.elevenlabs_api_key || '';
  $('ttsOpenAIKey').value = tts.openai_tts_key || '';
  $('ttsAzureKey').value = tts.azure_speech_key || '';
  $('ttsAzureRegion').value = tts.azure_speech_region || 'eastasia';
  $('ttsVoiceId').value = tts.voice_id || '';
  $('ttsSpeed').value = tts.speed || '1.0';
  onTTSProviderChange();

  // 素材
  const footage = data.footage || {};
  $('footagePexelsKey').value = footage.pexels_api_key || '';
  $('footagePixabayKey').value = footage.pixabay_api_key || '';

  // YouTube
  const yt = data.youtube || {};
  const btnAuth = $('btnYoutubeAuth');
  if(btnAuth) btnAuth.disabled = !yt.credentials_uploaded;
}

function onLLMProviderChange(){
  const provider = $('llmProvider').value;
  // 显示/隐藏对应的配置区域
  const groups = {
    anthropic: $('llmAnthropicGroup'),
    openai: $('llmOpenAIGroup'),
    deepseek: $('llmDeepSeekGroup'),
    google: $('llmGoogleGroup'),
  };
  Object.values(groups).forEach(g=>{ if(g) g.style.display='none'; });
  if(groups[provider]) groups[provider].style.display='block';

  // 更新提示
  const hints = {
    anthropic: '使用 Claude 系列，从 console.anthropic.com 获取 API Key',
    openai: '使用 GPT 系列，也支持兼容 OpenAI 接口的代理服务',
    deepseek: '使用 DeepSeek 系列，性价比较高，支持中文优化',
    google: '使用 Gemini 系列，有免费额度',
  };
  $('llmProviderHint').textContent = hints[provider] || '';

  // 更新模型提示
  const modelHints = {
    anthropic: '如 claude-opus-4-6 / claude-sonnet-4-20250514',
    openai: '如 gpt-4o / gpt-4o-mini',
    deepseek: '如 deepseek-chat / deepseek-reasoner',
    google: '如 gemini-2.0-flash / gemini-2.5-pro',
  };
  $('llmModelHint').textContent = modelHints[provider] || '';
}

function onTTSProviderChange(){
  const provider = $('ttsProvider').value;
  const groups = {
    elevenlabs: $('ttsElevenLabsGroup'),
    openai: $('ttsOpenAIGroup'),
    azure: $('ttsAzureGroup'),
  };
  Object.values(groups).forEach(g=>{ if(g) g.style.display='none'; });
  if(groups[provider]) groups[provider].style.display='block';
}

function toggleSection(id){
  const el = $(id);
  const toggle = $(id+'Toggle');
  if(!el) return;
  if(el.style.display==='none'){
    el.style.display='block';
    if(toggle) toggle.textContent='▼';
  } else {
    el.style.display='none';
    if(toggle) toggle.textContent='▶';
  }
}

async function saveSettings(section){
  const btn = event.target;
  btn.disabled = true;
  const origText = btn.textContent;
  btn.textContent = '⏳ 保存中...';

  let data = {};

  if(section==='llm'){
    data = {
      provider: $('llmProvider').value,
      anthropic_api_key: $('llmAnthropicKey').value,
      openai_api_key: $('llmOpenAIKey').value,
      openai_base_url: $('llmOpenAIBaseUrl').value,
      deepseek_api_key: $('llmDeepSeekKey').value,
      deepseek_base_url: $('llmDeepSeekBaseUrl').value,
      google_api_key: $('llmGoogleKey').value,
      model: $('llmModel').value,
    };
  } else if(section==='tts'){
    data = {
      provider: $('ttsProvider').value,
      elevenlabs_api_key: $('ttsElevenLabsKey').value,
      openai_tts_key: $('ttsOpenAIKey').value,
      azure_speech_key: $('ttsAzureKey').value,
      azure_speech_region: $('ttsAzureRegion').value,
      voice_id: $('ttsVoiceId').value,
      speed: parseFloat($('ttsSpeed').value) || 1.0,
    };
  } else if(section==='footage'){
    data = {
      pexels_api_key: $('footagePexelsKey').value,
      pixabay_api_key: $('footagePixabayKey').value,
    };
  }

  try{
    await api('/settings', {
      method:'PUT',
      body:JSON.stringify({section, data})
    });
    toast('配置已保存 ✓','success');
    // 刷新显示（重新加载以获取脱敏后的值）
    await loadSettings();
  } catch(e){
    toast('保存失败：'+e.message,'error');
  }

  btn.disabled = false;
  btn.textContent = origText;
}

async function uploadCredentials(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  const content = $('youtubeCredentialsJson').value.trim();
  if(!content){ toast('请粘贴 credentials.json 的内容','warning'); return; }

  // 验证 JSON 格式
  try{ JSON.parse(content); }catch(e){ toast('不是合法的 JSON 格式','error'); return; }

  try{
    await api('/youtube/credentials/'+currentChannel, {
      method:'POST',
      body:JSON.stringify({content})
    });
    toast('credentials.json 已上传 ✓','success');
    $('youtubeCredentialsJson').value = '';
    loadYoutubeStatus();
  } catch(e){
    toast('上传失败：'+e.message,'error');
  }
}

async function startYoutubeAuth(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  try{
    const result = await api('/youtube/auth/'+currentChannel);
    // 在新窗口中打开授权页面
    const authWindow = window.open(result.auth_url, 'youtube-auth', 'width=600,height=700');
    // 轮询检查授权状态
    toast('已打开授权页面，请在弹出窗口中完成授权','success');
    pollYoutubeAuth();
  } catch(e){
    toast('启动授权失败：'+e.message,'error');
  }
}

async function pollYoutubeAuth(){
  let attempts = 0;
  const maxAttempts = 60; // 最多等5分钟
  const interval = setInterval(async()=>{
    attempts++;
    if(attempts > maxAttempts){
      clearInterval(interval);
      return;
    }
    try{
      const status = await api('/youtube/status/'+currentChannel);
      if(status.token_valid){
        clearInterval(interval);
        toast('YouTube 频道授权成功！ ✓','success');
        loadYoutubeStatus();
      }
    }catch(e){}
  }, 5000);
}

async function loadYoutubeStatus(){
  if(!currentChannel) return;
  const statusEl = $('youtubeAuthStatus');
  const btnAuth = $('btnYoutubeAuth');
  const channelInfo = $('youtubeChannelInfo');

  if(!statusEl) return;

  try{
    const status = await api('/youtube/status/'+currentChannel);
    let html = '';
    if(status.credentials_uploaded){
      html += '<div style="color:var(--green)">✅ credentials.json 已上传</div>';
    } else {
      html += '<div style="color:var(--red)">❌ 未上传 credentials.json</div>';
    }

    if(status.token_valid){
      html += '<div style="color:var(--green)">✅ OAuth2 授权有效</div>';
      if(status.channel_id){
        html += `<div style="margin-top:4px;color:var(--text-dim)">频道 ID: ${status.channel_id}</div>`;
        if(channelInfo){
          channelInfo.style.display = 'block';
          channelInfo.innerHTML = `<strong style="color:var(--green)">✅ 已授权</strong> — 频道 ID: ${status.channel_id}`;
        }
      }
    } else if(status.token_exists && status.token_expired){
      html += '<div style="color:var(--yellow)">⚠️ Token 已过期，请重新授权</div>';
    } else {
      html += '<div style="color:var(--text-dim)">⏳ 尚未授权，请先上传凭据后点击授权按钮</div>';
    }

    statusEl.innerHTML = html;
    if(btnAuth) btnAuth.disabled = !status.credentials_uploaded;
  }catch(e){
    statusEl.innerHTML = '<div style="color:var(--red)">❌ 获取状态失败</div>';
  }
}

/* ════════════════ 字幕提取 ════════════════ */
let _subtitleFile = null;

function initSubtitleTab(){
  // 重置状态
  _subtitleFile = null;
}

function subtitleDragOver(e){
  e.preventDefault();
  const el = document.getElementById('subtitleDropZone');
  if(el) el.style.borderColor = 'var(--primary)';
}
function subtitleDragLeave(e){
  const el = document.getElementById('subtitleDropZone');
  if(el) el.style.borderColor = 'var(--border)';
}
function subtitleDrop(e){
  e.preventDefault();
  subtitleDragLeave(e);
  const f = e.dataTransfer.files[0];
  if(f) subtitleSetFile(f);
}
function subtitleFileSelected(input){
  if(input.files[0]) subtitleSetFile(input.files[0]);
}
function subtitleSetFile(f){
  _subtitleFile = f;
  const info = document.getElementById('subtitleFileInfo');
  if(!info) return;
  document.getElementById('subtitleFileName').textContent = f.name;
  document.getElementById('subtitleFileSize').textContent = (f.size/1024).toFixed(1) + ' KB';
  info.style.display = 'flex';
  document.getElementById('subtitleResultCard').style.display = 'none';
}

async function doParseSubtitle(){
  if(!_subtitleFile){ toast('请先选择字幕文件','warning'); return; }
  const loading = document.getElementById('subtitleLoading');
  if(loading) loading.style.display = 'block';
  const resultCard = document.getElementById('subtitleResultCard');
  if(resultCard) resultCard.style.display = 'none';

  const formData = new FormData();
  formData.append('file', _subtitleFile);

  try{
    const resp = await fetch('/api/tools/subtitle/parse', {method:'POST', body:formData});
    const data = await resp.json();
    if(!resp.ok) throw new Error(data.detail || resp.statusText);

    document.getElementById('subtitleFmt').textContent = data.format;
    document.getElementById('subtitleLines').textContent = data.line_count;
    document.getElementById('subtitleChars').textContent = data.char_count.toLocaleString();
    document.getElementById('subtitleOutput').value = data.text;
    if(resultCard) resultCard.style.display = 'block';
    toast('提取完成 ✓');
  } catch(e){
    toast('解析失败：'+e.message, 'error');
  }
  if(loading) loading.style.display = 'none';
}

function subtitleCopyText(){
  const txt = document.getElementById('subtitleOutput');
  if(!txt || !txt.value){ toast('没有内容可复制','warning'); return; }
  navigator.clipboard.writeText(txt.value).then(()=>toast('已复制到剪贴板 ✓')).catch(()=>toast('复制失败','error'));
}
function subtitleDownloadText(){
  const txt = document.getElementById('subtitleOutput');
  if(!txt || !txt.value){ toast('没有内容可下载','warning'); return; }
  const name = (_subtitleFile ? _subtitleFile.name.replace(/\.[^.]+$/,'') : 'subtitle') + '_extracted.txt';
  const blob = new Blob([txt.value], {type:'text/plain;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ════════════════ 音频转文字（双引擎） ════════════════ */
let _transcribeFile = null;
let _transcribeTimer = null;

function initTranscribeTab(){
  _transcribeFile = null;
  if(_transcribeTimer){ clearInterval(_transcribeTimer); _transcribeTimer = null; }

  // 拉取引擎状态
  fetch('/api/tools/transcribe/engines')
    .then(r => r.json())
    .then(data => {
      const container = document.getElementById('transcribeEngineStatus');
      if(!container) return;
      const badges = [];
      if(data.local?.available){
        badges.push('<span style="padding:6px 12px;background:rgba(34,197,94,0.12);border:1px solid rgba(34,197,94,0.3);border-radius:8px;color:var(--green)">🖥️ 本地引擎可用 (v'+data.local.version+')</span>');
      } else {
        badges.push('<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171">🖥️ 本地引擎不可用</span>');
      }
      if(data.openai_api?.available){
        badges.push('<span style="padding:6px 12px;background:rgba(99,102,241,0.12);border:1px solid rgba(99,102,241,0.3);border-radius:8px;color:var(--primary-light)">☁️ OpenAI API 已配置</span>');
      } else {
        badges.push('<span style="padding:6px 12px;background:rgba(148,163,184,0.1);border:1px solid rgba(148,163,184,0.2);border-radius:8px;color:var(--text-dim)">☁️ OpenAI API 未配置</span>');
      }
      container.innerHTML = badges.join('');

      // 本地引擎不可用时默认切 OpenAI
      if(!data.local?.available){
        const sel = document.getElementById('transcribeEngine');
        if(sel){ sel.value = 'openai'; transcribeEngineChanged(); }
      }
    })
    .catch(() => {});
}

function transcribeEngineChanged(){
  const engine = document.getElementById('transcribeEngine')?.value;
  const modelWrap = document.getElementById('transcribeModelWrap');
  const tip = document.getElementById('transcribeEngineTip');
  if(!engine) return;

  if(engine === 'local'){
    if(modelWrap) modelWrap.style.display = '';
    if(tip){
      tip.style.background = 'rgba(34,197,94,0.08)';
      tip.style.border = '1px solid rgba(34,197,94,0.25)';
      tip.style.color = 'var(--green)';
      tip.innerHTML = '🖥️ <strong>本地模式</strong>：使用 faster-whisper 在本机运行，完全免费，无需 API Key。首次使用会自动下载模型文件，之后复用缓存，速度取决于 CPU 性能。';
    }
  } else {
    if(modelWrap) modelWrap.style.display = 'none';
    if(tip){
      tip.style.background = 'rgba(99,102,241,0.08)';
      tip.style.border = '1px solid rgba(99,102,241,0.25)';
      tip.style.color = 'var(--primary-light)';
      tip.innerHTML = '☁️ <strong>OpenAI API 模式</strong>：调用 OpenAI Whisper API，质量高、速度快，但按用量计费（约 $0.006/分钟）。最大文件 25MB，需要在 ⚙️ 设置 → AI 大模型 中配置 OpenAI API Key。';
    }
  }
}

function transcribeDragOver(e){
  e.preventDefault();
  const el = document.getElementById('transcribeDropZone');
  if(el) el.style.borderColor = 'var(--primary)';
}
function transcribeDragLeave(e){
  const el = document.getElementById('transcribeDropZone');
  if(el) el.style.borderColor = 'var(--border)';
}
function transcribeDrop(e){
  e.preventDefault();
  transcribeDragLeave(e);
  const f = e.dataTransfer.files[0];
  if(f) transcribeSetFile(f);
}
function transcribeFileSelected(input){
  if(input.files[0]) transcribeSetFile(input.files[0]);
}
function transcribeSetFile(f){
  _transcribeFile = f;
  const infoEl = document.getElementById('transcribeFileName');
  const sizeEl = document.getElementById('transcribeFileSize');
  const infoWrap = document.getElementById('transcribeFileInfo');
  if(infoEl) infoEl.textContent = f.name;
  if(sizeEl) sizeEl.textContent = (f.size/1024/1024).toFixed(2) + ' MB';
  if(infoWrap) infoWrap.style.display = 'block';
  const resultCard = document.getElementById('transcribeResultCard');
  if(resultCard) resultCard.style.display = 'none';
  const progress = document.getElementById('transcribeProgress');
  if(progress) progress.style.display = 'none';

  // 文件大小警告（仅 OpenAI API）
  const engine = document.getElementById('transcribeEngine')?.value;
  if(engine === 'openai' && f.size > 25 * 1024 * 1024){
    toast('文件超过 25MB，OpenAI API 不支持，请换用本地引擎或压缩文件', 'warning');
  }
}

async function doTranscribe(){
  if(!_transcribeFile){ toast('请先选择音频文件','warning'); return; }

  const engine = document.getElementById('transcribeEngine')?.value || 'local';
  const modelSize = document.getElementById('transcribeModelSize')?.value || 'base';
  const lang = document.getElementById('transcribeLang')?.value || '';

  const progress = document.getElementById('transcribeProgress');
  const resultCard = document.getElementById('transcribeResultCard');
  if(progress) progress.style.display = 'block';
  if(resultCard) resultCard.style.display = 'none';

  const titleEl = document.getElementById('transcribeProgressTitle');
  const tipEl = document.getElementById('transcribeProgressTip');
  if(titleEl) titleEl.textContent = engine === 'local'
    ? '正在本地转录（'+modelSize+' 模型）...'
    : '正在调用 OpenAI Whisper API...';
  if(tipEl) tipEl.textContent = engine === 'local'
    ? '首次加载模型可能稍慢，后续复用缓存会更快'
    : 'Whisper API 处理中，时间取决于音频时长';

  let elapsed = 0;
  _transcribeTimer = setInterval(()=>{
    elapsed++;
    const el = document.getElementById('transcribeTimer');
    if(el) el.textContent = '已等待 '+elapsed+' 秒';
  }, 1000);

  const formData = new FormData();
  formData.append('file', _transcribeFile);
  formData.append('language', lang);
  formData.append('engine', engine);
  formData.append('model_size', modelSize);

  try{
    const resp = await fetch('/api/tools/transcribe', {method:'POST', body:formData});
    const data = await resp.json();
    if(!resp.ok) throw new Error(data.detail || resp.statusText);

    const dur = data.duration_sec || 0;
    const durStr = dur >= 60
      ? Math.floor(dur/60)+' 分 '+Math.round(dur%60)+' 秒'
      : dur+' 秒';

    const engineLabel = data.engine === 'local'
      ? '🖥️ 本地 ('+data.model_size+')'
      : '☁️ OpenAI API';

    document.getElementById('transcribeEngineResult').textContent = engineLabel;
    document.getElementById('transcribeLangResult').textContent = data.detected_language || '—';
    document.getElementById('transcribeDuration').textContent = durStr;
    document.getElementById('transcribeSegments').textContent = data.segment_count;
    document.getElementById('transcribeChars').textContent = (data.char_count||0).toLocaleString();
    document.getElementById('transcribeOutput').value = data.text;
    if(resultCard) resultCard.style.display = 'block';
    toast('转录完成 ✓');
  } catch(e){
    toast('转录失败：'+e.message, 'error');
  }

  clearInterval(_transcribeTimer);
  _transcribeTimer = null;
  if(progress) progress.style.display = 'none';
}

function transcribeCopyText(){
  const txt = document.getElementById('transcribeOutput');
  if(!txt || !txt.value){ toast('没有内容可复制','warning'); return; }
  navigator.clipboard.writeText(txt.value).then(()=>toast('已复制到剪贴板 ✓')).catch(()=>toast('复制失败','error'));
}
function transcribeDownloadText(){
  const txt = document.getElementById('transcribeOutput');
  if(!txt || !txt.value){ toast('没有内容可下载','warning'); return; }
  const name = (_transcribeFile ? _transcribeFile.name.replace(/\.[^.]+$/,'') : 'audio') + '_transcript.txt';
  const blob = new Blob([txt.value], {type:'text/plain;charset=utf-8'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ════════════════ 文字转语音（TTS 双引擎） ════════════════ */
let _ttsAudioBlob = null;
let _ttsVoiceData = null;   // 缓存后端返回的语音列表

function initTtsTab(){
  _ttsAudioBlob = null;
  _ttsVoiceData = null;

  // 拉取引擎状态 + 语音列表
  fetch('/api/tools/tts/voices')
    .then(r => r.json())
    .then(data => {
      _ttsVoiceData = data;

      // 渲染状态徽章
      const statusEl = document.getElementById('ttsEngineStatus');
      if(statusEl){
        const badges = [];
        if(data.edge?.available){
          badges.push('<span style="padding:6px 12px;background:rgba(34,197,94,0.12);border:1px solid rgba(34,197,94,0.3);border-radius:8px;color:var(--green)">🆓 Edge-TTS 可用 (v'+data.edge.version+')</span>');
        } else {
          badges.push('<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171">🆓 Edge-TTS 不可用</span>');
        }
        if(data.openai?.available){
          badges.push('<span style="padding:6px 12px;background:rgba(99,102,241,0.12);border:1px solid rgba(99,102,241,0.3);border-radius:8px;color:var(--primary-light)">💰 OpenAI TTS 已配置</span>');
        } else {
          badges.push('<span style="padding:6px 12px;background:rgba(148,163,184,0.1);border:1px solid rgba(148,163,184,0.2);border-radius:8px;color:var(--text-dim)">💰 OpenAI TTS 未配置</span>');
        }
        statusEl.innerHTML = badges.join('');
      }

      // 初始化语音下拉（默认 zh-CN）
      ttsPopulateVoices('zh-CN');

      // Edge 不可用时自动切 OpenAI
      if(!data.edge?.available){
        const sel = document.getElementById('ttsEngine');
        if(sel){ sel.value = 'openai'; ttsEngineChanged(); }
      }
    })
    .catch(() => {});
}

function ttsPopulateVoices(langGroup){
  if(!_ttsVoiceData) return;
  const voices = _ttsVoiceData.edge?.voices?.[langGroup] || [];
  const sel = document.getElementById('ttsVoice');
  if(!sel) return;
  sel.innerHTML = voices.map(([id, label]) =>
    `<option value="${id}">${label}</option>`
  ).join('');
}

function ttsLangGroupChanged(){
  const langGroup = document.getElementById('ttsLangGroup')?.value;
  if(langGroup) ttsPopulateVoices(langGroup);
}

function ttsEngineChanged(){
  const engine = document.getElementById('ttsEngine')?.value;
  const edgeOpts = document.getElementById('ttsEdgeOptions');
  const openaiOpts = document.getElementById('ttsOpenaiOptions');
  const tip = document.getElementById('ttsEngineTip');
  if(!engine) return;

  if(engine === 'edge'){
    if(edgeOpts) edgeOpts.style.display = '';
    if(openaiOpts) openaiOpts.style.display = 'none';
    if(tip){
      tip.style.background = 'rgba(34,197,94,0.08)';
      tip.style.border = '1px solid rgba(34,197,94,0.25)';
      tip.style.color = 'var(--green)';
      tip.innerHTML = '🆓 <strong>Edge-TTS</strong>：调用微软云端 TTS，完全免费，无需 API Key，支持 100+ 种语音，需要联网（国内可直接访问）。';
    }
  } else {
    if(edgeOpts) edgeOpts.style.display = 'none';
    if(openaiOpts) openaiOpts.style.display = '';
    if(tip){
      tip.style.background = 'rgba(99,102,241,0.08)';
      tip.style.border = '1px solid rgba(99,102,241,0.25)';
      tip.style.color = 'var(--primary-light)';
      tip.innerHTML = '💰 <strong>OpenAI TTS</strong>：高品质，支持 6 种音色，按字符计费（约 $15/百万字）。需要在 ⚙️ 设置 → AI 大模型 中配置 OpenAI API Key。';
    }
  }
}

function ttsUpdateCharCount(){
  const input = document.getElementById('ttsInput');
  const counter = document.getElementById('ttsCharCount');
  if(!input || !counter) return;
  const len = input.value.length;
  counter.textContent = len.toLocaleString() + ' / 50000 字';
  counter.style.color = len > 45000 ? 'var(--red)' : len > 30000 ? 'var(--yellow)' : 'var(--text-dim)';
}

function ttsUpdateRateLabel(){
  const val = parseInt(document.getElementById('ttsRate')?.value || '0');
  const label = document.getElementById('ttsRateLabel');
  if(label) label.textContent = (val >= 0 ? '+' : '') + val + '%';
}

function ttsUpdatePitchLabel(){
  const val = parseInt(document.getElementById('ttsPitch')?.value || '0');
  const label = document.getElementById('ttsPitchLabel');
  if(label) label.textContent = (val >= 0 ? '+' : '') + val + 'Hz';
}

function ttsClearText(){
  const input = document.getElementById('ttsInput');
  if(input){ input.value = ''; ttsUpdateCharCount(); }
}

async function ttsPasteText(){
  try{
    const text = await navigator.clipboard.readText();
    const input = document.getElementById('ttsInput');
    if(input){ input.value = text; ttsUpdateCharCount(); toast('已粘贴 ✓'); }
  } catch(e){
    toast('无法访问剪贴板，请手动粘贴', 'warning');
  }
}

function ttsSetExample(lang){
  const examples = {
    zh: '大家好，欢迎收看本期视频。今天我们来探讨一个有趣的科学现象：为什么天空是蓝色的？这背后其实隐藏着光的散射原理，也就是著名的瑞利散射。当太阳光穿过大气层时，蓝色光的波长较短，更容易被空气中的分子散射到各个方向，因此我们抬头看天空时，看到的就是这些被散射的蓝色光。',
    en: "Hello everyone, welcome to today's video. Let's explore a fascinating question: why is the sky blue? The answer lies in a phenomenon called Rayleigh scattering. When sunlight enters the Earth's atmosphere, blue light has a shorter wavelength and gets scattered in all directions by air molecules. That's why when we look up at the sky, we see blue light coming from every direction.",
    tw: '大家好，歡迎收看本期節目。今天我們要來探討一個有趣的科學問題：為什麼天空是藍色的？這背後其實藏著光的散射原理，也就是著名的瑞利散射效應。當太陽光穿過大氣層時，藍色光的波長較短，更容易被空氣中的分子散射到各個方向，所以我們抬頭看天空時，看到的就是這些被散射的藍色光。',
  };
  const input = document.getElementById('ttsInput');
  if(input){ input.value = examples[lang] || ''; ttsUpdateCharCount(); }
}

async function doTtsSynthesize(){
  const input = document.getElementById('ttsInput');
  const text = input?.value?.trim();
  if(!text){ toast('请先输入文字内容', 'warning'); return; }

  const engine = document.getElementById('ttsEngine')?.value || 'edge';
  const progress = document.getElementById('ttsProgress');
  const resultCard = document.getElementById('ttsResultCard');
  const progressTitle = document.getElementById('ttsProgressTitle');

  if(progress) progress.style.display = 'block';
  if(resultCard) resultCard.style.display = 'none';
  if(progressTitle) progressTitle.textContent = engine === 'edge'
    ? '正在调用 Edge-TTS 合成...'
    : '正在调用 OpenAI TTS 合成...';

  const formData = new FormData();
  formData.append('text', text);
  formData.append('engine', engine);

  if(engine === 'edge'){
    const voice = document.getElementById('ttsVoice')?.value || 'zh-CN-XiaoxiaoNeural';
    const rateVal = parseInt(document.getElementById('ttsRate')?.value || '0');
    const pitchVal = parseInt(document.getElementById('ttsPitch')?.value || '0');
    formData.append('voice', voice);
    formData.append('rate', (rateVal >= 0 ? '+' : '') + rateVal + '%');
    formData.append('pitch', (pitchVal >= 0 ? '+' : '') + pitchVal + 'Hz');
  } else {
    const voice = document.getElementById('ttsOpenaiVoice')?.value || 'alloy';
    const model = document.getElementById('ttsOpenaiModel')?.value || 'tts-1';
    formData.append('voice', voice);
    formData.append('openai_model', model);
  }

  try{
    const resp = await fetch('/api/tools/tts/synthesize', {method:'POST', body:formData});
    if(!resp.ok){
      let errMsg = resp.statusText;
      try{ const j = await resp.json(); errMsg = j.detail || errMsg; } catch(e){}
      throw new Error(errMsg);
    }

    // 拿到音频 blob
    const blob = await resp.blob();
    _ttsAudioBlob = blob;

    // 填充播放器
    const player = document.getElementById('ttsAudioPlayer');
    if(player){
      const url = URL.createObjectURL(blob);
      player.src = url;
      player.load();
    }

    // 统计信息
    const meta = document.getElementById('ttsResultMeta');
    if(meta){
      const voiceName = engine === 'edge'
        ? (document.getElementById('ttsVoice')?.selectedOptions[0]?.text || '')
        : (document.getElementById('ttsOpenaiVoice')?.value || '');
      const sizeKb = (blob.size / 1024).toFixed(0);
      meta.textContent = `${engine === 'edge' ? 'Edge-TTS' : 'OpenAI TTS'} · ${voiceName} · ${sizeKb} KB`;
    }

    if(resultCard) resultCard.style.display = 'block';
    toast('合成完成 ✓');
  } catch(e){
    toast('合成失败：'+e.message, 'error');
  }

  if(progress) progress.style.display = 'none';
}

function ttsDownloadAudio(){
  if(!_ttsAudioBlob){ toast('没有可下载的音频', 'warning'); return; }
  const a = document.createElement('a');
  a.href = URL.createObjectURL(_ttsAudioBlob);
  a.download = 'tts_output_' + Date.now() + '.mp3';
  a.click();
  URL.revokeObjectURL(a.href);
}

/* ════════════════ AI 文生图 ════════════════ */
let _imgStyles = {};
let _imgSelectedStyle = 'photorealistic';

function initImageTab(){
  _imgStyles = {};
  _imgSelectedStyle = 'photorealistic';

  fetch('/api/tools/image/styles')
    .then(r => r.json())
    .then(data => {
      _imgStyles = data.styles || {};

      // 渲染引擎状态
      const statusEl = document.getElementById('imgEngineStatus');
      if(statusEl){
        if(data.openai?.available){
          const extra = data.openai.is_custom_endpoint ? ' (自定义端点)' : '';
          statusEl.innerHTML = '<span style="padding:6px 12px;background:rgba(34,197,94,0.12);border:1px solid rgba(34,197,94,0.3);border-radius:8px;color:var(--green)">🤖 OpenAI Images 已配置' + extra + '</span>';
        } else {
          statusEl.innerHTML = '<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171">❌ 未配置 OPENAI_API_KEY，请在 ⚙️ 设置中填写</span>';
        }
      }

      // 渲染风格卡片
      imgRenderStyles();
    })
    .catch(() => {});

  // 模型切换时显示/隐藏选项
  const modelSel = document.getElementById('imgModel');
  if(modelSel) modelSel.addEventListener('change', imgModelChanged);
}

function imgRenderStyles(){
  const grid = document.getElementById('imgStyleGrid');
  if(!grid || !Object.keys(_imgStyles).length) return;
  grid.innerHTML = Object.entries(_imgStyles).map(([key, label]) =>
    '<div class="style-card' + (key === _imgSelectedStyle ? ' active' : '') + '" data-style="' + key + '" onclick="imgSelectStyle(\'' + key + '\')">' + label + '</div>'
  ).join('');
}

function imgSelectStyle(key){
  _imgSelectedStyle = key;
  document.querySelectorAll('.style-card').forEach(el => {
    el.classList.toggle('active', el.dataset.style === key);
  });
  // 显示风格后缀预览
  const preview = document.getElementById('imgStylePreview');
  const suffixEl = document.getElementById('imgStyleSuffix');
  if(preview && suffixEl){
    if(key === 'none'){
      preview.style.display = 'none';
    } else {
      preview.style.display = 'block';
      // 从 label 提取纯描述（去掉 emoji 和括号前缀）
      const label = _imgStyles[key] || '';
      suffixEl.textContent = label;
    }
  }
}

function imgModelChanged(){
  const model = document.getElementById('imgModel')?.value;
  const qualityRow = document.getElementById('imgQualityRow');
  const countRow = document.getElementById('imgCountRow');
  const sizeSel = document.getElementById('imgSize');

  if(model === 'dall-e-2'){
    if(qualityRow) qualityRow.style.display = 'none';
    if(countRow) countRow.style.display = 'block';
    // DALL-E 2 尺寸选项
    if(sizeSel) sizeSel.innerHTML = '<option value="1024x1024">1:1 正方形（1024×1024）</option><option value="512x512">1:1 小图（512×512）</option><option value="256x256">1:1 缩略图（256×256）</option>';
  } else {
    if(qualityRow) qualityRow.style.display = 'block';
    if(countRow) countRow.style.display = 'none';
    // DALL-E 3 尺寸选项
    if(sizeSel) sizeSel.innerHTML = '<option value="1024x1024">1:1 正方形（1024×1024）</option><option value="1024x1536">2:3 竖版（1024×1536）</option><option value="1536x1024">3:2 横版（1536×1024）</option><option value="1792x1024">16:9 宽屏（1792×1024）</option><option value="1024x1792">9:16 竖屏（1024×1792）</option>';
  }
}

function imgUpdateCharCount(){
  const input = document.getElementById('imgPrompt');
  const counter = document.getElementById('imgCharCount');
  if(!input || !counter) return;
  const len = input.value.length;
  counter.textContent = len.toLocaleString() + ' / 4000 字';
  counter.style.color = len > 3800 ? 'var(--red)' : len > 3000 ? 'var(--yellow)' : 'var(--text-dim)';
}

function imgClearPrompt(){
  const input = document.getElementById('imgPrompt');
  if(input){ input.value = ''; imgUpdateCharCount(); }
}

function imgSetExample(type){
  const examples = {
    cat: '一只橘色小猫坐在日式木质窗台上，阳光透过半透明窗帘洒在它身上，窗外是京都的街道，樱花飘落，氛围温馨治愈',
    landscape: '新西兰南岛米尔福德峡湾，雨后的清晨，巨大的瀑布从千米高的悬崖倾泻而下，彩虹横跨在峡湾上空，远处雪山隐约可见，无人机航拍视角',
    food: '一碗热气腾腾的台湾牛肉面，深褐色浓郁汤底，大块炖牛肉配嫩筋，手工面条，旁边放着筷子和一碟腌萝卜，木质桌面，俯拍视角，暖色调',
    scifi: '未来主义太空站内部，巨大的落地窗外是璀璨的星云和蓝色星球，全息屏幕上显示着数据流，冷色调蓝光照明，赛博朋克美学',
    portrait: '一位年轻女性站在东京涩谷十字路口，手持透明雨伞，霓虹灯光倒映在湿润的路面，夜晚，城市背景虚化，半身特写',
  };
  const input = document.getElementById('imgPrompt');
  if(input){ input.value = examples[type] || ''; imgUpdateCharCount(); }
}

// 图片生成数据缓存
let _imgGenerated = [];

async function doImageGenerate(){
  const input = document.getElementById('imgPrompt');
  const prompt = input?.value?.trim();
  if(!prompt){ toast('请先输入图片描述', 'warning'); return; }

  const model = document.getElementById('imgModel')?.value || 'dall-e-3';
  const size = document.getElementById('imgSize')?.value || '1024x1024';
  const quality = document.getElementById('imgQuality')?.value || 'standard';
  const count = model === 'dall-e-2' ? (parseInt(document.getElementById('imgCount')?.value) || 1) : 1;

  const progress = document.getElementById('imgProgress');
  const resultArea = document.getElementById('imgResultArea');
  const placeholder = document.getElementById('imgPlaceholder');
  const btn = document.getElementById('imgGenBtn');

  if(progress) progress.style.display = 'block';
  if(resultArea) resultArea.style.display = 'none';
  if(placeholder) placeholder.style.display = 'none';
  if(btn){ btn.disabled = true; btn.style.opacity = '0.6'; btn.textContent = '⏳ 生成中...'; }

  const formData = new FormData();
  formData.append('prompt', prompt);
  formData.append('style', _imgSelectedStyle);
  formData.append('size', size);
  formData.append('quality', quality);
  formData.append('n', String(count));
  formData.append('model', model);

  try{
    const resp = await fetch('/api/tools/image/generate', {method:'POST', body:formData});
    if(!resp.ok){
      let errMsg = resp.statusText;
      try{ const j = await resp.json(); errMsg = j.detail || errMsg; } catch(e){}
      throw new Error(errMsg);
    }
    const data = await resp.json();
    _imgGenerated = data.images;

    const grid = document.getElementById('imgGrid');
    if(grid){
      grid.innerHTML = data.images.map((img, i) => {
        const src = img.url || ('data:image/png;base64,' + img.b64_json);
        return '<div class="img-card">' +
          '<img src="' + src + '" alt="Generated image ' + (i+1) + '" onclick="window.open(\'' + (img.url || src) + '\', \'_blank\')">' +
          '<div class="img-card-actions">' +
            (img.url ? '<a href="' + img.url + '" target="_blank" rel="noopener">🔗 打开原图</a>' : '') +
            '<button onclick="imgDownloadImage(' + i + ')">💾 下载</button>' +
          '</div>' +
        '</div>';
      }).join('');
    }

    const rp = document.getElementById('imgRevisedPrompt');
    const rpText = document.getElementById('imgRevisedText');
    if(rp && rpText && data.images[0]?.revised_prompt){
      rpText.textContent = data.images[0].revised_prompt;
      rp.style.display = 'block';
    } else if(rp){
      rp.style.display = 'none';
    }

    const meta = document.getElementById('imgResultMeta');
    if(meta){
      const styleLabel = _imgStyles[_imgSelectedStyle] || _imgSelectedStyle;
      meta.textContent = model.toUpperCase() + ' · ' + styleLabel + ' · ' + size + ' · ' + data.images.length + ' 张';
    }

    if(resultArea) resultArea.style.display = 'block';
    toast('生成完成 ✓');
  } catch(e){
    toast('生成失败：' + e.message, 'error');
  }

  if(progress) progress.style.display = 'none';
  if(btn){ btn.disabled = false; btn.style.opacity = '1'; btn.textContent = '🎨 开始生成'; }
}

function imgDownloadImage(index){
  const img = _imgGenerated[index];
  if(!img) return;
  if(img.url){
    // URL 图片：打开新窗口下载
    const a = document.createElement('a');
    a.href = img.url;
    a.target = '_blank';
    a.download = 'ai_image_' + Date.now() + '.png';
    a.click();
  } else if(img.b64_json){
    // base64 图片
    const a = document.createElement('a');
    a.href = 'data:image/png;base64,' + img.b64_json;
    a.download = 'ai_image_' + Date.now() + '.png';
    a.click();
  }
}

/* ════════════════ 初始化 ════════════════ */
(function init(){
  // Loading overlay
  document.body.insertAdjacentHTML('beforeend', '<div id="appLoader" style="position:fixed;inset:0;z-index:99999;background:var(--bg);display:flex;align-items:center;justify-content:center;flex-direction:column;gap:16px"><div class="spinner" style="width:40px;height:40px;border-width:3px"></div><div style="color:var(--text-dim);font-size:14px">正在连接服务器...</div></div>');
  
  // 先加载导航和Tab按钮，再加载频道数据，最后加载默认tab内容
  loadComponent('nav-container', '/components/nav.html')
    .then(() => loadComponent('tabnav-container', '/components/tabnav.html'))
    .then(() => loadChannels())
    .then(() => switchTab('dashboard'))
    .then(() => {
      const loader = document.getElementById('appLoader');
      if (loader) loader.remove();
    })
    .catch(err => {
      const loader = document.getElementById('appLoader');
      if (loader) {
        loader.innerHTML = '<div style="text-align:center"><div style="font-size:48px;margin-bottom:16px">⚠️</div><div style="color:var(--red);font-size:16px;font-weight:600;margin-bottom:8px">无法连接服务器</div><div style="color:var(--text-dim);font-size:13px;max-width:360px">请确认后端已启动：<br><code style="background:var(--card);padding:2px 8px;border-radius:4px">uvicorn web.api:app --reload --port 7860</code></div><button class="btn btn-primary" style="margin-top:16px" onclick="location.reload()">重试</button></div>';
      }
      console.error('Init failed:', err);
    });
})();
