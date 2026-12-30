import {esc as h} from './icons.js';

const trouble = {
  profile_conflict:'这次修改与固定约束冲突，原人格未改变。请修改后再核对。',
  profile_text:'请输入有效文字，最多 12000 字。未更改当前人格。',
  profile_unchanged:'内容与当前人格相同，无需重复保存。',
  private_value:'内容里有会话凭据，请删掉后再试。当前人格未改变。',
  stale_snapshot:'人格或建议已经改变。本次未生效，请先查看最新版本。',
  stale_basis:'所依据的原件已经变化，请重新核对。当前人格未改变。',
};

/** 功能名：显示首页人格状态。适用条件：持有人打开首页。
 * 子功能：显示待确认、版本与成长建议数量，提供入口。不适用条件：不自动确认初始人格。
 */
export async function profileHint(root, request, active) {
  const box = root.querySelector('[data-profile-home]');
  try {
    const state = await request('profile');
    if (!active()) return;
    const count = state.proposals.length;
    box.innerHTML = `<div><strong>${state.active.confirmed?'人格已确认':'首次使用，选择这个 AI 的人格'}</strong>
      <p>${count ? '有 '+count+' 条人格成长建议，只有你能决定是否启用。' : state.active.confirmed ?
      '新聊天会收到已确认的版本。助手是否采用，需在新聊天核实。':'可以直接选默认人格。确认前，灵枢不会给助手添加个性设定。'}</p></div>
      <button class="btn" data-action="view" data-id="profile">${count?'核对建议':state.active.confirmed?'查看人格':'选择人格'}</button>`;
  } catch {
    if (active()) box.textContent = '暂时无法读取人格状态，请到「人格」查看。';
  }
}

/** 功能名：按原文分段。适用条件：持有人在完整提示词和分区之间切换。
 * 子功能：保留段落间换行、引言、自定义和重名段。不适用条件：不解释或执行其中内容。
 */
export function splitPrompt(text) {
  const parts = [];
  const pattern = /^##[ \t]+([^\r\n]+)(?:\r?\n|$)/gm;
  const rows = [...text.matchAll(pattern)];
  if (!rows.length || rows[0].index) {
    parts.push({title:rows.length?'引言':'自定义',heading:'',body:text.slice(0,rows[0]?.index ?? text.length)});
  }
  rows.forEach((item,index) => parts.push({title:item[1],heading:item[0],
    body:text.slice(item.index+item[0].length,rows[index+1]?.index ?? text.length)}));
  return parts;
}

/** 功能名：显示待核对建议。适用条件：持有人查看本人实例。
 * 子功能：展示理由、影响、有效依据和差异，无效的建议禁止启用。不适用条件：不在普通批准列表处理。
 */
function proposal(row,index) {
  return `<article class="pf-card">
    <h3>${h(row.reason)}</h3><p>可能的影响　${h(row.impact)}</p>
    <details><summary>查看依据与修改差异</summary>
    ${row.evidence.map(n=>`<h4>${h(n.title)}</h4><p>${h(n.content)}</p>`).join('')}
    <pre>${h(row.diff)}</pre></details>
    <p>${h(row.current?row.review.message:'人格或依据已经改变，请让助手根据最新资料重新提议。')}</p>
    <div class="pr-actions"><button class="btn" data-pf-growth="${index}" ${row.current?'':'disabled'}>核对完整建议</button>
      <button class="btn" data-pf-decline="${index}">拒绝建议</button></div></article>`;
}

/** 功能名：管理已确认人格。适用条件：通过本机工作台打开当前实例。
 * 子功能：预览默认、编写、分区调整、导入、核对成长及历史恢复，确认绑定当前预览。
 * 不适用条件：不在打开文件、切换编辑模式或进入页面时自动生效。
 */
