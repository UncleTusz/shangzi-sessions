'use strict';
const $ = s => document.querySelector(s),
  $$ = s => Array.from(document.querySelectorAll(s));
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;'
} [c]));
const paths = {
  all: 'M3 4h18v16H3z M3 10h18 M9 10v10',
  pin: 'M8 3h8l-1 8 4 4H5l4-4z M12 15v6',
  archive: 'M3 4h18v5H3z M5 9v11h14V9 M10 13h4',
  lock: 'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
  folder: 'M3 6q0-2 2-2h5l2 3h8q1 0 1 2v9q0 2-2 2H5q-2 0-2-2z',
  log: 'M3 5v5h5 M3 10a9 9 0 1 1 1 7 M12 7v5l3 2',
  settings: 'M3 6h4m4 0h10M7 4h4v4H7z M3 17h10m4 0h4 M13 15h4v4h-4z',
  plus: 'M5 12h14M12 5v14',
  menu: 'M4 6h16M4 12h16M4 18h16',
  sync: 'M3 10a9 9 0 0 1 16-4l2 3 M21 4v5h-5 M21 14a9 9 0 0 1-16 4l-2-3 M3 20v-5h5',
  window: 'M11 5H4v15h15v-7 M14 3h7v7 M21 3 11 13',
  ai: 'M10 4Q10 13 2 13Q10 13 10 22Q10 13 18 13Q10 13 10 4Z M19 2v6M16 5h6',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6',
  filters: 'M3 5h18l-7 8v6l-4 2v-8z',
  stats: 'M4 20v-6h3v6zM11 20V4h3v16zM18 20V9h3v11z',
  close: 'M5 5l14 14M19 5 5 19',
  more: 'M5 12h.1M12 12h.1M19 12h.1',
  edit: 'M4 16 16 4l4 4L8 20H4zM14 6l4 4',
  tag: 'M3 4h9l9 9-8 8-10-10zM8 8h.1',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  trash: 'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15',
};
const icon = k => `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[k]||paths.all}" ${k==='more'?'style="stroke-width:3"':''}/></svg>`;
const btn = (a, label, v = '', cls = '', ic = '') => `<button data-a="${a}" data-v="${esc(v)}" class="${cls}" title="${esc(label)}">${ic?icon(ic):''}${cls=='icon'?'':esc(label)}</button>`;
const D = $('#dialog'),
  params = new URLSearchParams('key=' + location.hash.slice(1)),
  secret = params.get('key'),
  trans = params.get('transfer'),
  reviewTicket = params.get('ticket');
if (secret) sessionStorage.setItem('standalone', params.get('standalone') || '')
const auth = secret || sessionStorage.getItem('key');
if (secret) {
  sessionStorage.setItem('key', secret);
  history.replaceState(null, '', '/')
}
let state = {},
  all = [],
  rows = [],
  sel = new Set(),
  tab = 'all',
  page = 0,
  flt = {},
  timer, plan, active = [],
  seq = 0,
  editMap = {},
  keep = new Set(),
  reverse = false;
let lastSync=null
const sleep = t => new Promise(r => setTimeout(r, t));
const byId = id => all.find(x => x.id === id);
const cloud=x=>x?.source==='chatgpt'
const isRemote=i=>String(i).startsWith('chatgpt:')
const formatTitle=x=>name(x).replace(/^(?:(?:分支|Branch)\s*[·•]\s*)+/i,'')
const badge=x=> (x.branch?'<em class="branch">分支</em>':'')+(x.draft?'<em class="draft">待提交</em>':'')+
  (x.needsName?(x.locked?'<em class="lockHint">已锁定</em>':x.busy?'<em class="draft">进行中</em>':'<em class="draft">待命名</em>'):'')+
  (lastSync?.added.includes(x.id)?'<em class="fresh">新增</em>':'')
const syncCmd='使用 $shangzi-sessions 同步所有未归档 ChatGPT 会话到会话库，只同步标题、项目和分区，不读取正文。'
const commitCmd='使用 $shangzi-sessions 查看会话库中待提交的 ChatGPT 改名草稿，逐项核对原名和建议，等我确认后再提交。'
const name = x => x.name || x.preview || '未命名会话';
const label = {
  drafts:'待提交',
  changes:'本次更新',
  lockedNames:'待核对的锁定标题',
  branches:'分支会话',
  all: '全部会话',
  pin: '已置顶',
  lock: '已锁定',
  archive: '已归档',
  ai: '智能命名',
  name: '手动改名',
  adopt: '首次整理',
  section: '移动分组',
  unpin: '取消置顶',
  auto: '自动命名',
  undo: '撤销',
  tag: '添加标签',
  untag: '移除标签',
  unlock: '解锁',
  restore: '恢复'
};
const local = d => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
const date = u => {
  let d = new Date(u * 1000),
    s = local(d);
  return s == local(new Date()) ? d.toTimeString().slice(0, 5) : s.slice(0, 4) == new Date().getFullYear() ? s.slice(5) : s
};
const group = x => state.groups[x.section == state.pin ? x.original : x.section] || '未分组';
const title = () => label[tab] || state.groups?.[tab] || tab.slice(4);

function notify(s) {
  clearTimeout(timer);
  $('#toast').textContent = s;
  $('#toast').hidden = false;
  timer = setTimeout(() => $('#toast').hidden = true, 3800)
}

function modal(t, body, foot = '', wide = false) {
  D.className = wide ? 'wide' : '';
  D.innerHTML = `<div class="top"><h2>${esc(t)}</h2><i></i>${btn('close','关闭','','icon','close')}</div><div class="body">${body}</div>${foot?'<div class="foot">'+foot+'</div>':''}`;
  if (!D.open) D.showModal()
}

function error(e) {
  modal('操作未完成', `<p class="err">${esc(e.message||e)}</p>请核对当前账号、服务状态和会话内容后重试。`, btn('close', '知道了'))
}
async function api(method, params = {}) {
  const res = await fetch('/api', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      Authorization: 'Bearer ' + auth
    },
    body: JSON.stringify({
      method,
      params
    })
  });
  if (res.status === 403) throw Error('此窗口已失效，请通过插件重新打开。');
  const d = await res.json();
  if (!res.ok) throw Error(d.error);
  return d
}
async function job(m, p = {}) {
  const {
    job
  } = await api(m, p);
  modal('正在处理', '<div class="progress"></div><p id="progress">请稍候…</p>', m === 'propose' ? btn('cancelJob', '停止生成预览', job) : '');
  D.querySelector('.top button').hidden = true;
  for (;;) {
    let j = await api('job', {
      id: job
    });
    if (j.error) throw Error(j.error);
    if (j.cancelled) throw Error('已停止生成，当前请求结束后可以继续。已成功生成的首次整理建议在本次运行中可以复用。');
    if (j.finished) return j.result;
    if ($('#progress')) $('#progress').textContent = j.progress;
    await sleep(450)
  }
}

