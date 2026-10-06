"use strict";

// HTML selectの値・FormDataは維持し、選択肢を画面内に描画する。
// Qtのネイティブポップアップは使用しない。
const selectButtons=new WeakMap();
let closeSelectMenu=null;
function enhanceSelects(root=document){
  root.querySelectorAll('select').forEach(select=>{
    let button=selectButtons.get(select);
    if(!button){
      select.classList.add('select-source');
      select.tabIndex=-1;
      select.setAttribute('aria-hidden','true');
      button=document.createElement('button');
      button.type='button';
      button.className='select-button';
      button.dataset.selectFor=select.id;
      button.setAttribute('role','combobox');
      button.setAttribute('aria-haspopup','listbox');
      button.setAttribute('aria-expanded','false');
      button.addEventListener('click',()=>openSelectMenu(select,button));
      button.addEventListener('keydown',event=>{
        if(['ArrowDown','ArrowUp','Home','End'].includes(event.key)){
          event.preventDefault();event.stopPropagation();openSelectMenu(select,button,event.key);
        }
      });
      select.after(button);
      selectButtons.set(select,button);
      select.addEventListener('change',()=>syncSelect(select));
      select.labels.forEach(label=>label.addEventListener('click',()=>button.focus()));
    }
    syncSelect(select);
  });
}
function syncSelect(select){
  const button=selectButtons.get(select);if(!button)return;
  const label=select.getAttribute('aria-label')||select.labels[0]?.textContent.trim()||'';
  const value=select.selectedOptions[0]?.textContent||'';
  button.innerHTML=`<span>${esc(value)}</span><span class="select-chevron" aria-hidden="true">⌄</span>`;
  button.setAttribute('aria-label',`${label}：${value}`);
  button.disabled=select.disabled;button.hidden=select.hidden;
}
function openSelectMenu(select,button,startKey=''){
  if(button.getAttribute('aria-expanded')==='true'){closeSelectMenu?.();return;}
  closeSelectMenu?.();
  const popup=document.createElement('div');
  popup.className='select-menu';popup.id=`${select.id}-options`;
  popup.setAttribute('popover','auto');popup.setAttribute('role','listbox');
  popup.setAttribute('aria-label',button.getAttribute('aria-label'));
  popup.innerHTML=[...select.options].map(option=>`<button type="button" role="option" tabindex="-1" data-value="${esc(option.value)}" aria-selected="${option.selected}" ${option.disabled?'disabled':''}>${esc(option.textContent)}</button>`).join('');
  (select.closest('dialog')||document.body).append(popup);
  button.setAttribute('aria-expanded','true');button.setAttribute('aria-controls',popup.id);
  let closed=false;
  const close=(focus=true)=>{
    if(closed)return;closed=true;
    popup.remove();button.setAttribute('aria-expanded','false');button.removeAttribute('aria-controls');
    if(focus&&button.isConnected)button.focus();
    if(closeSelectMenu===close)closeSelectMenu=null;
  };
  closeSelectMenu=close;
  popup.addEventListener('toggle',event=>{if(event.newState==='closed')close(false);});
  popup.addEventListener('click',event=>{
    const option=event.target.closest('[role="option"]');if(!option||option.disabled)return;
    select.value=option.dataset.value;
    select.dispatchEvent(new Event('input',{bubbles:true}));
    select.dispatchEvent(new Event('change',{bubbles:true}));
    close();
  });
  popup.addEventListener('keydown',event=>{
    event.stopPropagation();
    if(event.key==='Escape'){event.preventDefault();close();return;}
    if(event.key==='Tab'){close();return;}
    const options=[...popup.querySelectorAll('button:enabled')];
    const index=options.indexOf(document.activeElement);
    const next=event.key==='Home'?0:event.key==='End'?options.length-1:event.key==='ArrowDown'?Math.min(index+1,options.length-1):event.key==='ArrowUp'?Math.max(index-1,0):-1;
    if(next>=0){event.preventDefault();options[next].focus();}
  });
  const rect=button.getBoundingClientRect();
  popup.style.width=`${Math.max(150,Math.min(rect.width,innerWidth-16))}px`;
  popup.showPopover();
  const below=innerHeight-rect.bottom-8,above=rect.top-8;
  popup.style.maxHeight=`${Math.max(64,Math.min(280,Math.max(below,above)))}px`;
  popup.style.left=`${Math.max(8,Math.min(rect.left,innerWidth-popup.offsetWidth-8))}px`;
  popup.style.top=`${below>=popup.offsetHeight||below>=above?rect.bottom+3:Math.max(8,rect.top-popup.offsetHeight-3)}px`;
  const options=[...popup.querySelectorAll('button:enabled')];
  (startKey==='Home'?options[0]:startKey==='End'?options.at(-1):popup.querySelector('[aria-selected="true"]')||options[0])?.focus();
}

enhanceSelects();
