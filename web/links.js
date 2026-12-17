"use strict";

function normalizeLinkTarget(value){
  let target=value.trim();
  const pairs={'"':'"',"'":"'",'“':'”','”':'”','<':'>','＜':'＞'};
  while(target.length>=2&&pairs[target[0]]===target.at(-1))target=target.slice(1,-1).trim();
  if(/^file:/i.test(target)){
    try{const url=new URL(target);target=decodeURIComponent(url.pathname).replace(/^\/([a-z]:)/i,'$1').replaceAll('/','\\');if(url.hostname&&url.hostname!=='localhost')target='\\\\'+url.hostname+target;}catch{}
  }
  return target;
}
function normalizeLinkInput(){
  const input=$('#link-target');if(!input)return;
  input.value=normalizeLinkTarget(input.value);
  if(/^https?:\/\//i.test(input.value)){
    $('#link-kind').value='url';$('#link-kind').dispatchEvent(new Event('change',{bubbles:true}));
  }else if(/^(?:[a-z]:[\\/]|\\\\)/i.test(input.value)&&$('#link-kind').value==='url'){
    $('#link-kind').value='file';$('#link-kind').dispatchEvent(new Event('change',{bubbles:true}));
  }
}
function dropContext(){
  const dialog=$('#modal-root dialog');
  if(dialog){
    if($('#link-target'))return {input:true};
    const project=$('#modal-root').dataset.projectLinks;
    return project?{project_id:project}:null;
  }
  if(ui.selected)return {task_id:ui.selected};
  if(ui.project&&data.projects.some(p=>p.id===ui.project))return {project_id:ui.project};
  return null;
}
function showLocalDrag(active){
  document.querySelectorAll('.drop-active').forEach(el=>el.classList.remove('drop-active'));
  if(!active)return;
  const context=dropContext();if(!context)return;
  const area=context.input?$('#link-target'):$('#modal-root dialog')||(!$('#detail-panel').hidden?$('#detail-panel'):$('#main'));
  area?.classList.add('drop-active');
}
async function acceptLocalLinks(items){
  showLocalDrag(false);
  const context=dropContext();
  if(!context){notify('タスクを選択するか、リストの関連資料を開いてください');return;}
  if(context.input){
    if(items.length!==1){notify('この入力欄には1件ずつドロップしてください');return;}
    const item=items[0];$('#link-target').value=normalizeLinkTarget(item.target);
    $('#link-kind').value=item.kind||'file';$('#link-kind').dispatchEvent(new Event('change',{bubbles:true}));
    if(!$('#link-label').value)$('#link-label').value=item.label||shortPath($('#link-target').value);
    normalizeLinkInput();return;
  }
  let added=0;const errors=[];
  for(const item of items){
    const target=normalizeLinkTarget(item.target);if(!target)continue;
    try{await api('links','POST',{...context,target,label:item.label||shortPath(target),kind:item.kind||(/^https?:\/\//i.test(target)?'url':'file')});added++;}
    catch(error){errors.push(error.message);}
  }
  if(added){
    if(context.task_id===ui.selected)ui.detailTab='links';
    await refresh();
    if(context.project_id&&$('#modal-root').dataset.projectLinks===context.project_id)projectLinksDialog(context.project_id);
  }
  notify(`${added}件のリンクを追加${errors.length?` · ${errors[0]}`:''}`);
}
document.addEventListener('paste',event=>{
  if(event.target.id!=='link-target')return;
  const text=event.clipboardData?.getData('text/plain');if(!text)return;
  event.preventDefault();
  event.target.setRangeText(normalizeLinkTarget(text),event.target.selectionStart,event.target.selectionEnd,'end');
  normalizeLinkInput();
});
document.addEventListener('change',event=>{if(event.target.id==='link-target')normalizeLinkInput();});
document.addEventListener('dragover',event=>{
  if(event.dataTransfer?.types.some(type=>['Files','text/uri-list','text/plain'].includes(type))){event.preventDefault();event.dataTransfer.dropEffect='copy';showLocalDrag(true);}
});
document.addEventListener('dragleave',event=>{if(!event.relatedTarget)showLocalDrag(false);});
document.addEventListener('drop',async event=>{
  event.preventDefault();showLocalDrag(false);
  const files=event.dataTransfer?.files;
  if(files?.length&&native?.dropFiles?.(files))return;
  const raw=event.dataTransfer?.getData('text/uri-list')||event.dataTransfer?.getData('text/plain')||'';
  const items=raw.split(/\r?\n/).filter(line=>line.trim()&&!line.startsWith('#')).map(target=>({target}));
  if(items.length)await acceptLocalLinks(items);
  else notify('ローカルファイルのドロップはEXE版で利用できます');
});