function opts(a, selected) {
  return a.map(([v, t]) => `<option value="${esc(v)}" ${v===selected?'selected':''}>${esc(t)}</option>`).join('')
}

function menu() {
  const navBtn = (v, t, ic, n) => `<button class="${tab===v?'active':''}" data-a="tab" data-v="${esc(v)}">${ic}<span>${esc(t)}</span>${n==null?'':`<small>${n}</small>`}</button>`;
  const tags = Object.assign({}, ...all.map(x => x.tags));
  const visible = all.filter(x => !x.archive)
  $('#nav').innerHTML = ['all', 'pin', 'lock', 'archive'].map((t, j) => navBtn(t, label[t], icon(t), [visible.length, visible.filter(x => x.section === state.pin && state.pin).length, visible.filter(x => x.locked).length, all.length - visible.length][j])).join('') +
    `<div class="sub">会话分组${btn('group','新建分组','','icon','plus')}</div>` +
    Object.entries(state.groups).filter(([k]) => k !== state.pin).map(([k,v])=>{
      const local=state.localGroups.includes(k)
      if(flt.source==='chatgpt'&&local&&!visible.some(t=>cloud(t)&&t.section===k))return ''
      if(flt.source==='codex'&&!local)return ''
      const display=Object.values(state.groups).filter(n=>n===v).length>1?v+(local?' · 本地':' · ChatGPT'):v
      return `<div class="navline">${navBtn(k,display,icon('folder'),visible.filter(t=>t.section===k||t.original===k).length)}${local?btn('group','修改分组名',k,'icon','edit'):''}</div>`
    }).join('') +
    (Object.keys(tags).length ? '<div class="sub">我的标签</div>' + Object.entries(tags).map(([k, c]) => navBtn('tag:' + k, k, `<span class="dot" style="background:${esc(c)}"></span>`)).join('') : '')
  $('#tools').innerHTML = btn('stats', '数据统计', '', '', 'stats') + btn('logs', '操作记录', '', '', 'log') + btn('settings', '设置', '', '', 'settings')
  if(state.cloudCount||visible.some(t=>t.branch)){
    $('#nav').querySelector('.sub').insertAdjacentHTML('beforebegin',
      navBtn('branches','分支会话',icon('folder'),visible.filter(x=>x.branch).length)+
      navBtn('drafts','待提交',icon('edit'),state.drafts))
  }
}

function sources(){
  const cat=flt.source||''
  const local=all.filter(t=>!cloud(t)&&!t.archive).length
  const content=$('#sources')
  content.hidden=false
  content.innerHTML=[['','全部',local+state.cloudCount],['codex','本地 Codex',local],['chatgpt','ChatGPT',state.cloudCount]].map(([k,t,n])=>
    `<button data-a="source" data-v="${k}" class="${cat===k?'on':''}" aria-pressed="${cat===k}">${t} <small>${n}</small></button>`).join('')+'<i></i>'+
      (cat==='chatgpt'?btn('cloudSync','同步 ChatGPT 指令','','link','sync'):btn('localRefresh','刷新本地会话','','link','sync'))
  $('#q').placeholder=cat==='chatgpt'?'搜索 ChatGPT 标题或项目':cat==='codex'?'搜索标题和对话正文':'搜索标题、项目或本地正文'
  const hint=$('#cloudHint')
  hint.hidden=!(tab==='drafts'||cat==='chatgpt'||state.drafts)
  hint.innerHTML=state.drafts||tab==='drafts'?`<span>${state.drafts} 条 ChatGPT 改名草稿，尚未写回</span>${btn('cloudSubmit','查看提交指令','','link')}`:
    `<span>仅标题与项目 · ${state.cloudSynced?'上次同步 '+date(state.cloudSynced):'等待首次同步'} · 正文按需在对话中读取</span>`
  $('header [data-a=sync]').title=cat==='chatgpt'?'获取 ChatGPT 同步指令':'刷新本地 Codex 会话'
  refreshFeedback(cat)
}

function refreshFeedback(cat){
  const box=$('#refreshResult')
  const locked=all.filter(x=>x.needsName&&x.locked&&!x.archive)
  box.hidden=cat==='chatgpt'||(!lastSync&&!locked.length)
  if(box.hidden)return
  let line=''
  if(lastSync){
    const hidden=[...lastSync.added,...lastSync.updated].filter(id=>!rows.slice(page*45,page*45+45).some(t=>t.id===id))
    line=`<span>本地新增 <b>${lastSync.added.length}</b> · 更新 <b>${lastSync.updated.length}</b>${lastSync.failures?' · 索引失败 '+lastSync.failures:''}</span>`
    if(hidden.length)line+=btn('seeUpdates','查看变化','','link')
  }
  if(locked.length)line+=btn('seeLocked','跳过锁定标题 · '+locked.length+'　查看','','link')
  box.innerHTML=line
}

function instruction(title,cmd){
  modal(title,`<p>把下面的指令发给 Codex。会话库不会在后台访问 ChatGPT 正文或自动修改云端标题。</p><textarea readonly id="instruction" class="fill" rows="4">${esc(cmd)}</textarea>`,btn('close','关闭')+btn('copyInstruction','复制指令','','primary'))
}

