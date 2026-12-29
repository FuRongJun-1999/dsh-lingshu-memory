import {esc as h} from './icons.js';

const names = {create:'新建事项',rename:'改名',aliases:'更改别名',reparent:'调整层级',move:'移动资料',
  merge_matter:'合入另一事项',split_matter:'拆成新事项',archive:'归档',restore:'恢复',undo:'撤销'};
const parts = {diary:'日记',library:'知识',contacts:'联系人记录',plan:'计划',person:'人物卡',
  experience:'经历',contact_item:'人物资料',relation:'关系',self_pin:'六问确认'};
const advice={
  stale_snapshot:'有关资料刚有变更。这次没有保存，请查看最新内容后再试。',
  matter_ambiguous:'有同名事项。请选择已有事项，或明确另建同名事项。',
  matter_tree:'请改选其他上级。事项不能放到自己或自己的下级中。',
  matter_archived:'上级事项已归档。请先恢复上级事项。',
  matter_scope:'这次操作可能改变资料的可见范围。请保持私有资料的原归属。',
  dependency_unknown:'部分相关资料暂时无法核对，整批没有改动。请检查功能开关和原件是否还可用。',
  stale_target:'资料已被修改或撤回，请重新查找原件。',
  unchanged:'当前内容与所选结果相同，无需保存。',
  references:'请检查勾选的资料和归属。主要事项不能同时作为关联事项。',
  name:'请检查名称，不能留空、换行或重复填写同一别名。',
};

/** 功能名：显示可点选的事项树。适用条件：持有人进入单人格工作台。
 * 子功能：浏览、展开、核对原件、整理层级、预览移动、合并、拆分和撤销。不适用条件：不绑定聊天，不改变权限。
 */
