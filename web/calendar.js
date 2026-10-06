"use strict";

// 日付の直接入力は標準input、カレンダーは画面内に描画する。
// Qt WebEngineの別ウィンドウのポップアップに依存しない。
function dateField(id,value='',className=''){
  return `<div class="date-field"><input id="${id}" class="${className}" type="date" name="due_date" value="${esc(value)}"><button type="button" class="date-picker-toggle icon-button" data-date-picker="${id}" aria-label="期限のカレンダー" title="カレンダー">${icon('calendar')}</button></div>`;
}

function openCalendar(input){
  document.querySelector('.date-picker')?.remove();
  const selected=input.value;
  const initial=selected||today();
  let [year,month]=initial.split('-').map(Number);
  const popup=document.createElement('div');
  popup.className='date-picker';
  popup.setAttribute('popover','auto');
  popup.setAttribute('role','dialog');
  popup.setAttribute('aria-label','期限を選択');
  (input.closest('dialog')||document.body).append(popup);
  const iso=day=>`${String(year).padStart(4,'0')}-${String(month).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
  function close(){popup.hidePopover();popup.remove();if(input.isConnected)input.focus();}
  function choose(value){
    input.value=value;
    input.dispatchEvent(new Event('input',{bubbles:true}));
    input.dispatchEvent(new Event('change',{bubbles:true}));
    close();
  }
  function shift(amount){
    month+=amount;
    if(month<1){month=12;year--;}
    if(month>12){month=1;year++;}
    year=Math.min(9999,Math.max(1,year));
  }
  function draw(focusDate){
    const first=new Date(0);first.setFullYear(year,month-1,1);
    const last=new Date(0);last.setFullYear(year,month,0);
    popup.innerHTML=`<div class="calendar-heading"><button type="button" class="icon-button" data-month="-1" aria-label="前の月">‹</button><strong aria-live="polite">${year}年${month}月</strong><button type="button" class="icon-button" data-month="1" aria-label="次の月">›</button></div><div class="calendar-grid">${['日','月','火','水','木','金','土'].map(d=>`<span class="calendar-weekday">${d}</span>`).join('')}${'<span></span>'.repeat(first.getDay())}${Array.from({length:last.getDate()},(_,i)=>{const date=iso(i+1);return `<button type="button" class="calendar-day ${date===selected?'selected':''} ${date===today()?'today':''}" data-date="${date}" aria-label="${year}年${month}月${i+1}日" aria-pressed="${date===selected}">${i+1}</button>`;}).join('')}</div><div class="calendar-actions"><button type="button" class="button ghost small" data-date="${today()}">今日</button><button type="button" class="button ghost small" data-date="">期限なし</button><button type="button" class="button ghost small" data-calendar-close>閉じる</button></div>`;
    popup.querySelector(`[data-date="${focusDate||initial}"]`)?.focus();
  }
  popup.addEventListener('click',event=>{
    const button=event.target.closest('button');if(!button)return;
    if(button.hasAttribute('data-date'))choose(button.dataset.date);
    else if(button.hasAttribute('data-month')){shift(Number(button.dataset.month));draw(iso(1));}
    else close();
  });
  popup.addEventListener('keydown',event=>{
    event.stopPropagation();
    // Escはポップオーバーだけを閉じ、タスク詳細や追加フォームを閉じない。
    if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close();return;}
    const button=event.target.closest('.calendar-day');if(!button)return;
    const offsets={ArrowLeft:-1,ArrowRight:1,ArrowUp:-7,ArrowDown:7};
    if(event.key in offsets){
      event.preventDefault();event.stopPropagation();
      const date=new Date(`${button.dataset.date}T12:00:00`);
      date.setDate(date.getDate()+offsets[event.key]);
      if(date.getFullYear()<1||date.getFullYear()>9999)return;
      year=date.getFullYear();month=date.getMonth()+1;draw(iso(date.getDate()));
    }
  });
  draw();
  popup.showPopover();
  const anchor=input.getBoundingClientRect();
  popup.style.left=`${Math.max(8,Math.min(anchor.left,innerWidth-popup.offsetWidth-8))}px`;
  popup.style.top=`${anchor.bottom+popup.offsetHeight+8<innerHeight?anchor.bottom+4:Math.max(8,anchor.top-popup.offsetHeight-4)}px`;
  (popup.querySelector(`.calendar-day[data-date="${initial}"]`)||popup.querySelector('.calendar-day')).focus();
}

document.addEventListener('click',event=>{
  const button=event.target.closest('[data-date-picker]');
  if(button)openCalendar(document.getElementById(button.dataset.datePicker));
});