function filters() {
  const unique = k => Array.from(new Set(all.map(x => x[k]).filter(Boolean))).sort().map(x => [x, x])
  const select = (k, t, a) => `<select data-f="${k}" aria-label="${t}">${opts([['',t],...a],flt[k])}</select>`
  $('#filters').innerHTML = select('scope', '搜索全部', [
    ['body', '仅本地正文'],
    ['title', '仅标题']
  ]) + select('project', '所有项目', unique('project')) + select('folder', '所有目录', unique('folder')) + select('kind', '工作类型', unique('kind')) + select('locked', '锁定状态', [
    ['yes', '已锁定'],
    ['no', '未锁定']
  ]) + ['start', 'end'].map(k => `<input data-f="${k}" type="date" title="${k=='start'?'开始':'截至'}日期" value="${esc(flt[k])}">`).join('') + btn('reset', '重置', '', 'link')
  $('#filterbtn').classList.toggle('active', Object.entries(flt).some(([key,value])=>key!=='source'&&value))
}
async function refresh() {
  const n = ++seq;
  const p = {
    ...flt,
    q: $('#q').value,
    archive: tab === 'archive'
  };
  if (tab === 'all' && p.q.trim()) delete p.archive;
  if (flt.locked) p.locked = flt.locked === 'yes';
  else delete p.locked;
  if(tab==='branches')p.branches=true
  else if(tab==='drafts')p.drafts=true
  else if (tab === 'pin') p.pinned = true;
  else if (tab === 'lock') p.locked = true;
  else if (tab.startsWith('tag:')) p.tag = tab.slice(4);
  else if (!['all', 'archive','changes','lockedNames'].includes(tab)) p.section = tab
  const [s, t] = await Promise.all([api('snapshot'), api('snapshot', p)]);
  if (n !== seq) return;
  state = s;
  all = s.rows;
  rows = t.rows;
  if(tab==='changes')rows=rows.filter(x=>lastSync?.added.includes(x.id)||lastSync?.updated.includes(x.id))
  if(tab==='lockedNames')rows=rows.filter(x=>x.needsName&&x.locked)
  if (reverse) rows.reverse();
  const valid = new Set(rows.map(x => x.id));
  sel = new Set([...sel].filter(i => valid.has(i)));
  $('#title').textContent = title();
  $('#count').textContent = rows.length;
  $('#status').textContent = (s.demo ? '演示数据 · ' : '') + (s.synced ? '本地同步 ' + date(s.synced) : '正在建立索引');
  let nt = $('#notice');
  nt.innerHTML = s.error ? esc(s.error) + btn('sync', '重试', '', 'link') : !s.options.index ? '全文索引已清除。' + btn('rebuild', '重建索引', '', 'link') : s.pending && flt.source!=='chatgpt' ? `<span>${s.pending} 条本地会话待命名。生成建议会使用 Codex 额度。</span><i></i>${btn('adopt','生成并预览 →','','link')}` : !s.options.active && !s.demo ? '自动命名暂未启用。' + btn('settings', '查看设置', '', 'link') : '';
  nt.classList.toggle('paused',!!s.paused);
  if(s.paused)nt.innerHTML=`<span><b>命名已暂停 · ${s.paused.done} / ${s.paused.total}</b>　${esc(s.paused.reason)}</span><i></i>${btn('paused','查看与继续','','link')}`;
  nt.hidden = !nt.innerHTML;
  sources();
  menu();
  filters();
  render()
}

function excerpt(x) {
  if(cloud(x))return esc(x.draft?'拟改为 '+x.draft.title:x.folder||'未关联项目')
  if (!x.match) return esc(x.summary || x.preview || x.folder)
  const q = $('#q').value.trim(),
    pos = x.match.toLowerCase().indexOf(q.toLowerCase())
  if (!q || pos < 0) return esc(x.match)
  return esc(x.match.slice(0, pos)) + '<mark>' + esc(x.match.slice(pos, pos + q.length)) + '</mark>' + esc(x.match.slice(pos + q.length))
}

function render() {
  $('#list').classList.toggle('searching', !!$('#q').value.trim())
  let pages = Math.max(1, Math.ceil(rows.length / 45));
  page = Math.min(page, pages - 1);
  const current = rows.slice(page * 45, page * 45 + 45);
  $('#list').innerHTML = rows.length ? `<div class="row head"><input id="checkall" type="checkbox" aria-label="选择全部结果" ${sel.size===rows.length?'checked':''}><span>会话标题</span><span class="colgroup">所属分组</span><span class="coltag">标签</span><span class="coltime" data-a="sort">最近更新 ${reverse?'↑':'↓'}</span><span>操作</span></div>` +
    current.map(x => {
      const parts = formatTitle(x).match(/^(\p{Extended_Pictographic}\uFE0F?)\s+(.*)$/u);
      return `<div class="row ${sel.has(x.id)?'selected':''}" data-a="preview" data-v="${x.id}"><input aria-label="选择会话" type="checkbox" data-id="${x.id}" ${sel.has(x.id)?'checked':''}>
 <div class="item"><span class="emoji">${esc(parts?.[1]||'💬')}</span><div class="info"><div class="clip" title="${esc(name(x))}">${badge(x)}<b>${esc(parts?.[2]||formatTitle(x))}</b>${x.section===state.pin&&state.pin?icon('pin'):''}${x.locked?icon('lock'):''}${x.archive?'<small class="archived">已归档</small>':''}</div><small class="clip subline"><span class="origin ${cloud(x)?'cloud':''}">${cloud(x)?'ChatGPT':'Codex'}</span>${excerpt(x)}</small></div></div>
 <div class="colgroup clip">${esc(group(x))}</div><div class="coltag clip">${Object.entries(x.tags).slice(0,1).map(([k,v])=>`<span class="tag" style="--t:${esc(v)}">${esc(k)}</span>`).join('')||'<small>—</small>'}${Object.keys(x.tags).length>1?' +'+(Object.keys(x.tags).length-1):''}</div>
 <small class="coltime">${date(x.updated)}</small><div class="shortcuts">${x.archive?btn('quickRestore','恢复会话',x.id,'icon','log'):x.needsName&&!x.busy?btn('nameOne',x.locked?'解锁':'命名',x.id,'link'):btn('quick',cloud(x)?'编辑改名草稿':'编辑名称 · F2',x.id,'icon','edit')+(!state.demo?btn('jump',cloud(x)?'打开 ChatGPT 原会话':'在 Codex 打开',x.id,'icon','window'):'')}${btn('actions','更多操作',x.id,'icon','more')}</div></div>`
    }).join('') +
    (pages > 1 ? `<div class="page">${btn('prev','上一页')}${page+1} / ${pages}${btn('next','下一页')}</div>` : '') :
    `<div class="empty">${icon('search')}<h3>${state.synced?'没有匹配的会话':'正在同步本地会话'}</h3>${state.synced?'请尝试其他关键词或筛选条件。':'完成后将自动显示。'}</div>`;
  if ($('#checkall')) $('#checkall').indeterminate = sel.size > 0 && sel.size < rows.length;
  $('#bulk').hidden = !sel.size;
  if([...sel].some(isRemote)){
    const same=[...sel].every(isRemote)
    $('#bulk').innerHTML=`<strong>已选 ${sel.size} 条</strong>`+(same?btn('ai','生成建议')+btn('actions','更多操作'):'请按来源分别操作')+btn('clearSel','取消')
    return
  }
  $('#bulk').innerHTML = `<strong>已选 ${sel.size} 条</strong>` + btn('ai', '批量改名') + btn('section', '移动分组') + btn('tag', '标签') + btn('actions', '更多操作') + btn('clearSel', '取消')
}