export async function mountMatters(root,request,notice,active) {
  root.classList.add('mt');
  let rows=[], records=[], selection=null, showArchive=false, revision=0;
  const opened=new Set();
  /** 功能名：查找当前页面元素。适用条件：已创建的工作台节点。
   * 子功能：限定查询范围。不适用条件：不遍历其他助手的页面。
   */
  const field = key=>root.querySelector('[data-mt-'+key+']');
  /** 功能名：按编号找事项。适用条件：已从服务器取得可见树。
   * 子功能：兼容不同分支同名。不适用条件：不以展示名猜测。
   */
  const find = key=>rows.find(v=>v.id===key);
  /** 功能名：识别资料的标题。适用条件：浏览资料列表。
   * 子功能：兼容普通题名、人物和关系。不适用条件：不将题名用作授权。
   */
  const label = row=>row.title || row.name || row.label || '关联登记';
  /** 功能名：按归属查资料。适用条件：当前可见事项。
   * 子功能：同时包括主归属和次要关联。不适用条件：不复制原文。
   */
  const items = key=>records.filter(r=>r.matter===key||r.related.includes(key));
  /** 功能名：显示错误和恢复动作。适用条件：本机操作无法确认。
   * 子功能：保留输入，区分需重读和可直接修改的情形。不适用条件：不盲目重试写入。
   */
  function fail(error) {
    if (!active()) return;
    const message=advice[error.code]||'这次更改未能确认，请核对当前事项后再试。';
    const box=field('alert');
    if (box) {
      box.hidden=false;
      box.textContent=message;
    }
    notice(message);
  }
  /** 功能名：渲染层级。适用条件：已按编号取得单父树。
   * 子功能：保留展开状态、显示条目数量和归档标识。不适用条件：不改变归属。
   */
  function tree(parent=null){
    return rows.filter(r=>r.parent===parent && (showArchive||!r.inactive)).map(r=>{
      const sub=tree(r.id);
      const title=`<button type="button" data-mt-item="${h(r.id)}" aria-current="${r.id===selection}">
        ${h(r.name)}${r.restricted?' · 仅原聊天':''}${r.inactive?' · 归档':''}<small>${items(r.id).length}</small></button>`;
      return sub ? `<details data-group="${h(r.id)}" ${opened.has(r.id)?'open':''}><summary>${title}</summary>
        <div class="mt-branch">${sub}</div></details>` : `<div class="mt-leaf">${title}</div>`;
    }).join('');
  }
  /** 功能名：渲染当前事项。适用条件：用户选择节点。
   * 子功能：显示原名、路径、关联来源、历史和允许执行的动作。不适用条件：不直接对记录做变更。
   */
  function panel() {
    const item=find(selection);
    const box=field('records');
    if (!item) {
      box.textContent='从事项树选择要查看的事项，或点「新建事项」。';
      return;
    }
    const actions=item.inactive ? (item.archived?['restore']:[]) :
      ['rename','reparent','aliases','archive','merge_matter'];
    const list=items(item.id);
    box.innerHTML=`<small>${h(item.path)}</small><h2>${h(item.name)}</h2>
      ${item.aliases.length?`<p>别名　${item.aliases.map(h).join('、')}</p>`:''}
      ${item.inactive&&!item.archived?'<p>请先恢复上级事项。</p>':''}
      <div class="mt-actions">${actions.map(key=>`<button class="btn" data-mt-action="${key}">${names[key]}</button>`).join('')}
        <button class="btn" data-mt-history="${h(item.id)}">事项历史</button></div>
      <div class="mt-list">${list.map(row=>`<div class="mt-record">
        <label>${!item.inactive && row.matter===item.id?`<input type="checkbox" data-mt-check value="${h(row.id)}">`:''}
        <span>${h(label(row))}<small>${h(parts[row.part]||'记录')} · ${row.matter===item.id?'主要归属':'关联自 '+h(find(row.matter)?.path||'另一事项')}</small></span></label>
        <button class="btn" data-mt-history="${h(row.id)}">查看历史</button></div>`).join('')||'<p>这个事项还没有资料。</p>'}</div>
      ${item.inactive||!list.length?'':`<div class="mt-actions">
        <button class="btn" data-mt-action="move">移动或关联所选</button><button class="btn" data-mt-action="split_matter">拆成新事项</button></div>`}`;
  }
  /** 功能名：刷新可见资料。适用条件：首次打开、主动重读或保存完成。
   * 子功能：核对请求顺序和当前页面，重建目录并定位上次选择。不适用条件：不在未确认时自动改稿。
   */
  async function load() {
    const id=++revision;
    const data=await request('directory',{kind:'tree'});
    if (!active()||revision!==id) return;
    rows=data.matters;
    records=data.records;
    if (!find(selection)||(!showArchive && find(selection)?.inactive)) selection=rows.find(r=>showArchive||!r.inactive)?.id;
    for(let node=find(selection);node?.parent;node=find(node.parent)) opened.add(node.parent);
    root.innerHTML=`<header class="pr-bar"><h1>事项</h1><div class="mt-actions">
      <button class="btn pf-primary" data-mt-action="create">新建事项</button>
      <button class="btn" data-mt-reload>查看最新内容</button></div></header>
      <p>一个聊天可以处理多件事。移动资料时保留原文、时间和已有版本。</p>
      <label><input type="checkbox" data-mt-archive ${showArchive?'checked':''}> 显示已归档事项</label>
      <p role="alert" data-mt-alert hidden></p>
      <div class="mt-grid"><section aria-label="事项树" data-mt-tree>${tree()||'<p>还没有事项。</p>'}</section>
        <section data-mt-records></section></div>
      <section data-mt-editor hidden></section>
      ${data.arrangements.length?`<details data-mt-undo><summary>最近的整理记录</summary>
        ${data.arrangements.map(e=>`<div class="pr-bar">${h(new Date(e.at).toLocaleString())} · ${h(names[e.operation]||'整理')}
          <button class="btn" data-mt-revert="${h(e.id)}">核对并撤销</button></div>`).join('')}</details>`:''}`;
    for(const group of root.querySelectorAll('details[data-group]')){
      group.ontoggle=()=>group.open?opened.add(group.dataset.group):opened.delete(group.dataset.group);
    }
    panel();
  }
  /** 功能名：在工作台核对调整的范围。适用条件：动作对象和去向都已选择。
   * 子功能：显示实际差异与依赖，必要时显式选择联动，按预览版本确认一次。不适用条件：不允许只写一半。
   */
  async function preview(change) {
    const id=++revision;
    const seen=await request('organize',{change});
    if (!active()||id!==revision) return;
    const box=field('editor');
    box.hidden=false;
    if (seen.status==='dependencies') {
      box.innerHTML=`<h2>这些资料需要一起处理</h2><p>本次还没有移动任何内容。</p>
        ${seen.related.map(x=>`<p>${h(x.title)}</p>`).join('')}
        <button class="btn" data-mt-with>一起核对</button><button class="btn" data-mt-close>取消</button>`;
      field('with').onclick=()=>preview({...change,include_dependencies:true}).catch(fail);
    } else {
      box.innerHTML=`<h2>核对此次${h(names[change.operation])}</h2>
        ${seen.impact.map(item=>`<p>${h(item)}</p>`).join('')}
        <div class="mt-actions"><button class="btn pf-primary" data-mt-confirm>确认${h(names[change.operation])}</button>
        <button class="btn" data-mt-close>取消</button></div>`;
      field('confirm').onclick=async event=>{
        event.target.disabled=true;
        try {
          const saved=await request('organize',{change,review:seen.review,confirmed:true});
          if (!active()) return;
          selection=saved.matter_id || selection;
          notice('已保存。历史记录可随时核对。');
          await load();
        } catch(error) {fail(error);}
      };
    }
    box.scrollIntoView({block:'nearest'});
  }
  /** 功能名：弹出本次整理需要的字段。适用条件：从选中事项操作。
   * 子功能：上级、主事项和批量材料均按可读名称点选。不适用条件：不要求粘贴内部编号。
   */
  function edit(op) {
    ++revision;
    const selected=[...root.querySelectorAll('[data-mt-check]:checked')].map(e=>e.value);
    if (['move','split_matter'].includes(op)&&!selected.length) return notice('请先勾选要整理的资料。');
    const item=find(selection);
    const change={operation:op};
    if (op!=='create') change.target=selection;
    if (op==='move') change.target=selected[0];
    if (op==='archive'||op==='restore') return preview(change);
    const single=op==='move' && selected.length===1 ? records.find(r=>r.id===selected[0]) : null;
    const candidates=rows.filter(r=>!r.inactive&&(single||!['move','merge_matter','reparent'].includes(op)||r.id!==selection));
    const box=field('editor');
    box.hidden=false;
    box.innerHTML=`<h2>${h(names[op])}</h2><form>
      ${['create','rename','split_matter'].includes(op)?`<label>事项名称<input data-mt-name maxlength="96" value="${op==='rename'?h(item.name):''}" required></label>`:''}
      ${op==='create'?'<label><input type="checkbox" data-mt-separate> 与同名事项分开记录</label>':''}
      ${op==='aliases'?`<label>每行一个别名<textarea data-mt-aliases rows="4">${h(item.aliases.join('\n'))}</textarea></label>`:''}
      ${['create','reparent','move','merge_matter'].includes(op)?`<label>${['move','merge_matter'].includes(op)?'移入事项':'上级事项'}
      <select data-mt-destination ${['move','merge_matter'].includes(op)?'required':''}>
        <option value="">${['move','merge_matter'].includes(op)?'请选择':'最上层'}</option>
        ${candidates.map(r=>`<option value="${h(r.id)}">${h(r.path)}${candidates.some(c=>c.id!==r.id&&c.path===r.path)?' · '+h(r.id.slice(-6)):''}</option>`).join('')}
      </select></label>`:''}
      ${single?`<details class="mt-options" data-mt-options><summary>同时关联到其他事项</summary>
        <p>只增加查看入口，保留同一份原件。</p>
        ${candidates.map(r=>`<label><input type="checkbox" data-mt-associate value="${h(r.id)}" ${single.related.includes(r.id)?'checked':''}> ${h(r.path)}</label>`).join('')}</details>`:''}
      <div class="mt-actions"><button class="btn pf-primary" data-mt-review>核对影响</button><button type="button" class="btn" data-mt-close>取消</button></div></form>`;
    if (single) {
      const dest=field('destination');
      dest.value=selection;
      dest.onchange=()=>{
        for (const input of box.querySelectorAll('[data-mt-associate]')) {
          input.disabled=input.value===dest.value;
          if (input.disabled) input.checked=false;
        }
      };
      dest.onchange();
    }
    box.querySelector('form').onsubmit=event=>{
      event.preventDefault();
      if (field('name')) change.name=field('name').value.trim();
      if (op==='create') change.separate=field('separate').checked;
      if (op==='aliases') change.aliases=field('aliases').value.split(/\r?\n/).map(v=>v.trim()).filter(Boolean);
      if (['create','reparent'].includes(op)) change.parent=field('destination').value||null;
      if (op==='move') Object.assign(change,{matter:field('destination').value,items:selected.slice(1)});
      if (single) change.related=[...box.querySelectorAll('[data-mt-associate]:checked')].map(el=>el.value);
      if (op==='split_matter') change.items=selected;
      if (op==='merge_matter') change.into=field('destination').value;
      preview({...change}).catch(fail);
    };
    box.scrollIntoView({block:'nearest'});
    box.querySelector('input,select,textarea')?.focus();
  }
  root.onchange=event=>{
    if (event.target.matches('[data-mt-archive]')) {
      showArchive=event.target.checked;
      load().catch(fail);
    }
  };
  root.onclick=async event=>{
    const button=event.target.closest('button');
    if (!button || button.disabled) return;
    const data=button.dataset;
    try {
      if ('mtReload' in data) return await load();
      if ('mtItem' in data) {
        ++revision;
        selection=data.mtItem;
        for (const b of root.querySelectorAll('[data-mt-item]')) b.setAttribute('aria-current',String(b===button));
        field('alert').hidden=field('editor').hidden=true;
        field('editor').replaceChildren();
        panel();
      } else if ('mtClose' in data) {
        ++revision;
        field('editor').hidden=true;
        field('editor').replaceChildren();
      } else if ('mtAction' in data) {
        field('alert').hidden=true;
        await edit(data.mtAction);
      } else if ('mtRevert' in data) {
        await preview({operation:'undo',target:data.mtRevert});
      } else if ('mtHistory' in data) {
        const id=++revision;
        const history=await request('directory',{kind:'history',target:data.mtHistory});
        if (!active()||id!==revision) return;
        const box=field('editor');
        box.hidden=false;
        box.innerHTML=`<h2>变更历史</h2>
          ${history.revisions.map(r=>`<p>${h(new Date(r.at).toLocaleString())} · ${h(r.author)} · ${h(r.reason)}
            ${h(r.name||find(r.matter)?.path||'')}</p>`).join('') || '<p>保留原有归属，未登记新调整。</p>'}
          ${history.editions.map((r,i)=>`<p>原件第 ${i+1} 版 · ${h(r.author)} · ${h(new Date(r.known).toLocaleString())}</p>`).join('')}
          <button class="btn" data-mt-close>关闭</button>`;
        box.scrollIntoView({block:'nearest'});
      }
    } catch (error) {fail(error);}
  };
  await load();
}
