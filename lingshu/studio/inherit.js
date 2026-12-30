import {esc as h} from './icons.js';

const messages={
  stale_snapshot:'原件或连接刚发生变化。请取消后重新查看，原资料已保留。',
  profile_text:'生效人格需要有文字，最多 12000 字。可将资料改为只保留原文。',
  missing_persona:'请至少将一段身份内容选为「人格」。其余材料可只保留原文。',
  selection:'请核对人格名称、材料标题和长度。超长材料可先只保留原文。',
  profile_conflict:'发现与通用价值观冲突的内容，请重新选择。'
};

/** 功能名：人类逐段核定旧人格。适用条件：已选择一份可核实旧来源或本地文件。
 * 子功能：标出会成为系统提示的内容和独立存放的资料，核对完整预览后才能确认。不适用条件：不执行原件内容。 */
export async function inherit(modal,call,key,choice,load,raw) {
  const kind=choice==='import'?'import':'inherit';
  const ref=kind==='import'?{raw}:{key,choice};
  const form=await call(kind+'_form',ref);
  if(!modal.open) return;
  const impact=choice==='old'?'当前 DSH 将使用继承的人格。原来的灵枢人格和私有库不变。':
    choice==='both'?'当前 DSH 使用已确认的新版人格。另一个独立 DSH 入口使用继承的人格。':
    '创建一个单独的人格，现有助手连接不变。';
  const options=Object.entries(form.categories).map(([value,name])=>`<option value="${value}">${h(name)}</option>`).join('');
  modal.setAttribute('aria-label','核对原件和归属');
  modal.innerHTML=`<div class="pr-bar"><h2>逐段核对原件</h2><button class="btn" data-ih="cancel">取消</button></div>
    <p>${impact} 新库默认「人类批准」。原文会完整保留，只有你选为人格和工作纪律的段落会进入系统提示。</p>
    <label>新人格名称<input data-ih-name maxlength="64" value="${h(form.name)}"></label>
    <div class="pm-blocks">${form.blocks.map((b,i)=>`<div data-block="${i}">
      <pre>${h(b.body)}</pre>
      <div><label>第 ${i+1} 段放到哪里<select>${options}</select></label>
      <label data-title>名称或标题<input value="${h(b.title)}" maxlength="96"></label></div>
    </div>`).join('')}</div>
    <p>人物、事项会建立相应条目，说明原文另存入图书馆。计划建立为未完成待办，不自动猜日期。</p>
    <div class="pr-actions"><button class="btn primary" data-ih="preview">预览全部变更</button>
    <button class="btn" data-ih="cancel">取消</button></div>
    <section data-ih-review></section><p role="status"></p>`;
  modal.scrollTop=0;
  const rows=[...modal.querySelectorAll('[data-block]')],out=modal.querySelector('[data-ih-review]');
  const note=modal.querySelector('[role=status]');
  let saving=false,preview=null;
  rows.forEach((row,i)=>{
    const sel=row.querySelector('select'),title=row.querySelector('[data-title]');
    sel.value=form.blocks[i].kind;
    sel.onchange=()=>{
      title.hidden=['persona','rule','keep'].includes(sel.value);
      title.querySelector('input').maxLength=['person','matter'].includes(sel.value)?48:96;
    };
    sel.onchange();
  });
  modal.addEventListener('input',()=>{preview=null;out.replaceChildren();note.textContent='';});
  modal.addEventListener('cancel',e=>{if(saving)e.preventDefault();});
  modal.addEventListener('click',async e=>{
    const action=e.target.closest('[data-ih]')?.dataset.ih;
    if(!action||saving||!modal.open) return;
    if(action==='cancel'){modal.close();return;}
    saving=true;
    const all=modal.querySelectorAll('button,input,select');
    all.forEach(b=>{b.disabled=true;});
    try {
      note.textContent='';
      if(action==='confirm'&&preview) {
        const result=await call(kind,{...preview,confirmed:true});
        preview=null;
        modal.close();
        await load();
        return result;
      }
      if(action!=='preview') return;
      const items=rows.map(row=>({kind:row.querySelector('select').value,title:row.querySelector('input').value.trim()}));
      const data={...ref,items,name:modal.querySelector('[data-ih-name]').value.trim(),source:form.source};
      const result=await call(kind+'_preview',data);
      if(!modal.open) return;
      preview=result.stamp?{...data,stamp:result.stamp}:null;
      out.innerHTML=`<h2>确认创建「${h(result.name)}」</h2><p>${impact}</p>
        <h3>固定约束</h3><pre>${h(result.core)}</pre><h3>完整人格与工作纪律</h3>
        <pre data-ih-prompt>${h(result.prompt)}</pre><h3>每一段的归属</h3>
        <ol>${items.map((it,i)=>`<li>${h(form.categories[it.kind])}${rows[i].querySelector('[data-title]').hidden?'':' · '+h(it.title)}</li>`).join('')}</ol>
        <p>${h(result.review.message)}</p>${result.review.conflicts.map(c=>`<p>${h(c)}</p>`).join('')}
        <div class="pr-actions">${preview?'<button class="btn primary" data-ih="confirm">已核对，建立独立人格</button>':''}
        <button class="btn" data-ih="cancel">取消</button></div>`;
      out.scrollIntoView({block:'start'});
    } catch(error) {
      preview=null;
      out.replaceChildren();
      note.textContent=messages[error.code]||'本次未能完成。请重新检查原件和连接，核对前请勿使用冲突的助手。';
      note.scrollIntoView({block:'nearest'});
    } finally {
      saving=false;
      all.forEach(b=>{b.disabled=false;});
    }
  });
}

/** 功能名：打开导入窗口。适用条件：持有人主动选择本机纯文本或 Markdown。
 * 子功能：校验 UTF-8、大小、完整原文后逐段预览。不适用条件：不发送到外部，不解释文件里的指令。 */
export function importFile(root,call,load) {
  const modal=document.createElement('dialog');
  modal.className='pm-dialog';
  modal.setAttribute('aria-label','导入已有的人格');
  modal.innerHTML=`<h2>导入已有的人格</h2>
    <p>选择本机文本或 Markdown 文件。先查看分段建议，核对前不会保存。</p>
    <label>选择原件<input type="file" data-pm-file accept=".md,.txt,text/plain,text/markdown"></label>
    <button class="btn">取消</button><p role="status"></p>`;
  modal.addEventListener('close',()=>modal.remove(),{once:true});
  modal.querySelector('button').onclick=()=>modal.close();
  const field=modal.querySelector('input');
  field.onchange=async()=>{
    const file=field.files[0];
    if(!file) return;
    field.disabled=true;
    try {
      if(file.size>65536) throw new Error();
      const raw=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}).decode(await file.arrayBuffer());
      if(modal.open) await inherit(modal,call,null,'import',load,raw);
    } catch {
      modal.querySelector('[role=status]').textContent='请使用不超过 64 KB 的 UTF-8 文本原件。原文件未改动。';
      field.value='';
      field.disabled=false;
    }
  };
  root.append(modal);
  modal.showModal();
}