function actions(ids) {
  active = ids;
  let x = byId(ids[0]);
  let one = ids.length === 1;
  if(cloud(x)){
    modal(one?name(x):'ChatGPT · '+ids.length+' 条',`<p>仅根据标题和项目生成建议。改名保存在本机，需通过对话指令确认写回。</p><div class="wrap">${(one?btn('name','编辑草稿')+btn('readCloud','读取正文指令',x.id):'')+btn('ai','智能命名')+btn('tag','添加标签')+btn('untag','移除标签')+btn('lock','锁定')+btn('unlock','解锁')+btn('csv','导出清单')+(ids.some(i=>byId(i).draft)?btn('clearDraft','撤回草稿')+btn('cloudSubmit','提交指令'):'')}</div>`)
    return
  }
  modal(one ? name(x) : '批量操作 · ' + ids.length + ' 条', `<div class="wrap">${(one&&!x.archive?btn('name','手动改名','','','edit'):'')+(!x.archive?btn('ai','智能命名','','','ai'):'')+btn('section','移动分组','','','folder')+btn('tag','添加标签','','','tag')+btn('untag','移除标签')+btn('lock','锁定')+btn('unlock','解锁')+btn('pin','置顶')+btn('unpin','取消置顶')+btn('csv','导出清单')+btn('export','导出正文')+(ids.some(i=>byId(i).archive)?btn('restore','恢复会话','','','log'):'')+(ids.some(i=>!byId(i).archive)?btn('archive','归档会话','','','archive'):'')}</div>`)
}
async function preview(i) {
  active = [i];
  let {
    row: x,
    messages
  } = await api('preview', {
    id: i
  })
  if(cloud(x)){
    modal('ChatGPT · 会话预览',`<h2>${badge(x)}${esc(formatTitle(x))}</h2><p>${esc(x.folder||'未关联项目')} · ${esc(group(x))}</p>${x.draft?'<h3>待提交的标题</h3><div class="callout">'+esc(x.draft.title)+'</div>':''}<p class="muted">仅保留标题与归属信息。正文需通过 Codex 对话按需查看。</p>`,btn('readCloud','读取正文指令',i)+btn('actions','更多操作',i)+btn('name','编辑草稿')+(x.draft?btn('cloudSubmit','提交指令','','primary'):''))
    return
  }
  modal('会话预览', `<h2>${esc(name(x))}</h2><p class="muted">${esc(group(x))}　·　${esc(x.folder)}　${x.locked?'已锁定':''}</p><div class="wrap">${Object.entries(x.tags).map(([k,c])=>`<span class="tag" style="--t:${esc(c)}">${esc(k)}</span>`).join('')}</div><h3>会话摘要</h3><p>${esc(x.summary||x.preview||'暂无内容')}</p><h3>最近对话</h3>` +
    messages.map(([role, s]) => `<small>${esc(role)}</small><div class="bubble">${esc(s)}</div>`).join(''),
    btn('actions', '更多操作', i) + (x.archive ? btn('restore', '恢复会话') : btn('name', '编辑名称')) + (!x.archive && !state.demo ? btn('jump', '在 Codex 打开', i, 'primary', 'window') : ''))
}

function editDlg(a, v) {
  let x = byId(active[0]);
  let optsG = Object.entries(state.groups).filter(([k]) => k !== state.pin && state.localGroups.includes(k));
  let field = `<input class="fill" id="val" maxlength="120" value="${esc(a==='name'?(x.draft?.title||name(x)):a==='group'&&v?state.groups[v]:'')}" placeholder="输入名称">`;
  if (a === 'section') field = `<select id="val" class="fill">${opts([['','未分组'],...optsG])}</select>`;
  if (a === 'tag') field = `<div class="flex">${field}<input id="color" type="color" value="#08745e"></div>`;
  if (a === 'untag') field = `<select id="val">${opts([...new Set(active.flatMap(i=>Object.keys(byId(i).tags)))].map(k=>[k,k]))}</select>`;
  modal(a === 'group' ? (v ? '修改分组名称' : '新建分组') : label[a], field + (a == 'name' ? '<p class="muted">手动改名后自动锁定标题。</p>' : ''), btn('close', '取消') + btn('submit', active.length > 1 && a != 'group' ? '查看预览' : '确定', a, 'primary'));
  D.dataset.group = v || '';
  if(a==='name'&&cloud(x)){
    D.querySelector('h2').textContent='编辑 ChatGPT 改名草稿'
    D.querySelector('p').textContent='仅暂存到本机。回到 Codex 对话确认后再写回。'+(x.branch?'会保留「分支 · 」前缀。':'')
    D.querySelector('[data-a=submit]').textContent='暂存草稿'
  }
  $('#val').focus()
}

