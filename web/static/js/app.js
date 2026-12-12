/* ════════════════ 全局状态 ════════════════ */
let currentChannel = '';
let isRunning = false;
let guideStep = 1; // 1=选择频道 2=生成选题 3=执行流水线 4=查看结果
let currentTab = 'dashboard';  // 当前模块：九域之一
let currentSubTab = '';        // 模块内的子 tab id
let _storyboardAudio = null;   // 当前正在播放的音频对象

// ═══════ 九域平台架构 ═══════
// 每个域 = 左侧一个主菜单，内部可含多个子 tab（复用现有组件）
const MODULES = {
  dashboard: {
    default: 'home',
    tabs: [
      { id:'home', label:'总览', file:'dashboard-home.html', init:'loadDashboardHome' },
    ],
  },
  channels: {
    default: 'list',
    tabs: [
      { id:'list',   label:'频道列表', file:'channels.html', init:'loadChannelsPage' },
      { id:'detail', label:'频道详情', file:'channel-detail.html', init:'loadChannelDetail' },
    ],
  },
  content: {
    default: 'videos',
    tabs: [
      { id:'videos',  label:'视频库',   file:'videos.html',  init:'loadVideosPage' },
      { id:'gallery', label:'视频卡片', file:'video.html',   init:'loadVideos' },
      { id:'topics',  label:'选题池',   file:'topics.html',  init:'loadTopics' },
    ],
  },
  assets: {
    default: 'library',
    tabs: [
      { id:'library', label:'资产库', file:'assets.html', init:'loadAssets' },
    ],
  },
  production: {
    default: 'pipeline',
    tabs: [
      { id:'pipeline', label:'执行流水线', file:'pipeline.html', init:'initPipeline' },
      { id:'queue',    label:'任务队列',   file:'taskqueue.html', init:'loadTaskQueue' },
    ],
  },
  publishing: {
    default: 'calendar',
    tabs: [
      { id:'calendar', label:'发布日历', file:'publishing.html', init:'loadPublishing' },
    ],
  },
  analytics: {
    default: 'stats',
    tabs: [
      { id:'stats', label:'数据概览', file:'analytics.html', init:'loadAnalytics' },
    ],
  },
  tools: {
    default: 'subtitle',
    tabs: [
      { id:'subtitle',   label:'字幕提取',   file:'subtitle.html',   init:'initSubtitleTab' },
      { id:'transcribe', label:'音频转文字', file:'transcribe.html', init:'initTranscribeTab' },
      { id:'tts',        label:'文字转语音', file:'tts.html',        init:'initTtsTab' },
      { id:'image',      label:'文生图',     file:'image.html',      init:'initImageTab' },
    ],
  },
  settings: {
    default: 'system',
    tabs: [
      { id:'system', label:'系统配置', file:'settings.html', init:'loadSettings' },
    ],
  },
};

