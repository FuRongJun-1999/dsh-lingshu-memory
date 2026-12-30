import {esc as h} from './icons.js';

const parts={diary:'日记',library:'图书馆',contacts:'联系人',self:'自我',plan:'计划',derived:'提炼'};
const scope={common:'本人格共用',work:'工作范围',session:'原聊天私有'};
const reasons={
  stale_snapshot:'原件、权限或目标刚发生变化。请关闭后重新选择，未复制。',
  stale_settings:'工作台已切换，请刷新后重新选择。',
  private_value:'所选资料中可能包含会话凭据，无法复制。请先核对原文。',
  disabled:'目标人格未开启对应分区，未复制。',
  paused:'这个人格的记忆已暂停，未复制。请先核对状态。',
  selection:'原件或人格不可用，请重新选择。'
};

/** 功能名：区分同名人格。适用条件：已登记的本地人格摘要。
 * 子功能：名称附编号末六位。不适用条件：不将名称作为身份凭据。 */
function label(x){return h(x.name)+' · '+h(x.id.slice(-6));}

/** 功能名：持有人逐条分享。适用条件：当前工作台内点开普通原件或人格管理。
 * 子功能：查找、勾选、确认可见范围及目标，单次提交独立副本。不适用条件：不自动选择目的地，不连带依据和身份。 */
