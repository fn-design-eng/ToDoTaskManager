"use strict";
const ICONS = {
  check:'<path d="m5 12 4 4L19 6"/>',plus:'<path d="M12 5v14M5 12h14"/>',close:'<path d="m6 6 12 12M6 18 18 6"/>',
  layers:'<path d="m12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
  sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1 1m12 12 1 1M5 19l1-1M18 6l1-1"/>',moon:'<path d="M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11Z"/>',
  history:'<path d="M3 11a9 9 0 1 1 2 7M3 4v7h7m2-5v6l4 2"/>',folder:'<path d="M3 7V5h6l2 2h10v13H3V7Z"/>',file:'<path d="M14 3H5v18h14V8l-5-5Zm0 0v5h5M8 13h8M8 17h6"/>',
  link:'<path d="m9 15 6-6M8 16l-1 1a4 4 0 0 1-6-6l4-4a4 4 0 0 1 6 0m2 10a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-1 1" transform="translate(1 0)"/>',
  chat:'<path d="M21 11a8 8 0 0 1-8 8H8l-5 3V5a2 2 0 0 1 2-2h8a8 8 0 0 1 8 8Z"/><path d="M7 8h10M7 12h7"/>',
  arrow:'<path d="m9 5 7 7-7 7"/>',external:'<path d="M14 3h7v7m0-7L10 14M10 3H3v18h18v-7"/>',list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  columns:'<rect x="3" y="4" width="7" height="16" rx="1"/><rect x="14" y="4" width="7" height="16" rx="1"/>',calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4m10-4v4M3 11h18"/>',
  flag:'<path d="M5 21V3m0 1h14l-3 5 3 5H5"/>',database:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 4 16 4 16 0V5M4 12c0 4 16 4 16 0"/>',
  help:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 5 2c-2 1-2 1-2 3m0 3h.01"/>',edit:'<path d="m15 4 5 5M3 21l2-7L17 2l5 5-12 12-7 2Z"/>',
  archive:'<path d="M3 3h18v5H3zm2 5v13h14V8M9 12h6"/>',download:'<path d="M12 3v12m-5-5 5 5 5-5M3 16v5h18v-5"/>',upload:'<path d="M12 16V3m-5 5 5-5 5 5M3 16v5h18v-5"/>',
  clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',refresh:'<path d="M3 11a9 9 0 0 1 16-5l2 3m0-6v6h-6M21 13a9 9 0 0 1-16 5l-2-3m0 6v-6h6"/>',
  trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',spark:'<path d="m12 3 3 6 6 3-6 3-3 6-3-6-6-3 6-3 3-6Z"/>'
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.file}</svg>`;
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = selector => document.querySelector(selector);
const today = () => {const d=new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const dayAfter = n => {const d=new Date(); d.setDate(d.getDate()+n); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const STATUS = {todo:'未着手',doing:'進行中',waiting:'確認待ち',done:'完了'};
const COLORS = ['#28735e','#557bbb','#b58646','#9771b0','#bb7276','#687580'];
let data = {projects:[],tasks:[],comments:[],links:[],events:[],storage:{path:''}};
let ui = {view:'all',project:null,filter:'all',layout:'list',sort:'due',search:'',selected:null,detailTab:'comments'};
let native = null;
let nativeTheme = null;
const themeQuery = window.matchMedia('(prefers-color-scheme: dark)');
let toastTimer;
let busy = false;
const detailDrafts = new Map();
const commentDrafts = new Map();

function captureDetailDraft(){
  const id=$('#detail-panel').dataset.taskId;
  if(!id)return;
  const form=$('#detail-form');
  if(form&&!$('.detail-save-bar').hidden)detailDrafts.set(id,Object.fromEntries(new FormData(form)));
  const comment=$('#comment-form');
  if(comment){const text=comment.elements.body.value;if(text)commentDrafts.set(id,text);else commentDrafts.delete(id);}
}
function clearDetailDrafts(){detailDrafts.clear();commentDrafts.clear();$('#detail-panel').replaceChildren();delete $('#detail-panel').dataset.taskId;}
async function saveTaskDraft(id){
  captureDetailDraft();
  const values=detailDrafts.get(id);
  if(!values)return;
  await api(`tasks/${encodeURIComponent(id)}`,'PATCH',values);
  Object.assign(data.tasks.find(t=>t.id===id)||{},values);
  detailDrafts.delete(id);
  if($('#detail-panel').dataset.taskId===id&&$('.detail-save-bar'))$('.detail-save-bar').hidden=true;
}

async function api(path, method='GET', body) {
  const options={method,credentials:'same-origin',headers:{}};
  if(body !== undefined){options.headers['Content-Type']='application/json';options.body=JSON.stringify(body);}
  const response=await fetch(`/api/${path}`,options);
  const result=await response.json();
  if(!response.ok) throw new Error(result.error || '処理に失敗しました。');
  return result;
}
async function refresh(){data=await api('state');data.recovery=Boolean(data.storage?.recovery||data.recovery);render();}
function notify(message, actionLabel='', action=null) {
  clearTimeout(toastTimer);
  $('#toast-root').innerHTML=`<div class="toast"><span class="toast-text">${esc(message)}</span>${action?`<button class="toast-action">${esc(actionLabel)}</button>`:''}<button class="toast-close icon-button" aria-label="閉じる">${icon('close')}</button></div>`;
  $('.toast-close').onclick=()=>$('#toast-root').replaceChildren();
  if(action) $('.toast-action').onclick=async()=>{try{await action();$('#toast-root').replaceChildren();}catch(e){notify(e.message);}};
  toastTimer=setTimeout(()=>$('#toast-root').replaceChildren(),action?12000:6500);
}
async function mutate(path,method,body,message){const result=await api(path,method,body);await refresh();if(message)notify(message);return result;}
const projectFor = task => data.projects.find(p=>p.id===task.project_id);
const activeProjects = () => data.projects.filter(p=>!p.archived);
const activeTasks = () => data.tasks.filter(t=>t.status!=='done' && !projectFor(t)?.archived);
const commentsFor = id => data.comments.filter(c=>c.task_id===id);
const linksFor = (id,type='task') => data.links.filter(l=>l[`${type}_id`]===id);
function dateLabel(date){if(!date)return '';if(date===today())return '今日';if(date===dayAfter(1))return '明日';const d=new Date(`${date}T00:00:00`);return `${d.getMonth()+1}/${d.getDate()}`;}
function timestamp(value){const d=new Date(value);return Number.isNaN(d.getTime())?'':d.toLocaleString('ja-JP',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});}
function shortPath(path){return path.split(/[\\/]/).pop()||path;}
function navigate(view,project=null){ui.view=view;ui.project=project;ui.filter='all';ui.selected=null;render();}
function filteredTasks(){
  let tasks=ui.view==='history'?data.tasks.filter(t=>t.status==='done'):activeTasks();
  if(ui.project)tasks=tasks.filter(t=>t.project_id===ui.project);
  if(ui.view==='today')tasks=tasks.filter(t=>t.due_date && t.due_date<=today());
  if(ui.view==='history'){
    if(ui.filter!=='all'){const cutoff=new Date();cutoff.setDate(cutoff.getDate()-Number(ui.filter));tasks=tasks.filter(t=>new Date(t.completed_at)>=cutoff);}
  }else{
    if(ui.filter==='today')tasks=tasks.filter(t=>t.due_date && t.due_date<=today());
    if(ui.filter==='week')tasks=tasks.filter(t=>t.due_date && t.due_date<=dayAfter(7));
    if(ui.filter==='high')tasks=tasks.filter(t=>t.priority==='high');
  }
  if(ui.search){const q=ui.search.toLocaleLowerCase();tasks=tasks.filter(t=>[t.title,t.description,projectFor(t)?.name,...commentsFor(t.id).map(c=>c.body),...linksFor(t.id).flatMap(l=>[l.label,l.target])].some(x=>(x||'').toLocaleLowerCase().includes(q)));}
  return tasks.sort((a,b)=>ui.view==='history'?(b.completed_at||'').localeCompare(a.completed_at||''):ui.sort==='priority'?((b.priority==='high')-(a.priority==='high')||(a.due_date||'9999').localeCompare(b.due_date||'9999')):ui.sort==='created'?a.created_at.localeCompare(b.created_at):((a.due_date||'9999').localeCompare(b.due_date||'9999')||((b.priority==='high')-(a.priority==='high'))));
}
function render(){
  applyTheme(nativeTheme||(themeQuery.matches?'dark':'light'));
  renderNav();renderHeading();renderToolbar();renderContent();renderDetail();
  $('#demo-badge').hidden=!data.demo;
  $('#storage-label').textContent=data.demo?'サンプルデータ':data.recovery?'保存先を確認してください':'PC内に保存';
  $('#storage-label').title=data.storage?.path||'';
  const banner=$('#recovery-banner');banner.hidden=!data.recovery;
  if(data.recovery)banner.innerHTML=`${icon('database')}<span>${esc(data.startup_error||'設定したデータファイルを開けません。保存先を確認してください。')}</span><button class="button small secondary" data-action="storage">保存先を設定</button>`;
  $('#status-text').textContent=`${data.demo?'サンプル · ':''}${filteredTasks().length}件を表示${ui.search?' · 検索中':''}`;
}
function applyTheme(theme){
  data.theme=theme==='dark'?'dark':'light';
  document.documentElement.dataset.theme=data.theme;
  document.querySelector('meta[name="color-scheme"]').content=data.theme;
  const label=data.theme==='dark'?'ダーク · Windows設定':'通常 · Windows設定';
  $('#theme-status').innerHTML=icon(data.theme==='dark'?'moon':'sun')+`<span>${label}</span>`;
}
function renderNav(){
  const active=activeTasks();
  $('#primary-nav').innerHTML=[['all','layers','すべての案件',active.length],['today','sun','今日・期限',active.filter(t=>t.due_date&&t.due_date<=today()).length],['history','history','完了履歴',data.tasks.filter(t=>t.status==='done').length]].map(([view,i,label,n])=>`<button class="nav-item ${ui.view===view&&!ui.project?'active':''}" data-action="navigate" data-view="${view}"><span class="nav-icon">${icon(i)}</span><span class="nav-label">${label}</span><span class="nav-count">${n}</span></button>`).join('');
  $('#project-nav').innerHTML=activeProjects().map(p=>`<button class="project-nav ${ui.project===p.id?'active':''}" data-action="project" data-id="${esc(p.id)}"><span class="project-dot" style="--project-color:${esc(p.color)}"></span><span class="project-name">${esc(p.name)}</span><span class="project-count">${active.filter(t=>t.project_id===p.id).length}</span></button>`).join('')+`<button class="text-button archive-nav" data-action="archived">${icon('archive')}保管した案件${data.projects.some(p=>p.archived)?` (${data.projects.filter(p=>p.archived).length})`:''}</button>`;
}
function renderHeading(){
  const p=data.projects.find(p=>p.id===ui.project);
  $('#eyebrow').textContent=ui.view==='history'?'仕事の記録':ui.view==='today'?'今日の見通し':p?'案件のタスク':'案件ごとに整理';
  $('#page-title').textContent=ui.view==='history'?(p?`${p.name}の完了履歴`:'完了履歴'):ui.view==='today'?'今日・期限':p?p.name:'すべての案件';
  $('#page-description').textContent=ui.view==='history'?'終えた仕事と、そのときのメモを振り返れます。':ui.view==='today'?'今日が期限のタスクと、期限を過ぎたタスク。':p?(p.description||'この案件のやることを、ひとつずつ。'):'やることと、その背景をひとつに。';
  $('#page-actions').innerHTML=ui.view==='history'?`${p?'<button class="button secondary" data-action="back-project">'+icon('arrow')+'タスクに戻る</button>':''}`:p?`<button class="icon-button" data-action="edit-project" data-id="${esc(p.id)}" title="案件を編集" aria-label="案件を編集">${icon('edit')}</button><button class="button secondary" data-action="project-links" data-id="${esc(p.id)}">${icon('folder')}関連資料</button><button class="button primary" data-action="new-task">${icon('plus')}タスクを追加</button>`:`<button class="button secondary" data-action="new-project">${icon('plus')}案件を追加</button><button class="button primary" data-action="new-task">${icon('plus')}タスクを追加</button>`;
  const tasks=data.tasks.filter(t=>!p||t.project_id===p.id).filter(t=>!projectFor(t)?.archived||ui.view==='history');
  const active=tasks.filter(t=>t.status!=='done');
  const summary=ui.view==='history'?[['check',tasks.filter(t=>t.status==='done').length,'完了したタスク','green'],['chat',data.comments.filter(c=>tasks.some(t=>t.id===c.task_id&&t.status==='done')).length,'残したコメント','blue'],['layers',new Set(tasks.filter(t=>t.status==='done').map(t=>t.project_id)).size,'案件','amber']]:[['layers',active.length,'未完了のタスク','green'],['clock',active.filter(t=>t.status==='waiting').length,'確認待ち','amber'],['calendar',active.filter(t=>t.due_date&&t.due_date<=today()).length,'今日までの期限','blue']];
  $('#summary').innerHTML=summary.map(([i,n,label,color])=>`<div class="summary-card ${color}"><span class="summary-icon">${icon(i)}</span><div><span class="summary-value">${n}</span><span class="summary-label">${label}</span></div></div>`).join('');
  const resources=$('#project-resources');resources.hidden=!p||ui.view==='history'||linksFor(p.id,'project').length===0;
  resources.innerHTML=p?linksFor(p.id,'project').map(l=>`<button class="resource-pill" data-action="open-link" data-id="${esc(l.id)}" title="${esc(l.target)}">${icon(l.kind==='url'?'link':l.kind)}${esc(l.label)}${icon('external')}</button>`).join(''):'';
}
function renderToolbar(){
  const filters=ui.view==='history'?[['all','すべて'],['7','過去7日'],['30','過去30日']]:[['all','すべて'],['today','今日まで'],['week','1週間以内'],['high','優先']];
  $('#filter-tabs').innerHTML=filters.map(([value,label])=>`<button class="filter-tab ${ui.filter===value?'active':''}" data-action="filter" data-value="${value}">${label}</button>`).join('');
  $('#view-switch').hidden=ui.view==='history';$('#sort').hidden=ui.view==='history';
  document.querySelectorAll('.view-button').forEach(b=>b.classList.toggle('active',b.dataset.value===ui.layout));
}
function taskRow(t,board=false){
  const p=projectFor(t);const comments=commentsFor(t.id).length;const links=linksFor(t.id).length;
  const date=t.due_date?`<span class="due-label ${t.due_date<today()?'overdue':t.due_date===today()?'today':''}">${icon('calendar')}${dateLabel(t.due_date)}</span>`:'';
  const metadata=`${t.priority==='high'?`<span class="priority-mark">${icon('flag')}優先</span>`:''}${t.status!=='todo'?`<span class="status-badge ${t.status}">${STATUS[t.status]}</span>`:''}${comments?`<span class="meta-item" title="コメント">${icon('chat')}${comments}</span>`:''}${links?`<span class="meta-item" title="関連資料">${icon('link')}${links}</span>`:''}`;
  return `<div class="${board?'board-card':'task-row'} ${ui.selected===t.id?'selected':''}" data-task-id="${esc(t.id)}" tabindex="0" role="button" aria-label="${esc(t.title)}の詳細"><button class="complete-button" data-action="complete" data-id="${esc(t.id)}" aria-label="${esc(t.title)}を完了" title="完了にする">${icon('check')}</button><div class="task-body"><div class="task-title">${esc(t.title)}</div><div class="task-meta">${board?`<span class="meta-item"><span class="project-dot" style="--project-color:${esc(p?.color)}"></span>${esc(p?.name)}</span>`:''}${metadata}</div></div><div class="task-trailing">${date}${!board?`<span class="task-arrow">${icon('arrow')}</span>`:''}</div></div>`;
}
function renderContent(){
  const tasks=filteredTasks();let html='';
  if(!data.projects.length&&!data.recovery){
    html=`<div class="welcome-panel"><span class="empty-icon">${icon('layers')}</span><h2>最初の案件から、始めましょう。</h2><p>案件を作り、やることを追加する。<br>完了した仕事も、コメントも、あとから振り返れます。</p><div class="welcome-steps"><div class="welcome-step"><span>1</span><strong>案件を作る</strong><p>お客様名や仕事の名前で整理</p></div><div class="welcome-step"><span>2</span><strong>タスクを追加</strong><p>期限は必要なときだけ</p></div><div class="welcome-step"><span>3</span><strong>終わったらチェック</strong><p>記録は完了履歴へ</p></div></div><button class="button primary" data-action="new-project">${icon('plus')}最初の案件を作成</button></div>`;
  }else if(!tasks.length){
    html=`<div class="empty-state"><span class="empty-icon">${icon(ui.view==='history'?'history':ui.search?'search':'check')}</span><h2>${ui.search?'一致するタスクがありません':ui.view==='history'?'完了履歴はまだありません':ui.view==='today'?'今日までのタスクはありません':'すっきり、片づいています。'}</h2><p>${ui.search?'別の言葉やフィルターで検索してください。':ui.view==='history'?'タスクを完了すると、コメントや資料と一緒にここに残ります。':'次のやることは、必要になったときに追加しましょう。'}</p>${ui.view!=='history'&&!ui.search?'<button class="button secondary" data-action="new-task">'+icon('plus')+'タスクを追加</button>':''}</div>`;
  }else if(ui.view==='history'){
    const groups=new Map();tasks.forEach(t=>{const key=new Date(t.completed_at).toLocaleDateString('ja-JP',{year:'numeric',month:'long',day:'numeric',weekday:'short'});if(!groups.has(key))groups.set(key,[]);groups.get(key).push(t);});
    html=[...groups].map(([day,items])=>`<section class="history-group"><h2 class="history-date">${esc(day)}<span class="group-count">${items.length}件</span></h2>${items.map(t=>`<div class="history-row ${ui.selected===t.id?'selected':''}" data-task-id="${esc(t.id)}" tabindex="0" role="button" aria-label="${esc(t.title)}の記録"><span class="history-check">${icon('check')}</span><div class="history-info"><div class="history-title">${esc(t.title)}</div><div class="history-meta"><span class="project-dot" style="--project-color:${esc(projectFor(t)?.color)}"></span>${esc(projectFor(t)?.name)}<span>完了 ${timestamp(t.completed_at)}</span>${commentsFor(t.id).length?`${icon('chat')}${commentsFor(t.id).length}`:''}</div></div><button class="restore-button button ghost small" data-action="restore" data-id="${esc(t.id)}">${icon('refresh')}再開</button></div>`).join('')}</section>`).join('');
  }else if(ui.layout==='board'){
    html=`<div class="board">${['todo','doing','waiting'].map(status=>`<section class="board-column"><div class="board-column-header"><span class="status-badge ${status}">${STATUS[status]}</span><span class="group-count">${tasks.filter(t=>t.status===status).length}</span></div>${tasks.filter(t=>t.status===status).map(t=>taskRow(t,true)).join('')}<button class="inline-add" data-action="new-task" data-status="${status}">${icon('plus')}タスクを追加</button></section>`).join('')}</div>`;
  }else{
    const projects=activeProjects().filter(p=>tasks.some(t=>t.project_id===p.id)||p.id===ui.project);
    html=projects.map(p=>{const pt=tasks.filter(t=>t.project_id===p.id);const all=data.tasks.filter(t=>t.project_id===p.id);const done=all.filter(t=>t.status==='done').length;return `<section class="project-group"><div class="group-header"><button class="group-heading" data-action="project" data-id="${esc(p.id)}"><span class="project-dot" style="--project-color:${esc(p.color)}"></span><h2>${esc(p.name)}</h2><span class="group-count">${pt.length}</span></button><div class="group-actions"><span class="group-progress" title="${done}/${all.length}件完了"><span style="width:${all.length?done/all.length*100:0}%"></span></span><button class="text-button" data-action="project-history" data-id="${esc(p.id)}">完了 ${done}件</button><button class="icon-button" data-action="new-task" data-project="${esc(p.id)}" title="タスクを追加" aria-label="${esc(p.name)}にタスクを追加">${icon('plus')}</button></div></div><div class="task-list">${pt.map(t=>taskRow(t)).join('')}</div><button class="inline-add" data-action="new-task" data-project="${esc(p.id)}">${icon('plus')}タスクを追加</button></section>`;}).join('');
  }
  $('#task-content').innerHTML=(ui.search?`<div class="search-note">「${esc(ui.search)}」の検索結果 · ${tasks.length}件 <span>現在の表示範囲を検索しています</span></div>`:'')+html;
}
function renderDetail(){
  captureDetailDraft();
  const t=data.tasks.find(t=>t.id===ui.selected);const panel=$('#detail-panel');panel.hidden=!t;
  if(!t){panel.replaceChildren();delete panel.dataset.taskId;return;}
  panel.dataset.taskId=t.id;
  const p=projectFor(t);const done=t.status==='done';
  panel.innerHTML=`<div class="detail-header"><span class="detail-project"><span class="project-dot" style="--project-color:${esc(p?.color)}"></span>${esc(p?.name)}</span><div><button class="button small ${done?'secondary':'primary'}" data-action="${done?'restore':'complete'}" data-id="${esc(t.id)}">${icon(done?'refresh':'check')}${done?'再開する':'完了にする'}</button><button class="icon-button" data-action="close-detail" aria-label="詳細を閉じる">${icon('close')}</button></div></div><div class="detail-scroll"><form id="detail-form"><textarea class="detail-title" name="title" aria-label="タスク名" rows="2" maxlength="300" required>${esc(t.title)}</textarea><div class="detail-properties"><div class="property-row"><label class="property-label" for="detail-status">${icon('clock')}状態</label><select id="detail-status" class="property-input" name="status">${Object.entries(STATUS).filter(([s])=>s!=='done'||done).map(([s,label])=>`<option value="${s}" ${t.status===s?'selected':''}>${label}</option>`).join('')}</select></div><div class="property-row"><label class="property-label" for="detail-project">${icon('layers')}案件</label><select id="detail-project" class="property-input" name="project_id">${data.projects.filter(p=>!p.archived||p.id===t.project_id).map(p=>`<option value="${esc(p.id)}" ${p.id===t.project_id?'selected':''}>${esc(p.name)}</option>`).join('')}</select></div><div class="property-row"><label class="property-label" for="detail-date">${icon('calendar')}期限</label><input id="detail-date" class="property-input" type="date" name="due_date" value="${esc(t.due_date)}"></div><div class="property-row"><label class="property-label" for="detail-priority">${icon('flag')}優先度</label><select id="detail-priority" class="property-input" name="priority"><option value="normal" ${t.priority==='normal'?'selected':''}>通常</option><option value="high" ${t.priority==='high'?'selected':''}>優先</option></select></div></div><label class="detail-description"><span>メモ</span><textarea name="description" rows="3" placeholder="目的や確認事項を書いておけます" maxlength="20000">${esc(t.description)}</textarea></label><div class="detail-save-bar" hidden><span class="muted">変更を保存してください</span><button type="submit" class="button primary small">変更を保存</button></div></form><div class="detail-tabs">${[['comments','コメント',commentsFor(t.id).length],['links','関連資料',linksFor(t.id).length],['activity','記録','']].map(([tab,label,n])=>`<button class="detail-tab ${ui.detailTab===tab?'active':''}" data-action="detail-tab" data-value="${tab}">${label}${n!==''?`<span>${n}</span>`:''}</button>`).join('')}</div><div id="detail-tab-content">${renderDetailTab(t)}</div></div><div class="detail-footer">${done?`完了 ${timestamp(t.completed_at)}`:`追加 ${timestamp(t.created_at)}`}<span>変更 ${timestamp(t.updated_at)}</span></div>`;
  const form=$('#detail-form');
  const draft=detailDrafts.get(t.id);
  if(draft){for(const [name,value] of Object.entries(draft)){const input=form.elements.namedItem(name);if(input)input.value=value;}$('.detail-save-bar').hidden=false;}
  form.addEventListener('input',()=>$('.detail-save-bar').hidden=false);
  form.onsubmit=async event=>{event.preventDefault();await submitOnce(form,async()=>{await saveTaskDraft(t.id);await refresh();notify('変更を保存しました');});};
  const comment=$('#comment-form');if(comment){
    comment.elements.body.value=commentDrafts.get(t.id)||'';
    comment.onsubmit=async event=>{event.preventDefault();await submitOnce(comment,async()=>{const body=new FormData(comment).get('body').trim();if(!body)return;await api('comments','POST',{task_id:t.id,body});comment.elements.body.value='';commentDrafts.delete(t.id);await refresh();notify('コメントを保存しました');});};
  }
}
function renderDetailTab(t){
  if(ui.detailTab==='comments')return `<div class="comment-list">${commentsFor(t.id).map(c=>`<article class="comment"><div class="avatar">自</div><div class="comment-body"><div class="comment-top"><strong>自分</strong><time>${timestamp(c.created_at)}</time></div><div class="comment-text">${esc(c.body)}</div></div></article>`).join('')||'<p class="field-hint">経緯や確認したことを残しておけます。</p>'}</div><form id="comment-form" class="comment-form"><textarea name="body" placeholder="コメントを残す…" rows="3" maxlength="10000" required aria-label="コメント"></textarea><div class="comment-actions"><span class="field-hint">完了後も記録に残ります</span><button class="button primary small" type="submit">コメントを追加</button></div></form>`;
  if(ui.detailTab==='links')return `<div class="resource-list">${linksFor(t.id).map(resourceCard).join('')||'<p class="field-hint">図面、見積書、案件フォルダーなどを登録できます。</p>'}</div><button class="button secondary" data-action="new-link" data-task="${esc(t.id)}">${icon('plus')}資料へのリンクを追加</button><p class="field-hint">元のファイルを既定のアプリで開きます。</p>`;
  return `<div class="activity-list">${data.events.filter(e=>e.task_id===t.id).sort((a,b)=>b.created_at.localeCompare(a.created_at)).map(e=>`<div class="activity-item"><span class="activity-dot"></span><div class="activity-text">${esc(e.body)}<time>${timestamp(e.created_at)}</time></div></div>`).join('')||'<p class="field-hint">操作の記録はまだありません。</p>'}</div>`;
}
function resourceCard(l){return `<div class="resource-card"><span class="resource-icon">${icon(l.kind==='url'?'link':l.kind)}</span><div class="resource-info"><button class="resource-label text-button" data-action="open-link" data-id="${esc(l.id)}">${esc(l.label)}${icon('external')}</button><div class="resource-target" title="${esc(l.target)}">${esc(l.target)}</div></div><button class="icon-button" data-action="remove-link" data-id="${esc(l.id)}" aria-label="${esc(l.label)}のリンクを解除" title="リンクを解除">${icon('close')}</button></div>`;}
async function submitOnce(form,fn){if(busy)return;busy=true;const buttons=[...form.querySelectorAll('button[type="submit"]')];buttons.forEach(b=>b.disabled=true);try{await fn();}catch(e){notify(e.message);}finally{busy=false;buttons.forEach(b=>b.disabled=false);}}
function modal(title,content,callback=null){
  $('#modal-root').innerHTML=`<dialog class="modal"><div class="modal-heading"><h2>${esc(title)}</h2><button class="icon-button modal-close" data-action="close-modal" aria-label="閉じる">${icon('close')}</button></div>${content}</dialog>`;
  const dialog=$('#modal-root dialog');dialog.showModal();dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeModal();}});
  const form=dialog.querySelector('form');if(form&&callback)form.onsubmit=async e=>{e.preventDefault();await submitOnce(form,()=>callback(Object.fromEntries(new FormData(form)),form));};
  setTimeout(()=>dialog.querySelector('input:not([type="hidden"]),textarea,button')?.focus(),0);
}
function closeModal(){$('#modal-root dialog')?.close();$('#modal-root').replaceChildren();delete $('#modal-root').dataset.projectLinks;}
function taskDialog(projectId=ui.project,status='todo'){
  if(!activeProjects().length){projectDialog();return;}
  modal('タスクを追加',`<form class="dialog-form"><div class="form-field"><label for="new-title">やること <span class="required-mark">必須</span></label><input id="new-title" name="title" placeholder="例：改訂図面を確認して返答する" maxlength="300" required></div><div class="form-field"><label for="new-project">案件</label><select id="new-project" name="project_id">${activeProjects().map(p=>`<option value="${esc(p.id)}" ${p.id===projectId?'selected':''}>${esc(p.name)}</option>`).join('')}</select></div><div class="form-grid"><div class="form-field"><label for="new-date">期限 <span class="muted">任意</span></label><input id="new-date" type="date" name="due_date"></div><div class="form-field"><label for="new-status">状態</label><select id="new-status" name="status">${['todo','doing','waiting'].map(s=>`<option value="${s}" ${s===status?'selected':''}>${STATUS[s]}</option>`).join('')}</select></div></div><div class="form-field"><label for="new-description">メモ <span class="muted">任意</span></label><textarea id="new-description" name="description" rows="3" placeholder="必要なことだけ、あとから追記できます。" maxlength="20000"></textarea></div><input type="hidden" name="priority" value="normal"><div class="modal-actions"><button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">タスクを追加</button></div></form>`,async values=>{const t=await api('tasks','POST',values);closeModal();ui.selected=t.id;ui.detailTab='comments';await refresh();notify('タスクを追加しました');});
}
function projectDialog(id=null){
  const p=data.projects.find(p=>p.id===id);
  modal(p?'案件を編集':'案件を追加',`<form class="dialog-form"><div class="form-field"><label for="project-name">案件名 <span class="required-mark">必須</span></label><input id="project-name" name="name" placeholder="例：A社 設備更新" value="${esc(p?.name)}" maxlength="120" required></div><div class="form-field"><label for="project-description">説明 <span class="muted">任意</span></label><textarea id="project-description" name="description" rows="3" maxlength="10000" placeholder="案件の目的や概要">${esc(p?.description)}</textarea></div><div class="form-field"><label>色</label><div class="color-options">${COLORS.map(color=>`<label class="color-option ${color===(p?.color||COLORS[0])?'selected':''}" style="--project-color:${color}"><input type="radio" name="color" value="${color}" ${color===(p?.color||COLORS[0])?'checked':''} aria-label="${color}"></label>`).join('')}</div></div><div class="modal-actions">${p?`<button type="button" class="button ghost" data-action="archive-project" data-id="${esc(p.id)}">${icon('archive')}案件を保管</button>`:''}<button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">${p?'保存':'案件を追加'}</button></div></form>`,async values=>{const result=await api(p?`projects/${encodeURIComponent(p.id)}`:'projects',p?'PATCH':'POST',values);closeModal();navigate('all',result.id);await refresh();notify(p?'案件を更新しました':'案件を追加しました');});
  document.querySelectorAll('.color-option input').forEach(input=>input.onchange=()=>document.querySelectorAll('.color-option').forEach(label=>label.classList.toggle('selected',label.querySelector('input').checked)));
}
function linkDialog(taskId=null,projectId=null){
  modal('資料へのリンクを追加',`<form class="dialog-form"><div class="form-field"><label for="link-kind">種類</label><select id="link-kind" name="kind"><option value="file">ファイル</option><option value="folder">フォルダー</option><option value="url">Webページ</option></select></div><div class="form-field"><label for="link-target">パスまたはURL <span class="required-mark">必須</span></label><div class="picker-row"><input id="link-target" name="target" placeholder="C:\\資料\\見積書.xlsx" maxlength="4000" required><button id="link-picker" type="button" class="button secondary" data-action="pick-link">参照…</button></div><p class="field-hint">ファイル・フォルダーは絶対パス、Webページは https://… を入力します。</p></div><div class="form-field"><label for="link-label">表示名 <span class="muted">任意</span></label><input id="link-label" name="label" placeholder="例：最新の見積書" maxlength="200"></div><div class="modal-actions"><button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">リンクを追加</button></div></form>`,async values=>{await api('links','POST',{...values,...(taskId?{task_id:taskId}:{project_id:projectId}),label:values.label.trim()||shortPath(values.target)});closeModal();await refresh();if(projectId)projectLinksDialog(projectId);notify('リンクを追加しました');});
  $('#link-picker').hidden=!native;
  $('#link-kind').onchange=()=>{$('#link-picker').hidden=!native||$('#link-kind').value==='url';$('#link-target').placeholder=$('#link-kind').value==='url'?'https://…':'C:\\資料\\…';};
}
function projectLinksDialog(id){const p=data.projects.find(p=>p.id===id);modal(`${p.name}の関連資料`,`<div class="resource-list">${linksFor(id,'project').map(resourceCard).join('')||'<p class="field-hint">案件で共通に使うフォルダーや資料を登録できます。</p>'}</div><div class="modal-actions"><button class="button secondary" data-action="new-link" data-project="${esc(id)}">${icon('plus')}リンクを追加</button><button class="button primary" data-action="close-modal">閉じる</button></div>`);$('#modal-root').dataset.projectLinks=id;}
function archivedDialog(){modal('保管した案件',`<p class="field-hint">案件を保管すると通常の一覧から隠れます。タスクやコメントは残ります。</p><div class="project-management">${data.projects.filter(p=>p.archived).map(p=>`<div class="resource-card"><span class="project-dot" style="--project-color:${esc(p.color)}"></span><div class="resource-info"><strong>${esc(p.name)}</strong><div class="field-hint">${data.tasks.filter(t=>t.project_id===p.id).length}件のタスク</div></div><button class="button secondary small" data-action="unarchive-project" data-id="${esc(p.id)}">一覧に戻す</button></div>`).join('')||'<p class="muted">保管した案件はありません。</p>'}</div><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);}
function storageDialog(){
  modal('保存先・バックアップ',`<p class="field-hint">設定したデータを次回起動時も自動で開きます。</p><div class="form-field"><label for="storage-path">現在のデータファイル</label><textarea id="storage-path" rows="2" readonly>${esc(data.storage?.path)}</textarea>${data.demo?'<p class="field-hint">サンプル用データです。通常のデータとは別に保存します。</p>':''}</div><div class="storage-choices"><button class="button secondary" data-action="select-storage" data-value="open">${icon('folder')}既存ファイルを開く</button><button class="button secondary" data-action="select-storage" data-value="create">${icon('plus')}新しいデータファイル</button></div><hr><div class="storage-choices"><button class="button secondary" data-action="backup">${icon('database')}バックアップを作成</button><button class="button secondary" data-action="export">${icon('download')}JSONで書き出す</button><button class="button ghost" data-action="import">${icon('upload')}JSONから復元</button><input id="import-file" type="file" accept=".json,application/json" hidden></div><p class="field-hint">バックアップは現在のデータファイルの近くに保存します。</p><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);
  $('#import-file').onchange=async event=>{const file=event.target.files[0];if(!file)return;try{const content=JSON.parse(await file.text());if(!confirm('現在のデータをJSONの内容で置き換えます。置き換え前のバックアップも作成します。続けますか？'))return;await api('import','POST',content);clearDetailDrafts();ui.selected=null;closeModal();await refresh();notify('JSONから復元しました');}catch(e){notify(`復元できませんでした。${e.message}`);}};
}
async function selectStorage(action){
  let path='';if(native)path=await new Promise(resolve=>native.chooseDatabase(action,resolve));
  else path=prompt(action==='open'?'開くデータファイルの絶対パスを入力してください':'新しく作成するデータファイルの絶対パスを入力してください','')||'';
  if(!path)return;
  await api('storage','POST',{path,action});clearDetailDrafts();ui.project=null;ui.selected=null;ui.view='all';ui.filter='all';ui.search='';$('#search').value='';closeModal();await refresh();notify('保存先を設定しました。次回もこのファイルを開きます。');
}
function helpDialog(){modal('案件ノートの使い方',`<div class="help-content"><p><strong>1. 案件を作る</strong><br>お客様や仕事ごとに整理します。案件名だけで始められます。</p><p><strong>2. タスクを追加する</strong><br>期限・状態・優先度は必要に応じて設定。タスクを選ぶと右側に詳細が開きます。</p><p><strong>3. コメントと資料を残す</strong><br>詳細の「コメント」「関連資料」から登録できます。案件共通の資料も登録できます。</p><p><strong>4. 終わったらチェック</strong><br>通常一覧から消えて「完了履歴」に残ります。間違えたときは取り消し、履歴から再開できます。</p><p><strong>保存先</strong><br>一度設定すると、次回も同じファイルを自動で開きます。データを別の場所へ移す際はコピー後に「既存ファイルを開く」で設定してください。</p><p class="field-hint">ショートカット：N タスク追加 ／ Ctrl+K 検索 ／ Esc 閉じる</p></div><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);}
async function complete(id){await saveTaskDraft(id);const previous=data.tasks.find(t=>t.id===id)?.status||'todo';await api(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:'done'});if(ui.selected===id)ui.selected=null;await refresh();notify('完了しました。履歴に残っています。','取り消す',()=>mutate(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:previous}));}
async function restore(id){await saveTaskDraft(id);const t=data.tasks.find(t=>t.id===id);const p=projectFor(t);if(p?.archived)await api(`projects/${encodeURIComponent(p.id)}`,'PATCH',{archived:false});await api(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:'todo'});ui.selected=null;await refresh();notify('タスクを再開しました');}
document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action]');
  if(button){event.stopPropagation();const d=button.dataset;try{
    switch(d.action){
      case 'navigate':navigate(d.view);break;
      case 'project':navigate('all',d.id);break;
      case 'project-history':navigate('history',d.id);break;
      case 'back-project':navigate('all',ui.project);break;
      case 'filter':ui.filter=d.value;render();break;
      case 'layout':ui.layout=d.value;render();break;
      case 'new-task':taskDialog(d.project||ui.project,d.status||'todo');break;
      case 'new-project':projectDialog();break;
      case 'edit-project':projectDialog(d.id);break;
      case 'complete':button.disabled=true;await complete(d.id);break;
      case 'restore':button.disabled=true;await restore(d.id);break;
      case 'close-detail':ui.selected=null;render();break;
      case 'detail-tab':ui.detailTab=d.value;renderDetail();break;
      case 'close-modal':closeModal();break;
      case 'new-link':linkDialog(d.task||null,d.project||null);break;
      case 'project-links':projectLinksDialog(d.id);break;
      case 'pick-link':{const kind=$('#link-kind').value;const path=await new Promise(resolve=>native[kind==='folder'?'chooseFolder':'chooseFile'](resolve));if(path){$('#link-target').value=path;if(!$('#link-label').value)$('#link-label').value=shortPath(path);}break;}
      case 'open-link':await api('open','POST',{id:d.id});break;
      case 'remove-link':{const id=$('#modal-root').dataset.projectLinks;await mutate(`links/${encodeURIComponent(d.id)}`,'DELETE',undefined,'リンクを解除しました');if($('#modal-root dialog')&&id)projectLinksDialog(id);break;}
      case 'archive-project':if(confirm('この案件を保管しますか？ タスクと記録は残り、あとから一覧に戻せます。')){await api(`projects/${encodeURIComponent(d.id)}`,'PATCH',{archived:true});closeModal();navigate('all');await refresh();notify('案件を保管しました');}break;
      case 'unarchive-project':await mutate(`projects/${encodeURIComponent(d.id)}`,'PATCH',{archived:false},'案件を一覧に戻しました');archivedDialog();break;
      case 'archived':archivedDialog();break;
      case 'storage':storageDialog();break;
      case 'select-storage':await selectStorage(d.value);break;
      case 'backup':{const result=await api('backup','POST',{});notify(`バックアップを作成しました：${result.filename}`);break;}
      case 'export':{const response=await fetch('/api/export');if(!response.ok)throw new Error('書き出せませんでした');const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=`案件ノート-${today()}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);break;}
      case 'import':$('#import-file').click();break;
      case 'help':helpDialog();break;
    }
  }catch(e){button.disabled=false;notify(e.message);}return;}
  const row=event.target.closest('[data-task-id]');if(row){ui.selected=row.dataset.taskId;ui.detailTab='comments';renderContent();renderDetail();}
});
document.addEventListener('keydown',event=>{
  const typing=event.target.matches('input,textarea,select,[contenteditable]');
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();$('#search').focus();}
  if(event.key==='Escape'){if($('#modal-root dialog'))closeModal();else if(ui.selected){ui.selected=null;render();}}
  if(!typing&&!event.ctrlKey&&!event.metaKey&&event.key.toLowerCase()==='n'&&!$('#modal-root dialog')){event.preventDefault();taskDialog();}
  if((event.key==='Enter'||event.key===' ')&&event.target.matches('[data-task-id]')){event.preventDefault();event.target.click();}
});
$('#search').addEventListener('input',event=>{ui.search=event.target.value.trim();renderContent();$('#status-text').textContent=`${filteredTasks().length}件を表示 · 検索中`;});
$('#sort').addEventListener('change',event=>{ui.sort=event.target.value;renderContent();});
async function initNative(){
  if(!window.qt?.webChannelTransport)return;
  await new Promise(resolve=>{const script=document.createElement('script');script.src='qrc:///qtwebchannel/qwebchannel.js';script.onload=resolve;script.onerror=resolve;document.head.append(script);});
  if(window.QWebChannel)await new Promise(resolve=>new QWebChannel(qt.webChannelTransport,channel=>{
    native=channel.objects.native||channel.objects.nativeBridge;
    native?.themeChanged?.connect(theme=>{nativeTheme=theme;applyTheme(theme);});
    if(native?.getTheme)native.getTheme(theme=>{nativeTheme=theme;applyTheme(theme);resolve();});else resolve();
  }));
}
themeQuery.addEventListener('change',event=>{if(!nativeTheme)applyTheme(event.matches?'dark':'light');});
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
$('#brand-icon').innerHTML=icon('check');
(async()=>{try{await initNative();await refresh();}catch(e){$('#task-content').innerHTML=`<div class="empty-state"><h2>データを読み込めませんでした</h2><p>${esc(e.message)}</p><button class="button secondary" onclick="location.reload()">再読み込み</button></div>`;notify(e.message);}})();