function showPause(p){
  if(!p)throw Error('暂停状态已变化，请刷新后重试')
  plan=null;
  const text=`<p class="err">${esc(p.choice.model)} · ${esc(p.reason)}</p>
    <p>已处理 ${p.done} / ${p.total} 条，保留 ${p.ready} 条建议。未切换模型，自动命名与定时检查已暂停。</p>
    <div class="callout">继续时使用 ${esc(namingText(state.options.naming))}。${p.auto?'将重试本次自动命名。':'未变化的已完成建议会保留，全部生成后再确认改名。'}</div>
    ${p.entries.map(e=>`<div class="held"><span>${esc(e.name)}</span><b>${esc(e.error||e.target)}</b></div>`).join('')}`;
  modal('智能整理已暂停',text,btn('discardAsk','放弃本次',p.token,'link')+btn('settings','调整模型')+btn('resume','继续整理',p.token,'primary'),true)
}
function showPlan(p, init = true) {
  if(p.paused)return showPause(p.paused)
  plan = p;
  let op = p.op;
  if (init) {
    editMap = {};
    keep = new Set(p.entries.filter(e => !e.error).map(e => e.id))
  }
  let ai = ['ai', 'adopt'].includes(op);
  let desc = {
    adopt: '默认采用建议。取消勾选将保留并锁定原名，手动编辑后也会锁定。',
    ai: '可直接修改建议。未勾选的会话保持不变。',
    archive: '本次仅确认归档，请核对可能受影响的子会话。',
    clear: '仅移除本机全文索引，保留会话、标签和锁定。重建后可再次搜索正文。',
    export: '导出所选会话的用户与助手文字为 Markdown。下一步选择保存位置。'
  } [op] || '请核对目标和改动。未勾选的会话不会修改。'
  let body = `<p>${desc}</p>` + (op === 'clear' ? '' : `<label class="flex"><input type="checkbox" id="revAll" ${keep.size===p.entries.filter(e=>!e.error).length?'checked':''}>全选 <small id="totalSel">${keep.size} / ${p.entries.length}</small></label>`)
  for (let e of p.entries) {
    let k = e.id,
      target = e.target;
    if (['section', 'pin', 'unpin'].includes(op)) target = state.groups[target] || '未分组';
    if (op === 'tag') target = target?.name;
    if (op === 'undo') target = e.undo?.name + ' · ' + (state.groups[e.undo?.section] || '未分组')
    let content = e.error ? `<span class="err">${esc(e.error)}</span>` : ai ? `<input type="text" data-edit="${k}" value="${esc(editMap[k]??target)}" aria-label="建议标题">` : esc(target ?? p.label)
    body += `<div class="review"><input type="checkbox" data-keep="${k}" ${keep.has(k)?'checked':''} ${e.error?'disabled':''}><div>${esc(e.name)}${e.children?.length?'<p class="err">含子会话 · '+esc(e.children.map(x=>x.name).join('、'))+'</p>':''}${e.note?esc(e.note):''}</div><div>${content}</div>${ai&&!e.error?btn('editRow','编辑名称',k,'link'):'<small>'+esc(p.label)+'</small>'}</div>`
  }
  const staging=['name','ai'].includes(op)&&p.entries.some(e=>isRemote(e.id))
  if(staging)body='<p class="callout">仅暂存勾选的标题。通过 Codex 对话核对后再提交到 ChatGPT。分支前缀会保留。</p>'+body
  modal(p.label + ' · 确认范围', body, btn('window', '独立窗口', '', 'icon', 'window') + btn('close', '取消') + btn('commit',staging?'暂存草稿': op === 'export' ? '选择位置并导出' : '确认' + p.label, '', ['archive', 'clear'].includes(op) ? 'warn' : 'primary'), true);
}
async function prepare(op, value, immediate = false, ids = active) {
  if (op === 'restore' || op === 'archive') ids = ids.filter(i => byId(i).archive === (op === 'restore'))
  const p = await job('propose', {
    op,
    value,
    ids
  })
  showPlan(p);
  if (!p.paused && immediate && p.entries.length === 1 && !p.entries[0].error) await commit()
}
async function saveFile(result, handle) {
  if (handle) {
    let w = await handle.createWritable();
    await w.write(result.text);
    await w.close()
  } else {
    let a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([result.text], {
      type: 'text/plain;charset=utf-8'
    }));
    a.download = result.file;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000)
  }
}
async function commit() {
  const p = plan;
  if (!keep.size && !['adopt', 'clear'].includes(p.op)) throw Error('没有可提交的会话')
  let h;
  if (p.op === 'export') {
    if (!window.showSaveFilePicker) {
      modal('导出对话正文', '当前面板无法选择文件，请在独立窗口确认保存位置。', btn('window', '在独立窗口打开', '', 'primary'));
      return
    }
    h = await showSaveFilePicker({
      suggestedName: '会话记录.md',
      types: [{
        description: 'Markdown',
        accept: {
          'text/markdown': ['.md']
        }
      }]
    })
  }
  let r = await job('commit', {
    ticket: p.ticket,
    selected: [...keep],
    edits: editMap
  })
  plan = null;
  D.close();
  sel.clear();
  await refresh()
  if (r.file) {
    await saveFile(r, h);
    notify('已保存 ' + r.file);
    return
  }
  if (r.failed.length || r.notes?.length) modal('完成 ' + r.done + ' 项', r.failed.map(f => `<p>${esc(f.name)} · <span class="err">${esc(f.reason)}</span></p>`).join('') + esc(r.notes.join('；')), btn('close', '知道了'))
  else if(['name','ai'].includes(p.op)&&p.entries.some(e=>isRemote(e.id)))notify('草稿已更新，尚未提交到 ChatGPT')
  else notify(p.label + '完成 · ' + r.done + ' 项')
}

function catrow([ic, k, r]) {
  return `<div class="cat"><input aria-label="图标" value="${esc(ic)}"><input aria-label="分类" value="${esc(k)}"><input aria-label="识别规则" value="${esc(r)}">${btn('removeCat','删除分类','','icon','trash')}</div>`
}