export async function mountProfile(root, request, notice, active) {
  const state = await request('profile');
  if (!active()) return;
  const current = state.active, initial = current.prompt || state.default;
  root.classList.add('profile');
  root.innerHTML = `<div class="pr-bar"><h1>人格</h1>
    <span>${current.confirmed?'当前版本 · '+h(new Date(current.at).toLocaleString()):'尚未启用'}</span></div>
    <p>这是每次新聊天会收到的系统提示词。普通记忆不会改变人格。即使打开完全访问，所有人格变更仍由你确认。</p>
    <details class="pf-core" open><summary>固定的通用价值观</summary><p>${h(state.core)}</p></details>
    ${state.proposals.length ? `<section><h2>等待你核对的成长建议</h2>${state.proposals.map(proposal).join('')}</section>`:''}
    <div class="pr-bar"><h2>${current.confirmed?'编辑人格':'选择人格'}</h2>
      <div class="pr-actions"><button class="btn" data-pf-default>使用默认人格</button>
        <button class="btn" data-pf-import>导入文字</button>
        <input type="file" accept=".txt,.md,text/plain,text/markdown" hidden data-pf-file></div></div>
    <p>可以直接确认默认内容，也可以修改。导入支持纯文本和 Markdown 文件。</p>
    <div class="pr-actions" role="group" aria-label="编辑方式">
      <button class="btn" data-pf-tab="full" aria-pressed="true">完整提示词</button>
      <button class="btn" data-pf-tab="parts" aria-pressed="false">分区编辑</button></div>
    <div data-pf-editor></div>
    <div class="pr-actions"><button class="btn pf-primary" data-pf-preview>查看并核对</button>
    ${current.confirmed?'<button class="btn" data-pf-remove>停用当前人格</button>':''}</div>
    <p role="status" data-pf-note></p>
    <section data-pf-review hidden></section>
    <h2>版本历史</h2>
    ${state.history.map((r,i)=>`<details><summary>${h(new Date(r.at).toLocaleString())} · ${r.prompt?'已确认':'已停用'}</summary>
      <pre>${h(r.prompt)}</pre>${i && r.prompt?`<button class="btn" data-pf-restore="${i}">核对并恢复这一版</button>`:''}
    </details>`).join('') || '<p>第一次确认后，旧版会保留在这里。</p>'}`;

  /** 功能名：定位当前页面控件。适用条件：本次挂载。
   * 子功能：限制查询范围。不适用条件：不访问其他窗口。
   */
  const find = key => root.querySelector('[data-pf-'+key+']');
  const editor = find('editor'), note = find('note'), preview = find('review');
  let tab = 'full', draft = initial, from = current.confirmed?'edit':'default', intent = null, serial = 0;
  /** 功能名：失效旧确认。适用条件：正文或选择已改变。
   * 子功能：清空旧预览并取消等待中请求的展示。不适用条件：不提交更改。
   */
  function reset() {
    serial++;
    intent = null;
    preview.hidden = true;
    preview.replaceChildren();
    note.textContent = '';
  }
  /** 功能名：还原完整提示词。适用条件：输入已同步至编辑器。
   * 子功能：读取完整区或分区内容，原样保留未编辑的段落。不适用条件：不从预览差异推断正文。
   */
  function read() {
    draft = [...editor.querySelectorAll('textarea')].map((field,i,arr)=>{
      const content = field.value===field.originalValue ? field.originalText : field.value;
      const end = i+1<arr.length && content && !content.endsWith('\n')?'\n':'';
      return field.promptHeading+content+end;
    }).join('');
  }
  /** 功能名：展示对应编辑器。适用条件：已经读取之前的草稿。
   * 子功能：保留分段头和原文，提供可访问的输入标签。不适用条件：不把文本渲染为 HTML。
   */
  function show() {
    const rows = tab==='full'?[{title:'完整提示词',heading:'',body:draft}]:splitPrompt(draft);
    editor.replaceChildren();
    for (const row of rows) {
      const label = document.createElement('label');
      label.textContent = row.title;
      const field = document.createElement('textarea');
      field.setAttribute('aria-label',row.title);
      field.defaultValue = row.body;
      field.originalText = row.body;
      field.originalValue = field.value;
      field.promptHeading = row.heading;
      field.rows = tab==='full'?16:Math.max(3,Math.min(12,row.body.split('\n').length));
      label.append(field);
      editor.append(label);
    }
    root.querySelectorAll('[data-pf-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.pfTab===tab)));
  }
  /** 功能名：呈现本地失败。适用条件：提交、预览或读文件失败。
   * 子功能：保留用户输入和旧人格，提示下一步。不适用条件：不重新提交失败请求。
   */
  function failure(error) {
    note.textContent=trouble[error.code] || '这次操作没有完成。请保留输入，再核对当前版本。';
    notice(note.textContent);
  }
  /** 功能名：取得确认所需的版本和完整内容。适用条件：用户主动选择要查看的文本。
   * 子功能：等待服务器核对，明确冲突不显示启用按钮。不适用条件：不自行选择历史版本。
   */
  async function review(params) {
    reset();
    const id=serial;
    const input={...params,expected:current.version};
    const result=await request('profile_preview',input);
    if (!active()||id!==serial) return;
    intent={...input,stamp:result.stamp,confirmed:true};
    preview.hidden=false;
    preview.innerHTML=`<h2>${params.source==='remove'?'确认停用':'核对本次人格'}</h2>
      <p>${h(result.review.message)}</p>
      ${result.review.conflicts.map(s=>`<p class="pf-alert">${h(s)}</p>`).join('')}
      ${result.prompt?`<pre>${h(result.prompt)}</pre>`:''}
      ${current.prompt?`<details><summary>对比当前版本</summary><pre>${h(result.diff)}</pre></details>`:''}
      <p>确认后将影响连接这个实例的所有助手。已经打开的聊天可能需要重新连接。</p>
      <div class="pr-actions">${result.review.conflicts.length?'':`<button class="btn pf-primary" data-pf-confirm>${params.source==='remove'?'确认停用':'我已核对，确认启用'}</button>`}
      <button class="btn" data-pf-cancel>返回编辑</button></div>`;
    preview.scrollIntoView({block:'start'});
  }
  editor.addEventListener('input',()=>{reset();from='edit';});
  root.profileAbort?.abort();
  root.profileAbort=new AbortController();
  root.addEventListener('click',async event=>{
    const button = event.target.closest('button');
    if (!button || button.disabled) return;
    const data = button.dataset;
    try {
      if ('pfTab' in data) {
        read();tab=data.pfTab;show();
      } else if ('pfDefault' in data) {
        draft=state.default; from='default'; show(); await review({source:'default'});
      } else if ('pfImport' in data) {
        find('file').click();
      } else if ('pfPreview' in data) {
        read();
        await review(from==='default'?{source:from}:{source:from,prompt:draft});
      } else if ('pfGrowth' in data) {
        await review({source:'growth',target:state.proposals[Number(data.pfGrowth)].id});
      } else if ('pfRemove' in data) {
        await review({source:'remove'});
      } else if ('pfRestore' in data) {
        await review({source:'restore',target:state.history[Number(data.pfRestore)].version});
      } else if ('pfCancel' in data) {
        reset();editor.scrollIntoView({block:'center'});
      } else if ('pfConfirm' in data && intent) {
        button.disabled=true;
        const reply=await request('profile_confirm',intent);
        notice(reply.refresh);
        await mountProfile(root,request,notice,active);
      } else if ('pfDecline' in data) {
        const row=state.proposals[Number(data.pfDecline)];
        await request('profile_decline',{target:row.id,version:row.version});
        await mountProfile(root,request,notice,active);
      }
    } catch(error) { failure(error); }
  },{signal:root.profileAbort.signal});
  find('file').addEventListener('change',async event=>{
    const file=event.target.files[0];
    event.target.value='';
    if (!file) return;
    try {
      if (file.size>48000) throw new Error();
      const text=new TextDecoder('utf-8',{fatal:true}).decode(await file.arrayBuffer());
      if (!text.trim()||[...text].length>12000) throw new Error();
      reset();draft=text;from='import';show();
      note.textContent='已读入编辑区。确认前不会改变当前人格。';
    } catch {note.textContent='无法读入。请选择最多 12000 字的 UTF-8 文本文件。原内容未改变。';}
  });
  show();
}
