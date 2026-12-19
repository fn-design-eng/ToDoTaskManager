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
  grip:'<circle cx="8" cy="5" r="1"/><circle cx="16" cy="5" r="1"/><circle cx="8" cy="12" r="1"/><circle cx="16" cy="12" r="1"/><circle cx="8" cy="19" r="1"/><circle cx="16" cy="19" r="1"/>',trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',spark:'<path d="m12 3 3 6 6 3-6 3-3 6-3-6-6-3 6-3 3-6Z"/>'
};
const icon = name => `<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONS[name] || ICONS.file}</svg>`;
const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $ = selector => document.querySelector(selector);
const today = () => {const d=new Date(); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const dayAfter = n => {const d=new Date(); d.setDate(d.getDate()+n); return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;};
const STATUS = {todo:'未着手',doing:'進行中',waiting:'確認待ち',done:'完了'};
const UNASSIGNED = {id:'__unassigned__',name:'未分類',description:'',color:'#808080',archived:false};
const TASK_ROW = '.task-row[data-task-id], .board-card[data-task-id], .history-row[data-task-id]';
const COLORS = ['#28735e','#557bbb','#b58646','#9771b0','#bb7276','#687580'];
const detailTaskId = new URLSearchParams(location.hash.slice(1)).get('detail');
const detailWindowMode = Boolean(detailTaskId);
document.body.classList.toggle('detail-window',detailWindowMode);
let data = {projects:[],tasks:[],comments:[],links:[],events:[],storage:{path:''}};
let ui = {view:'all',project:null,filter:'all',layout:'list',sort:'manual',search:'',selected:null,detailTab:'comments'};
if(detailWindowMode)ui.selected=detailTaskId;
let native = null;
let nativeTheme = null;
const themeQuery = window.matchMedia('(prefers-color-scheme: dark)');
let toastTimer;
let busy = false;
const detailDrafts = new Map();
const commentDrafts = new Map();
const inlineDrafts = new Map();
const inlineSaves = new Map();
const quickDrafts = new Map();
let folding = false;
let initialWindowFitted = false;
let detailWindowFitted = false;
let detailClosing = false;
let detailFitFrame = 0;
let detailResizeObserver = null;

function captureDetailDraft(){
  const id=$('#detail-panel').dataset.detailTaskId;
  if(!id)return;
  const form=$('#detail-form');
  if(form?.dataset.dirty)detailDrafts.set(id,Object.fromEntries(new FormData(form)));
  const comment=$('#comment-form');
  if(comment){const text=comment.elements.body.value;if(text)commentDrafts.set(id,text);else commentDrafts.delete(id);}
}
function clearDetailDrafts(){detailDrafts.clear();commentDrafts.clear();inlineDrafts.clear();quickDrafts.clear();$('#detail-panel').replaceChildren();delete $('#detail-panel').dataset.detailTaskId;}
async function saveTaskDraft(id){
  await saveInlineTitle(id);
  captureDetailDraft();
  const values=detailDrafts.get(id);
  if(!values)return;
  await api(`tasks/${encodeURIComponent(id)}`,'PATCH',values);
  Object.assign(data.tasks.find(t=>t.id===id)||{},values);
  detailDrafts.delete(id);
  const form=$('#detail-form');
  if($('#detail-panel').dataset.detailTaskId===id&&form){
    delete form.dataset.dirty;
    form.elements.save.disabled=true;
  }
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
  if(action) $('.toast-action').onclick=async event=>{const button=event.currentTarget;button.disabled=true;clearTimeout(toastTimer);try{await action();if(button.isConnected)$('#toast-root').replaceChildren();}catch(e){notify(e.message);}};
  toastTimer=setTimeout(()=>$('#toast-root').replaceChildren(),action?12000:6500);
}
async function mutate(path,method,body,message){const result=await api(path,method,body);await refresh();if(message)notify(message);return result;}
const allProjects = () => {
  const projects=[UNASSIGNED,...data.projects.filter(p=>p.id!==UNASSIGNED.id)];
  const order=new Map((data.ui_settings?.project_order||[]).map((id,index)=>[id,index]));
  return projects.sort((a,b)=>(order.get(a.id)??Infinity)-(order.get(b.id)??Infinity));
};
const projectFor = task => allProjects().find(p=>p.id===task.project_id);
const activeProjects = () => allProjects().filter(p=>!p.archived);
const activeTasks = () => data.tasks.filter(t=>t.status!=='done' && !projectFor(t)?.archived);
const commentsFor = id => data.comments.filter(c=>c.task_id===id);
const linksFor = (id,type='task') => data.links.filter(l=>l[`${type}_id`]===id);
function dateLabel(date){if(!date)return '';if(date===today())return '今日';if(date===dayAfter(1))return '明日';const d=new Date(`${date}T00:00:00`);return `${d.getMonth()+1}/${d.getDate()}`;}
function timestamp(value){const d=new Date(value);return Number.isNaN(d.getTime())?'':d.toLocaleString('ja-JP',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});}
function shortPath(path){return path.split(/[\\/]/).pop()||path;}
function navigate(view,project=null){ui.view=view;ui.project=project;ui.filter='all';ui.selected=null;render();}
function taskOrder(a,b){return (a.sort_order??0)-(b.sort_order??0)||a.created_at.localeCompare(b.created_at)||a.id.localeCompare(b.id);}
function collapsedProjects(){return new Set(data.ui_settings?.collapsed_projects||[]);}
async function toggleGroup(id){
  if(folding||data.recovery)return;
  folding=true;
  const previous=[...collapsedProjects()];const next=new Set(previous);
  if(next.has(id))next.delete(id);else next.add(id);
  try{
    if(ui.selected&&data.tasks.find(t=>t.id===ui.selected)?.project_id===id){await saveTaskDraft(ui.selected);ui.selected=null;}
    data.ui_settings={...data.ui_settings,collapsed_projects:[...next]};renderContent();
    await api('ui-settings','POST',{collapsed_projects:[...next]});
  }catch(e){data.ui_settings={...data.ui_settings,collapsed_projects:previous};renderContent();notify(e.message);}
  finally{folding=false;}
}
async function saveInlineTitle(id){
  if(inlineSaves.has(id)){await inlineSaves.get(id);if(inlineDrafts.has(id))return saveInlineTitle(id);return;}
  if(!inlineDrafts.has(id))return;
  const title=inlineDrafts.get(id).trim();
  if(!title)throw new Error('タスク名を入力してください');
  const pending=(async()=>{
    const result=await api(`tasks/${encodeURIComponent(id)}`,'PATCH',{title});
    Object.assign(data.tasks.find(t=>t.id===id)||{},result);
    if(inlineDrafts.get(id)?.trim()===title){inlineDrafts.delete(id);const input=document.querySelector(`[data-inline-title="${CSS.escape(id)}"]`);if(input)input.value=title;}
    updateStatus();
  })();
  inlineSaves.set(id,pending);
  try{await pending;}finally{inlineSaves.delete(id);}
}
function updateStatus(){
  $('#status-text').textContent=data.recovery?'保存先を確認してください':inlineDrafts.size?'タスク名に未保存の変更があります':`${filteredTasks().length}件${ui.search?' · 検索中':''}`;
}
async function addQuickTasks(form,titles){
  const group=form.dataset.projectId;
  const values=titles.map(t=>t.trim().replace(/^[□☐・]\s*/, '')).filter(Boolean);
  if(!values.length)return;
  if(values.some(t=>t.length>300)){notify('タスク名は300文字以内で入力してください');return;}
  await submitOnce(form,async()=>{
    let added=0;
    try{for(const title of values){await api('tasks','POST',{project_id:group,title});added++;}}
    finally{
      const remaining=values.slice(added).join('\n');
      if(remaining)quickDrafts.set(group,remaining);else quickDrafts.delete(group);
      await refresh();
      document.querySelector(`.quick-task-add[data-project-id="${CSS.escape(group)}"] input`)?.focus();
    }
  });
}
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
  return tasks.sort((a,b)=>ui.view==='history'?(b.completed_at||'').localeCompare(a.completed_at||''):taskOrder(a,b));
}
function render(){
  applyTheme(nativeTheme||(themeQuery.matches?'dark':'light'));
  if(detailWindowMode){renderDetail();return;}
  renderNav();renderContent();
  $('#demo-badge').hidden=!data.demo;
  $('#storage-label').textContent=data.demo?'サンプルデータ':data.recovery?'保存先を確認してください':'PC内に保存';
  $('#storage-label').title=data.storage?.path||'';
  const banner=$('#recovery-banner');banner.hidden=!data.recovery;
  if(data.recovery)banner.innerHTML=`${icon('database')}<span>${esc(data.startup_error||'設定したデータファイルを開けません。保存先を確認してください。')}</span><button class="button small secondary" data-action="storage">保存先を設定</button>`;
  updateStatus();
}
function applyTheme(theme){
  data.theme=theme==='dark'?'dark':'light';
  document.documentElement.dataset.theme=data.theme;
  document.querySelector('meta[name="color-scheme"]').content=data.theme;
  const label=data.theme==='dark'?'ダーク':'通常';
  $('#theme-status').innerHTML=icon(data.theme==='dark'?'moon':'sun')+`<span>${label}</span>`;
}
function renderNav(){
  $('#primary-nav').innerHTML=[['all','タスク'],['history','完了履歴']].map(([view,label])=>`<button class="nav-item ${ui.view===view?'active':''}" data-action="navigate" data-view="${view}" aria-pressed="${ui.view===view}">${label}</button>`).join('');
  $('.new-group').hidden=ui.view==='history'||data.recovery;
}
function taskRow(t){
  const title=inlineDrafts.get(t.id)??t.title;
  const date=t.due_date?`<span class="due-label ${t.due_date<today()?'overdue':''}">${dateLabel(t.due_date)}</span>`:'';
  const memo=t.description||commentsFor(t.id).length||linksFor(t.id).length;
  return `<div class="task-item"><div class="task-row ${ui.selected===t.id?'selected':''}" data-task-id="${esc(t.id)}"><button class="drag-handle icon-button" data-drag-task="${esc(t.id)}" aria-label="${esc(t.title)}を移動" title="ドラッグで移動・上下キーで並べ替え">${icon('grip')}</button><button class="complete-button" data-action="complete" data-id="${esc(t.id)}" aria-label="${esc(t.title)}を完了" title="完了にする"></button><input class="task-inline-title" data-inline-title="${esc(t.id)}" aria-label="タスク名" maxlength="300" title="${esc(title)}" value="${esc(title)}">${date}<button class="task-details text-button" data-action="toggle-detail" data-id="${esc(t.id)}" aria-expanded="${ui.selected===t.id}">${memo?'メモ':'詳細'}${icon('arrow')}</button></div><div class="task-detail-slot" data-detail-slot="${esc(t.id)}"></div></div>`;
}
function renderContent(){
  if(detailWindowMode){renderDetail();return;}
  captureDetailDraft();
  $('#detail-parking').append($('#detail-panel'));
  const tasks=filteredTasks();let html='';
  if(ui.view==='history'){
    const days=new Map();tasks.forEach(t=>{const day=new Date(t.completed_at).toLocaleDateString('ja-JP');if(!days.has(day))days.set(day,[]);days.get(day).push(t);});
    html=[...days].map(([day,items])=>`<section class="history-group"><h2 class="history-date">${esc(day)}</h2>${items.map(t=>`<div class="task-item"><div class="history-row" data-task-id="${esc(t.id)}"><span class="history-check">${icon('check')}</span><div class="history-info"><div class="history-title">${esc(t.title)}</div><div class="history-meta">${esc(projectFor(t)?.name)}</div></div><button class="text-button" data-action="toggle-detail" data-id="${esc(t.id)}">詳細</button><button class="button ghost small" data-action="restore" data-id="${esc(t.id)}">戻す</button></div><div class="task-detail-slot" data-detail-slot="${esc(t.id)}"></div></div>`).join('')}</section>`).join('')||'<p class="empty-state">完了履歴はありません</p>';
  }else{
    const folded=collapsedProjects();
    const projects=activeProjects().filter(p=>(!ui.project||p.id===ui.project)&&(!ui.search||tasks.some(t=>t.project_id===p.id)));
    html=projects.map(p=>{
      const items=tasks.filter(t=>t.project_id===p.id);const closed=folded.has(p.id);
      return `<section class="project-group ${closed?'collapsed':''}" data-project-id="${esc(p.id)}" style="--project-color:${esc(p.color)}"><div class="group-header"><button class="project-drag-handle drag-handle icon-button" data-drag-project="${esc(p.id)}" aria-label="${esc(p.name)}の分類を移動" title="分類をドラッグで移動・上下キーで並べ替え">${icon('grip')}</button><button class="group-heading" data-action="toggle-group" data-id="${esc(p.id)}" aria-expanded="${!closed}" aria-controls="group-${esc(p.id)}"><span class="group-toggle-icon">${icon('arrow')}</span><h2>${esc(p.name)}</h2><span class="group-count">${items.length}</span></button><div class="group-actions"><button class="icon-button" data-action="project-links" data-id="${esc(p.id)}" title="分類の資料" aria-label="${esc(p.name)}の資料">${icon('folder')}</button>${p.id===UNASSIGNED.id?'':`<button class="icon-button" data-action="edit-project" data-id="${esc(p.id)}" title="分類を編集" aria-label="${esc(p.name)}を編集">${icon('edit')}</button>`}</div></div><div class="group-body" id="group-${esc(p.id)}" ${closed?'hidden':''}><div class="task-list">${items.map(taskRow).join('')}</div><form class="quick-task-add" data-project-id="${esc(p.id)}"><input name="title" aria-label="${esc(p.name)}にタスクを追加" placeholder="タスクを追加" maxlength="300" autocomplete="off" value="${esc(quickDrafts.get(p.id)||'')}"><button type="submit" class="text-button">追加</button></form></div></section>`;
    }).join('')||(ui.search?'<p class="empty-state">該当するタスクはありません</p>':'');
  }
  $('#task-content').innerHTML=html;
  renderDetail();
  updateStatus();
}
function renderDetail(){
  closeSelectMenu?.(false);
  captureDetailDraft();
  const t=data.tasks.find(t=>t.id===ui.selected);const panel=$('#detail-panel');
  const slot=detailWindowMode?$('#task-content'):t?document.querySelector(`[data-detail-slot="${CSS.escape(t.id)}"]`):null;panel.hidden=!t||!slot;
  if(slot)slot.append(panel);
  if(!t){panel.replaceChildren();delete panel.dataset.detailTaskId;return;}
  panel.dataset.detailTaskId=t.id;
  const optionsOpen=panel.querySelector('.task-options')?.open||false;
  const p=projectFor(t);const done=t.status==='done';
  panel.innerHTML=`<div class="detail-header"><span class="detail-project"><span class="project-dot" style="--project-color:${esc(p?.color)}"></span>${esc(p?.name)}</span><div class="detail-actions"><button type="button" class="button secondary small" data-action="close-detail">キャンセル</button><button type="submit" name="save" form="detail-form" class="button primary small" disabled>保存</button></div></div><div class="detail-scroll"><form id="detail-form">${done||detailWindowMode?`<textarea class="detail-title" name="title" aria-label="タスク名" rows="2" maxlength="300" required>${esc(t.title)}</textarea>`:''}<details class="task-options"><summary>その他</summary><div class="detail-properties"><div class="property-row"><label class="property-label" for="detail-status">${icon('clock')}状態</label><select id="detail-status" class="property-input" name="status">${Object.entries(STATUS).filter(([s])=>s!=='done'||done).map(([s,label])=>`<option value="${s}" ${t.status===s?'selected':''}>${label}</option>`).join('')}</select></div><div class="property-row"><label class="property-label" for="detail-project">${icon('layers')}分類</label><select id="detail-project" class="property-input" name="project_id">${allProjects().filter(p=>!p.archived||p.id===t.project_id).map(p=>`<option value="${esc(p.id)}" ${p.id===t.project_id?'selected':''}>${esc(p.name)}</option>`).join('')}</select></div><div class="property-row"><label class="property-label" for="detail-date">${icon('calendar')}期限</label>${dateField('detail-date',t.due_date,'property-input')}</div><div class="property-row"><label class="property-label" for="detail-priority">${icon('flag')}優先度</label><select id="detail-priority" class="property-input" name="priority"><option value="normal" ${t.priority==='normal'?'selected':''}>通常</option><option value="high" ${t.priority==='high'?'selected':''}>優先</option></select></div></div></details><label class="detail-description"><span>メモ</span><textarea name="description" rows="3" placeholder="メモ" maxlength="20000">${esc(t.description)}</textarea></label></form><div class="detail-tabs">${[['comments','コメント',commentsFor(t.id).length],['links','関連資料',linksFor(t.id).length],['activity','記録','']].map(([tab,label,n])=>`<button class="detail-tab ${ui.detailTab===tab?'active':''}" data-action="detail-tab" data-value="${tab}">${label}${n!==''?`<span>${n}</span>`:''}</button>`).join('')}</div><div id="detail-tab-content">${renderDetailTab(t)}</div></div><div class="detail-footer">${done?`完了 ${timestamp(t.completed_at)}`:`追加 ${timestamp(t.created_at)}`}<span>変更 ${timestamp(t.updated_at)}</span></div><div class="detail-delete-bar"><button class="task-delete" data-action="delete-task" data-id="${esc(t.id)}">${icon('trash')}タスクを削除</button></div>`;
  const form=$('#detail-form');
  $('.task-options').open=optionsOpen;
  const draft=detailDrafts.get(t.id);
  const markDirty=()=>{form.dataset.dirty='true';form.elements.save.disabled=false;};
  if(draft){for(const [name,value] of Object.entries(draft)){const input=form.elements.namedItem(name);if(input)input.value=value;}markDirty();}
  enhanceSelects(panel);
  form.addEventListener('input',markDirty);
  form.onsubmit=async event=>{
    event.preventDefault();
    if(detailClosing||!form.dataset.dirty)return;
    await submitOnce(form,async()=>{
      panel.inert=true;
      try{
        await saveTaskDraft(t.id);
        if(detailWindowMode)closeDetail();
        else{await refresh();notify('変更を保存しました');}
      }finally{panel.inert=false;}
    });
  };
  const comment=$('#comment-form');if(comment){
    comment.elements.body.value=commentDrafts.get(t.id)||'';
    comment.onsubmit=async event=>{event.preventDefault();await submitOnce(comment,async()=>{const body=new FormData(comment).get('body').trim();if(!body)return;await api('comments','POST',{task_id:t.id,body});comment.elements.body.value='';commentDrafts.delete(t.id);await refresh();notify('コメントを保存しました');});};
  }
  if(detailWindowMode){
    expandDetailTextareas();
    if(!detailResizeObserver){detailResizeObserver=new ResizeObserver(fitDetailWindow);detailResizeObserver.observe(panel);}
    fitDetailWindow();
  }
}
function renderDetailTab(t){
  if(ui.detailTab==='comments')return `<div class="comment-list">${commentsFor(t.id).map(c=>`<article class="comment"><div class="avatar">自</div><div class="comment-body"><div class="comment-top"><strong>自分</strong><time>${timestamp(c.created_at)}</time></div><div class="comment-text">${esc(c.body)}</div></div></article>`).join('')||'<p class="field-hint">コメントはありません</p>'}</div><form id="comment-form" class="comment-form"><textarea name="body" placeholder="コメント" rows="3" maxlength="10000" required aria-label="コメント"></textarea><div class="comment-actions"><button class="button primary small" type="submit">コメントを追加</button></div></form>`;
  if(ui.detailTab==='links')return `<div class="resource-list">${linksFor(t.id).map(resourceCard).join('')||'<p class="field-hint">関連資料はありません</p>'}</div><button class="button secondary" data-action="new-link" data-task="${esc(t.id)}">${icon('plus')}資料へのリンクを追加</button><p class="drop-hint">ファイル・フォルダーをドロップして追加</p>`;
  return `<div class="activity-list">${data.events.filter(e=>e.task_id===t.id).sort((a,b)=>b.created_at.localeCompare(a.created_at)).map(e=>`<div class="activity-item"><span class="activity-dot"></span><div class="activity-text">${esc(e.body)}<time>${timestamp(e.created_at)}</time></div></div>`).join('')||'<p class="field-hint">操作の記録はまだありません。</p>'}</div>`;
}
async function openDetail(id){
  if(native?.openTaskDetail&&!detailWindowMode){
    await saveInlineTitle(id);
    if(native===window.ttmDesktop)native.openTaskDetail(id,data.storage?.path||'');
    else native.openTaskDetail(id);
  }else{
    ui.selected=ui.selected===id?null:id;ui.detailTab='comments';renderContent();
  }
}
function closeDetail(){
  const form=$('#detail-form');
  if(form)delete form.dataset.dirty;
  detailDrafts.delete(ui.selected);
  captureDetailDraft();
  if(detailWindowMode&&native?.finishDetailClose){
    detailClosing=true;
    native.finishDetailClose(commentDrafts.get(ui.selected)||'');
  }else{
    ui.selected=null;
    render();
  }
}
function requestDetailClose(){
  if(detailClosing||(!detailWindowMode&&!ui.selected))return;
  if(busy){notify('保存処理が終わるまでお待ちください');return;}
  closeDetail();
}
function showTaskDeleted(result){
  notify('タスクを削除しました','取り消す',async()=>{
    await api('tasks/restore-deleted','POST',{undo_token:result.undo_token});
    await refresh();
  });
}
async function deleteTask(id){
  if(busy||detailClosing)return;
  busy=true;
  const panel=$('#detail-panel');
  captureDetailDraft();
  const comment=commentDrafts.get(id)||'';
  panel.inert=true;
  try{
    if(inlineSaves.has(id))await inlineSaves.get(id);
    const result=await api(`tasks/${encodeURIComponent(id)}`,'DELETE');
    detailDrafts.delete(id);inlineDrafts.delete(id);
    if(detailWindowMode&&native?.finishTaskDelete){
      detailClosing=true;
      native.finishTaskDelete(JSON.stringify(result),comment);
    }else{
      ui.selected=null;panel.replaceChildren();delete panel.dataset.detailTaskId;
      await refresh();showTaskDeleted(result);
    }
  }finally{busy=false;panel.inert=false;}
}
function expandDetailTextareas(){
  if(!detailWindowMode)return;
  document.querySelectorAll('#detail-panel textarea').forEach(input=>{
    input.style.height='auto';input.style.height=`${input.scrollHeight+2}px`;
  });
}
function fitDetailWindow(){
  if(!detailWindowMode)return;
  const desktop=native===window.ttmDesktop&&native;
  if(desktop)clearTimeout(detailFitFrame);
  else cancelAnimationFrame(detailFitFrame);
  const schedule=desktop?setTimeout:requestAnimationFrame;
  detailFitFrame=schedule(()=>{
    const panel=$('#detail-panel');if(panel.hidden)return;
    const style=getComputedStyle($('#main'));
    const height=Math.ceil(panel.getBoundingClientRect().height+parseFloat(style.paddingTop)+parseFloat(style.paddingBottom)+2);
    if(native?.fitDetailHeight)native.fitDetailHeight(height,()=>{detailWindowFitted=true;});
    else detailWindowFitted=true;
  });
}
document.addEventListener('input',event=>{
  if(detailWindowMode&&event.target.matches('#detail-panel textarea'))expandDetailTextareas();
});
function resourceCard(l){return `<div class="resource-card"><span class="resource-icon">${icon(l.kind==='url'?'link':l.kind)}</span><div class="resource-info"><button class="resource-label text-button" data-action="open-link" data-id="${esc(l.id)}">${esc(l.label)}${icon('external')}</button><div class="resource-target" title="${esc(l.target)}">${esc(l.target)}</div></div><button class="icon-button" data-action="remove-link" data-id="${esc(l.id)}" aria-label="${esc(l.label)}のリンクを解除" title="リンクを解除">${icon('close')}</button></div>`;}
async function submitOnce(form,fn){if(busy)return;busy=true;const buttons=[...form.querySelectorAll('button[type="submit"]')];buttons.forEach(b=>b.disabled=true);try{await fn();}catch(e){notify(e.message);}finally{busy=false;buttons.forEach(b=>b.disabled=false);}}
function modal(title,content,callback=null){
  $('#modal-root').innerHTML=`<dialog class="modal"><div class="modal-heading"><h2>${esc(title)}</h2><button class="icon-button modal-close" data-action="close-modal" aria-label="閉じる">${icon('close')}</button></div>${content}</dialog>`;
  const dialog=$('#modal-root dialog');enhanceSelects(dialog);dialog.showModal();dialog.addEventListener('click',e=>{if(e.target===dialog){const r=dialog.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)closeModal();}});
  const form=dialog.querySelector('form');if(form&&callback)form.onsubmit=async e=>{e.preventDefault();await submitOnce(form,()=>callback(Object.fromEntries(new FormData(form)),form));};
  setTimeout(()=>dialog.querySelector('input:not([type="hidden"]),textarea,button')?.focus(),0);
}
function closeModal(){closeSelectMenu?.();$('#modal-root dialog')?.close();$('#modal-root').replaceChildren();delete $('#modal-root').dataset.projectLinks;}
function taskDialog(projectId=ui.project,status='todo'){
  projectId=projectId||UNASSIGNED.id;
  modal('タスクを追加',`<form class="dialog-form"><div class="form-field"><label for="new-title">タスク名 <span class="required-mark">必須</span></label><input id="new-title" name="title" placeholder="例：備品を発注" maxlength="300" required></div><div class="form-field"><label for="new-project">分類</label><select id="new-project" name="project_id">${activeProjects().map(p=>`<option value="${esc(p.id)}" ${p.id===projectId?'selected':''}>${esc(p.name)}</option>`).join('')}</select></div><div class="form-grid"><div class="form-field"><label for="new-date">期限 <span class="muted">任意</span></label>${dateField('new-date')}</div><div class="form-field"><label for="new-status">状態</label><select id="new-status" name="status">${['todo','doing','waiting'].map(s=>`<option value="${s}" ${s===status?'selected':''}>${STATUS[s]}</option>`).join('')}</select></div></div><div class="form-field"><label for="new-description">メモ <span class="muted">任意</span></label><textarea id="new-description" name="description" rows="3" placeholder="メモ" maxlength="20000"></textarea></div><input type="hidden" name="priority" value="normal"><div class="modal-actions"><button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">タスクを追加</button></div></form>`,async values=>{const t=await api('tasks','POST',values);closeModal();ui.selected=t.id;ui.detailTab='comments';await refresh();notify('タスクを追加しました');});
}
function projectDialog(id=null){
  const p=data.projects.find(p=>p.id===id);
  modal(p?'分類を編集':'分類を追加',`<form class="dialog-form"><div class="form-field"><label for="project-name">分類名 <span class="required-mark">必須</span></label><input id="project-name" name="name" placeholder="例：庶務、設備更新" value="${esc(p?.name)}" maxlength="120" required></div><div class="form-field"><label for="project-description">説明 <span class="muted">任意</span></label><textarea id="project-description" name="description" rows="3" maxlength="10000" placeholder="説明">${esc(p?.description)}</textarea></div><div class="form-field"><label>色</label><div class="color-options">${COLORS.map(color=>`<label class="color-option ${color===(p?.color||COLORS[0])?'selected':''}" style="--project-color:${color}"><input type="radio" name="color" value="${color}" ${color===(p?.color||COLORS[0])?'checked':''} aria-label="${color}"></label>`).join('')}</div></div><div class="modal-actions">${p?`<button type="button" class="button ghost" data-action="archive-project" data-id="${esc(p.id)}">${icon('archive')}分類を保管</button>`:''}<button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">${p?'保存':'分類を追加'}</button></div></form>`,async values=>{const result=await api(p?`projects/${encodeURIComponent(p.id)}`:'projects',p?'PATCH':'POST',values);closeModal();navigate('all');await refresh();document.querySelector(`[data-project-id="${CSS.escape(result.id)}"]`)?.scrollIntoView({block:'nearest'});notify(p?'分類を更新しました':'分類を追加しました');});
  document.querySelectorAll('.color-option input').forEach(input=>input.onchange=()=>document.querySelectorAll('.color-option').forEach(label=>label.classList.toggle('selected',label.querySelector('input').checked)));
}
function linkDialog(taskId=null,projectId=null){
  modal('資料へのリンクを追加',`<form class="dialog-form"><div class="form-field"><label for="link-kind">種類</label><select id="link-kind" name="kind"><option value="file">ファイル</option><option value="folder">フォルダー</option><option value="url">Webページ</option></select></div><div class="form-field"><label for="link-target">パスまたはURL <span class="required-mark">必須</span></label><div class="picker-row"><input id="link-target" name="target" placeholder="C:\\資料\\見積書.xlsx" maxlength="4000" required><button id="link-picker" type="button" class="button secondary" data-action="pick-link">参照…</button></div><p class="field-hint">パス・URLを貼り付け、またはファイル・フォルダーを1件ドロップ</p></div><div class="form-field"><label for="link-label">表示名 <span class="muted">任意</span></label><input id="link-label" name="label" placeholder="例：最新の見積書" maxlength="200"></div><div class="modal-actions"><button type="button" class="button secondary" data-action="close-modal">キャンセル</button><button type="submit" class="button primary">リンクを追加</button></div></form>`,async values=>{values.target=normalizeLinkTarget(values.target);await api('links','POST',{...values,...(taskId?{task_id:taskId}:{project_id:projectId}),label:values.label.trim()||shortPath(values.target)});closeModal();await refresh();if(projectId)projectLinksDialog(projectId);notify('リンクを追加しました');});
  $('#link-picker').hidden=!native;
  $('#link-kind').onchange=()=>{$('#link-picker').hidden=!native||$('#link-kind').value==='url';$('#link-target').placeholder=$('#link-kind').value==='url'?'https://…':'C:\\資料\\…';};
}
function projectLinksDialog(id){const p=allProjects().find(p=>p.id===id);modal(`${p.name}の関連資料`,`<p class="drop-hint">ファイル・フォルダーをドロップして追加</p><div class="resource-list">${linksFor(id,'project').map(resourceCard).join('')||'<p class="field-hint">関連資料はありません</p>'}</div><div class="modal-actions"><button class="button secondary" data-action="new-link" data-project="${esc(id)}">${icon('plus')}リンクを追加</button><button class="button primary" data-action="close-modal">閉じる</button></div>`);$('#modal-root').dataset.projectLinks=id;}
function archivedDialog(){modal('保管した分類',`<p class="field-hint">分類を保管すると通常の一覧から隠れます。タスクやコメントは残ります。</p><div class="project-management">${data.projects.filter(p=>p.archived).map(p=>`<div class="resource-card"><span class="project-dot" style="--project-color:${esc(p.color)}"></span><div class="resource-info"><strong>${esc(p.name)}</strong><div class="field-hint">${data.tasks.filter(t=>t.project_id===p.id).length}件のタスク</div></div><button class="button secondary small" data-action="unarchive-project" data-id="${esc(p.id)}">一覧に戻す</button></div>`).join('')||'<p class="muted">保管した分類はありません。</p>'}</div><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);}
function storageDialog(){
  modal('保存先・バックアップ',`<p class="field-hint">設定したデータを次回起動時も自動で開きます。</p>${data.storage?.can_copy_to_profile?'<p class="field-hint">旧版のファイルを「標準の保存先にコピー」で取り込むと、アプリのフォルダーを移動しても同じデータを開けます。</p>':''}<div class="form-field"><label for="storage-path">現在のデータファイル</label><textarea id="storage-path" rows="2" readonly>${esc(data.storage?.path)}</textarea>${data.demo?'<p class="field-hint">サンプル用データです。通常のデータとは別に保存します。</p>':''}</div><div class="storage-choices"><button class="button secondary" data-action="select-storage" data-value="open">${icon('folder')}既存ファイルを開く</button><button class="button secondary" data-action="select-storage" data-value="create">${icon('plus')}新しいデータファイル</button>${data.storage?.can_copy_to_profile?`<button class="button secondary" data-action="select-storage" data-value="copy-to-profile">${icon('database')}標準の保存先にコピー</button>`:''}</div><hr><div class="storage-choices"><button class="button secondary" data-action="backup">${icon('database')}バックアップを作成</button><button class="button secondary" data-action="export">${icon('download')}JSONで書き出す</button><button class="button ghost" data-action="import">${icon('upload')}JSONから復元</button><input id="import-file" type="file" accept=".json,application/json" hidden></div><p class="field-hint">バックアップは現在のデータファイルの近くに保存します。</p><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);
  $('#import-file').onchange=async event=>{const file=event.target.files[0];if(!file)return;try{const content=JSON.parse(await file.text());if(!confirm('現在のデータをJSONの内容で置き換えます。置き換え前のバックアップも作成します。続けますか？'))return;await api('import','POST',content);clearDetailDrafts();ui.selected=null;closeModal();await refresh();notify('JSONから復元しました');}catch(e){notify(`復元できませんでした。${e.message}`);}};
}
async function selectStorage(action){
  const pickerAction=action==='create'?'create':'open';
  let path='';if(native)path=await new Promise(resolve=>{
    if(native===window.ttmDesktop)native.chooseDatabase(pickerAction,resolve,data.storage?.path||'');
    else native.chooseDatabase(pickerAction,resolve);
  });
  else path=prompt(pickerAction==='open'?'開くデータファイルの絶対パスを入力してください':'新しく作成するデータファイルの絶対パスを入力してください','')||'';
  if(!path)return;
  await api('storage','POST',{path,action});clearDetailDrafts();ui.project=null;ui.selected=null;ui.view='all';ui.filter='all';ui.search='';$('#search').value='';closeModal();await refresh();notify(action==='copy-to-profile'?'標準の保存先にコピーしました。次回もこのコピーを開きます。':'保存先を設定しました。次回もこのファイルを開きます。');
}
function helpDialog(){modal('使い方',`<div class="help-content"><p><strong>追加・編集</strong><br>分類の末尾に入力してEnter。複数行の貼り付けもできます。タスク名は直接編集し、Enterまたは別の場所をクリックして保存します。</p><p><strong>移動</strong><br>タスク行の左端をドラッグして並べ替え・分類間移動。分類見出しの左端をドラッグすると分類の順序を変更します。閉じた分類の見出しへのドロップは末尾へ追加します。移動ボタンにフォーカスして上下キーでも並べ替えられます。</p><p><strong>分類</strong><br>見出しをクリックして折りたたみ。開閉状態とタスクの順序は次回起動時も復元します。</p><p><strong>詳細</strong><br>メモ・コメント・資料は各行の詳細から。期限などは「その他」にあります。詳細の編集は「保存」で確定します。「キャンセル」やウィンドウを閉じる操作で未保存の編集を取り消せます。</p><p><strong>完了</strong><br>チェックすると完了履歴へ移動。「戻す」で再開できます。</p><p><strong>削除</strong><br>詳細の下部にある「タスクを削除」を使います。直後の通知から12秒以内なら取り消せます。リンク先のファイルは残ります。</p><p class="field-hint">N：タスク追加 ／ Ctrl+K：検索 ／ Esc：閉じる</p></div><div class="modal-actions"><button class="button primary" data-action="close-modal">閉じる</button></div>`);}
async function complete(id){await saveTaskDraft(id);const previous=data.tasks.find(t=>t.id===id)?.status||'todo';await api(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:'done'});if(ui.selected===id)ui.selected=null;await refresh();notify('完了しました','取り消す',()=>mutate(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:previous}));}
async function restore(id){await saveTaskDraft(id);const t=data.tasks.find(t=>t.id===id);const p=projectFor(t);if(p?.archived)await api(`projects/${encodeURIComponent(p.id)}`,'PATCH',{archived:false});await api(`tasks/${encodeURIComponent(id)}`,'PATCH',{status:'todo'});ui.selected=null;await refresh();notify('タスクを再開しました');}
document.addEventListener('click',async event=>{
  const button=event.target.closest('[data-action]');
  if(button){event.stopPropagation();const d=button.dataset;try{
    switch(d.action){
      case 'toggle-group':await toggleGroup(d.id);break;
      case 'toggle-detail':await openDetail(d.id);break;
      case 'navigate':navigate(d.view);break;
      case 'project':navigate('all',d.id);break;
      case 'project-history':navigate('history',d.id);break;
      case 'back-project':navigate('all',ui.project);break;
      case 'filter':ui.filter=d.value;render();break;
      case 'layout':ui.layout=d.value;render();break;
      case 'new-task':focusQuickAdd(d.project||ui.project||UNASSIGNED.id);break;
      case 'new-project':projectDialog();break;
      case 'edit-project':projectDialog(d.id);break;
      case 'complete':button.disabled=true;await complete(d.id);break;
      case 'restore':button.disabled=true;await restore(d.id);break;
      case 'delete-task':await deleteTask(d.id);break;
      case 'close-detail':requestDetailClose();break;
      case 'detail-tab':ui.detailTab=d.value;renderDetail();break;
      case 'close-modal':closeModal();break;
      case 'new-link':linkDialog(d.task||null,d.project||null);break;
      case 'project-links':projectLinksDialog(d.id);break;
      case 'pick-link':{const kind=$('#link-kind').value;const path=await new Promise(resolve=>native[kind==='folder'?'chooseFolder':'chooseFile'](resolve));if(path){$('#link-target').value=path;if(!$('#link-label').value)$('#link-label').value=shortPath(path);}break;}
      case 'open-link':await api('open','POST',{id:d.id});break;
      case 'remove-link':{const id=$('#modal-root').dataset.projectLinks;await mutate(`links/${encodeURIComponent(d.id)}`,'DELETE',undefined,'リンクを解除しました');if($('#modal-root dialog')&&id)projectLinksDialog(id);break;}
      case 'archive-project':if(confirm('この分類を保管しますか？ タスクと履歴は保持されます。')){await api(`projects/${encodeURIComponent(d.id)}`,'PATCH',{archived:true});closeModal();navigate('all');await refresh();notify('分類を保管しました');}break;
      case 'unarchive-project':await mutate(`projects/${encodeURIComponent(d.id)}`,'PATCH',{archived:false},'分類を一覧に戻しました');archivedDialog();break;
      case 'archived':archivedDialog();break;
      case 'storage':storageDialog();break;
      case 'select-storage':await selectStorage(d.value);break;
      case 'backup':{const result=await api('backup','POST',{});notify(`バックアップを作成しました：${result.filename}`);break;}
      case 'export':{const response=await fetch('/api/export');if(!response.ok)throw new Error('書き出せませんでした');const blob=await response.blob();const url=URL.createObjectURL(blob);const a=document.createElement('a');a.href=url;a.download=`ToDoTaskManager-${today()}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),10000);break;}
      case 'import':$('#import-file').click();break;
      case 'help':helpDialog();break;
    }
  }catch(e){button.disabled=false;notify(e.message);}return;}
});
document.addEventListener('keydown',event=>{
  const typing=event.target.matches('input,textarea,select,[contenteditable]');
  if(!detailWindowMode&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();$('#search').focus();}
  if(event.key==='Escape'&&!event.isComposing){if($('#modal-root dialog'))closeModal();else requestDetailClose();}
  if(!detailWindowMode&&!typing&&!event.ctrlKey&&!event.metaKey&&event.key.toLowerCase()==='n'&&!$('#modal-root dialog')){event.preventDefault();focusQuickAdd(ui.project||UNASSIGNED.id);}
  if(event.key==='Enter'&&!event.isComposing&&event.target.matches('[data-inline-title]')){event.preventDefault();event.target.blur();}
});
$('#search').addEventListener('input',event=>{ui.search=event.target.value.trim();renderContent();$('#status-text').textContent=`${filteredTasks().length}件を表示 · 検索中`;});


async function focusQuickAdd(project){
  ui.view='all';ui.project=null;ui.search='';$('#search').value='';
  if(collapsedProjects().has(project))await toggleGroup(project);else render();
  const input=document.querySelector(`.quick-task-add[data-project-id="${CSS.escape(project)}"] input`);
  input?.scrollIntoView({block:'nearest'});input?.focus();
}
document.addEventListener('input',event=>{
  const input=event.target;
  if(input.dataset.inlineTitle){inlineDrafts.set(input.dataset.inlineTitle,input.value);updateStatus();}
  const form=input.closest('.quick-task-add');if(form)quickDrafts.set(form.dataset.projectId,input.value);
});
document.addEventListener('change',event=>{
  if(event.target.dataset.inlineTitle)saveInlineTitle(event.target.dataset.inlineTitle).catch(e=>notify(e.message));
});
document.addEventListener('submit',event=>{
  if(!event.target.matches('.quick-task-add'))return;
  event.preventDefault();addQuickTasks(event.target,[event.target.elements.title.value]);
});
document.addEventListener('paste',event=>{
  const form=event.target.closest('.quick-task-add');if(!form||busy)return;
  const text=event.clipboardData?.getData('text/plain')||'';if(!text.includes('\n'))return;
  event.preventDefault();addQuickTasks(form,text.split(/\r?\n/));
});
function bindNativeEvents(){
  native?.filesDropped?.connect(raw=>acceptLocalLinks(JSON.parse(raw)).catch(error=>notify(error.message)));
  native?.localDragChanged?.connect(showLocalDrag);
  native?.closeRequested?.connect(requestDetailClose);
  if(!detailWindowMode)native?.detailClosed?.connect(async deleted=>{try{await refresh();if(deleted)showTaskDeleted(JSON.parse(deleted));}catch(error){notify(error.message);}});
  if(!detailWindowMode)native?.quickTaskAdded?.connect(async()=>{
    try{await refresh();}catch(error){notify(error.message);}
  });
  native?.themeChanged?.connect(theme=>{nativeTheme=theme;applyTheme(theme);});
}
async function initNative(){
  if(window.ttmDesktop){
    native=window.ttmDesktop;
    bindNativeEvents();
    const version=await new Promise(resolve=>native.initialize(resolve));
    const label=$('.version-label');
    label.textContent=version;
    return;
  }
  if(!window.qt?.webChannelTransport)return;
  await new Promise(resolve=>{const script=document.createElement('script');script.src='qrc:///qtwebchannel/qwebchannel.js';script.onload=resolve;script.onerror=resolve;document.head.append(script);});
  if(window.QWebChannel)await new Promise(resolve=>new QWebChannel(qt.webChannelTransport,channel=>{
    native=channel.objects.native||channel.objects.nativeBridge;
    bindNativeEvents();
    if(native?.getTheme)native.getTheme(theme=>{nativeTheme=theme;applyTheme(theme);resolve();});else resolve();
  }));
}
themeQuery.addEventListener('change',event=>{if(!nativeTheme)applyTheme(event.matches?'dark':'light');});
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
$('#brand-icon').innerHTML=icon('check');
(async()=>{try{await initNative();if(detailWindowMode&&native?.getCommentDraft){const draft=await new Promise(resolve=>native.getCommentDraft(resolve));if(draft)commentDrafts.set(ui.selected,draft);}await refresh();if(!detailWindowMode){await fitInitialWidth();fitInitialWindow();}}catch(e){$('#task-content').innerHTML=`<div class="empty-state"><h2>データを読み込めませんでした</h2><p>${esc(e.message)}</p><button class="button secondary" id="retry-load">再読み込み</button></div>`;notify(e.message);native?.loadFailed?.();}})();

async function fitInitialWidth(){
  if(!native?.fitInitialWidth)return;
  const groupIds=new Set(data.projects.filter(p=>!p.archived).map(p=>p.id));
  groupIds.add('__unassigned__');
  const collapsed=new Set(data.ui_settings?.collapsed_projects);
  const ctx=document.createElement('canvas').getContext('2d');
  ctx.font='13px "Yu Gothic UI"';
  let widest=0;
  for(const project of data.projects)if(groupIds.has(project.id))widest=Math.max(widest,ctx.measureText(project.name).width);
  for(const task of data.tasks)if(task.status!=='done'&&groupIds.has(task.project_id)&&!collapsed.has(task.project_id)){
    widest=Math.max(widest,ctx.measureText(task.title).width);
  }
  await new Promise(resolve=>native.fitInitialWidth(Math.ceil(widest+140),resolve));
}

// 起動時だけ内容に合わせる。編集中や手動リサイズ後にはサイズを変えない。
function fitInitialWindow(){
  if(!native?.fitInitialHeight){initialWindowFitted=true;return;}
  const schedule=native===window.ttmDesktop?setTimeout:requestAnimationFrame;
  schedule(()=>{
    const main=$('#main');const last=$('.new-group');
    const styles=getComputedStyle(main);
    const contentBottom=last.hidden?$('#task-content').getBoundingClientRect().bottom:last.getBoundingClientRect().bottom+parseFloat(getComputedStyle(last).marginBottom);
    const mainHeight=contentBottom-main.getBoundingClientRect().top+parseFloat(styles.paddingBottom);
    const chrome=['.topbar','.statusbar','#recovery-banner'].reduce((height,selector)=>height+$(selector).getBoundingClientRect().height,0);
    native.fitInitialHeight(Math.ceil(mainHeight+chrome+2),()=>{initialWindowFitted=true;});
  });
}
