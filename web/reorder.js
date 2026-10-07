"use strict";

// Pointer-based task movement is separate from OS file/link drops.
let taskDrag = null;
let movePending = false;
let dragFrame = 0;

function projectTasks(projectId){
  return data.tasks.filter(t=>t.project_id===projectId&&t.status!=='done').sort(taskOrder);
}
function clearDropMarkers(){
  document.querySelectorAll('.drop-before,.drop-after,.drop-target,.group-drop-before,.group-drop-after').forEach(el=>el.classList.remove('drop-before','drop-after','drop-target','group-drop-before','group-drop-after'));
}
function stopTaskDrag(){
  if(!taskDrag)return;
  const drag=taskDrag;taskDrag=null;
  cancelAnimationFrame(dragFrame);dragFrame=0;
  if(drag.handle.hasPointerCapture(drag.pointerId))drag.handle.releasePointerCapture(drag.pointerId);
  document.body.classList.remove('task-dragging');
  document.querySelectorAll('.dragging,.group-dragging').forEach(el=>el.classList.remove('dragging','group-dragging'));
  document.querySelector('.task-drag-label')?.remove();clearDropMarkers();
}
function locateTaskDrop(x,y){
  clearDropMarkers();
  const target=document.elementFromPoint(x,y);
  const group=target?.closest('.project-group[data-project-id]');
  if(!group)return null;
  const projectId=group.dataset.projectId;
  const row=target.closest('.task-row[data-task-id]');
  group.classList.add('drop-target');
  let beforeId=null;
  if(row){
    const id=row.dataset.taskId;
    if(id===taskDrag.id)return null;
    const rect=row.getBoundingClientRect();
    if(y<rect.y+rect.height/2){beforeId=id;row.classList.add('drop-before');}
    else{
      const tasks=projectTasks(projectId).filter(t=>t.id!==taskDrag.id);
      beforeId=tasks[tasks.findIndex(t=>t.id===id)+1]?.id||null;
      row.classList.add('drop-after');
    }
  }else if(!group.classList.contains('collapsed')&&target.closest('.group-header')){
    beforeId=projectTasks(projectId).find(t=>t.id!==taskDrag.id)?.id||null;
    group.querySelector('.task-row')?.classList.add('drop-before');
  }
  return {project_id:projectId,before_id:beforeId};
}
function locateProjectDrop(x,y){
  clearDropMarkers();
  const group=document.elementFromPoint(x,y)?.closest('.project-group[data-project-id]');
  if(!group||group.dataset.projectId===taskDrag.id)return null;
  const id=group.dataset.projectId;const rect=group.getBoundingClientRect();
  const before=y<rect.y+rect.height/2;
  group.classList.add(before?'group-drop-before':'group-drop-after');
  const projects=activeProjects().filter(p=>p.id!==taskDrag.id);
  return {before_id:before?id:projects[projects.findIndex(p=>p.id===id)+1]?.id||null};
}
function locateDrop(x,y){return taskDrag.kind==='project'?locateProjectDrop(x,y):locateTaskDrop(x,y);}
function dragTick(){
  if(!taskDrag?.active)return;
  const main=$('#main');const rect=main.getBoundingClientRect();
  const {x,y}=taskDrag;
  if(x>=rect.left&&x<=rect.right){
    if(y<rect.top+42)main.scrollTop-=Math.min(20,Math.max(0,(rect.top+42-y)/2));
    else if(y>rect.bottom-42)main.scrollTop+=Math.min(20,Math.max(0,(y-rect.bottom+42)/2));
  }
  taskDrag.destination=locateDrop(x,y);
  dragFrame=requestAnimationFrame(dragTick);
}
async function moveTask(id,destination){
  if(movePending||!destination)return;
  const task=data.tasks.find(t=>t.id===id);if(!task)return;
  const oldProject=task.project_id;const original=projectTasks(oldProject);
  const oldBefore=original[original.findIndex(t=>t.id===id)+1]?.id||null;
  if(destination.project_id===oldProject&&destination.before_id===oldBefore)return;
  movePending=true;
  try{
    await saveTaskDraft(id);
    await api(`tasks/${encodeURIComponent(id)}/move`,'POST',destination);
    // A captured detail draft must not move the task back on its next save.
    detailDrafts.delete(id);
    if(ui.selected===id)ui.selected=null;
    await refresh();
    notify('移動しました','取り消す',async()=>{
      await api(`tasks/${encodeURIComponent(id)}/move`,'POST',{project_id:oldProject,before_id:oldBefore});
      await refresh();
    });
  }catch(error){notify(error.message);}
  finally{movePending=false;}
}
async function moveProject(id,destination){
  if(movePending||!destination)return;
  const projects=activeProjects();const index=projects.findIndex(p=>p.id===id);
  if(index<0)return;
  const oldBefore=projects[index+1]?.id||null;
  if(destination.before_id===oldBefore)return;
  movePending=true;
  try{
    await api(`projects/${encodeURIComponent(id)}/move`,'POST',destination);
    await refresh();
    notify('分類を移動しました','取り消す',async()=>{
      await api(`projects/${encodeURIComponent(id)}/move`,'POST',{before_id:oldBefore});await refresh();
    });
  }catch(error){notify(error.message);}
  finally{movePending=false;}
}
document.addEventListener('pointerdown',event=>{
  const handle=event.target.closest('[data-drag-task],[data-drag-project]');
  if(!handle||event.button!==0||movePending||busy||folding||ui.view==='history'||data.recovery)return;
  handle.focus();event.preventDefault();
  const kind=handle.dataset.dragProject?'project':'task';
  taskDrag={id:handle.dataset.dragProject||handle.dataset.dragTask,kind,handle,pointerId:event.pointerId,startX:event.clientX,startY:event.clientY,x:event.clientX,y:event.clientY,active:false,destination:null};
  handle.setPointerCapture(event.pointerId);
});
document.addEventListener('pointermove',event=>{
  const drag=taskDrag;if(!drag||event.pointerId!==drag.pointerId)return;
  drag.x=event.clientX;drag.y=event.clientY;
  if(!drag.active&&Math.hypot(drag.x-drag.startX,drag.y-drag.startY)<5)return;
  event.preventDefault();
  if(!drag.active){
    drag.active=true;document.body.classList.add('task-dragging');
    drag.handle.closest(drag.kind==='project'?'.project-group':'.task-row').classList.add(drag.kind==='project'?'group-dragging':'dragging');
    const label=document.createElement('div');label.className='task-drag-label';
    label.textContent=drag.kind==='project'?allProjects().find(p=>p.id===drag.id)?.name||'':data.tasks.find(t=>t.id===drag.id)?.title||'';document.body.append(label);
    dragFrame=requestAnimationFrame(dragTick);
  }
  const label=$('.task-drag-label');
  label.style.left=`${Math.min(drag.x+16,window.innerWidth-310)}px`;
  label.style.top=`${Math.min(drag.y+14,window.innerHeight-48)}px`;
  drag.destination=locateDrop(drag.x,drag.y);
});
document.addEventListener('pointerup',event=>{
  const drag=taskDrag;if(!drag||event.pointerId!==drag.pointerId)return;
  const destination=drag.active?locateDrop(event.clientX,event.clientY):null;
  stopTaskDrag();if(destination)(drag.kind==='project'?moveProject:moveTask)(drag.id,destination);
});
document.addEventListener('pointercancel',stopTaskDrag);
window.addEventListener('blur',stopTaskDrag);
document.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&taskDrag){event.preventDefault();stopTaskDrag();return;}
  const handle=event.target.closest('[data-drag-task],[data-drag-project]');
  if(!handle||!['ArrowUp','ArrowDown'].includes(event.key)||movePending)return;
  event.preventDefault();
  if(handle.dataset.dragProject){
    const id=handle.dataset.dragProject;const projects=activeProjects();const index=projects.findIndex(p=>p.id===id);
    const before=event.key==='ArrowUp'&&index>0?projects[index-1].id:event.key==='ArrowDown'&&index<projects.length-1?projects[index+2]?.id||null:undefined;
    if(before!==undefined)moveProject(id,{before_id:before}).then(()=>document.querySelector(`[data-drag-project="${CSS.escape(id)}"]`)?.focus());
    return;
  }
  const id=handle.dataset.dragTask;const task=data.tasks.find(t=>t.id===id);if(!task)return;
  const tasks=projectTasks(task.project_id);const index=tasks.findIndex(t=>t.id===id);
  if(event.key==='ArrowUp'&&index>0)moveTask(id,{project_id:task.project_id,before_id:tasks[index-1].id}).then(()=>document.querySelector(`[data-drag-task="${CSS.escape(id)}"]`)?.focus());
  if(event.key==='ArrowDown'&&index<tasks.length-1)moveTask(id,{project_id:task.project_id,before_id:tasks[index+2]?.id||null}).then(()=>document.querySelector(`[data-drag-task="${CSS.escape(id)}"]`)?.focus());
});