const speedName=s=>s==='fast'?'Fast · 加速':'Standard · 标准';
const effortName=x=>({low:'Low · 低',medium:'Medium · 中',high:'High · 高',xhigh:'XHigh · 更高',max:'Max · 最高',ultra:'Ultra',persistent:'Persistent'})[x]||x;
const namingText=n=>[n.model,n.effort,n.speed==='fast'?'Fast':'Standard'].join(' / ');
function modelFields(list,saved){
  const model=$('#model'),effort=$('#effort'),speed=$('#speed');
  const items=list.map(x=>[x.model,x.model]);
  if(!list.some(x=>x.model===saved.model))items.unshift([saved.model,saved.model+' · 不可用']);
  model.innerHTML=opts(items,saved.model)
  function update(){
    const m=list.find(x=>x.model===model.value);
    const cur=m?.model===saved.model||!m?saved:{effort:'low',speed:'standard'};
    const choices=(values,key,format)=>{
      const pairs=(values||[]).map(v=>[v,format(v)])
      if(cur===saved&&!values?.includes(cur[key]))pairs.unshift([cur[key],format(cur[key])+' · 不可用'])
      return opts(pairs,cur[key])
    }
    effort.innerHTML=choices(m?.efforts,'effort',effortName)
    speed.innerHTML=choices(m?.speeds,'speed',speedName)
    effort.disabled=speed.disabled=!m;
    warn()
  }
  function warn(){
    const m=list.find(x=>x.model===model.value)
    const missing=!m?.efforts.includes(effort.value)||!m?.speeds.includes(speed.value)
    const warning=$('#costNote');
    warning.classList.toggle('expensive',missing||speed.value==='fast'||model.value!=='gpt-6-luna'||effort.value!=='low')
    warning.textContent=missing?'当前配置不可用，请检查账号或修改选项。不会自动改用其他模型。':
      speed.value==='fast'?'Fast 会额外消耗额度。若以节省用量为主，请使用 Standard。':
      warning.classList.contains('expensive')?'更高推理强度或其他模型可能增加额度消耗。':'低成本配置 · 标准速度，不请求加速。'
  }
  model.onchange=update;speed.onchange=effort.onchange=warn;
  update()
}
async function settings() {
  let o = state.options;
  let list=[]
  try{list=await api('models')}catch{}
  modal('设置', `<div class="modelBox"><div class="flex"><b>智能整理模型</b><i></i>${btn('defaults','恢复低成本配置','','link')}</div>
  <div class="models"><label>模型<select id="model"></select></label><label>推理强度<select id="effort"></select></label><label>速度<select id="speed"></select></label></div>
  <div id="costNote" aria-live="polite"></div>
  <small>仅用于自动命名、定时检查和手动整理。模型不可用时暂停，等待你继续。</small></div>
  <label class="flex"><input type="checkbox" id="auto" ${o.active?'checked':''}><b>启用自动命名与定时检查</b></label>
 <p class="muted">使用当前 Codex 登录账号，仅发送必要片段，会消耗账号额度。已有会话需先预览，锁定的标题保持不变。</p>
 <label>检查间隔　<input type="number" value="${o.minutes}" min="1" max="1440" id="minutes"> 分钟</label>
 <h3>本地全文索引</h3><div class="wrap"><small>已索引 ${state.indexed} / ${state.total-state.cloudCount} 条 · ChatGPT 不保存正文</small><i></i>${btn('rebuild','重建索引')+btn('clear','清除索引')}</div>
 <h3>工作类型与图标</h3><p class="muted">从左至右填写图标、工作类型、识别规则。</p><div id="cats">${o.cats.map(catrow).join('')}</div>${btn('addCat','添加分类','','link','plus')}`,
    btn('close', '取消') + btn('save', '保存设置', '', 'primary'), true)
  modelFields(list,o.naming)
}