// 左侧一级菜单元数据（分组 / 图标 / 名称 / 描述）——与 MODULES 共同构成导航单一数据源
const MODULE_META = {
  dashboard:  { group:'概览', label:'工作台',   desc:'全局概览 · 待办',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/></svg>' },
  channels:   { group:'资源', label:'频道矩阵', desc:'多频道 · 独立授权',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M10 9l5 3-5 3z" fill="currentColor" stroke="none"/></svg>' },
  content:    { group:'资源', label:'内容中心', desc:'视频库 · 选题池',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M7 4v16M17 4v16M3 9h4M3 15h4M17 9h4M17 15h4"/></svg>' },
  assets:     { group:'资源', label:'素材资产', desc:'图片 · 音频 · 成片',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 6a2 2 0 012-2h5l2 2h7a2 2 0 012 2v11a2 2 0 01-2 2H5a2 2 0 01-2-2z"/></svg>' },
  production: { group:'工作流', label:'生产中心', desc:'流水线 · 任务队列',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 21V8l6 3V8l6 3V5l6 3v13z"/><path d="M3 21h18"/></svg>' },
  publishing: { group:'工作流', label:'发布中心', desc:'排期 · 发布日历',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="5" width="18" height="16" rx="2"/><path d="M3 10h18M8 3v4M16 3v4"/></svg>' },
  analytics:  { group:'工作流', label:'数据中心', desc:'表现 · 周报',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M3 3v18h18"/><path d="M7 15l4-5 3 3 5-7"/></svg>' },
  tools:      { group:'工具与配置', label:'创作工具', desc:'字幕 · 转写 · 配音',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.7 6.3a1 1 0 000 1.4l1.6 1.6a1 1 0 001.4 0l3.77-3.77a6 6 0 01-7.94 7.94l-6.91 6.91a2.12 2.12 0 01-3-3l6.91-6.91a6 6 0 017.94-7.94l-3.76 3.76z"/></svg>' },
  settings:   { group:'工具与配置', label:'系统设置', desc:'模型 · TTS · 密钥',
    icon:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 01-2.83 2.83l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-4 0v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 010-4h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-.33-1.82l-.06-.06a2 2 0 012.83-2.83l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 014 0v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9a1.65 1.65 0 001.51 1H21a2 2 0 010 4h-.09a1.65 1.65 0 00-1.51 1z"/></svg>' },
};
const MODULE_GROUPS = ['概览', '资源', '工作流', '工具与配置'];
const _CHEVRON = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 18l6-6-6-6"/></svg>';

// 旧 tab 名兼容 → [模块, 子tab]（保证老代码里的 switchTab('xxx') 不失效）
const TAB_ALIAS = {
  dashboard:  ['dashboard','home'],
  settings:   ['settings','system'],
  channels:   ['channels','list'],
  topics:     ['content','topics'],
  videos:     ['content','videos'],
  subtitle:   ['tools','subtitle'],
  transcribe: ['tools','transcribe'],
  tts:        ['tools','tts'],
  image:      ['tools','image'],
  pipeline:   ['production','pipeline'],
};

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
    const response = await fetch(componentPath, {cache:'no-store'});
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const html = await response.text();
    container.innerHTML = html;
  } catch (err) {
    container.innerHTML = `<div style="color:var(--red)">加载组件失败: ${err.message}</div>`;
    console.error(`加载组件 ${componentPath} 失败:`, err);
  }
}

/* ════════════════ 导航：左侧可折叠一级/二级菜单 ════════════════ */
let _expandedModules = new Set();
let _sidebarCollapsed = false;
try{
  _expandedModules = new Set(JSON.parse(localStorage.getItem('wb_expanded_modules') || '[]'));
  _sidebarCollapsed = localStorage.getItem('wb_sidebar_collapsed') === '1';
}catch(e){}

function persistSidebarState(){
  try{
    localStorage.setItem('wb_expanded_modules', JSON.stringify([..._expandedModules]));
    localStorage.setItem('wb_sidebar_collapsed', _sidebarCollapsed ? '1' : '0');
  }catch(e){}
}

/** 依据 MODULES + MODULE_META 生成左侧菜单（分组 → 一级 → 二级） */
function renderSidebar(){
  const root = $('sideMenuRoot');
  if(!root) return;
  let html = '';
  MODULE_GROUPS.forEach(group=>{
    const mods = Object.keys(MODULES).filter(m=>(MODULE_META[m]?.group||'其他')===group);
    if(!mods.length) return;
    html += `<div class="side-group-label">${group}</div>`;
    html += mods.map(m=>{
      const meta = MODULE_META[m] || {label:m, desc:''};
      const subs = MODULES[m].tabs.map(t=>
        `<button class="side-sub-item" data-module="${m}" data-sub="${t.id}" onclick="onSideSubClick('${m}','${t.id}')"><span class="side-sub-mark"></span>${t.label}</button>`
      ).join('');
      return `<div class="side-group" data-mod="${m}">
        <button class="side-item side-l1" data-module="${m}" title="${meta.label}" onclick="onSideModuleClick('${m}')">
          <span class="side-icon">${meta.icon||''}</span>
          <span class="side-text"><b>${meta.label}</b><small>${meta.desc||''}</small></span>
          <span class="side-chevron">${_CHEVRON}</span>
        </button>
        <div class="side-sub">${subs}</div>
      </div>`;
    }).join('');
  });
  root.innerHTML = html;
  syncSidebarState();
}

/** 只做 class 同步，不重建 DOM（避免切换时的闪烁） */
function syncSidebarState(){
  const aside = $('sidebar-container');
  if(aside) aside.classList.toggle('collapsed', _sidebarCollapsed);
  const btn = $('sidebarCollapseBtn');
  if(btn){ btn.title = _sidebarCollapsed ? '展开侧栏' : '收起侧栏'; btn.setAttribute('aria-label', btn.title); }
  document.querySelectorAll('.side-group').forEach(g=>{
    const m = g.dataset.mod;
    g.classList.toggle('open', _expandedModules.has(m));
    g.classList.toggle('current', m===currentTab);
    const l1 = g.querySelector('.side-l1');
    if(l1) l1.classList.toggle('active', m===currentTab);
  });
  document.querySelectorAll('.side-sub-item').forEach(b=>{
    b.classList.toggle('active', b.dataset.module===currentTab && b.dataset.sub===currentSubTab);
  });
}

/** 整个侧栏收起为图标条 / 展开 */
function toggleSidebar(){
  _sidebarCollapsed = !_sidebarCollapsed;
  persistSidebarState();
  syncSidebarState();
}

/** 点击一级菜单：当前域仅折叠/展开；其他域展开并进入其默认子页 */
async function onSideModuleClick(module){
  if(!MODULES[module]) return;
  if(currentTab === module && !_sidebarCollapsed){
    if(_expandedModules.has(module)) _expandedModules.delete(module);
    else _expandedModules.add(module);
    persistSidebarState();
    syncSidebarState();
    return;
  }
  _expandedModules.add(module);
  persistSidebarState();
  await switchModule(module);
}

/** 点击二级菜单 */
async function onSideSubClick(module, subId){
  if(module !== currentTab){
    _expandedModules.add(module);
    persistSidebarState();
    await switchModule(module, subId);
  }else{
    await switchSubTab(subId);
  }
}

/** 切换左侧大模块；第二参数可为字符串子页 id，兼容旧代码传入的按钮 DOM */
async function switchModule(module, subOrBtn){
  if(!MODULES[module]){ toast('未知模块: '+module, 'error'); return; }
  currentTab = module;
  _expandedModules.add(module);
  persistSidebarState();
  syncSidebarState();
  const subId = (typeof subOrBtn === 'string') ? subOrBtn : null;
  const def = (subId && MODULES[module].tabs.some(t=>t.id===subId)) ? subId : MODULES[module].default;
  await switchSubTab(def);
}

/** 内容区顶部面包屑（替代原横向子 tab，导航已收归左侧） */
function renderSubTabs(module){
  const wrap = $('subtab-container');
  if(!wrap) return;
  const meta = MODULE_META[module] || {label:module};
  const sub = (MODULES[module]?.tabs || []).find(t=>t.id===currentSubTab)?.label || '';
  wrap.innerHTML = `<div class="breadcrumb"><span>${meta.label}</span>` +
    (sub ? `<span class="crumb-sep">/</span><span class="crumb-current">${sub}</span>` : '') + `</div>`;
}

/** 切换模块内的子页，加载对应组件并初始化 */
async function switchSubTab(subId, btn){
  const module = currentTab;
  const defs = MODULES[module].tabs;
  const tab = defs.find(t=>t.id===subId);
  if(!tab){ toast('未知子页面: '+subId, 'error'); return; }

  const container = $('tab-content-container');
  if(!container) return;
  try{
    const res = await fetch('/components/'+tab.file, {cache:'no-store'});
    if(!res.ok) throw new Error('HTTP '+res.status);
    container.innerHTML = await res.text();
    currentSubTab = subId;
    syncSidebarState();
    renderSubTabs(module);
    try{
      if(typeof window[tab.init] === 'function') await window[tab.init]();
    }catch(initErr){
      console.error('子页初始化失败 ['+module+'/'+subId+']:', initErr);
      toast('页面加载失败：'+initErr.message, 'error');
    }
  }catch(err){
    container.innerHTML = '<div style="padding:40px;text-align:center;color:var(--red)"> 加载失败: '+err.message+'</div>';
  }
}

/** 兼容旧调用：老代码里的 switchTab('topics') 等统一走这里 */
async function switchTab(name, btn){
  const alias = TAB_ALIAS[name];
  if(alias){
    const [mod, sub] = alias;
    if(mod !== currentTab) await switchModule(mod, sub);
    else await switchSubTab(sub);
    return;
  }
  if(MODULES[name]){ await switchModule(name); return; }
  toast('未知页面: '+name, 'error');
}

/* ════════════════ 工作台（全局聚合） ════════════════ */
const _metricIcons = {
  channels: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="2" y="5" width="20" height="14" rx="2"/><path d="M10 9l5 3-5 3z"/></svg>',
  auth: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 018 0v3"/></svg>',
  topics: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18h6M10 22h4M12 2a7 7 0 00-4 12.7V17h8v-2.3A7 7 0 0012 2z"/></svg>',
  videos: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="4" width="18" height="16" rx="2"/><path d="M10 9l5 3-5 3z"/></svg>',
  published: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 6L9 17l-5-5"/></svg>',
};

const _nextIcons = {
  accent: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M5 3l14 9-14 9z"/></svg>',
  warn:   '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M12 3l10 18H2z"/><path d="M12 9v5M12 17h.01"/></svg>',
  neutral:'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M9 18h6M10 22h4M12 2a7 7 0 00-4 12.7V17h8v-2.3A7 7 0 0012 2z"/></svg>',
  ok:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="9"/><path d="M8 12l3 3 5-6"/></svg>',
};

async function loadDashboardHome(){
  const statsEl = $('homeStats');
  if(!statsEl) return;
  try{
    const [channels, runs] = await Promise.all([
      api('/channels'),
      api('/pipeline/runs?limit=60').catch(()=>[]),
    ]);
    const details = await Promise.all(channels.map(async ch=>{
      try{ return await api('/channels/'+ch.name+'/detail'); }
      catch(e){ return {name:ch.name, display_name:ch.display_name,
                        auth:{}, topics:{total:0,status_counts:{}}, assets:{}}; }
    }));
    const totalTopics  = details.reduce((n,d)=>n+(d.topics?.total||0),0);
    const totalVideos  = details.reduce((n,d)=>n+(d.assets?.videos||0),0);
    const totalPub     = details.reduce((n,d)=>n+(d.topics?.status_counts?.published||0),0);
    const authorized   = details.filter(d=>d.auth?.authorized).length;
    const readyCount   = details.reduce((n,d)=>n+(d.topics?.status_counts?.ready||0),0);
    const pendingCount = details.reduce((n,d)=>n+(d.topics?.status_counts?.pending||0),0);
    const failedRuns   = (Array.isArray(runs)?runs:[]).filter(r=>{
      const s = String(r.status||r.state||'').toLowerCase();
      return s.includes('fail')||s.includes('error')||s.includes('abort');
    });
    // lab 是沙盒频道（设计上不授权、成片为占位图），不计入发布待办
    const isSandbox = d => d.name === 'lab';
    const unauth = details.filter(d=>!d.auth?.authorized && !isSandbox(d));

    // 拉取已就绪内容明细，供「下一步」与待办展示标题
    const readyItems = [];
    await Promise.all(details.filter(d=>(d.topics?.status_counts?.ready||0)>0 && !isSandbox(d)).map(async d=>{
      try{
        const items = await api('/content?channel='+encodeURIComponent(d.name)+'&status=ready');
        (Array.isArray(items)?items:[]).forEach(it=>readyItems.push(it));
      }catch(e){}
    }));

    // ① 统计卡（可点击直达）
    const cards = [
      ['channels','频道总数',channels.length,"switchModule('channels')"],
      ['auth','已授权',authorized,"switchModule('channels')"],
      ['topics','选题总数',totalTopics,"switchModule('content','topics')"],
      ['videos','成片总数',totalVideos,"switchModule('content','videos')"],
      ['published','已发布',totalPub,"switchModule('content','videos')"],
    ];
    statsEl.innerHTML = cards.map(([key,label,val,act])=>
      `<button class="glass metric-card stat-card" onclick="${act}" title="点击前往${label}">
        <div class="metric-icon">${_metricIcons[key]}</div>
        <div class="metric-value">${val}</div>
        <div class="metric-label">${label}</div>
        <span class="stat-arrow">→</span>
      </button>`).join('');

    // ② 下一步行动：按优先级给出最该做的一件事
    const nextEl = $('homeNext');
    if(nextEl){
      let next;
      if(readyItems.length){
        const it = readyItems[0];
        next = {tag:'现在该做', tone:'accent',
          title:`有 ${readyItems.length} 条视频已就绪，可以发布`,
          desc:`${it.topic||'未命名选题'} · ${it.channel||''}`,
          btn:'去发布', act:"switchModule('publishing')"};
      }else if(failedRuns.length){
        next = {tag:'需要关注', tone:'warn',
          title:`${failedRuns.length} 个任务执行失败`,
          desc:'从失败的那一步续跑，不必从头再来',
          btn:'去处理', act:"switchModule('production','queue')"};
      }else if(unauth.length){
        const d = unauth[0];
        next = {tag:'先做这个', tone:'warn',
          title:`${d.display_name||d.name} 尚未完成授权`,
          desc:'授权后才能真正发布到 YouTube',
          btn:'去授权', act:`switchModule('channels');setTimeout(()=>selectChannelPage('${d.name}'),300)`};
      }else if(pendingCount>0){
        next = {tag:'继续生产', tone:'neutral',
          title:`还有 ${pendingCount} 条选题待生产`,
          desc:'选一条跑完整流水线：脚本 → 图片 → 配音 → 成片',
          btn:'去选题池', act:"switchModule('content','topics')"};
      }else{
        next = {tag:'一切就绪', tone:'ok',
          title:'当前没有待办', desc:'可以生成新选题，保持频道更新',
          btn:'生成选题', act:"switchModule('content','topics')"};
      }
      nextEl.className = 'next-action tone-'+next.tone;
      nextEl.innerHTML = `
        <div class="na-icon">${_nextIcons[next.tone]||_nextIcons.neutral}</div>
        <div class="na-body">
          <div class="na-tag">${next.tag}</div>
          <div class="na-title">${next.title}</div>
          <div class="na-desc">${next.desc}</div>
        </div>
        <button class="btn btn-primary na-btn" onclick="${next.act}">${next.btn} <span>→</span></button>`;
    }

    // ③ 频道一览（可点击进详情）
    const chEl = $('homeChannels');
    if(chEl) chEl.innerHTML = details.length ? details.map(d=>{
      const a = d.auth||{};
      const dot = a.authorized?'dot-ok':(a.token_exists?'dot-warn':'dot-off');
      const act = `switchModule('channels');setTimeout(()=>selectChannelPage('${d.name}'),300)`;
      return `<div class="row channel-row" onclick="${act}" title="点击进入频道详情">
        <span><span class="dot ${dot}"></span>${d.display_name||d.name} <span class="muted">(${d.name})</span></span>
        <span class="muted">${d.topics?.total||0} 选题 · ${d.assets?.videos||0} 成片</span>
      </div>`;
    }).join('') : '<div class="empty-state"><div>还没有频道。</div><button class="btn btn-primary" onclick="switchModule(\'channels\')">去新建频道</button></div>';

    // ④ 待办事项（真实可执行）
    const todos = [];
    if(readyItems.length){
      const it = readyItems[0];
      todos.push({dot:'dot-warn', text:`待发布：${it.topic||it.id}`,
        btn:'去发布', act:"switchModule('publishing')"});
    }
    if(failedRuns.length){
      todos.push({dot:'dot-off', text:`${failedRuns.length} 个任务失败，可断点续跑`,
        btn:'去续跑', act:"switchModule('production','queue')"});
    }
    unauth.forEach(d=>{
      const hasToken = !!d.auth?.token_exists;
      todos.push({dot:hasToken?'dot-warn':'dot-off',
        text:`${d.display_name||d.name} ${hasToken?'待完成授权':'未上传凭据'}`,
        btn:'去处理', act:`switchModule('channels');setTimeout(()=>selectChannelPage('${d.name}'),300)`});
    });
    if(pendingCount>0){
      todos.push({dot:'dot-ok', text:`${pendingCount} 条选题待生产`,
        btn:'去选题池', act:"switchModule('content','topics')"});
    }
    if(!todos.length){
      todos.push({dot:'dot-ok', text:'一切就绪，暂无待办',
        btn:'生成选题', act:"switchModule('content','topics')"});
    }
    const todoEl = $('homeTodos');
    if(todoEl) todoEl.innerHTML = todos.map(t=>
      `<div class="todo-row">
        <span class="dot ${t.dot}"></span>
        <span class="todo-text">${t.text}</span>
        <button class="btn btn-ghost todo-btn" onclick="${t.act}">${t.btn} →</button>
      </div>`).join('');
    const cntEl = $('homeTodoCount');
    if(cntEl) cntEl.textContent = todos.length ? `· ${todos.length} 项` : '';
  }catch(e){
    statsEl.innerHTML = `<div style="color:var(--red);grid-column:1/-1">加载失败：${e.message}</div>`;
  }
}

/* ════════════════ 频道管理 ════════════════ */
let _allChannels = [];  // 保存频道列表供复用

async function loadChannels(){
  try {
    _allChannels = await api('/channels');
  } catch(e) {
    console.error('加载频道失败:', e);
    _allChannels = [];
  }
  if(_allChannels.length){
    currentChannel = _allChannels[0].name;
    updateGuide(2);
  }
}

/* ════════════════ 模块 1: 频道管理页 ════════════════ */
async function loadChannelsPage(){
  try{ _allChannels = await api('/channels'); }
  catch(e){ _allChannels = []; toast('加载频道失败：'+e.message,'error'); }

  // 频道上下文下沉到各页面
  if(_allChannels.length && !currentChannel) currentChannel = _allChannels[0].name;

  const wrap = $('channelCards');
  if(!wrap) return;
  if(!_allChannels.length){
    wrap.innerHTML = `<div class="glass panel empty-state" style="grid-column:1/-1">
      <div>还没有频道，先创建一个频道来隔离凭据与授权。</div>
      <button class="btn btn-primary" onclick="showCreateChannelModal()">新建频道</button></div>`;
    renderChannelAuthDetail();
    return;
  }

  // 并行拉取每个频道的详情（授权状态 + 产物统计）
  const details = await Promise.all(_allChannels.map(async ch=>{
    try{ return await api('/channels/'+ch.name+'/detail'); }
    catch(e){ return {name:ch.name, display_name:ch.display_name, niche:ch.niche,
                      auth:{}, topics:{status_counts:{},total:0}, assets:{}}; }
  }));

  wrap.innerHTML = details.map(d=>{
    const a = d.auth || {};
    const selected = d.name === currentChannel;
    const dot = a.authorized ? 'dot-ok' : (a.token_exists ? 'dot-warn' : 'dot-off');
    const badge = a.authorized ? 's-published' : (a.token_exists ? 's-scheduled' : 's-pending');
    const badgeText = a.authorized ? ' 已授权' : (a.token_exists ? ' 待绑定' : ' 未授权');
    return `<div class="glass channel-card ${selected?'glass-glow':''}"
        style="${selected?'border-color:var(--primary)':''}" onclick="selectChannelPage('${d.name}')">
      <div class="channel-card-top">
        <div>
          <div class="channel-name">${d.display_name||d.name}</div>
          <div style="font-size:12px;color:var(--text-dim);margin-top:3px">${d.name} · ${d.niche||'-'}</div>
        </div>
        <span class="status-badge ${badge}">${badgeText}</span>
      </div>
      <div class="auth-row">
        <span class="auth-item"><span class="dot ${a.credentials_uploaded?'dot-ok':'dot-off'}"></span>凭据</span>
        <span class="auth-item"><span class="dot ${a.token_exists?'dot-ok':'dot-off'}"></span>Token</span>
        <span class="auth-item"><span class="dot ${dot}"></span>${a.channel_id?'ID 已绑定':'ID 未绑定'}</span>
      </div>
      <div class="stat-line">
        <span>选题 <b>${d.topics?.total||0}</b></span>
        <span>成片 <b>${d.assets?.videos||0}</b></span>
        <span>已发布 <b>${d.topics?.status_counts?.published||0}</b></span>
      </div>
    </div>`;
  }).join('');
  renderChannelAuthDetail();
}

function selectChannelPage(name){
  currentChannel = name;
  // 资源导航：点频道卡片 → 进入该频道详情页（授权/配置/数据都在此页）
  switchSubTab('detail');
}

async function renderChannelAuthDetail(){
  const el = $('channelAuthDetail');
  if(!el) return;
  if(!currentChannel){ el.textContent = '请先在上方选择一个频道'; return; }
  try{
    const s = await api('/youtube/status/'+currentChannel);
    el.innerHTML = `<div class="kv-grid">
      <div class="kv-item"><div class="kv-label">凭据文件</div><div class="kv-value">${s.credentials_uploaded?'':''}</div></div>
      <div class="kv-item"><div class="kv-label">Token</div><div class="kv-value">${s.token_exists?(s.token_valid?'':''):''}</div></div>
      <div class="kv-item"><div class="kv-label">频道 ID</div><div style="font-size:12px;margin-top:6px">${s.channel_id||'未绑定'}</div></div>
    </div>`;
  }catch(e){ el.textContent = '读取状态失败：'+e.message; }
}

/* ════════════════ 频道详情 ════════════════ */
async function loadChannelDetail(){
  if(!currentChannel){
    const o = $('detailOverview'); if(o) o.textContent = '请先到「频道列表」选择一个频道';
    return;
  }
  const subtitle = $('detailSubtitle');
  if(subtitle) subtitle.textContent = '授权与配置属于频道的属性，在此管理。独立凭据与 token，频道之间彻底隔离。';

  // 概览 + 配置：复用频道详情接口
  try{
    const d = await api('/channels/'+currentChannel+'/detail');
    const title = $('detailSubtitle');
    if(title) title.textContent = `${d.display_name||d.name} · ${d.name}　授权与配置属于该频道的属性，独立隔离`;
    const ov = $('detailOverview');
    if(ov) ov.innerHTML = `<div class="kv-grid">
      <div class="kv-item"><div class="kv-label">细分赛道</div><div class="kv-value" style="font-size:14px">${d.niche||'-'}</div></div>
      <div class="kv-item"><div class="kv-label">语言</div><div class="kv-value" style="font-size:14px">${d.language||'-'}</div></div>
      <div class="kv-item"><div class="kv-label">选题数</div><div class="kv-value">${d.topics?.total||0}</div></div>
      <div class="kv-item"><div class="kv-label">已发布</div><div class="kv-value">${d.topics?.status_counts?.published||0}</div></div>
      <div class="kv-item"><div class="kv-label">成片</div><div class="kv-value">${d.assets?.videos||0}</div></div>
      <div class="kv-item"><div class="kv-label">脚本</div><div class="kv-value">${d.assets?.scripts||0}</div></div>
    </div>`;
    const cfg = $('detailConfig');
    if(cfg) cfg.innerHTML = `<div class="kv-grid">
      <div class="kv-item"><div class="kv-label">目录名</div><div style="font-size:13px;margin-top:6px">channels/${d.name}/</div></div>
      <div class="kv-item"><div class="kv-label">显示名称</div><div style="font-size:13px;margin-top:6px">${d.display_name||'-'}</div></div>
    </div>`;
  }catch(e){
    const ov = $('detailOverview'); if(ov) ov.textContent = '读取详情失败：'+e.message;
  }

  // 授权状态（复用现有 loadYoutubeStatus，DOM id 已对齐）
  loadYoutubeStatus();
}

/* ════════════════ 发布中心（S3-4：日历 + 排期） ════════════════ */
let _calYear = new Date().getFullYear();
let _calMonth = new Date().getMonth();
let _schedulesCache = [];

function calShift(delta){
  _calMonth += delta;
  if(_calMonth < 0){ _calMonth = 11; _calYear--; }
  if(_calMonth > 11){ _calMonth = 0; _calYear++; }
  renderCalendar();
}

function renderCalendar(){
  const grid = $('calendarGrid');
  if(!grid) return;
  const title = $('calTitle');
  if(title) title.textContent = `${_calYear} 年 ${_calMonth+1} 月`;
  const first = new Date(_calYear, _calMonth, 1);
  const startDow = first.getDay();
  const days = new Date(_calYear, _calMonth+1, 0).getDate();
  const today = new Date();
  const byDate = {};
  _schedulesCache.forEach(s=>{
    const d = (s.scheduled_at||'').slice(0,10);
    if(d) (byDate[d] = byDate[d] || []).push(s);
  });
  let html = ['日','一','二','三','四','五','六'].map(d=>
    `<div class="muted" style="text-align:center;font-size:10px;padding-bottom:4px">${d}</div>`).join('');
  for(let i=0;i<startDow;i++) html += '<div></div>';
  for(let day=1; day<=days; day++){
    const ds = `${_calYear}-${String(_calMonth+1).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
    const isToday = today.getFullYear()===_calYear && today.getMonth()===_calMonth && today.getDate()===day;
    const evs = byDate[ds] || [];
    const evHtml = evs.slice(0,3).map(e=>
      `<div class="calendar-event" title="${e.topic_id}">${e.topic_id} ${e.status==='published'?'已发布':'待发布'}</div>`).join('');
    html += `<div class="calendar-cell${isToday?' today':''}">
      <div class="calendar-day">${day}</div>${evHtml}</div>`;
  }
  grid.innerHTML = html;
}

/** 发布中心 · 待发布内容预览卡：频道身份 + 封面 + 内容要点 + 发布动作 */
async function renderPublishPreview(){
  const box = $('publishPreview');
  if(!box) return;
  try{
    const data = await api('/publish/preview');
    if(!data.total){
      box.innerHTML = `<div class="glass panel empty-state">
        <div>当前没有待发布的成片。先去流水线把一条选题做成视频。</div>
        <button class="btn btn-primary" onclick="switchModule('production','pipeline')">去生产视频</button></div>`;
      return;
    }
    const fmtDur = s => s ? `${Math.floor(s/60)}:${String(Math.round(s%60)).padStart(2,'0')}` : '—';
    box.innerHTML = data.items.map(it=>{
      const q = it.quality||{};
      const qBadge = q.verdict==='pass'
        ? `<span class="pp-badge ok">✓ 质量通过 ${q.score||''}</span>`
        : `<span class="pp-badge warn">质量 ${q.verdict||'待检'}</span>`;
      const authBadge = it.authorized
        ? `<span class="pp-badge ok">✓ 已授权</span>`
        : `<span class="pp-badge warn">未授权</span>`;
      const thumb = it.thumbnail_url
        ? `<img src="${it.thumbnail_url}" alt="封面预览" class="pp-thumb">`
        : `<div class="pp-thumb pp-thumb-empty">暂无封面</div>`;
      const points = (it.key_points||[]).slice(0,3).map(p=>`<li>${p}</li>`).join('');
      const kws = (it.keywords||[]).slice(0,5).map(k=>`<span class="pp-kw">${k}</span>`).join('');
      return `<div class="glass pp-card">
        <div class="pp-cover">
          ${thumb}
          <span class="pp-dur">${fmtDur(it.duration_sec)}</span>
        </div>
        <div class="pp-body">
          <div class="pp-channel">
            <span class="pp-avatar">${(it.channel_name||'频').slice(0,1)}</span>
            <span class="pp-channel-name">${it.channel_name||it.channel}</span>
            <span class="pp-handle">${it.channel_handle||''}</span>
            ${authBadge}
          </div>
          <div class="pp-title">${it.title}</div>
          <div class="pp-hook">${it.hook||''}</div>
          <div class="pp-meta">
            ${qBadge}
            <span class="pp-badge">${it.category||''}</span>
            <span class="pp-badge">${it.size_mb} MB</span>
          </div>
          ${points?`<ul class="pp-points">${points}</ul>`:''}
          ${kws?`<div class="pp-kws">${kws}</div>`:''}
        </div>
        <div class="pp-actions">
          <button class="btn btn-primary" onclick="switchModule('content','videos')">查看视频</button>
          <button class="btn btn-secondary" onclick="previewVideo('${it.channel}','${it.topic_id}','${it.title}')">播放成片</button>
          <button class="btn btn-ghost" onclick="switchModule('publishing');setTimeout(()=>{const e=\$('pfChannel');if(e)e.value='${it.channel}';const t=\$('pfTopic');if(t)t.value='${it.topic_id}'},200)">发布预检</button>
        </div>
      </div>`;
    }).join('');
  }catch(e){
    box.innerHTML = `<div class="glass panel" style="color:var(--red)">预览加载失败：${e.message}</div>`;
  }
}

/** 弹出播放成片 */
function previewVideo(channel, topicId, title){
  const url = `/channels/${channel}/videos/${topicId}.mp4`;
  const modal = $('previewVideoModal');
  if(modal) modal.style.display = 'flex';
  const box = $('previewVideoBody');
  if(box) box.innerHTML = `
    <h3 style="margin:0 0 12px;font-size:14px">${title}</h3>
    <video src="${url}" controls autoplay style="width:100%;max-height:60vh;border-radius:var(--radius-sm);background:#000"></video>
    <div class="muted" style="font-size:11px;margin-top:8px">频道 ${channel} · 本地成片预览（未发布）</div>`;
}
function closePreviewVideo(){ const m=$('previewVideoModal'); if(m) m.style.display='none'; }

async function loadPublishing(){
  const statsEl = $('publishStats');
  loadPublishingGuard();
  renderPublishPreview();
  if(!statsEl) return;
  try{
    _schedulesCache = await api('/publish/schedules');
    const videos = await api('/videos');
    const pub = videos.filter(v=>v.status==='published');
    const sched = _schedulesCache.filter(s=>s.status==='scheduled');
    const done = _schedulesCache.filter(s=>s.status==='published');
    statsEl.innerHTML = `
      <div class="kv-item"><div class="kv-label">已发布</div><div class="kv-value">${pub.length}</div></div>
      <div class="kv-item"><div class="kv-label">待发布排期</div><div class="kv-value" style="color:var(--accent)">${sched.length}</div></div>
      <div class="kv-item"><div class="kv-label">排期已完成</div><div class="kv-value" style="color:var(--green)">${done.length}</div></div>`;
    renderCalendar();

    const body = $('scheduleBody');
    if(body){
      body.innerHTML = _schedulesCache.length ? _schedulesCache.map(s=>{
        const badge = s.status==='published'?'s-published':s.status==='failed'?'s-failed':'s-scheduled';
        return `<tr>
          <td class="mono muted">#${s.id}</td>
          <td>${s.channel}</td>
          <td>${s.topic_id}</td>
          <td class="mono">${(s.scheduled_at||'').replace('T',' ')}</td>
          <td><span class="status-badge ${badge}">${s.status}</span></td>
          <td class="mono muted">${s.video_id||'—'}</td>
          <td><button class="btn btn-ghost" style="font-size:11px;padding:3px 8px" onclick="deleteSchedule(${s.id})">删除</button></td>
        </tr>`;
      }).join('') : `<tr><td colspan="7" style="text-align:center;color:var(--text-dim);padding:30px">
        暂无排期。<button class="btn btn-primary" style="margin-left:8px" onclick="showScheduleModal()">新建排期</button></td></tr>`;
    }
    const listEl = $('publishList');
    if(listEl){
      listEl.innerHTML = pub.length ? pub.slice(0,20).map(v=>
        `<div class="row"><span class="mono muted">${v.id}</span><span>${v.topic||''}</span>
          <a href="${v.video_url}" target="_blank" class="mono" style="color:var(--accent)">${v.video_id} ↗</a></div>`).join('')
        : '<div class="muted">暂无已发布视频（能力建设期，正常）。</div>';
    }
  }catch(e){ statsEl.textContent = '加载失败：'+e.message; }
}

/* ════════════════ 发布闸门 / 预检 / dry-run ════════════════ */
async function loadPublishingGuard(){
  const box = $('guardStatus');
  if(!box) return;
  try{
    const g = await api('/publish/guard');
    const q = g.quota || {}, tok = g.token || {}, on = g.allow_real_publish;
    box.innerHTML = `
      <div class="kv-item"><div class="kv-label">真实发布</div><div class="kv-value" style="font-size:14px"><span class="dot ${on?'dot-warn':'dot-off'}"></span>${on?'已开启':'关闭'}</div></div>
      <div class="kv-item"><div class="kv-label">今日配额</div><div class="kv-value">${q.used_today||0} / ${q.daily_limit||10000}</div></div>
      <div class="kv-item"><div class="kv-label">剩余可上传</div><div class="kv-value" style="color:var(--accent)">${q.estimated_uploads_left||0} 次</div></div>
      <div class="kv-item"><div class="kv-label">到期排期</div><div class="kv-value">${g.due_schedules||0}</div></div>
      <div class="kv-item"><div class="kv-label">授权 Token</div><div class="kv-value" style="font-size:14px"><span class="dot ${tok.valid?'dot-ok':'dot-off'}"></span>${tok.valid?'有效':'失效'}</div></div>`;
    const notice = $('guardNotice');
    if(notice) notice.textContent = g.reauth_warning || (on
      ? '总开关已开启：upload 步骤将真实调用 YouTube 上传 API，请谨慎。'
      : '平台级总开关默认关闭，仅允许预检与 dry-run。');
    const btn = $('guardToggleBtn');
    if(btn){
      btn.textContent = on ? '关闭真实发布' : '⚠ 开启真实发布';
      btn.className = on ? 'btn btn-secondary' : 'btn btn-danger';
    }
    const badge = $('guardBadge');
    if(badge){
      badge.textContent = on ? '闸门已开启' : '闸门关闭';
      badge.style.background = on ? 'rgba(248,81,73,.14)' : 'rgba(210,153,34,.14)';
      badge.style.color = on ? 'var(--red)' : 'var(--yellow)';
      badge.style.borderColor = on ? 'rgba(248,81,73,.32)' : 'rgba(210,153,34,.32)';
    }
    const sel = $('pfChannel');
    if(sel && !sel.options.length){
      const channels = await api('/channels');
      sel.innerHTML = channels.map(c=>`<option value="${c.name}">${c.display_name||c.name}</option>`).join('');
    }
  }catch(e){ box.textContent = '加载失败：'+e.message; }
}

async function togglePublishGuard(){
  try{
    const g = await api('/publish/guard');
    const turnOn = !g.allow_real_publish;
    if(turnOn && !confirm('开启后，流水线 upload 步骤将真实调用 YouTube 上传 API。\n\n请确认：已完成真实频道定位与独立凭据授权，且内容与频道定位一致。\n\n确定开启？')) return;
    await api('/publish/guard', {method:'PUT', body:JSON.stringify({allow:turnOn, confirm:true})});
    toast(turnOn?'真实发布已开启':'真实发布已关闭','success');
    loadPublishingGuard();
  }catch(e){ toast('切换失败：'+e.message,'error'); }
}

function renderPreflight(r){
  const checks = (r.checks||[]).map(c=>`<div class="row" style="padding:5px 0"><span><span class="dot ${c.ok?'dot-ok':'dot-off'}"></span>${c.name}</span><span class="muted">${c.detail||''}</span></div>`).join('');
  const warns = (r.warnings||[]).map(w=>`<div style="color:var(--yellow);padding:3px 0">· ${w}</div>`).join('');
  return `<div style="display:grid;grid-template-columns:1fr 1fr;gap:16px">
    <div><div class="kv-label" style="margin-bottom:6px">检查项</div>${checks}</div>
    <div><div class="kv-label" style="margin-bottom:6px">预演结果</div>
      <div class="row"><span>隐私状态</span><span>${r.would_privacy||'—'}</span></div>
      <div class="row"><span>配额消耗</span><span>${r.would_cost_units||0} units</span></div>
      <div class="row"><span>目标频道</span><span>${r.target?r.target.decided_by:'—'}</span></div>
      <div class="row"><span>闸门</span><span>${r.guard_open?'已开启':'关闭（仅 dry-run）'}</span></div>
      ${warns?`<div style="margin-top:10px">${warns}</div>`:''}
    </div></div>`;
}

async function runPreflight(){
  const out = $('preflightResult');
  const channel = $('pfChannel').value;
  const topic_id = $('pfTopic').value.trim().padStart(3,'0');
  if(!topic_id){ toast('请填选题 ID','warning'); return; }
  if(out) out.innerHTML = '<span class="spinner"></span> 预检中...';
  try{
    const r = await api('/publish/preflight', {method:'POST', body:JSON.stringify({
      channel, topic_id, scheduled_at:$('pfTime').value.trim(), schedule:false})});
    out.innerHTML = renderPreflight(r);
  }catch(e){ out.textContent = '预检失败：'+e.message; }
}

async function runExecutorOnce(){
  try{
    const r = await api('/publish/executor/run', {method:'POST', body:JSON.stringify({dry_run:true})});
    const s = r.stats || {};
    toast(`排期检查完成：到期 ${s.checked||0} / 发布 ${s.published||0} / 跳过 ${s.skipped||0} / 失败 ${s.failed||0}`,'success');
    loadPublishingGuard();
  }catch(e){ toast('检查失败：'+e.message,'error'); }
}

async function runUploadDryRun(){
  const out = $('preflightResult');
  const channel = $('pfChannel').value;
  const topic_id = $('pfTopic').value.trim().padStart(3,'0');
  if(!topic_id){ toast('请填选题 ID','warning'); return; }
  if(out) out.innerHTML = '<span class="spinner"></span> dry-run 预演中（不调用 YouTube API）...';
  try{
    const r = await api('/publish/dry-run', {method:'POST', body:JSON.stringify({
      channel, topic_id, scheduled_at:$('pfTime').value.trim(), schedule:false})});
    out.innerHTML = (r.ok?'':'<div style="color:var(--red);margin-bottom:8px">预演中断，见日志</div>')
      + renderPreflight(r)
      + `<pre class="log-box" style="margin-top:12px;max-height:220px">${(r.dry_run_log||'').replace(/</g,'&lt;')||'(无输出)'}</pre>`;
    toast('dry-run 完成，未上传','success');
    loadPublishingGuard();
  }catch(e){ out.textContent = 'dry-run 失败：'+e.message; }
}

async function showScheduleModal(){
  const chSel = $('schChannel');
  if(!chSel) return;
  try{
    const channels = await api('/channels');
    chSel.innerHTML = channels.map(c=>`<option value="${c.name}">${c.display_name||c.name}</option>`).join('');
    await loadSchTopics();
    $('scheduleModal').style.display = 'flex';
  }catch(e){ toast('加载频道失败：'+e.message,'error'); }
}
function closeScheduleModal(){ const m=$('scheduleModal'); if(m) m.style.display='none'; }
async function loadSchTopics(){
  const ch = $('schChannel')?.value;
  const tSel = $('schTopic');
  if(!ch || !tSel) return;
  try{
    const topics = await api('/channels/'+ch+'/topics');
    const ready = topics.filter(t=>['ready','producing','scripting'].includes(t.status));
    tSel.innerHTML = (ready.length?ready:topics).map(t=>
      `<option value="${t.id}">${t.id} · ${t.topic}</option>`).join('');
  }catch(e){ tSel.innerHTML=''; }
}
async function createSchedule(){
  const channel = $('schChannel').value;
  const topicId = $('schTopic').value;
  const time = $('schTime').value.trim();
  if(!time){ toast('请填写计划发布时间','error'); return; }
  try{
    await api('/publish/schedule', {method:'POST', body:JSON.stringify({channel,topic_id:topicId,scheduled_at:time})});
    closeScheduleModal();
    toast('排期已创建');
    loadPublishing();
  }catch(e){ toast('创建失败：'+e.message,'error'); }
}
async function deleteSchedule(id){
  if(!confirm('确认删除该排期？')) return;
  try{ await api('/publish/schedule/'+id,{method:'DELETE'}); toast('已删除'); loadPublishing(); }
  catch(e){ toast('删除失败：'+e.message,'error'); }
}

/* ════════════════ 数据中心（S4-2） ════════════════ */
async function loadAnalytics(){
  const listEl = $('analyticsList');
  if(!listEl) return;
  try{
    const summary = await api('/analytics/summary');
    const statsEl = $('analyticsStats');
    if(statsEl){
      statsEl.innerHTML = `
        <div class="kv-item"><div class="kv-label">总播放</div><div class="kv-value">${(summary.total_views||0).toLocaleString()}</div></div>
        <div class="kv-item"><div class="kv-label">总点赞</div><div class="kv-value">${(summary.total_likes||0).toLocaleString()}</div></div>
        <div class="kv-item"><div class="kv-label">总评论</div><div class="kv-value">${(summary.total_comments||0).toLocaleString()}</div></div>
        <div class="kv-item"><div class="kv-label">CTR</div><div class="kv-value muted">—</div></div>`;
    }
    listEl.innerHTML = `<div class="table-wrap"><table class="data-table">
      <thead><tr><th>频道</th><th>播放</th><th>平均观看</th><th>观看比例</th><th>CTR</th></tr></thead>
      <tbody>${(summary.per_channel||[]).map(c=>`<tr>
        <td>${c.channel}</td><td class="mono">${(c.views||0).toLocaleString()}</td>
        <td class="muted">${c.average_view_duration||'—'}</td>
        <td class="muted">${c.average_view_percentage||'—'}</td>
        <td class="muted">—</td></tr>`).join('')}</tbody></table></div>
      <div class="section-note">${summary.note||'CTR 字段留空（API 能力边界）'}。更细的观看时长指标可运行 verify_youtube.py 拉取。</div>`;
  }catch(e){ listEl.textContent = '加载失败：'+e.message; }
}

/* ════════════════ 素材资产（缩略图网格 / 列表，只读扫描） ════════════════ */
let _assetsCache = [];
let _assetView = 'grid';
try{ _assetView = localStorage.getItem('wb_asset_view') || 'grid'; }catch(e){}

const ASSET_KIND_LABEL = {
  images:'分镜图', thumbnails:'缩略图', videos:'成片', audio:'音频', scripts:'脚本'
};
const ASSET_FALLBACK_ICON = {
  images:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 16l-5-5-6 6-2-2-5 5"/></svg>',
  thumbnails: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="M21 16l-5-5-6 6-2-2-5 5"/></svg>',
  videos:     '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M10 9l5 3-5 3z"/></svg>',
  audio:      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>',
  scripts:    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z"/><path d="M14 2v6h6M8 13h8M8 17h6"/></svg>',
};

/** 后端返回的是相对 ROOT 的路径，逐段编码后可直接访问 /channels 静态挂载 */
function assetUrl(a){
  const p = (a.url || ('/' + (a.path||''))).replace(/\\/g,'/');
  return p.split('/').map((s,i)=> i===0 ? s : encodeURIComponent(s)).join('/');
}

async function initAssetFilters(){
  const sel = $('assetChannelFilter');
  if(!sel || sel.dataset.ready) return;
  try{
    const chs = await api('/channels');
    sel.innerHTML = '<option value="">全部频道</option>' +
      chs.map(c=>`<option value="${escHtml(c.name)}">${escHtml(c.display_name||c.name)}</option>`).join('');
    sel.dataset.ready = '1';
  }catch(e){}
}

function setAssetView(view){
  _assetView = view;
  try{ localStorage.setItem('wb_asset_view', view); }catch(e){}
  const g = $('assetViewGrid'), l = $('assetViewList');
  if(g) g.classList.toggle('active', view==='grid');
  if(l) l.classList.toggle('active', view==='list');
  renderAssets(_assetsCache);
}

async function loadAssets(){
  const listEl = $('assetsList');
  if(!listEl) return;
  await initAssetFilters();
  try{
    const kind = $('assetKindFilter')?.value || '';
    const ch = $('assetChannelFilter')?.value || '';
    const q = ['limit=500'];
    if(kind) q.push('kind='+encodeURIComponent(kind));
    if(ch) q.push('channel='+encodeURIComponent(ch));
    const assets = await api('/assets/list?'+q.join('&'));
    _assetsCache = assets;
    const g = $('assetViewGrid'), l = $('assetViewList');
    if(g) g.classList.toggle('active', _assetView==='grid');
    if(l) l.classList.toggle('active', _assetView==='list');
    renderAssets(assets);
  }catch(e){ listEl.textContent = '加载失败：'+e.message; }
}

function renderAssets(assets){
  const listEl = $('assetsList');
  if(!listEl) return;
  const countEl = $('assetCount');
  if(countEl) countEl.textContent = assets.length + ' 项资产';
  if(!assets.length){ listEl.innerHTML = '<div class="empty-state">没有匹配的素材资产。</div>'; return; }

  if(_assetView === 'list'){
    listEl.innerHTML = `<div class="table-wrap"><table class="data-table">
      <thead><tr><th>类型</th><th>频道</th><th>文件</th><th>大小</th><th>修改时间</th></tr></thead>
      <tbody>${assets.map((a,i)=>`<tr class="clickable" onclick="openAssetPreview(${i})">
        <td><span class="channel-tag">${ASSET_KIND_LABEL[a.kind]||a.kind}</span></td><td>${escHtml(a.channel)}</td>
        <td class="mono" style="max-width:380px;overflow:hidden;text-overflow:ellipsis">${escHtml(a.name)}</td>
        <td class="mono muted">${a.size_kb} KB</td>
        <td class="mono muted">${(a.modified_at||'').replace('T',' ')}</td></tr>`).join('')}</tbody></table></div>`;
    return;
  }

  listEl.innerHTML = `<div class="asset-grid">` + assets.map((a,i)=>{
    const url = assetUrl(a);
    let media = '';
    if(a.kind==='images' || a.kind==='thumbnails'){
      media = `<img src="${url}" loading="lazy" alt="" onerror="this.style.display='none'">`;
    }else if(a.kind==='videos'){
      media = `<video src="${url}#t=0.5" preload="metadata" muted playsinline onerror="this.style.display='none'"></video>`;
    }
    return `<div class="asset-card" onclick="openAssetPreview(${i})" title="${escHtml(a.name)}">
      <div class="asset-thumb">
        <span class="asset-fallback">${ASSET_FALLBACK_ICON[a.kind]||ASSET_FALLBACK_ICON.scripts}</span>
        ${media}
        <span class="asset-kind-badge">${ASSET_KIND_LABEL[a.kind]||a.kind}</span>
      </div>
      <div class="asset-card-body">
        <div class="asset-name">${escHtml(a.name)}</div>
        <div class="asset-meta"><span>${escHtml(a.channel)}</span><span class="mono">${a.size_kb} KB</span></div>
        <div class="asset-meta muted">${(a.modified_at||'').replace('T',' ').slice(0,16)}</div>
      </div>
    </div>`;
  }).join('') + `</div>`;
}

function openAssetPreview(i){
  const a = _assetsCache[i];
  if(!a) return;
  const url = assetUrl(a);
  $('assetPreviewTitle').textContent = a.name;
  $('assetPreviewMeta').textContent =
    `${a.channel} · ${ASSET_KIND_LABEL[a.kind]||a.kind} · ${a.size_kb} KB · ${(a.modified_at||'').replace('T',' ')}`;
  $('assetPreviewLink').href = url;
  const body = $('assetPreviewBody');
  if(a.kind==='images' || a.kind==='thumbnails'){
    body.innerHTML = `<img class="asset-preview-media" src="${url}" alt="">`;
  }else if(a.kind==='videos'){
    body.innerHTML = `<video class="asset-preview-media" src="${url}" controls preload="metadata"></video>`;
  }else if(a.kind==='audio'){
    body.innerHTML = `<div class="asset-preview-audio"><span class="asset-fallback">${ASSET_FALLBACK_ICON.audio}</span>
      <audio src="${url}" controls style="width:100%;margin-top:20px"></audio></div>`;
  }else{
    body.innerHTML = `<pre class="asset-preview-text" id="assetPreviewText">加载中...</pre>`;
    fetch(url).then(r=>r.text()).then(t=>{
      const el = $('assetPreviewText'); if(el) el.textContent = t;
    }).catch(e=>{ const el = $('assetPreviewText'); if(el) el.textContent = '无法读取文件内容：'+e.message; });
  }
  $('assetPreviewModal').style.display = 'flex';
}

function closeAssetPreview(){
  const modal = $('assetPreviewModal');
  if(!modal) return;
  modal.style.display = 'none';
  $('assetPreviewBody').innerHTML = '';
}

document.addEventListener('keydown', function(e){
  if(e.key === 'Escape'){
    const modal = $('assetPreviewModal');
    if(modal && modal.style.display !== 'none') closeAssetPreview();
  }
});

/* ════════════════ 任务队列（S2-4 真实数据 + 失败步重试） ════════════════ */
async function loadTaskQueue(){
  const listEl = $('taskQueueList');
  if(!listEl) return;
  try{
    const filter = $('queueStatusFilter')?.value || '';
    const runs = await api('/pipeline/runs?limit=60'+(filter?'&status='+filter:''));
    if(!runs.length){
      listEl.innerHTML = `<div class="empty-state"><div>当前没有执行记录。</div>
        <button class="btn btn-primary" onclick="switchModule('production')">去执行流水线</button></div>`;
      return;
    }
    listEl.innerHTML = `<div class="table-wrap"><table class="data-table">
      <thead><tr><th>ID</th><th>频道</th><th>选题</th><th>步骤</th><th>状态</th><th>重试</th><th>时间</th><th>操作</th></tr></thead>
      <tbody>${runs.map(r=>{
        const badge = r.status==='success'?'s-published':r.status==='failed'?'s-failed':'s-scripting';
        const retryBtn = r.status==='failed'
          ? `<button class="btn btn-secondary" style="font-size:11px;padding:3px 8px" onclick="retryFailedStep('${r.channel}','${r.topic_id}','${r.failed_step||r.step}')">重试</button>` : '—';
        const err = r.error ? `<div class="section-note" style="color:var(--red)">${r.error.slice(0,160)}</div>` : '';
        return `<tr><td class="mono muted">#${r.id}</td><td>${r.channel}</td><td class="mono">${r.topic_id||'—'}</td>
          <td>${r.failed_step||r.step}</td>
          <td><span class="status-badge ${badge}">${r.status}</span>${err}</td>
          <td class="mono">${r.retry_count||0}</td>
          <td class="mono muted">${(r.started_at||'').replace('T',' ').slice(0,19)}</td>
          <td>${retryBtn}</td></tr>`;
      }).join('')}</tbody></table></div>`;
  }catch(e){ listEl.textContent = '加载失败：'+e.message; }
}

async function retryFailedStep(channel, topicId, step){
  if(!confirm(`从失败步「${step}」重试？已完成步骤会跳过。`)) return;
  try{
    await api('/pipeline/step', {method:'POST', body:JSON.stringify({channel, step, topic_id:topicId})});
    toast('已触发重试，请到流水线查看日志');
    setTimeout(loadTaskQueue, 1200);
  }catch(e){ toast('重试失败：'+e.message,'error'); }
}

function showCreateChannelModal(){ $('createChannelModal').style.display = 'flex'; }
function closeCreateChannelModal(){ $('createChannelModal').style.display = 'none'; }

async function createChannel(){
  const name = $('newChannelName').value.trim();
  if(!name){ toast('请填写频道标识','warning'); return; }
  const body = {
    name,
    display_name: $('newChannelDisplay').value.trim(),
    niche: $('newChannelNiche').value.trim(),
    language: $('newChannelLang').value,
  };
  try{
    await api('/channels', {method:'POST', body:JSON.stringify(body)});
    closeCreateChannelModal();
    toast('频道 '+name+' 已创建，请为它上传凭据并授权','success');
    await loadChannels();
    currentChannel = name;
    await loadChannelsPage();
  }catch(e){ toast('创建失败：'+e.message,'error'); }
}

function startYoutubeAuthFromChannel(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  startYoutubeAuth();
}

function _fillChannelSelect(el, channels, withPlaceholder){
  if(!el) return;
  el.innerHTML = withPlaceholder ? '<option value="">选择频道...</option>' : '';
  channels.forEach(ch=>{
    el.innerHTML += `<option value="${ch.name}">${ch.display_name}</option>`;
  });
}

function syncPipelineChannel(){
  // 同步流水线频道选择器
  const pch = $('pipelineChannel');
  if(!pch) return;
  if(pch.options.length === 0){
    _fillChannelSelect(pch, _allChannels, false);
  }
  if(currentChannel) pch.value = currentChannel;
}

function initPipeline(){
  // 填充并同步频道选择器
  syncPipelineChannel();
  // 自动加载状态
  if(currentChannel){
    refreshPipelineStatus();
  }
}

/* ════════════════ Pipeline 状态刷新（新增） ════════════════ */
let _pipelineStatusCache = null;  // 缓存最近一次状态

async function refreshPipelineStatus(){
  const channel = $('pipelineChannel') ? $('pipelineChannel').value : currentChannel;
  if(!channel) return;
  const topicId = ($('pipelineTopicId') ? $('pipelineTopicId').value.trim() : '') || '';
  
  try{
    const status = await api('/pipeline/status?channel='+encodeURIComponent(channel)+'&topic_id='+encodeURIComponent(topicId));
    _pipelineStatusCache = status;
    _updateStepCards(status);
    _updateProgressBar(status);
    _updateLockStatus(status);
  } catch(e){
    console.warn('刷新 pipeline 状态失败:', e.message);
  }
}

function onPipelineChannelChange(){
  currentChannel = $('pipelineChannel').value;
  refreshPipelineStatus();
}

function onTopicIdChange(){
  refreshPipelineStatus();
}

function _updateStepCards(status){
  if(!status || !status.steps) return;
  
  for(const step of status.steps){
    const card = document.querySelector(`.step-card[data-step-id="${step.id}"]`);
    if(!card) continue;
    
    const badge = $(`badge-${step.id}`);
    const btn = card.querySelector(`.btn-step`);
    
    // 移除旧状态 class
    card.classList.remove('step-card-ready','step-card-done','step-card-running','step-card-locked','step-card-failed');
    if(btn) btn.disabled = false;
    if(btn) btn.style.opacity = '1';
    
    // 设置新状态
    if(step.status === 'done'){
      card.classList.add('step-card-done');
      if(badge){ badge.className = 'step-badge badge-done'; badge.textContent = '\u2705 已完成'; }
      if(btn) { btn.textContent = '\uD83D\uDD04 重跑'; btn.style.opacity = '0.7'; }
    } else if(step.status === 'failed'){
      card.classList.add('step-card-failed');
      if(badge){ badge.className = 'step-badge badge-failed'; badge.textContent = '\u274c 失败'; }
      if(btn) { btn.textContent = ' 重试'; }
    } else if(step.status === 'running'){
      card.classList.add('step-card-running');
      if(badge){ badge.className = 'step-badge badge-running'; badge.textContent = '\u23f3 执行中...'; }
      if(btn) { btn.disabled = true; btn.style.opacity = '.4'; btn.textContent = '执行中...'; }
    } else {
      // pending — 检查前置依赖
      if(badge){ badge.className = 'step-badge badge-pending'; badge.textContent = '\u23f3 待执行'; }
      
      // 检查前置是否满足
      let prereqOk = true;
      for(const s of status.steps){
        if(s.id !== step.id && step.prerequisites && step.prerequisites.includes(s.id)){
          if(s.status !== 'done') prereqOk = false;
        }
      }
      
      if(!prereqOk && step.prerequisites && step.prerequisites.length > 0){
        card.classList.add('step-card-locked');
        if(btn) { btn.disabled = true; btn.style.opacity = '.4'; }
      } else {
        card.classList.add('step-card-ready');
        if(step.id === 'analytics') card.classList.add('step-card-ready');  // analytics 始终可点
      }
    }
  }
}

function _updateProgressBar(status){
  if(!status || !status.steps) return;
  const wrap = $('pipelineProgressWrap');
  const bar = $('progressBar');
  const pct = $('progressPercent');
  if(!wrap || !bar || !pct) return;
  
  const doneCount = status.steps.filter(s => s.status === 'done').length;
  const total = status.steps.length;
  const percent = Math.round(doneCount / total * 100);
  
  wrap.style.display = 'block';
  bar.style.width = percent + '%';
  pct.textContent = percent + '% (' + doneCount + '/' + total + ')';
}

function _updateLockStatus(status){
  if(!status || !status.lock) return;
  const dot = $('statusDot');
  const text = $('statusText');
  
  if(status.lock.is_locked){
    if(dot){
      dot.style.background = '#F59E0B';
      dot.style.boxShadow = '0 0 8px #F59E0B';
    }
    if(text) text.textContent = `运行中 (${status.lock.info?.holder || '?'})`;
    // 显示锁定覆盖层
    _showLockOverlay(true, status.lock);
  } else {
    if(dot){
      dot.style.background = 'var(--green)';
      dot.style.boxShadow = '0 0 8px var(--green)';
    }
    if(text) text.textContent = '就绪';
    _showLockOverlay(false);
  }
}

function _showLockOverlay(show, lockInfo){
  // 移除已有的 overlay
  document.querySelectorAll('.lock-overlay').forEach(el => el.remove());
  
  if(show && lockInfo){
    const grid = $('stepsGrid');
    if(grid){
      const overlay = document.createElement('div');
      overlay.className = 'lock-overlay';
      overlay.id = 'lockOverlay';
      overlay.innerHTML = `<span> Pipeline 正在被 ${lockInfo.holder || '?'} 占用</span>`;
      grid.style.position = 'relative';
      grid.appendChild(overlay);
    }
  } else {
    const grid = $('stepsGrid');
    if(grid) grid.style.position = '';
  }
}

/* ════════════════ Dashboard ════════════════ */
async function loadDashboard(){
  const statsCards = $('statsCards');
  const channelConfig = $('channelConfig');
  const topPending = $('topPending');
  
  if(!statsCards) return; // dashboard 组件未加载
  
  if(!currentChannel){
    if(channelConfig) channelConfig.innerHTML = '<div style="color:var(--text-dim);font-size:14px">请先在右上角选择频道</div>';
    if(topPending) topPending.innerHTML = '<div style="color:var(--text-dim);font-size:14px">请先在右上角选择频道</div>';
    if(statsCards) statsCards.innerHTML = '';
    return;
  }
  
  // 加载中状态
  if(statsCards) statsCards.innerHTML = '<div style="grid-column:1/-1;color:var(--text-dim);font-size:14px;padding:20px;text-align:center"> 加载中...</div>';
  
  try{
    const [stats, config] = await Promise.all([
      api('/channels/'+currentChannel+'/stats'),
      api('/channels/'+currentChannel+'/config')
    ]);
    // 状态卡片
    const statusEmojis = {pending:'',scripting:'',producing:'',scheduled:'',published:'',archived:''};
    const statusColors = {pending:'#F59E0B',scripting:'#6366F1',producing:'#3B82F6',scheduled:'#A855F7',published:'var(--green)',archived:'#64748B'};
    let cardsHtml = '';
    for(const [s,e] of Object.entries(statusEmojis)){
      const c = stats.status_counts[s]||0;
      cardsHtml += `<div class="glass glass-glow" style="padding:16px;text-align:center;cursor:pointer" onclick="switchTab('topics')">
        <div style="font-size:28px">${e}</div>
        <div style="font-size:28px;font-weight:700;color:${statusColors[s]};margin:4px 0">${c}</div>
        <div style="font-size:12px;color:var(--text-dim)">${s}</div>
      </div>`;
    }
    if(statsCards) statsCards.innerHTML = cardsHtml;

    // 频道配置
    const ch = config.channel||{};
    const ai = config.ai||{};
    const tts = config.tts||{};
    if(channelConfig) channelConfig.innerHTML = `
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:8px;font-size:14px">
        <div><span style="color:var(--text-dim)">频道名：</span>${ch.name||'-'}</div>
        <div><span style="color:var(--text-dim)">赛道：</span>${ch.niche||'-'}</div>
        <div><span style="color:var(--text-dim)">语言：</span>${ch.language||'-'}</div>
        <div><span style="color:var(--text-dim)">发布频率：</span>${(config.content||{}).upload_frequency||'-'}</div>
        <div><span style="color:var(--text-dim)">AI 模型：</span>${ai.model||'-'}</div>
        <div><span style="color:var(--text-dim)">TTS：</span>${tts.provider||'-'} / ${tts.voice_id||'-'}</div>
      </div>
      <div style="margin-top:12px">
        <button class="btn btn-secondary" style="font-size:12px;padding:4px 12px" onclick="switchTab('settings')"> 修改配置</button>
      </div>`;

    // 热门选题
    if(topPending){
      if(stats.top_pending && stats.top_pending.length){
        topPending.innerHTML = '<table><thead><tr><th>ID</th><th>选题</th><th>潜力</th><th>操作</th></tr></thead><tbody>'+
          stats.top_pending.map(t=>`<tr>
            <td style="color:var(--accent-hover);font-weight:600">${t.id}</td>
            <td style="max-width:200px;word-break:break-all">${t.topic||''}</td>
            <td><span style="color:${t.estimated_virality>=8?'var(--green)':t.estimated_virality>=6?'var(--yellow)':'var(--red)'};font-weight:700">${t.estimated_virality||0}</span></td>
            <td><button class="btn btn-secondary" style="font-size:11px;padding:2px 8px" onclick="goToPipeline('${t.id}')">▶ 生产</button></td>
          </tr>`).join('')+'</tbody></table>';
      } else {
        topPending.innerHTML = `<div style="padding:20px;text-align:center;color:var(--text-dim)">
          <div style="font-size:32px;margin-bottom:8px"></div>
          <div>暂无 pending 选题</div>
          <button class="btn btn-primary" style="margin-top:12px;font-size:13px" onclick="switchTab('topics')">去生成选题</button>
        </div>`;
      }
    }
    updateGuide(currentChannel ? 2 : 1);
  } catch(e){
    console.error('loadDashboard error:', e);
    toast('加载总览失败：'+e.message, 'error');
    if(statsCards) statsCards.innerHTML = '<div style="grid-column:1/-1;color:var(--red);padding:20px;text-align:center"> '+e.message+'</div>';
  }
}

// 从总览跳转到流水线并自动填入选题ID
async function goToPipeline(topicId, channel){
  // 跨频道视频库点「生产」时，先把流水线频道切到该视频所属频道
  if(channel){
    currentChannel = channel;
    try{ syncPipelineChannel(); }catch(e){}
  }
  await switchTab('pipeline');
  if(channel){ try{ syncPipelineChannel(); }catch(e){} }
  const el = $('pipelineTopicId');
  if(el){ el.value = topicId; onTopicIdChange(); }
  updateGuide(3);
}

/* ════════════════ 选题管理 ════════════════ */
async function jumpToTopicDetail(topicId){
  // 切换到 topics tab 并等待组件加载完成，再填入 ID 查看详情
  await switchTab('topics');
  const el = $('detailTopicId');
  if(el){ el.value = topicId; showTopicDetail(); }
}
/* ════════════════ 模块 2: 视频管理页 ════════════════ */
async function loadVideosPage(){
  const sel = $('videoChannel');
  if(sel && sel.options.length <= 1){
    _fillChannelSelect(sel, _allChannels, true);
    // 视频库是跨频道汇总视图：默认「全部频道」，避免只看到当前频道而漏掉别的频道成片
    if(sel.options[0]) sel.options[0].text = '全部频道';
    sel.value = '';
  }
  const channel = sel ? sel.value : '';  // 空 = 全部频道
  const statusEl = $('videoStatusFilter');
  const status = statusEl ? statusEl.value : 'all';

  const params = new URLSearchParams();
  if(channel) params.set('channel', channel);
  if(status !== 'all') params.set('status', status);

  const body = $('videosBody');
  if(!body) return;
  body.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--text-dim);padding:30px"> 加载中...</td></tr>';
  try{
    const rows = await api('/videos?'+params.toString());
    const label = $('videoCountLabel');
    if(label) label.textContent = `共 ${rows.length} 条`;
    if(!rows.length){
      body.innerHTML = `<tr><td colspan="8" style="text-align:center;color:var(--text-dim);padding:40px">
        <div style="font-size:32px;margin-bottom:8px"></div><div>暂无视频，点右上角「AI 生成选题」开始</div></td></tr>`;
      return;
    }
    body.innerHTML = rows.map(r=>{
      const v = r.estimated_virality||0;
      const vColor = v>=8?'var(--green)':v>=6?'var(--yellow)':'var(--text-dim)';
      const file = r.has_video
        ? '<span style="color:var(--green)">● 本地成片</span>'
        : '<span style="color:var(--text-dim)">—</span>';
      const safeTitle = (r.topic||'').replace(/'/g,"\\'").replace(/"/g,'&quot;');
      const channel = (r.channel||'').replace(/'/g,"\\'");
      // 「播放」列：本地成片直接播本地；已发布走 YouTube；都没有则显示播放量
      let playCell = `<span style="color:var(--text-dim)">${(r.views||0).toLocaleString()}</span>`;
      if(r.local_video_url){
        playCell = `<button class="btn btn-primary" style="font-size:11px;padding:4px 11px"
             onclick="event.stopPropagation();playVideo('${r.local_video_url}','${safeTitle}')">▶ 播放</button>`;
      } else if(r.video_id){
        playCell = `<a class="btn btn-secondary" style="font-size:11px;padding:4px 11px;text-decoration:none"
             href="https://www.youtube.com/watch?v=${r.video_id}" target="_blank" onclick="event.stopPropagation()">▶ YouTube</a>`;
      }
      // 状态友好化：ready 让「待发布」一眼可见
      const statusText = ({ready:'待发布', scheduled:'已排期', published:'已发布',
                           pending:'待选题', scripting:'写脚本中', producing:'生产中', archived:'已归档'})[r.status||''] || (r.status||'');
      return `<tr class="clickable" onclick="pickVideo('${r.id}','${channel}')">
        <td style="color:var(--accent-hover);font-weight:600">${r.id}</td>
        <td style="color:var(--text-dim)">${r.channel}</td>
        <td>${r.topic||''}</td>
        <td><span style="color:${vColor};font-weight:700">${v}</span></td>
        <td><span class="status-badge s-${r.status||''}">${statusText}</span></td>
        <td>${file}</td>
        <td>${playCell}</td>
        <td><div style="display:flex;gap:5px;flex-wrap:wrap">
          <button class="btn btn-ghost" style="font-size:11px;padding:4px 10px"
             onclick="event.stopPropagation();goToPipeline('${r.id}','${channel}')">生产</button></div></td>
      </tr>`;
    }).join('');
  }catch(e){
    body.innerHTML = '<tr><td colspan="8" style="text-align:center;color:var(--red);padding:30px"> '+e.message+'</td></tr>';
    toast('加载视频失败：'+e.message,'error');
  }
}

function pickVideo(tid, channel){
  // 切换当前频道到该视频所属频道，保证详情查询走对频道
  currentChannel = channel;
  const vsel = $('videoChannel'); if(vsel) vsel.value = channel;
  $('detailTopicId').value = tid;
  $('changeTopicId').value = tid;
  showTopicDetail();
}

function onVideoChannelChange(){
  const v = $('videoChannel').value;
  // 「全部频道」仅作为视频库筛选，不改写全局当前频道，避免其它模块失去频道上下文
  if(v) currentChannel = v;
  loadVideosPage();
}

async function loadTopics(){
  const tbody = $('topicsBody');
  if(!tbody) return; // 组件未加载
  
  if(!currentChannel){
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-dim);padding:40px">请先在右上角选择频道</td></tr>';
    return;
  }
  
  const statusFilter = $('statusFilter');
  const status = statusFilter ? statusFilter.value : 'all';
  tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--text-dim);padding:20px"> 加载中...</td></tr>';
  
  try{
    const topics = await api('/channels/'+currentChannel+'/topics?status='+status);
    if(!topics.length){
      tbody.innerHTML = `<tr><td colspan="6" style="text-align:center;color:var(--text-dim);padding:40px">
        <div style="font-size:32px;margin-bottom:8px"></div>
        <div>暂无选题${status !== 'all' ? '（当前筛选：'+status+'）' : ''}</div>
        <button class="btn btn-primary" style="margin-top:12px;font-size:13px" onclick="generateTopics()"> 立即生成选题</button>
      </td></tr>`;
      return;
    }
    tbody.innerHTML = topics.map(t=>{
      const v = t.estimated_virality||0;
      const vColor = v>=8?'var(--green)':v>=6?'var(--yellow)':'var(--red)';
      return `<tr class="clickable" onclick="$('detailTopicId').value='${t.id}';$('changeTopicId').value='${t.id}';showTopicDetail()">
        <td style="color:var(--accent-hover);font-weight:600">${t.id}</td>
        <td>${t.topic||''}</td>
        <td style="color:var(--text-dim)">${t.category||''}</td>
        <td><span style="color:${vColor};font-weight:700">${v}</span></td>
        <td><span class="status-badge s-${t.status||''}">${t.status||''}</span></td>
        <td style="color:var(--text-dim)">${t.created_at||''}</td>
      </tr>`;
    }).join('');
    if(guideStep < 3) updateGuide(3);
  } catch(e){ 
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:var(--red);padding:20px"> '+e.message+'</td></tr>';
    toast('加载选题失败：'+e.message,'error'); 
  }
}

async function goToPipelineFromTopic(){
  const tid = $('detailTopicId') ? $('detailTopicId').value.trim() : '';
  if(!tid){ toast('请先选中一个选题','warning'); return; }
  await goToPipeline(tid);
}

async function generateTopics(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  const countEl = $('topicCount');
  const count = countEl ? (parseInt(countEl.value)||30) : 30;
  const log = $('topicLog') || $('videoLog');
  const btn = $('btnGenTopics');

  if(btn){ btn.disabled = true; btn.textContent = ' 生成中...'; }
  if(log){ log.style.display = 'block'; log.textContent = ` 开始为频道 [${currentChannel}] 生成 ${count} 个选题...\n`; }
  try{
    const result = await api('/channels/'+currentChannel+'/topics/generate', {
      method:'POST', body:JSON.stringify({count})
    });
    if(log){
      log.textContent += ` 已生成 ${result.count} 个选题\n`;
      result.topics.forEach((t,i)=>{
        const v = t.estimated_virality||0;
        log.textContent += `  ${i+1}. [${v}/10] ${t.topic} — ${t.category||''}\n`;
      });
    }
    toast(`成功生成 ${result.count} 个选题！`,'success');
    updateGuide(3);
    if(currentSubTab==='topics') loadTopics(); else loadVideosPage();
  } catch(e){
    if(log) log.textContent += ` ${e.message}\n`;
    toast(e.message,'error');
  }
  if(btn){ btn.disabled = false; btn.textContent = ' 生成选题'; }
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
      <div style="margin-top:12px"><span style="color:var(--text-dim)"> 钩子开头</span><div style="margin-top:4px;font-style:italic">${t.hook||'-'}</div></div>
      <div style="margin-top:8px"><span style="color:var(--text-dim)"> 关键词：</span>${(t.keywords||[]).join(', ')||'-'}</div>
      <div style="margin-top:8px"><span style="color:var(--text-dim)"> 要点：</span><ul style="margin-top:4px;padding-left:16px">${(t.key_points||[]).map(p=>'<li>'+p+'</li>').join('')}</ul></div>`;
  } catch(e){ $('topicDetail').innerHTML = `<span style="color:var(--red)"> ${e.message}</span>`; }
}

async function changeTopicStatus(){
  const tid = $('changeTopicId').value.trim().padStart(3,'0');
  const status = $('newStatus').value;
  if(!currentChannel||!tid){ toast('请输入选题 ID','warning'); return; }
  try{
    await api('/channels/'+currentChannel+'/topics/'+tid, {
      method:'PATCH', body:JSON.stringify({status})
    });
    $('changeResult').innerHTML = '<span style="color:var(--green)"> 状态已更新</span>';
    toast('选题 '+tid+' 状态已更新为 '+status,'success');
    if(currentSubTab==='topics') loadTopics(); else loadVideosPage();
  } catch(e){
    $('changeResult').innerHTML = `<span style="color:var(--red)"> ${e.message}</span>`;
    toast(e.message,'error');
  }
}

/* ════════════════ 流水线 SSE ════════════════ */
const STEP_MAP = {topics:1,script:2,audio:3,images:4,video:5,upload:6,analytics:7};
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
              const errorTypeMap = {config:'API Key 未配置',network:'网络连接失败',youtube:'YouTube 访问失败',auth:'认证失败',file:'文件不存在',param:'参数错误',pipeline:'Pipeline 执行错误',locked:' 并发冲突',prerequisite:' 前置未完成'};
              const prefix = errorTypeMap[data.type] || data.type;
              toast(`${prefix}：${data.message}`,'error');
              appendLog(`\n\u274c [${prefix}] ${data.message}`);
              // 特殊处理：如果是 locked 或 prerequisite，刷新状态
              if(data.type === 'locked' || data.type === 'prerequisite'){
                setTimeout(refreshPipelineStatus, 1000);
              }
            } else if(eventType==='done'){
              if(data.success){
                toast('步骤执行完成 ','success');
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
  }
  const btnFull = $('btnFullPipeline');
  if(btnFull) btnFull.disabled = false;
  setTimeout(clearStepHighlight, 2000);
  // 执行完成后刷新步骤状态
  setTimeout(refreshPipelineStatus, 500);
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
  appendLog(' 开始全流程执行');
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
  $('llmAnthropicBaseUrl').value = llm.anthropic_base_url || '';
  $('llmOpenAIKey').value = llm.openai_api_key || '';
  $('llmOpenAIBaseUrl').value = llm.openai_base_url || '';
  $('llmDeepSeekKey').value = llm.deepseek_api_key || '';
  $('llmDeepSeekBaseUrl').value = llm.deepseek_base_url || '';
  $('llmGoogleKey').value = llm.google_api_key || '';
  $('llmGoogleBaseUrl').value = llm.google_base_url || '';
  $('llmSiliconFlowKey').value = llm.siliconflow_api_key || '';
  $('llmSiliconFlowBaseUrl').value = llm.siliconflow_base_url || '';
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
  // custom 与 openai 共用配置区（都是 OpenAI/Codex 协议）
  const groupKey = provider === 'custom' ? 'openai' : provider;
  const groups = {
    anthropic: $('llmAnthropicGroup'),
    openai: $('llmOpenAIGroup'),
    deepseek: $('llmDeepSeekGroup'),
    google: $('llmGoogleGroup'),
    siliconflow: $('llmSiliconFlowGroup'),
  };
  Object.values(groups).forEach(g=>{ if(g) g.style.display='none'; });
  if(groups[groupKey]) groups[groupKey].style.display='block';

  // 更新提示
  const hints = {
    anthropic: 'Claude 协议。填 API 地址可接入任何 Anthropic Messages 兼容网关/厂商',
    openai: 'OpenAI / Codex 协议。填 API 地址可接入任何兼容该协议的网关/厂商',
    custom: '自定义端点：用 OpenAI/Codex 协议连接任意第三方大模型厂商，务必填写 API 地址',
    deepseek: '使用 DeepSeek 系列，性价比较高，支持中文优化',
    google: 'Gemini 协议。填 API 地址可接入 Gemini 兼容服务',
    siliconflow: '硅基流动，国内平台，支持 FLUX/SD3 文生图，注册送免费额度',
  };
  $('llmProviderHint').textContent = hints[provider] || '';

  // 更新模型提示
  const modelHints = {
    anthropic: '如 claude-opus-4-6 / claude-sonnet-4-20250514（兼容端点填对方支持的模型名）',
    openai: '如 gpt-4o / gpt-4o-mini（兼容端点填对方模型名）',
    custom: '填第三方厂商要求的模型名，如 claude-3-5-sonnet / qwen-plus 等',
    deepseek: '如 deepseek-chat / deepseek-reasoner',
    google: '如 gemini-2.0-flash / gemini-2.5-pro',
    siliconflow: '如 deepseek-ai/DeepSeek-V3 / Qwen/Qwen2.5-72B-Instruct',
  };
  $('llmModelHint').textContent = modelHints[provider] || '';
}

/* ════════════════ 视频管理 ════════════════ */
let _videoData = null;

async function loadVideos(){
  if(!currentChannel){ toast('请先选择频道','error'); return; }
  const grid = $('videoGrid');
  if(grid) grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;color:var(--text-dim);padding:40px"> 加载中...</div>';
  try{
    _videoData = await api(`/channels/${encodeURIComponent(currentChannel)}/videos`);
    renderVideos();
  }catch(e){
    if(grid) grid.innerHTML = `<div style="grid-column:1/-1;text-align:center;color:var(--red);padding:40px"> 加载失败：${e.message}</div>`;
    toast('加载视频列表失败：'+e.message,'error');
  }
}

function _fmtDuration(sec){
  if(!sec) return '--:--';
  const m=Math.floor(sec/60), s=Math.floor(sec%60);
  return `${m}:${String(s).padStart(2,'0')}`;
}

function renderVideos(){
  const grid = $('videoGrid');
  if(!grid || !_videoData) return;
  const filter = $('videoStatusFilter') ? $('videoStatusFilter').value : 'all';
  let videos = _videoData.videos || [];

  // 统计
  const ready = videos.filter(v=>!v.pending).length;
  const pending = videos.filter(v=>v.pending).length;
  const views = videos.reduce((s,v)=>s+(v.views||0),0);
  if($('vStatTotal')) $('vStatTotal').textContent = _videoData.total||0;
  if($('vStatReady')) $('vStatReady').textContent = ready;
  if($('vStatPending')) $('vStatPending').textContent = pending;
  if($('vStatViews')) $('vStatViews').textContent = views.toLocaleString();

  // 过滤
  if(filter==='ready') videos = videos.filter(v=>!v.pending);
  else if(filter==='pending') videos = videos.filter(v=>v.pending);
  else if(filter==='published') videos = videos.filter(v=>v.status==='published');

  if(videos.length===0){
    grid.innerHTML = '<div style="grid-column:1/-1;text-align:center;color:var(--text-dim);padding:40px"> 暂无视频。先在「流水线」生成视频，或生成缩略图。</div>';
    return;
  }

  grid.innerHTML = videos.map(v=>{
    const statusColor = v.status==='published'?'var(--green)':v.pending?'var(--yellow)':'var(--accent-hover)';
    const statusLabel = v.pending?'待生产':v.status;
    const thumb = v.thumbnail_url
      ? `<img src="${v.thumbnail_url}" alt="封面" style="width:100%;height:100%;object-fit:cover" onerror="this.parentElement.innerHTML='<div style=\\'display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-dim)\\'> 无封面</div>'">`
      : '<div style="display:flex;align-items:center;justify-content:center;height:100%;color:var(--text-dim)"> 暂无缩略图</div>';
    const qualityBadge = v.quality
      ? `<span style="font-size:11px;padding:2px 8px;border-radius:10px;background:${v.quality.verdict==='pass'?'var(--green)':'var(--red)'}22;color:${v.quality.verdict==='pass'?'var(--green)':'var(--red)'}">质量 ${v.quality.verdict==='pass'?'':'×'} ${v.quality.score||''}</span>`
      : '';
    return `
      <div class="video-card" style="background:var(--card);border:1px solid var(--border);border-radius:12px;overflow:hidden">
        <div style="position:relative;aspect-ratio:16/9;background:var(--bg);cursor:${v.video_url?'pointer':'default'}" ${v.video_url?`onclick="playVideo('${v.video_url}','${(v.title||'').replace(/'/g,"\\'")}')"`:''}>
          ${thumb}
          <span style="position:absolute;top:8px;left:8px;font-size:11px;padding:3px 8px;border-radius:10px;background:#000a;color:${statusColor}">${statusLabel}</span>
          ${v.duration_sec?`<span style="position:absolute;bottom:8px;right:8px;font-size:11px;padding:2px 6px;border-radius:4px;background:#000a;color:#fff">${_fmtDuration(v.duration_sec)}</span>`:''}
        </div>
        <div style="padding:12px">
          <div style="font-weight:600;font-size:13px;margin-bottom:6px;line-height:1.4;min-height:36px" title="${v.title||''}">${v.title||v.topic_id}</div>
          <div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap;font-size:11px;color:var(--text-dim);margin-bottom:10px">
            <span>ID ${v.topic_id}</span>
            ${v.size_mb?`<span>${v.size_mb} MB</span>`:''}
            ${v.views?`<span>▶ ${v.views.toLocaleString()}</span>`:''}
            ${qualityBadge}
          </div>
          <div style="display:flex;gap:6px;flex-wrap:wrap">
            ${v.video_url?`<button class="btn btn-secondary" style="font-size:11px;padding:5px 10px" onclick="playVideo('${v.video_url}','${(v.title||'').replace(/'/g,"\\'")}')">▶ 播放</button>`:''}
            <button class="btn btn-secondary" style="font-size:11px;padding:5px 10px" onclick="openThumbModal('${v.topic_id}','${(v.title||'').replace(/'/g,"\\'")}')"> 封面</button>
            ${v.quality?`<button class="btn ${v.quality.human_approved?'btn-secondary':'btn-primary'}" style="font-size:11px;padding:5px 10px" onclick="reviewQuality('${v.topic_id}',${v.quality.human_approved})" title="人工审核质量门禁">${v.quality.human_approved?'✓ 已审核':' 审核'}</button>`:''}
            ${v.video_id?`<a class="btn btn-secondary" style="font-size:11px;padding:5px 10px;text-decoration:none" href="https://www.youtube.com/watch?v=${v.video_id}" target="_blank"> YouTube</a>`:''}
          </div>
        </div>
      </div>`;
  }).join('');
}

async function reviewQuality(topicId, alreadyApproved){
  const ch = currentChannel;
  let approved = true, note = '';
  if(alreadyApproved){
    // 已审核 -> 提供撤销确认
    if(!confirm(`ID ${topicId} 已通过人工审核，是否撤销审核？撤销后将被质量门禁拦截，无法发布。`)) return;
    approved = false;
    note = '人工撤销审核';
  } else {
    const reason = prompt(`人工审核 ID ${topicId}：\n确认内容事实、合规与封面无误后输入备注（可留空），取消则放弃：`);
    if(reason === null) return;
    note = reason || '人工审核通过';
    if(!confirm(`确认通过 ID ${topicId} 的质量审核？\n\n注意：这只是允许进入待发布队列，不会立即上传到 YouTube。`)) return;
  }
  try{
    const r = await api(`/quality/${ch}/${topicId}/review`, {
      method:'POST', body: JSON.stringify({approved, note})
    });
    toast(approved ? `✓ 已通过审核，verdict=${r.verdict||'pass'}` : '已撤销审核', approved?'success':'warning');
    loadVideosPage();
  }catch(e){ toast('审核失败：'+e.message, 'error'); }
}

function playVideo(url, title){
  // 播放弹窗（复用全局 .modal-mask 定位样式）
  let modal = $('videoPlayerModal');
  if(!modal){
    modal = document.createElement('div');
    modal.id = 'videoPlayerModal';
    modal.className = 'modal-mask';
    modal.onclick = function(e){ if(e.target === this) closeVideoPlayer(); };
    modal.innerHTML = `<div class="glass modal-box" style="max-width:920px">
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:12px">
        <h3 id="videoPlayerTitle" style="font-size:15px;font-weight:600;margin:0"></h3>
        <button class="btn btn-ghost" style="font-size:12px" onclick="closeVideoPlayer()">✕ 关闭</button>
      </div>
      <video id="videoPlayerEl" controls autoplay playsinline style="width:100%;border-radius:var(--radius-sm);background:#000;max-height:70vh"></video>
      <div class="muted" style="font-size:11px;margin-top:8px">本地成片预览 · 未发布的视频仅存于本机</div>
    </div>`;
    document.body.appendChild(modal);
  }
  $('videoPlayerTitle').textContent = title||'视频预览';
  const el = $('videoPlayerEl');
  el.src = url;
  el.load();
  modal.style.display = 'flex';
}
function closeVideoPlayer(){
  const modal = $('videoPlayerModal');
  if(modal){ modal.style.display='none'; const v=$('videoPlayerEl'); if(v) v.pause(); }
}

async function openThumbModal(topicId, title){
  const modal = $('thumbModal');
  if(!modal) return;
  $('thumbModalTitle').textContent = title||topicId;
  $('thumbOptions').innerHTML = '<div style="grid-column:1/-1;text-align:center;color:var(--text-dim);padding:20px"> 加载封面方案...</div>';
  modal.style.display = 'flex';
  try{
    const data = await api(`/channels/${encodeURIComponent(currentChannel)}/videos/${encodeURIComponent(topicId)}/thumbnail-options`);
    if(!data.options || data.options.length===0){
      $('thumbOptions').innerHTML = '<div style="grid-column:1/-1;text-align:center;color:var(--text-dim);padding:30px"> 暂无缩略图方案。请先在「流水线」生成缩略图。</div>';
      return;
    }
    $('thumbOptions').innerHTML = data.options.map(o=>{
      const isSelected = data.selected===o.id;
      const read = o.readability||{};
      return `<div style="border:2px solid ${isSelected?'var(--accent)':'var(--border)'};border-radius:10px;overflow:hidden;cursor:pointer" onclick="selectThumb('${topicId}',${o.id})">
        <img src="${o.url}" alt="${o.name}" style="width:100%;aspect-ratio:16/9;object-fit:cover">
        <div style="padding:10px">
          <div style="font-weight:600;font-size:13px;margin-bottom:4px">${o.name} ${isSelected?'':''}</div>
          <div style="font-size:11px;color:var(--text-dim)">${o.angle||''} · 可读性 ${read.score||'--'}</div>
        </div>
      </div>`;
    }).join('');
  }catch(e){
    $('thumbOptions').innerHTML = `<div style="grid-column:1/-1;text-align:center;color:var(--red);padding:20px"> ${e.message}</div>`;
  }
}

async function selectThumb(topicId, optionId){
  try{
    await api(`/channels/${encodeURIComponent(currentChannel)}/videos/${encodeURIComponent(topicId)}/thumbnail-select`, {
      method:'POST', body: JSON.stringify({option_id:optionId})
    });
    toast('封面已更新','success');
    closeThumbModal();
    loadVideos();
  }catch(e){ toast('选择封面失败：'+e.message,'error'); }
}
function closeThumbModal(){ const m=$('thumbModal'); if(m) m.style.display='none'; }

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
  btn.textContent = ' 保存中...';

  let data = {};

  if(section==='llm'){
    data = {
      provider: $('llmProvider').value,
      anthropic_api_key: $('llmAnthropicKey').value,
      anthropic_base_url: $('llmAnthropicBaseUrl').value,
      openai_api_key: $('llmOpenAIKey').value,
      openai_base_url: $('llmOpenAIBaseUrl').value,
      deepseek_api_key: $('llmDeepSeekKey').value,
      deepseek_base_url: $('llmDeepSeekBaseUrl').value,
      google_api_key: $('llmGoogleKey').value,
      google_base_url: $('llmGoogleBaseUrl').value,
      siliconflow_api_key: $('llmSiliconFlowKey').value,
      siliconflow_base_url: $('llmSiliconFlowBaseUrl').value,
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
    toast('配置已保存 ','success');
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
  // 凭据输入框：优先频道详情页，兼容旧设置页
  const input = $('detailCredentialsJson') || $('youtubeCredentialsJson');
  if(!input || !input.value.trim()){ toast('请粘贴 credentials.json 的内容','warning'); return; }
  const content = input.value.trim();

  // 验证 JSON 格式
  try{ JSON.parse(content); }catch(e){ toast('不是合法的 JSON 格式','error'); return; }

  try{
    await api('/youtube/credentials/'+currentChannel, {
      method:'POST',
      body:JSON.stringify({content})
    });
    toast('credentials.json 已上传 ','success');
    input.value = '';
    loadYoutubeStatus();
  } catch(e){
    toast('上传失败：'+e.message,'error');
  }
}

async function startYoutubeAuth(){
  if(!currentChannel){ toast('请先选择频道','warning'); return; }
  try{
    const result = await api('/youtube/auth/'+currentChannel);
    // 在新窗口中打开授权页面；若被浏览器拦截，退回当前页跳转
    const authWindow = window.open(result.auth_url, 'youtube-auth', 'width=600,height=700');
    if(!authWindow){
      toast('弹窗被拦截，正在当前页打开授权页','warning');
      window.location.href = result.auth_url;
      return;
    }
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
        toast('YouTube 频道授权成功','success');
        loadYoutubeStatus();
      }
    }catch(e){}
  }, 5000);
}

async function loadYoutubeStatus(){
  if(!currentChannel) return;
  // 兼容频道详情页（detailAuthStatus）与旧设置页（youtubeAuthStatus）两种状态容器
  const statusEl = $('detailAuthStatus') || $('youtubeAuthStatus');
  const btnAuth = $('btnYoutubeAuth');
  const channelInfo = $('youtubeChannelInfo');

  // 即使状态容器不存在，也要同步授权按钮的可用状态，避免按钮一直 disabled
  if(!statusEl){
    try{
      const s = await api('/youtube/status/'+currentChannel);
      if(btnAuth) btnAuth.disabled = !s.credentials_uploaded;
    }catch(e){}
    return;
  }

  try{
    const status = await api('/youtube/status/'+currentChannel);
    const line = (cls, text) => `<div style="padding:3px 0"><span class="dot ${cls}"></span>${text}</div>`;
    let html = '';
    if(status.credentials_uploaded){
      html += line('dot-ok', 'credentials.json 已上传');
    } else {
      html += line('dot-off', '未上传 credentials.json');
    }

    if(status.token_valid){
      html += line('dot-ok', 'OAuth2 授权有效');
      if(status.channel_id){
        html += `<div style="margin-top:4px;color:var(--text-dim)">频道 ID: ${status.channel_id}</div>`;
        if(channelInfo){
          channelInfo.style.display = 'block';
          channelInfo.innerHTML = `<span class="dot dot-ok"></span><strong>已授权</strong> — 频道 ID: ${status.channel_id}`;
        }
      }
    } else if(status.token_expired && status.refreshable && !status.needs_reauth){
      html += line('dot-ok', 'Token 已过期，等待自动续期');
    } else if(status.needs_reauth){
      html += line('dot-warn', status.warning || 'Token 续期失败，请重新授权');
    } else {
      html += line('dot-warn', '尚未授权，请先上传凭据后点击授权按钮');
    }

    statusEl.innerHTML = html;
    if(btnAuth) btnAuth.disabled = !status.credentials_uploaded;
  }catch(e){
    statusEl.innerHTML = '<div><span class="dot dot-off"></span>获取状态失败</div>';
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
    toast('提取完成 ');
  } catch(e){
    toast('解析失败：'+e.message, 'error');
  }
  if(loading) loading.style.display = 'none';
}

function subtitleCopyText(){
  const txt = document.getElementById('subtitleOutput');
  if(!txt || !txt.value){ toast('没有内容可复制','warning'); return; }
  navigator.clipboard.writeText(txt.value).then(()=>toast('已复制到剪贴板 ')).catch(()=>toast('复制失败','error'));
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
        badges.push('<span style="padding:6px 12px;background:rgba(39,166,68,0.12);border:1px solid rgba(39,166,68,0.30);border-radius:8px;color:var(--green)"> 本地引擎可用 (v'+data.local.version+')</span>');
      } else {
        badges.push('<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171"> 本地引擎不可用</span>');
      }
      if(data.openai_api?.available){
        badges.push('<span style="padding:6px 12px;background:var(--accent-dim);border:1px solid var(--accent-border);border-radius:8px;color:var(--accent-hover)"> OpenAI API 已配置</span>');
      } else {
        badges.push('<span style="padding:6px 12px;background:rgba(148,163,184,0.1);border:1px solid rgba(148,163,184,0.2);border-radius:8px;color:var(--text-dim)"> OpenAI API 未配置</span>');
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
      tip.style.background = 'rgba(39,166,68,0.08)';
      tip.style.border = '1px solid rgba(39,166,68,0.25)';
      tip.style.color = 'var(--green)';
      tip.innerHTML = ' <strong>本地模式</strong>：使用 faster-whisper 在本机运行，完全免费，无需 API Key。首次使用会自动下载模型文件，之后复用缓存，速度取决于 CPU 性能。';
    }
  } else {
    if(modelWrap) modelWrap.style.display = 'none';
    if(tip){
      tip.style.background = 'rgba(94,106,210,0.08)';
      tip.style.border = '1px solid var(--accent-border)';
      tip.style.color = 'var(--accent-hover)';
      tip.innerHTML = ' <strong>OpenAI API 模式</strong>：调用 OpenAI Whisper API，质量高、速度快，但按用量计费（约 $0.006/分钟）。最大文件 25MB，需要在  设置 → AI 大模型 中配置 OpenAI API Key。';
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
      ? ' 本地 ('+data.model_size+')'
      : ' OpenAI API';

    document.getElementById('transcribeEngineResult').textContent = engineLabel;
    document.getElementById('transcribeLangResult').textContent = data.detected_language || '—';
    document.getElementById('transcribeDuration').textContent = durStr;
    document.getElementById('transcribeSegments').textContent = data.segment_count;
    document.getElementById('transcribeChars').textContent = (data.char_count||0).toLocaleString();
    document.getElementById('transcribeOutput').value = data.text;
    if(resultCard) resultCard.style.display = 'block';
    toast('转录完成 ');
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
  navigator.clipboard.writeText(txt.value).then(()=>toast('已复制到剪贴板 ')).catch(()=>toast('复制失败','error'));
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
          badges.push('<span style="padding:6px 12px;background:rgba(39,166,68,0.12);border:1px solid rgba(39,166,68,0.30);border-radius:8px;color:var(--green)"> Edge-TTS 可用 (v'+data.edge.version+')</span>');
        } else {
          badges.push('<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171"> Edge-TTS 不可用</span>');
        }
        if(data.openai?.available){
          badges.push('<span style="padding:6px 12px;background:var(--accent-dim);border:1px solid var(--accent-border);border-radius:8px;color:var(--accent-hover)"> OpenAI TTS 已配置</span>');
        } else {
          badges.push('<span style="padding:6px 12px;background:rgba(148,163,184,0.1);border:1px solid rgba(148,163,184,0.2);border-radius:8px;color:var(--text-dim)"> OpenAI TTS 未配置</span>');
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
      tip.style.background = 'rgba(39,166,68,0.08)';
      tip.style.border = '1px solid rgba(39,166,68,0.25)';
      tip.style.color = 'var(--green)';
      tip.innerHTML = ' <strong>Edge-TTS</strong>：调用微软云端 TTS，完全免费，无需 API Key，支持 100+ 种语音，需要联网（国内可直接访问）。';
    }
  } else {
    if(edgeOpts) edgeOpts.style.display = 'none';
    if(openaiOpts) openaiOpts.style.display = '';
    if(tip){
      tip.style.background = 'rgba(94,106,210,0.08)';
      tip.style.border = '1px solid var(--accent-border)';
      tip.style.color = 'var(--accent-hover)';
      tip.innerHTML = ' <strong>OpenAI TTS</strong>：高品质，支持 6 种音色，按字符计费（约 $15/百万字）。需要在  设置 → AI 大模型 中配置 OpenAI API Key。';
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
    if(input){ input.value = text; ttsUpdateCharCount(); toast('已粘贴 '); }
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
    toast('合成完成 ');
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
          statusEl.innerHTML = '<span style="padding:6px 12px;background:rgba(39,166,68,0.12);border:1px solid rgba(39,166,68,0.30);border-radius:8px;color:var(--green)"> OpenAI Images 已配置' + extra + '</span>';
        } else {
          statusEl.innerHTML = '<span style="padding:6px 12px;background:rgba(239,68,68,0.1);border:1px solid rgba(239,68,68,0.3);border-radius:8px;color:#f87171"> 未配置 OPENAI_API_KEY，请在  设置中填写</span>';
        }
      }

      // 渲染风格卡片
      imgRenderStyles();
      // 如果分镜面板已显示，也同步填充风格下拉
      sbPopulateStyles();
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
  if(btn){ btn.disabled = true; btn.style.opacity = '0.6'; btn.textContent = ' 生成中...'; }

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
            (img.url ? '<a href="' + img.url + '" target="_blank" rel="noopener"> 打开原图</a>' : '') +
            '<button onclick="imgDownloadImage(' + i + ')"> 下载</button>' +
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
    toast('生成完成 ');
  } catch(e){
    toast('生成失败：' + e.message, 'error');
  }

  if(progress) progress.style.display = 'none';
  if(btn){ btn.disabled = false; btn.style.opacity = '1'; btn.textContent = ' 开始生成'; }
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


/* ════════════════ 文章分镜 ════════════════ */

// 切换单图/分镜模式
function switchImgMode(mode){
  document.getElementById('imgPanel-single').style.display  = mode === 'single'     ? '' : 'none';
  document.getElementById('imgPanel-storyboard').style.display = mode === 'storyboard' ? '' : 'none';
  document.querySelectorAll('.img-mode-btn').forEach(btn => {
    btn.classList.toggle('active', btn.id === 'imgModeBtn-' + mode);
  });
  // 切换到分镜时初始化风格下拉
  if(mode === 'storyboard') sbPopulateStyles();
}

// 填充风格下拉（复用 _imgStyles）
function sbPopulateStyles(){
  const sel = document.getElementById('sbStyle');
  if(!sel || !_imgStyles || !Object.keys(_imgStyles).length) return;
  if(sel.options.length > 0) return; // 已经填充过
  Object.entries(_imgStyles).forEach(([key, label]) => {
    const opt = document.createElement('option');
    opt.value = key;
    opt.textContent = label;
    if(key === 'cinematic') opt.selected = true;
    sel.appendChild(opt);
  });
}

// 字数统计
function sbUpdateCharCount(){
  const ta = document.getElementById('sbArticle');
  const el = document.getElementById('sbCharCount');
  if(ta && el) el.textContent = ta.value.length + ' 字';
}

// 当前 SSE 实例（用于取消）
let _sbEventSource = null;
let _sbTotal = 0;
let _sbDone = 0;
// 已完成的场景数据（用于导出）
let _sbScenes = [];
// 预分析缓存（用户确认后直接使用，无需再次调用 LLM）
let _sbPreviewScenes = null;

/**
 * 第一步：预分析 — 调用 preview 接口获取场景列表，弹出确认弹窗
 */
async function doStoryboard(){
  const article = (document.getElementById('sbArticle')?.value || '').trim();
  if(!article){ showToast('请先粘贴文章内容'); return; }
  if(article.length < 50){ showToast('文章太短，至少 50 字'); return; }

  const btn = document.getElementById('sbGenBtn');
  if(btn){ btn.disabled = true; btn.textContent = ' 正在分析文章...'; }

  // 如果没有缓存的预分析结果，先调 preview
  if(!_sbPreviewScenes){
    try {
      const resp = await fetch('/api/tools/image/storyboard/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ article }),
      });
      if(!resp.ok){
        const err = await resp.json().catch(() => ({detail: resp.statusText}));
        throw new Error(err.detail || '预分析失败');
      }
      const data = await resp.json();
      _sbPreviewScenes = data.scenes;
    } catch(e){
      showToast(' ' + e.message);
      if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }
      return;
    }
  }

  if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }

  // 弹出确认弹窗
  showSbConfirmModal(_sbPreviewScenes);
}

/**
 * 显示确认弹窗：场景列表 + 最大张数调节
 */
function showSbConfirmModal(scenes){
  const total = scenes.length;
  const defaultMax = total;
  const minMax = 3;

  // 生成场景预览列表
  const sceneListHtml = scenes.map((s, i) =>
    `<div style="display:flex;gap:10px;align-items:flex-start;padding:8px 0;${i < total - 1 ? 'border-bottom:1px solid var(--border)' : ''}">
      <span style="color:var(--text-dim);font-size:12px;min-width:28px">${s.index}.</span>
      <div style="flex:1;min-width:0">
        <div style="font-size:13px;font-weight:600;margin-bottom:2px">${escHtml(s.scene || '场景 ' + s.index)}</div>
        <div style="font-size:12px;color:var(--text-dim);overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${escHtml(s.excerpt || '')}</div>
      </div>
    </div>`
  ).join('');

  // 创建弹窗
  const overlay = document.createElement('div');
  overlay.id = 'sbConfirmOverlay';
  overlay.style.cssText = 'position:fixed;inset:0;background:rgba(0,0,0,0.5);z-index:10000;display:flex;align-items:center;justify-content:center;padding:20px';
  overlay.innerHTML = `
    <div style="background:var(--card);border:1px solid var(--border);border-radius:16px;max-width:560px;width:100%;max-height:80vh;display:flex;flex-direction:column;box-shadow:0 12px 40px rgba(0,0,0,.5)">
      <!-- 头部 -->
      <div style="padding:20px 24px 16px;border-bottom:1px solid var(--border);flex-shrink:0">
        <div style="font-size:16px;font-weight:700;margin-bottom:6px"> 场景预览</div>
        <div style="font-size:13px;color:var(--text-dim)">AI 分析文章后识别出 <span id="sbModalTotal" style="color:var(--primary);font-weight:700">${total}</span> 个画面场景，将逐一生成对应配图</div>
      </div>
      <!-- 场景列表 -->
      <div style="padding:16px 24px;overflow-y:auto;flex:1">${sceneListHtml}</div>
      <!-- 底部控制栏 -->
      <div style="padding:16px 24px;border-top:1px solid var(--border);flex-shrink:0">
        <div style="display:flex;align-items:center;gap:14px;margin-bottom:14px">
          <label style="font-size:13px;color:var(--text-dim);white-space:nowrap">最大张数</label>
          <div style="display:flex;align-items:center;gap:10px;flex:1">
            <button id="sbMaxMinus" style="width:32px;height:32px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:18px;cursor:pointer;display:flex;align-items:center;justify-content:center">−</button>
            <input id="sbMaxInput" type="number" value="${defaultMax}" min="${minMax}" max="${total}"
              style="width:64px;text-align:center;padding:6px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:15px;font-weight:600">
            <button id="sbMaxPlus" style="width:32px;height:32px;border-radius:8px;border:1px solid var(--border);background:var(--bg);color:var(--text);font-size:18px;cursor:pointer;display:flex;align-items:center;justify-content:center">+</button>
            <span style="font-size:12px;color:var(--text-dim)">（超出部分将合并或截断）</span>
          </div>
        </div>
        <div style="display:flex;gap:10px;justify-content:flex-end">
          <button id="sbModalCancel" style="padding:9px 20px;border-radius:10px;border:1px solid var(--border);background:var(--bg);color:var(--text-dim);font-size:13px;cursor:pointer">取消</button>
          <button id="sbModalConfirm" style="padding:9px 28px;border-radius:10px;border:none;background:var(--accent);color:#fff;font-size:14px;font-weight:600;cursor:pointer">确认生成</button>
        </div>
      </div>
    </div>
  `;

  document.body.appendChild(overlay);

  // 绑定事件
  const maxInput = document.getElementById('sbMaxInput');
  const totalSpan = document.getElementById('sbModalTotal');

  const updateMaxHint = () => {
    const val = parseInt(maxInput.value) || defaultMax;
    totalSpan.textContent = Math.min(val, total);
  };
  maxInput.addEventListener('input', updateMaxHint);
  document.getElementById('sbMaxMinus').addEventListener('click', () => {
    const cur = parseInt(maxInput.value) || defaultMax;
    maxInput.value = Math.max(minMax, cur - 1);
    updateMaxHint();
  });
  document.getElementById('sbMaxPlus').addEventListener('click', () => {
    const cur = parseInt(maxInput.value) || defaultMax;
    maxInput.value = Math.min(total, cur + 1);
    updateMaxHint();
  });

  document.getElementById('sbModalCancel').addEventListener('click', () => {
    _sbPreviewScenes = null;
    overlay.remove();
  });

  document.getElementById('sbModalConfirm').addEventListener('click', () => {
    const maxScenes = Math.min(Math.max(parseInt(maxInput.value) || defaultMax, minMax), total);
    overlay.remove();
    // 启动正式生成
    _startStoryboardGeneration(maxScenes);
  });

  // 点击遮罩关闭
  overlay.addEventListener('click', (e) => {
    if(e.target === overlay){
      _sbPreviewScenes = null;
      overlay.remove();
    }
  });
}

/**
 * 第二步：正式生成 — 带 SSE 流式进度
 */
async function _startStoryboardGeneration(maxScenes){
  const article = (document.getElementById('sbArticle')?.value || '').trim();
  const style   = document.getElementById('sbStyle')?.value   || 'cinematic';
  const size    = document.getElementById('sbSize')?.value    || '1536x1024';
  const model   = document.getElementById('sbModel')?.value   || 'dall-e-3';
  const quality = document.getElementById('sbQuality')?.value || 'standard';

  // 重置 UI
  _sbTotal = 0; _sbDone = 0; _sbScenes = [];
  const sceneList  = document.getElementById('sbSceneList');
  const placeholder = document.getElementById('sbPlaceholder');
  const summary    = document.getElementById('sbSummary');
  const progress   = document.getElementById('sbProgress');
  if(sceneList)   sceneList.innerHTML = '';
  if(placeholder) placeholder.style.display = 'none';
  if(summary)     summary.style.display = 'none';
  if(progress)    progress.style.display = '';
  sbSetProgress(0, 0, ' 准备生成图片...');

  // 使用缓存的场景数据（如 maxScenes 小于总数则截断）
  const scenesToUse = maxScenes >= (_sbPreviewScenes || []).length
    ? _sbPreviewScenes
    : _sbPreviewScenes.slice(0, maxScenes).map((s, i) => ({ ...s, index: i + 1 }));

  const btn = document.getElementById('sbGenBtn');
  if(btn){ btn.disabled = true; btn.textContent = ' 生成中...'; }

  // 关闭旧 SSE
  if(_sbEventSource){ _sbEventSource.close(); _sbEventSource = null; }

  let reader;
  try {
    const resp = await fetch('/api/tools/image/storyboard', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ article, style, size, model, quality, max_scenes: maxScenes, scenes: scenesToUse }),
    });
    if(!resp.ok){
      const err = await resp.json().catch(() => ({detail: resp.statusText}));
      throw new Error(err.detail || '请求失败');
    }
    reader = resp.body.getReader();
  } catch(e){
    sbSetProgress(0, 0, ' ' + e.message);
    if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }
    return;
  }

  const decoder = new TextDecoder();
  let buffer = '';

  const processLine = (line) => {
    if(!line.startsWith('data:')) return;
    const raw = line.slice(5).trim();
    if(!raw) return;
    let msg;
    try { msg = JSON.parse(raw); } catch { return; }

    if(msg.type === 'progress'){
      sbSetProgress(0, 0, msg.message);

    } else if(msg.type === 'scenes'){
      _sbTotal = msg.total;
      sbSetProgress(0, _sbTotal, ` 共 ${_sbTotal} 个场景，开始生成图片...`);
      msg.scenes.forEach(s => sbRenderCard(s, null, 'loading'));

    } else if(msg.type === 'generating'){
      _sbTotal = msg.total;
      sbSetProgress(msg.current - 1, _sbTotal, ` 正在生成场景 ${msg.current}/${_sbTotal}：${msg.scene}`);

    } else if(msg.type === 'done'){
      _sbDone++;
      _sbTotal = msg.total;
      _sbScenes.push(msg);
      sbSetProgress(msg.current, _sbTotal, ` 场景 ${msg.current}/${_sbTotal} 完成`);
      sbUpdateCard(msg.index, msg.image, null);

    } else if(msg.type === 'img_error'){
      _sbDone++;
      sbUpdateCard(msg.index, null, msg.error);
      sbSetProgress(msg.current, _sbTotal, ` 场景 ${msg.current} 生成失败，继续...`);

    } else if(msg.type === 'error'){
      sbSetProgress(0, 0, ' ' + msg.message);
      if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }

    } else if(msg.type === 'complete'){
      if(progress) progress.style.display = 'none';
      if(summary){
        summary.style.display = '';
        const sumText = document.getElementById('sbSummaryText');
        if(sumText) sumText.textContent = ` 全部完成！共生成 ${msg.total} 个场景`;
      }
      if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }
      // 生成完成后清除缓存
      _sbPreviewScenes = null;
    }
  };

  // 读取流
  try {
    while(true){
      const { done, value } = await reader.read();
      if(done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split('\n');
      buffer = lines.pop();
      lines.forEach(processLine);
    }
    if(buffer.trim()) processLine(buffer.trim());
  } catch(e){
    sbSetProgress(0, 0, ' 连接中断：' + e.message);
  } finally {
    if(btn){ btn.disabled = false; btn.textContent = ' 开始分镜生成'; }
  }
}

function sbSetProgress(current, total, text){
  const pText  = document.getElementById('sbProgressText');
  const pBar   = document.getElementById('sbProgressBar');
  const pCount = document.getElementById('sbProgressCount');
  if(pText)  pText.textContent  = text;
  if(pCount) pCount.textContent = total > 0 ? `${current} / ${total}` : '';
  if(pBar)   pBar.style.width   = total > 0 ? Math.round(current / total * 100) + '%' : '0%';
}

function sbRenderCard(scene, imgData, state){
  const list = document.getElementById('sbSceneList');
  if(!list) return;
  const idx = scene.index;
  const div = document.createElement('div');
  div.className = 'sb-card';
  div.id = 'sb-card-' + idx;
  div.innerHTML = `
    <div class="sb-card-header">
      <div class="sb-scene-num">${idx}</div>
      <span class="sb-scene-title">${escHtml(scene.scene || '场景 ' + idx)}</span>
    </div>
    <div class="sb-card-body">
      <div class="sb-text-col">
        <div class="excerpt-label"> 原文摘录</div>
        <div>${escHtml(scene.excerpt || '')}</div>
      </div>
      <div class="sb-img-col" id="sb-img-col-${idx}">
        <div class="sb-img-placeholder">
          <div class="spinner" style="width:24px;height:24px;border-width:2px"></div>
          <span>生成中...</span>
        </div>
      </div>
    </div>`;
  list.appendChild(div);
}

function sbUpdateCard(idx, imgData, error){
  const col = document.getElementById('sb-img-col-' + idx);
  if(!col) return;
  if(error){
    col.innerHTML = `<div class="sb-img-error"> 生成失败<br><small>${escHtml(error)}</small></div>`;
    return;
  }
  if(!imgData) return;
  const src = imgData.url
    ? imgData.url
    : (imgData.b64_json ? 'data:image/png;base64,' + imgData.b64_json : '');
  if(!src){ col.innerHTML = '<div class="sb-img-error">图片 URL 为空</div>'; return; }

  const revisedHtml = imgData.revised_prompt
    ? `<div style="padding:10px 14px;background:var(--bg);font-size:11px;color:var(--text-dim);line-height:1.6;border-top:1px solid var(--border)">${escHtml(imgData.revised_prompt)}</div>`
    : '';

  col.innerHTML = `
    <div style="width:100%">
      <img src="${src}" alt="场景图片" onclick="window.open('${src}','_blank')" title="点击放大">
      <div style="display:flex;gap:6px;padding:8px 10px;background:var(--bg);border-top:1px solid var(--border)">
        <a href="${src}" download="scene-${idx}.png"
          style="flex:1;padding:5px;text-align:center;background:var(--card);border:1px solid var(--border);border-radius:6px;color:var(--text);font-size:12px;text-decoration:none;cursor:pointer">
           下载
        </a>
        <button onclick="window.open('${src}','_blank')"
          style="flex:1;padding:5px;background:var(--card);border:1px solid var(--border);border-radius:6px;color:var(--text);font-size:12px;cursor:pointer">
           查看原图
        </button>
      </div>
      ${revisedHtml}
    </div>`;
}

// 导出 HTML 分镜报告
function sbExportHTML(){
  if(!_sbScenes.length){ showToast('没有可导出的场景'); return; }

  const rows = _sbScenes.map(s => {
    const src = s.image?.url || (s.image?.b64_json ? 'data:image/png;base64,' + s.image.b64_json : '');
    return `<tr>
      <td style="padding:12px;vertical-align:top;width:40px;text-align:center;font-weight:700;font-size:18px;color:var(--accent)">${s.index}</td>
      <td style="padding:12px;vertical-align:top;min-width:200px">
        <div style="font-weight:600;color:#333;margin-bottom:6px">${escHtml(s.scene || '')}</div>
        <div style="color:#555;font-size:13px;line-height:1.8">${escHtml(s.excerpt || '')}</div>
      </td>
      <td style="padding:12px;vertical-align:top">
        ${src ? `<img src="${src}" style="max-width:400px;width:100%;border-radius:8px;box-shadow:0 2px 12px rgba(0,0,0,.1)" />` : '<em style="color:#aaa">图片生成失败</em>'}
      </td>
    </tr>`;
  }).join('');

  const article = (document.getElementById('sbArticle')?.value || '').slice(0, 100);
  const now = new Date().toLocaleString('zh-CN');

  const html = `<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="UTF-8"><title>文章分镜报告</title>
<style>
  body{font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;max-width:960px;margin:40px auto;padding:0 20px;color:#333}
  h1{font-size:22px;color:var(--accent);margin-bottom:4px}
  .meta{color:#999;font-size:13px;margin-bottom:24px}
  table{width:100%;border-collapse:collapse}
  tr{border-bottom:1px solid #eee}
  tr:last-child{border-bottom:none}
</style>
</head><body>
<h1> 文章分镜报告</h1>
<div class="meta">生成时间：${now} &nbsp;|&nbsp; 共 ${_sbScenes.length} 个场景</div>
<div style="padding:12px 16px;background:var(--surface-2);border-left:3px solid var(--accent);font-size:13px;color:var(--text-dim);margin-bottom:24px;border-radius:0 8px 8px 0">
  ${escHtml(article)}${article.length >= 100 ? '...' : ''}
</div>
<table>${rows}</table>
</body></html>`;

  const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = '分镜报告_' + Date.now() + '.html';
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
  showToast(' 分镜报告已导出');
}

function escHtml(str){
  return String(str).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

/* ════════════════ 分镜预览（Pipeline Tab） ════════════════ */

async function loadStoryboard(){
  const channel = $('pipelineChannel') ? $('pipelineChannel').value : currentChannel;
  const topicId = $('pipelineTopicId') ? $('pipelineTopicId').value.trim().padStart(3,'0') : '';
  if(!channel){ toast('请先选择频道','warning'); return; }
  if(!topicId || topicId === '000'){ toast('请输入选题 ID','warning'); return; }

  const emptyEl = $('storyboardEmpty');
  const gridEl  = $('storyboardGrid');
  const metaEl  = $('storyboardMeta');
  if(emptyEl){ emptyEl.style.display='block'; emptyEl.innerHTML = '<div class="spinner" style="margin:0 auto"></div>'; }
  if(gridEl)  gridEl.style.display = 'none';

  try{
    const data = await api(`/channels/${channel}/topics/${topicId}/storyboard`);
    if(!data.shots || !data.shots.length){
      if(emptyEl) emptyEl.innerHTML = ' 该选题暂无分镜数据，请先执行「脚本」步骤';
      return;
    }
    if(metaEl){
      const imgOk = data.shots.filter(s=>s.image_exists).length;
      const audOk = data.shots.filter(s=>s.audio_exists).length;
      metaEl.textContent = `共 ${data.shots.length} 个分镜 · 图片 ${imgOk}/${data.shots.length} · 音频 ${audOk}/${data.shots.length}`;
    }
    renderStoryboardCards(data.shots, channel, topicId);
    if(emptyEl) emptyEl.style.display = 'none';
    if(gridEl)  gridEl.style.display  = 'block';
  } catch(e){
    if(emptyEl) emptyEl.innerHTML = `<span style="color:var(--red)"> ${e.message}</span>`;
    toast('加载分镜失败：'+e.message,'error');
  }
}

function renderStoryboardCards(shots, channel, topicId){
  const container = $('storyboardCards');
  if(!container) return;
  container.innerHTML = shots.map(shot => {
    const idx   = shot.index;
    const label = shot.label || '';
    const narr  = escHtml(shot.narration || '（无旁白）');
    const vis   = escHtml(shot.visual_prompt || '（无画面描述）');
    const hasImg = shot.image_exists;
    const hasAud = shot.audio_exists;

    const imgContent = hasImg
      ? `<img src="${shot.image_url}?t=${Date.now()}" alt="分镜图${idx}" loading="lazy"
             onerror="this.parentElement.innerHTML='<div class=shot-img-placeholder><span class=icon></span><span>图片加载失败</span></div>'">`
      : `<div class="shot-img-placeholder">
           <span class="icon"></span>
           <span>尚未生成图片</span>
         </div>`;

    return `<div class="shot-card" id="shot-card-${idx}">
      <div class="shot-img-wrap">
        ${imgContent}
        <button class="shot-regen-btn" onclick="regenShotImage('${channel}','${topicId}',${idx},this)"
                title="重新生成此分镜图片"> 重生成</button>
      </div>
      <div class="shot-body">
        <div class="shot-label">
          <span class="shot-index">${idx}</span>${escHtml(label)}
        </div>
        <div class="shot-narration">${narr}</div>
        <div class="shot-visual" title="${vis}"> ${vis}</div>
      </div>
      <div class="shot-footer">
        <span class="shot-badge ${hasImg ? 'ok' : 'miss'}">${hasImg ? ' 图片' : '× 图片'}</span>
        <span class="shot-badge ${hasAud ? 'ok' : 'miss'}">${hasAud ? ' 音频' : '× 音频'}</span>
        ${hasAud
          ? `<button class="shot-audio-btn" id="shot-audio-btn-${idx}"
                     onclick="playShotAudio('${shot.audio_url}',${idx})">▶ 试听</button>`
          : ''}
      </div>
    </div>`;
  }).join('');
}

async function regenShotImage(channel, topicId, shotIndex, btn){
  const originalText = btn ? btn.textContent : '';
  if(btn){ btn.textContent = ' 生成中...'; btn.disabled = true; }
  try{
    const res = await fetch(`/api/channels/${channel}/topics/${topicId}/storyboard/regenerate-image/${shotIndex}`,{
      method:'POST', headers:{'Content-Type':'application/json'}
    });
    if(!res.ok){
      const err = await res.json().catch(()=>({detail:res.statusText}));
      throw new Error(err.detail||'生成失败');
    }
    toast(`分镜 ${shotIndex} 图片重生成成功 `,'success');
    loadStoryboard();
  } catch(e){
    toast(`重生成失败：${e.message}`,'error');
    if(btn){ btn.textContent = originalText; btn.disabled = false; }
  }
}

function playShotAudio(url, idx){
  if(_storyboardAudio){
    _storyboardAudio.pause();
    _storyboardAudio = null;
    document.querySelectorAll('.shot-audio-btn').forEach(b=>{
      b.classList.remove('playing');
      b.textContent = '▶ 试听';
    });
  }
  const btn = $('shot-audio-btn-'+idx);
  if(btn && btn.classList.contains('playing')){ return; }

  _storyboardAudio = new Audio(url);
  _storyboardAudio.play().catch(e=>toast('音频播放失败：'+e.message,'error'));
  if(btn){ btn.classList.add('playing'); btn.textContent = '■ 停止'; }
  _storyboardAudio.onended = ()=>{
    if(btn){ btn.classList.remove('playing'); btn.textContent = '▶ 试听'; }
    _storyboardAudio = null;
  };
}


document.addEventListener('DOMContentLoaded', async function() {
  // Loading overlay
  document.body.insertAdjacentHTML('beforeend',
    '<div id="appLoader" style="position:fixed;inset:0;z-index:99999;background:var(--bg);display:flex;align-items:center;justify-content:center;flex-direction:column;gap:16px">' +
    '<div class="spinner" style="width:40px;height:40px;border-width:3px"></div>' +
    '<div style="color:var(--text-dim);font-size:14px" id="loaderText">正在初始化...</div>' +
    '</div>'
  );
  const setLoaderText = (t) => { const el = $('loaderText'); if(el) el.textContent = t; };

  try {
    setLoaderText('加载界面组件...');
    await loadComponent('nav-container', '/components/nav.html');
    await loadComponent('sidebar-container', '/components/tabnav.html');
    renderSidebar();

    setLoaderText('读取频道数据...');
    await loadChannels();

    setLoaderText('加载工作台...');
    await switchModule('dashboard');

    // 移除 loading
    const loader = $('appLoader');
    if (loader) loader.remove();

  } catch(err) {
    const loader = $('appLoader');
    if (loader) {
      loader.innerHTML =
        '<div style="text-align:center">' +
        '<div style="font-size:48px;margin-bottom:16px"></div>' +
        '<div style="color:var(--red);font-size:16px;font-weight:600;margin-bottom:8px">初始化失败</div>' +
        '<div style="color:var(--text-dim);font-size:13px;max-width:360px;margin-bottom:16px">' + (err.message||'未知错误') + '</div>' +
        '<div style="color:var(--text-dim);font-size:12px;margin-bottom:16px">请确认后端已启动：<br>' +
        '<code style="background:var(--card);padding:2px 8px;border-radius:4px">python -m uvicorn web.api:app --port 7860</code></div>' +
        '<button class="btn btn-primary" onclick="location.reload()"> 重试</button>' +
        '</div>';
    }
    console.error('App init failed:', err);
  }
});