export async function openShare(call,only) {
  const box=document.createElement('dialog');
  box.className='pm-dialog pm-share';
  box.setAttribute('aria-label','分享独立副本');
  box.innerHTML=`<div class="pr-bar"><h2>分享独立副本</h2><button class="btn" data-share="close">取消</button></div>
    <p data-source></p><div data-edit>
      <label>分享给哪个人格<select data-recipient><option value="">请选择目标人格</option></select></label>
      ${only?'':`<form class="pm-find"><input aria-label="搜索原件" placeholder="搜索标题或正文" maxlength="128"><button class="btn">查找</button></form>`}
      <p>可选当前有效的普通原件。待批、争议、失效的记录和人格、关系、审批等设置均不交给对方。</p>
      <div data-options>正在核对原件…</div><div data-pages class="pr-actions"></div>
      <div class="pr-bar"><span data-count></span><button class="btn primary" disabled data-share="preview">核对分享内容</button></div>
    </div><div data-review hidden></div><p role="status"></p>`;
  document.body.append(box);
  box.showModal();
  box.addEventListener('close',()=>box.remove(),{once:true});
  box.addEventListener('keydown',e=>e.stopPropagation());
  const edit=box.querySelector('[data-edit]'),recipient=box.querySelector('[data-recipient]');
  const options=box.querySelector('[data-options]'),pages=box.querySelector('[data-pages]');
  const note=box.querySelector('[role=status]'),review=box.querySelector('[data-review]');
  const action=box.querySelector('[data-share=preview]'),picked=new Set();
  let busy=false,locked=false,offer=null,query='',limit=0,initial=true;
  box.addEventListener('cancel',e=>{if(locked)e.preventDefault();});

  /** 功能名：展示当前选择数量。适用条件：用户已查看或更改选项。
   * 子功能：目标未选或原件为空时禁止预览。不适用条件：不替人勾选其他原件。 */
  function update(){
    box.querySelector('[data-count]').textContent=`已选 ${picked.size} 条 · 每次最多 ${limit} 条`;
    action.disabled=busy||!picked.size||!recipient.value||picked.size>limit;
  }

  /** 功能名：分批核对当前库可用原件。适用条件：选择窗口仍打开。
   * 子功能：保留本次跨页选择，区分同题及私有记录。不适用条件：不查询目标库的记忆内容。 */
  async function page(offset=0) {
    if(busy||!box.open) return;
    busy=true;
    note.textContent='';
    try {
      const result=await call('share_list',only?{only}:{query,offset});
      if(!box.open) return;
      limit=result.limit;
      if(initial) {
        initial=false;
        box.querySelector('[data-source]').innerHTML='来自 <strong>'+label(result.source)+'</strong>';
        if(!result.targets.length){
          edit.hidden=true;
          note.textContent='还没有其他人格。请先在「人格管理」中创建一个。';
          return;
        }
        for(const dest of result.targets) recipient.add(new Option(dest.name+' · '+dest.id.slice(-6),dest.id));
        if(only&&result.items.length) picked.add(only);
      }
      options.innerHTML=result.items.map(r=>`<label class="pm-check">
          <input type="checkbox" value="${h(r.id)}" ${picked.has(r.id)?'checked':''}>
          <span><b>${h(r.title)}</b> · ${h(r.share_label)} · ${scope[r.area]}
          <small>${h(r.content)}</small></span></label>`).join('')||'<p>没有符合条件的原件。</p>';
      pages.innerHTML=(offset?`<button class="btn" data-offset="${offset-result.page}">上一页</button>`:'')+
        (offset+result.page<result.total?`<button class="btn" data-offset="${offset+result.page}">下一页</button>`:'');
    } catch(e) {
      note.textContent=reasons[e.code]||'暂时无法核对原件，请稍后重新查看。';
    } finally {busy=false;update();}
  }

  box.querySelector('form')?.addEventListener('submit',e=>{
    e.preventDefault();
    if(!busy) {query=e.target.querySelector('input').value;void page();}
  });
  box.addEventListener('change',e=>{
    if(e.target.matches('[type=checkbox]')) {
      if(e.target.checked) picked.add(e.target.value);
      else picked.delete(e.target.value);
    }
    update();
  });
  box.addEventListener('click',async e=>{
    const button=e.target.closest('button');
    if(!button||locked) return;
    const what=button.dataset.share;
    if(what==='close'){box.close();return;}
    if(busy) return;
    if(button.dataset.offset!==undefined) {await page(Number(button.dataset.offset));return;}
    if(!what) return;
    note.textContent='';
    if(what==='back'){
      offer=null;
      review.replaceChildren();
      edit.hidden=false;
      review.hidden=true;
      update();
      return;
    }
    busy=true;
    button.disabled=true;
    try {
      if(what==='preview'){
        const request={ids:[...picked],target:recipient.value};
        const result=await call('share_preview',request);
        if(!box.open || request.target!==recipient.value||request.ids.join()!==[...picked].join()) return;
        offer={...request,stamp:result.stamp};
        edit.hidden=true;
        review.hidden=false;
        review.innerHTML=`<h3>分享给「${label(result.target)}」</h3>
          <p>以下 ${result.items.length} 条将复制标题、正文和来源类别，仍待核实。任务会标明分享时的状态，不会给对方新建任务。提炼内容保留转述标记。<strong>对方所有聊天都能查到副本</strong>，包括原本限当前聊天查看的内容。</p>
          <p>对方当前为「${result.target.mode==='full'?'完全访问':'人类批准'}」。不附带关联记录、审批、工作身份或人格。两边不会同步修改或撤回。</p>
          ${result.items.map(r=>`<article><strong>${h(r.share_label)}</strong> <small>${scope[r.area]} → 对方的${parts[r.destination]}</small>
            <h3>${h(r.title)}</h3><pre>${h(r.content)}</pre></article>`).join('')}
          <div class="pr-actions"><button class="btn" data-share="back">返回调整</button>
          <button class="btn primary" data-share="confirm">确认分享 ${result.items.length} 条</button></div>`;
        box.scrollTop=0;
      } else if(what==='confirm'&&offer) {
        locked=true;
        const result=await call('share',{...offer,confirmed:true});
        offer=null;
        review.innerHTML=`<p>已为「${label(result.target)}」独立保存 ${result.count} 条，原件保留。</p>`;
        box.querySelector('[data-share=close]').textContent='完成';
      }
    } catch(error) {
      offer=null;
      review.replaceChildren();
      note.textContent=reasons[error.code]||'未能核对复制结果。请先到目标人格查看，确认后再决定是否重试。';
      note.scrollIntoView({block:'nearest'});
    } finally {busy=false;locked=false;button.disabled=false;update();}
  });
  await page();
}