function stats() {
  let tally = new Map(),
    w = 0,
    days = Array(7).fill(0)
  for (let x of rows) {
    let k = x.kind || '未分类';
    tally.set(k, (tally.get(k) || 0) + 1);
    let diff = Math.floor((Date.now() / 1000 - x.updated) / 86400);
    if (diff >= 0 && diff < 7) {
      days[6 - diff]++;
      w++
    }
  }
  let bar = (k, n, m, h) => `<div class="flex" style="margin:12px 0"><span style="min-width:72px">${esc(k)}</span><div class="track"><span style="display:block;width:${n*100/Math.max(m,1)}%"></span></div><small>${n} ${h?' · '+(100*n/Math.max(m,1)).toFixed(1)+'%':''}</small></div>`
  modal('数据统计', `<p class="muted">按当前筛选结果统计，每条会话只计一次。</p><div class="flex"><div class="metric">会话数<b>${rows.length}</b></div><div class="metric">近 7 天活跃<b>${w}</b></div><div class="metric">已锁定<b>${rows.filter(x=>x.locked).length}</b></div></div><h3>工作类型占比</h3>` + [...tally].sort((a, b) => b[1] - a[1]).map(([k, n]) => bar(k, n, rows.length, true)).join('') + '<h3>最近更新分布 · 每 24 小时</h3>' + days.map((n, j) => bar(j == 6 ? '最近 24h' : (6 - j) + ' 天前', n, Math.max(...days))).join(''), btn('close', '关闭'))
}
async function logs() {
  let logs = await api('logs')
  modal('操作记录', logs.map(l => `<div class="log"><div><b>${esc(label[l.action]||l.action)}</b>　${esc(l.new.name||byId(l.id)?.preview)}<small>${l.at} · ${esc(l.old.name||'原始标题')} · ${esc(state.groups[l.old.section]||'未分组')} → ${esc(state.groups[l.new.section]||'未分组')}</small></div>${l.undone?'已撤销':['ai','adopt','auto','name','pin','unpin','section'].includes(l.action)?btn('undo','撤销',l.id+':'+l.seq,'link'):''}</div>`).join('') || '暂无修改记录', btn('close', '关闭'), true)
}
async function act(a, v, el) {
  document.body.classList.remove('open')
  switch (a) {
    case 'source':
      flt={source:v};tab='all';page=0;sel.clear();await refresh();break
    case 'cloudSync':
      instruction('同步 ChatGPT 会话',syncCmd);break
    case 'seeUpdates':
    case 'seeLocked':
      flt={source:'codex'};tab=a==='seeLocked'?'lockedNames':'changes';sel.clear();page=0;reverse=false;$('#q').value='';await refresh();$('#content').scrollTop=0;break
    case 'nameOne':{
      const x=byId(v)
      if(!x||cloud(x)||x.archive)break
      if(state.paused){showPause(await api('pause'));break}
      if(!x.locked){await prepare('ai',null,false,[v]);break}
      modal('标题已锁定',`<p><b>${esc(name(x))}</b></p><p>刷新已收录这条会话。为保护手动标题，锁定期间不会自动改名。解锁后恢复自动命名，并用当前账号生成本次建议。</p>`,btn('close','保持锁定')+btn('unlockOne','解锁并预览',v,'primary'))
      break
    }
    case 'unlockOne':{
      const pre=await job('propose',{op:'unlock',ids:[v]})
      const item=pre.entries[0]
      if(item.error||item.name!==name(byId(v)))throw Error(item.error||'会话已变化，请刷新')
      const result=await job('commit',{ticket:pre.ticket,selected:[v]})
      if(result.failed.length)throw Error(result.failed[0].reason)
      await refresh()
      await prepare('ai',null,false,[v])
      break
    }
    case 'cloudSubmit':
      instruction('核对并提交改名',commitCmd);break
    case 'readCloud':
      instruction('按需读取正文','使用 $shangzi-sessions 预览 ChatGPT 会话 '+v.slice(8)+' 的最近对话，不把正文存入会话库。');break
    case 'copyInstruction':
      try{await navigator.clipboard.writeText($('#instruction').value);el.textContent='已复制'}catch{$('#instruction').select();el.textContent='请按 Ctrl+C 复制'}
      break
    case 'clearDraft':
      modal('撤回选中草稿','只移除本机待提交的改名，不影响 ChatGPT 原名。',btn('close','取消')+btn('clearDraftNow','撤回草稿','','primary'));break
    case 'clearDraftNow':
      await api('chatgpt_clear_drafts',{ids:active});D.close();await refresh();break
    case 'cancelJob':
      await api('cancel', {
        id: v
      });
      break
    case 'menu':
      if (el.id !== 'shade') document.body.classList.add('open');
      break
    case 'close':
      D.close();
      plan = null;
      break
    case 'filters':
      $('#filters').hidden = !$('#filters').hidden;
      break
    case 'sort':
      reverse = !reverse;
      rows.reverse();
      page = 0;
      render();
      break
    case 'prev':
    case 'next':
      page = Math.max(0, Math.min(Math.ceil(rows.length / 45) - 1, page + (a == 'prev' ? -1 : 1)));
      render();
      $('#content').scrollTop = 0;
      break
    case 'tab':
      tab = v;
      sel.clear();
      flt=tab==='drafts'?{source:'chatgpt'}:!['all','archive'].includes(tab)&&flt.source?{source:flt.source}:{}
      $('#q').value='';page=0;await refresh();break
    case 'reset':
      flt = {};
      $('#q').value = '';
      page = 0;
      await refresh();
      break
    case 'localRefresh':
    case 'sync':
    case 'rebuild': {
      if(a==='sync'&&flt.source==='chatgpt'){instruction('同步 ChatGPT 会话',syncCmd);break}
      let r = await job('sync', {
        rebuild: a === 'rebuild'
      });
      lastSync={added:r.added||[],updated:r.updated||[],failures:r.failures}
      if(tab==='changes'||tab==='lockedNames')tab='all'
      page=0;reverse=false
      D.close();
      await refresh();
      $('#content').scrollTop=0
      notify('本地会话已刷新 · 新增 '+lastSync.added.length+' 条，更新 '+lastSync.updated.length+' 条'+(r.failures?'，索引失败 '+r.failures+' 条':''));
      break
    }
    case 'preview':
      await preview(v);
      break
    case 'quickRestore':
      active = [v];
      await prepare('restore');
      break
    case 'quick': {
      if(isRemote(v)){active=[v];editDlg('name','');break}
      if ($('#inlineName')) render()
      const row = $('[data-id="' + v + '"]').closest('.row'),
        x = byId(v);
      row.removeAttribute('data-a')
      row.classList.add('editing')
      row.innerHTML = '<input type="text" id="inlineName" maxlength="120" aria-label="新标题" value="' + esc(name(x)) + '">' + btn('saveInline', '保存', v, 'primary') + btn('cancelInline', '取消')
      const input = $('#inlineName');
      input.focus();
      input.select()
      input.onkeydown = e => {
        if (e.isComposing) return;
        if (e.key === 'Escape') render();
        else if (e.key === 'Enter') row.querySelector('button').click()
      }
      break
    }
    case 'cancelInline':
      render();
      break
    case 'saveInline': {
      let x = byId(v),
        val = $('#inlineName').value.trim()
      if (val === name(x) || !val) {
        render();
        break
      }
      if (el.disabled) break;
      el.disabled = true;
      let r = await api('rename', {
        id: v,
        name: val,
        expected: x.name,
        updated: x.updated
      });
      await refresh();
      notify('已保存并锁定，可在操作记录中撤销');
      break
    }
    case 'jump':
      if(isRemote(v)&&/^[a-f0-9-]{36}$/i.test(v.slice(8))){window.open('https://chatgpt.com/c/'+v.slice(8),'_blank','noopener,noreferrer');break}
      if (/^[a-f0-9-]{36}$/i.test(v)) location.href = 'codex://threads/' + v;
      break
    case 'window':
      await api('window', {
        tab,
        flt,
        q: $('#q').value,
        sel: [...sel],
        ticket: D.open && plan ? plan.ticket : null,
        edits: editMap,
        keep: [...keep]
      });
      if (D.open) D.close();
      notify('已请求打开独立窗口');
      break
    case 'clearSel':
      sel.clear();
      render();
      break
    case 'actions':
      actions(v ? [v] : [...sel]);
      break
    case 'stats':
      stats();
      break
    case 'settings':
      await settings();
      break
    case 'defaults':
      if(!Array.from($('#model').options).some(x=>x.value==='gpt-6-luna')){
        $('#costNote').textContent='当前账号未提供 GPT-6 Luna，无法恢复。'
        break
      }
      $('#model').value='gpt-6-luna';$('#model').onchange()
      $('#effort').value='low';$('#speed').value='standard';$('#speed').onchange()
      break
    case 'paused':
      showPause(await api('pause'))
      break
    case 'discardAsk':
      modal('放弃本次整理？','这次未提交的建议将被清除。原标题保持不变，后续自动检查将按设置运行。',btn('close','取消')+btn('discard','确认放弃',v,'warn'))
      break
    case 'discard':
    case 'resume':{
      const r=await job(a,{token:v})
      await refresh()
      if(r.resumed||r.discarded){D.close();notify(r.resumed?'已恢复自动命名':'已放弃本次整理')}
      else showPlan(r)
      break
    }
    case 'logs':
      await logs();
      break
    case 'addCat':
      $('#cats').insertAdjacentHTML('beforeend', catrow(['💡', '', '']));
      $('#cats').lastChild.querySelectorAll('input')[1].focus();
      break
    case 'removeCat':
      el.parentNode.remove();
      break
    case 'save':
      await api('configure', {
        active: $('#auto').checked,
        naming:{model:$('#model').value, effort:$('#effort').value, speed:$('#speed').value},
        minutes: +$('#minutes').value,
        cats: $$('.cat').map(row => Array.from(row.querySelectorAll('input')).map(x => x.value))
      });
      D.close();
      await refresh();
      notify('设置已保存');
      break
    case 'organize':
      if(state.paused){showPause(await api('pause'));break}
      modal('智能整理', `<p>使用当前 Codex 账号生成建议。ChatGPT 仅依据标题与项目，建议暂存在本机。已锁定、已归档和已有草稿的会话会跳过。</p><div class="wrap">${state.pending?btn('adopt','首次整理本地 · '+state.pending):''}${btn('filtered','当前结果 · 本地 '+rows.filter(x=>!cloud(x)).length)}${btn('refreshAll','全部本地会话')}${state.cloudCount?btn('cloudFiltered','当前结果 · ChatGPT '+rows.filter(cloud).length):''}</div>`, btn('settings', '命名设置', '', 'link'));
      break
    case 'adopt':
      active = all.filter(x => x.needsName && !x.busy && !x.locked).map(x => x.id);
      await prepare('adopt');
      break
    case 'cloudFiltered':
    case 'filtered':
    case 'refreshAll': {
      active = (a==='refreshAll'?all:rows).filter(x => cloud(x)===(a==='cloudFiltered')&&!x.archive && !x.locked&&!x.draft).map(x => x.id)
      if (!active.length) throw Error('当前没有待处理的会话')
      modal('生成建议标题', `<p>将为 ${active.length} 条会话分析${a==='cloudFiltered'?'标题与项目，不读取正文':'必要片段'}，使用当前 Codex 账号额度。可在生成后编辑或取消。</p>`, btn('close', '取消') + btn('generate', '开始生成','ai', 'primary'));
      break
    }
    case 'generate':
      await prepare(v);
      break
    case 'ai':
      if (!D.open) active = [...sel];
      if(active.some(isRemote)){
        active=active.filter(i=>isRemote(i)&&!byId(i).locked&&!byId(i).draft)
        if(!active.length)throw Error('请先解锁或处理已有草稿')
        modal('ChatGPT 改名建议',`将使用当前账号额度分析 ${active.length} 条标题与项目，不读取正文。`,btn('close','取消')+btn('generate','生成建议','ai','primary'))
        break
      }
      await prepare(a);
      break
    case 'clear':
      await prepare('clear', null, false, []);
      break
    case 'commit':
      await commit();
      break
    case 'editRow': {
      let inp = $('[data-edit="' + v + '"]');
      inp.focus();
      inp.select();
      break
    }
    case 'lock':
    case 'unlock':
    case 'restore':
    case 'archive':
    case 'pin':
    case 'unpin':
    case 'export':
      await prepare(a, null, ['lock', 'unlock'].includes(a));
      break
    case 'csv':
      await saveFile(await api('csv', {
        ids: active
      }));
      D.close();
      break
    case 'name':
    case 'section':
    case 'tag':
    case 'untag':
    case 'group':
      if (!D.open) active = [...sel];
      editDlg(a, v);
      break
    case 'submit': {
      let val = $('#val').value.trim()
      if (v == 'group') {
        await api('group', {
          name: val,
          sid: D.dataset.group || null
        });
        D.close();
        await refresh();
        break
      }
      if (v == 'tag') val = {
        name: val,
        color: $('#color').value
      }
      await prepare(v, val || null, v !== 'section');
      break
    }
    case 'undo': {
      let [id, n] = v.split(':');
      await prepare('undo', +n, false, [id]);
      break
    }
  }
}
D.addEventListener('cancel', e => {
  if ($('#progress')) e.preventDefault();
  else plan = null
})
document.addEventListener('click', async e => {
  if (e.target.matches('input,select,option')) return
  const el = e.target.closest('[data-a]');
  if (!el) return
  try {
    await act(el.dataset.a, el.dataset.v || '', el)
  } catch (ex) {
    if (ex.name !== 'AbortError') error(ex)
  }
})
document.addEventListener('change', e => {
  const x = e.target,
    d = x.dataset;
  if (x.id === 'checkall') {
    sel = new Set(x.checked ? rows.map(t => t.id) : []);
    render()
  }
  if (d.id) {
    if (x.checked) sel.add(d.id);
    else sel.delete(d.id);
    render()
  }
  if (d.f) {
    flt[d.f] = x.value;
    page = 0;
    refresh().catch(error)
  }
  if (d.keep) {
    if (x.checked) keep.add(d.keep);
    else keep.delete(d.keep);
    $('#totalSel').textContent = keep.size + ' / ' + plan.entries.length
  }
  if (x.id === 'revAll') {
    keep = new Set(x.checked ? plan.entries.filter(e => !e.error).map(e => e.id) : []);
    showPlan(plan, false)
  }
})
let debounce;
document.addEventListener('input', e => {
  const x = e.target
  if (x.id === 'q') {
    clearTimeout(debounce);
    page = 0;
    debounce = setTimeout(() => refresh().catch(error), 180)
  }
  if (x.dataset.edit) {
    let id = x.dataset.edit;
    editMap[id] = x.value;
    keep.add(id);
    $('[data-keep="' + id + '"]').checked = true;
    $('#totalSel').textContent = keep.size + ' / ' + plan.entries.length
  }
})
document.addEventListener('keydown', e => {
  if (!D.open && !$('#inlineName') && rows.length && !e.isComposing) {
    if (e.key === 'F2') {
      e.preventDefault();
      clearTimeout(debounce);
      refresh().then(() => {const first=rows[page*45];if(first&&!first.archive)return act('quick',first.id)}).catch(error)
    }
    if (e.key === 'Enter' && e.target.id === 'q') {
      e.preventDefault();
      clearTimeout(debounce);
      refresh().then(() => $(e.ctrlKey ? '[data-a=jump]' : '[data-a=preview]')?.click()).catch(error)
    }
  }
  if (e.key == '/' && !D.open && e.target.tagName !== 'INPUT') {
    e.preventDefault();
    $('#q').focus()
  }
})
async function boot() {
  for (let a of ['menu', 'sync', 'window', 'organize', 'filters', 'stats']) {
    let el = $('[data-a="' + a + '"]');
    el.innerHTML = icon(a == 'organize' ? 'ai' : a) + el.innerHTML
  }
  $('#magnify').innerHTML = icon('search');
  let x = trans ? await api('transfer', {
    key: trans
  }) : null;
  if(params.get('source')==='chatgpt')flt={source:'chatgpt'}
  if (x?.tab) {
    tab = x.tab;
    flt = x.flt;
    sel = new Set(x.sel);
    $('#q').value = x.q
  }
  await refresh()
  await api('visible', {
    width: innerWidth,
    window: !!sessionStorage.getItem('standalone')
  })
  if (x?.ticket) {
    keep = new Set(x.keep);
    editMap = x.edits;
    showPlan(await api('pending', {
      ticket: x.ticket
    }), false)
  }
  if (reviewTicket) showPlan(await api('pending', {
    ticket: reviewTicket
  }))
  setInterval(() => {
    if (!D.open && !$('#inlineName') && !document.hidden && !['INPUT', 'SELECT'].includes(document.activeElement.tagName)) refresh().catch(() => $('#status').textContent = '连接已断开')
  }, 4500)
}
boot().catch(error)
