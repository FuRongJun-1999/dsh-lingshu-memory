import {esc as h} from './icons.js';
import {saves} from './save.js';
import {states as taskStates} from './tasks.js';

const names = {create:'新建事项',rename:'改名',aliases:'更改别名',reparent:'调整层级',move:'移动资料',
  merge_matter:'合入另一事项',split_matter:'拆成新事项',archive:'归档',restore:'恢复',undo:'撤销',
  correct:'订正原记载',change:'登记现实变化',reclassify:'改正分类',split_record:'拆分用途',
  deduplicate:'归并重复资料',dispute:'登记明确反证',expire:'标为过期',undo_correction:'撤销资料整理'};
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
  correction_undo:'整理后有其他变更。请先核对新资料和历史，再决定如何处理。',
  correction_dependency:'还有任务、人物或其他资料在使用这份原件。请先处理引用它的资料。',
  duplicate_basis:'两份资料的内容或来源不同，不能直接合并。请先核对原文。',
  effective_time:'发生时间要晚于原记载，并且不能晚于现在。',
  protected:'这份资料有专门的核对规则。请从相应的任务、人物或原件入口处理。',
  draft_unchanged:'内容没有变化，请核对要修改的文字或分类。',
  reason:'请简短说明为什么要这样处理。',
  correction_fields:'请检查资料分类和填写的内容。拆出的两份资料应有不同用途或内容。',
  name:'请检查名称，不能留空、换行或重复填写同一别名。',
};

/** 功能名：显示可点选的事项树。适用条件：持有人进入单人格工作台。
 * 子功能：浏览、展开、核对原件、整理层级、预览移动、合并、拆分和撤销。不适用条件：不绑定聊天，不改变权限。
 */
export async function mountMatters(root,request,notice,active) {
  root.classList.add('mt');
  let rows=[], records=[], selection=null, showArchive=false, revision=0;
  const opened=new Set();
  const flow=saves({root,page:'matters',request,notice,active,refresh:afterSave,restore:recover,advice,reportFailure:fail});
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
    const message=advice[error.code]||'暂时无法确认处理结果。请先查看最新内容和变更历史，确认没有保存后再试。';
    const box=field('alert');
    if (box) {
      box.hidden=false;
      box.textContent=message;
    }
    const editor=field('editor');
    if (editor&&!editor.hidden) {
      editor.querySelector('[data-mt-failure]')?.remove();
      const local=document.createElement('div');
      local.setAttribute('data-mt-failure','');
      local.innerHTML=`<p>${h(message)}</p><button type="button" class="btn" data-mt-reload>查看最新内容</button>`;
      editor.append(local);
      local.scrollIntoView({block:'nearest'});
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
        <span>${h(label(row))}<small>${h(parts[row.part]||'记录')} · ${row.share_label||row.state?h(row.share_label||taskStates[row.state])+' · ':''}${row.matter===item.id?'主要归属':'关联自 '+h(find(row.matter)?.path||'另一事项')}</small></span></label>
        ${!item.inactive&&['diary','library','plan','contacts'].includes(row.part)&&row.occurred?`<button class="btn" data-mt-correct="${h(row.id)}">纠错和整理</button>`:''}
        <button class="btn" data-mt-history="${h(row.id)}">查看历史</button></div>`).join('')||'<p>这个事项还没有资料。</p>'}</div>
      ${item.inactive||!list.length?'':`<div class="mt-actions">
        <button class="btn" data-mt-action="move">移动或关联所选</button><button class="btn" data-mt-action="split_matter">拆成新事项</button></div>`}`;
  }
  /** 功能名：刷新可见资料。适用条件：首次打开、主动重读或保存完成。
   * 子功能：核对请求顺序和当前页面，重建目录并定位上次选择。不适用条件：不在未确认时自动改稿。
   */
  async function load(changed) {
    const id=++revision;
    const data=await request('directory',{kind:'tree'});
    if(!active())return;
    if(changed?.()) {
      rows=data.matters;
      records=data.records;
      field('tree').innerHTML=tree()||'<p>还没有事项。</p>';
      return;
    }
    if(revision!==id) return;
    rows=data.matters;
    records=data.records;
    if (!find(selection)||(!showArchive && find(selection)?.inactive)) selection=rows.find(r=>showArchive||!r.inactive)?.id;
    for(let node=find(selection);node?.parent;node=find(node.parent)) opened.add(node.parent);
    root.innerHTML=`<header class="pr-bar"><h1>事项</h1><div class="mt-actions">
      <button class="btn pf-primary" data-mt-action="create">新建事项</button>
      <button class="btn" data-mt-hints>查看整理建议</button>
      <button class="btn" data-mt-reload>查看最新内容</button></div></header>
      <p>一个聊天可以处理多件事。移动资料时保留原文、时间和已有版本。</p>
      <label><input type="checkbox" data-mt-archive ${showArchive?'checked':''}> 显示已归档事项</label>
      <p role="alert" data-mt-alert hidden></p>
      <div class="mt-grid"><section aria-label="事项树" data-mt-tree>${tree()||'<p>还没有事项。</p>'}</section>
        <section data-mt-records></section></div>
      <section data-mt-editor hidden></section>
      ${data.corrections.length?`<details data-mt-corrections><summary>最近的资料整理</summary>
        ${data.corrections.map(e=>`<div class="pr-bar">${h(new Date(e.at).toLocaleString())} · ${h(names[e.operation])} · ${h(e.reason)}
          <button class="btn" data-mt-recover="${h(e.id)}">核对并撤销</button></div>`).join('')}</details>`:''}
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
    const anchor=selection&&!['create','undo','undo_correction'].includes(change.operation)?{matter:selection}:undefined;
    let seen;
    try { seen=await request('organize',{change}); }
    catch(error) { if (active()&&id===revision) fail(error); return; }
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
      field('confirm').onclick=event=>active()&&id===revision&&flow.send('organize',
        {change,review:seen.review,confirmed:true,_anchor:anchor},event.currentTarget);
    }
    box.scrollIntoView({block:'nearest'});
  }
  /** 功能名：按回执选中存放事项。适用条件：已有正式保存结果。
   * 子功能：重读树后定位真实去向，保留后续表单。不适用条件：不重复确认已生效的操作。 */
  async function afterSave(saved,changed) {
    if(!changed()) selection=saved.matter_id||selection;
    await load(changed);
  }
  /** 功能名：恢复尚未保存的事项整理。适用条件：明确未写入或重新核对。
   * 子功能：按原目标定位和保留关键输入，确认过期时重新展示最新影响。不适用条件：不代替使用者重新确认。 */
  async function recover(body,changed,review){
    if(!body?.change||changed())return;
    const c=body.change, op=c.operation;
    if(review)await load(changed);
    if(changed())return;
    const undo=op==='undo'||op==='undo_correction';
    const fixed=['correct','change','reclassify','split_record','deduplicate','dispute','expire'].includes(op);
    const moving=op==='move'||op==='split_matter';
    const record=records.find(r=>r.id===c.target);
    if(undo){
      const attr=op==='undo'?'mtRevert':'mtRecover';
      const prior=[...root.querySelectorAll('[data-mt-revert],[data-mt-recover]')].find(el=>el.dataset[attr]===c.target);
      if(!prior)return;
      prior.closest('details').open=true;
      return reconsider(c,prior.parentElement.firstChild.textContent.trim());
    }
    if(op!=='create'){
      const parent=fixed?record?.matter:(body._anchor?.matter||(op==='move'?record?.matter:c.target));
      const node=find(parent);
      if(!node||!!node.inactive!==(op==='restore')||(!fixed&&op!=='move'&&c.target!==parent))return;
      if(node.inactive){
        showArchive=true;
        field('archive').checked=true;
      }
      selection=parent;
      for(let node=find(selection);node?.parent;node=find(node.parent))opened.add(node.parent);
      field('tree').innerHTML=tree();
      panel();
      if(op==='archive'||op==='restore')return reconsider(c,node.path);
    }
    if(fixed){
      if(!record||record.edition!==c.version||record.matter!==selection)return;
      await revise(c.target,changed);
      if(changed()||!field('method'))return;
      field('method').value=op;
      if(field('method').value!==op)return;
      field('method').onchange();
      for(const key of ['content','title','part','reason'])if(field(key))field(key).value=c[key]||'';
      if(field('other'))field('other').value=c.items?.[0]||'';
      if(c.effective&&field('time')){
        const date=new Date(c.effective);
        field('time').value=new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
      }
      c.pieces?.forEach((part,i)=>{
        field('kind'+(i+1)).value=part.part;
        field('label'+(i+1)).value=part.title;
        field('text'+(i+1)).value=part.content;
      });
      return field('evaluate');
    }
    if(moving){
      const ids=new Set(op==='move'?[c.target,...c.items]:c.items);
      if(!ids.size)return;
      for(const input of root.querySelectorAll('[data-mt-check]'))input.checked=ids.delete(input.value);
      if(ids.size){
        notice('有勾选的资料已移走或不可用，请重新核对后选择。');
        return;
      }
    }
    if(!moving&&!['create','rename','aliases','reparent','merge_matter'].includes(op))return;
    edit(op);
    if(field('name'))field('name').value=c.name;
    if(field('aliases'))field('aliases').value=c.aliases.join('\n');
    if(field('separate'))field('separate').checked=!!c.separate;
    if(field('reason'))field('reason').value=c.reason||'';
    const dest=field('destination');
    if(dest){
      const id=c.matter||c.into||c.parent||'';
      dest.value=id;
      if(dest.value!==id){
        dest.required=true;
        if(!dest.value)dest.selectedIndex=-1;
        notice('原来的去向已不可用，请重新选择。');
      }
      dest.onchange?.();
    }
    if(field('options')){
      for(const input of root.querySelectorAll('[data-mt-associate]')){
        input.checked=!input.disabled&&c.related?.includes(input.value);
      }
      field('options').open=!!c.related?.length;
    }
    return field('review');
  }
  /** 功能名：重开简单整理的核对页。适用条件：归档、恢复或撤销没有单独的编辑器。
   * 子功能：列出原操作及原因，需再点按才能取新预览。不适用条件：不重放上次确认。 */
  function reconsider(change,label){
    const box=field('editor');
    box.hidden=false;
    box.innerHTML=`<h2>${h(names[change.operation])}</h2><p>${h(label)}</p>
      <form><label>说明（选填）<input data-mt-reason maxlength="512" value="${h(change.reason||'')}"></label>
      <div class="mt-actions"><button class="btn pf-primary" data-mt-review>核对影响</button>
      <button type="button" class="btn" data-mt-close>取消</button></div></form>`;
    box.querySelector('form').onsubmit=event=>{
      event.preventDefault();
      const params={...change}, reason=field('reason').value.trim();
      if(reason)params.reason=reason;else delete params.reason;
      preview(params).catch(fail);
    };
    return field('review');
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
      ${op==='create'?'':'<label>说明（选填）<input data-mt-reason maxlength="512"></label>'}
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
      const reason=field('reason')?.value.trim();
      if(reason)change.reason=reason;
      else delete change.reason;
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
  /** 功能名：逐份核对原文和用途。适用条件：在事项中选择可整理的记录。
   * 子功能：区分订正与新变化，按范围选取材料，提交版本化预览。不适用条件：不改变工作身份、人设或审批权限。
   */
  async function revise(target,changed) {
    const row=records.find(x=>x.id===target);
    if (!row) return;
    const id=++revision;
    const old=(await request('directory',{kind:'history',target,edition:row.edition})).snapshot;
    if (!active()||id!==revision||changed?.()) return;
    const box=field('editor');
    const actions=row.part==='plan'?['reclassify']:['correct','change','reclassify','split_record','deduplicate','dispute','expire'];
    const types=['diary','library','contacts','plan'];
    box.hidden=false;
    box.innerHTML=`<h2>纠错和整理 · ${h(old.title)}</h2>
      <p>${h(parts[old.part])} · ${h(new Date(old.occurred).toLocaleString())}</p>
      <p class="mt-source">${h(old.content)}</p>
      <form><label>怎么处理<select data-mt-method>${actions.map(k=>`<option value="${k}">${names[k]}</option>`).join('')}</select></label>
      <div data-mt-revision></div>
      <label>原因<input data-mt-reason required maxlength="512" placeholder="例如：核对了原件，登记时抄错了"></label>
      <div class="mt-actions"><button class="btn pf-primary" data-mt-evaluate>查看影响</button>
      <button type="button" class="btn" data-mt-close>取消</button></div></form>`;
    /** 功能名：列出改类和拆分可选用途。适用条件：已读取原件。
     * 子功能：将允许的类别列成可点选的名称。不适用条件：不改变资料的可见范围。
     */
    const typeOptions=keys=>keys.map(k=>`<option value="${k}">${parts[k]}</option>`).join('');
    const method=field('method');
    method.onchange=()=>{
      const op=method.value;
      let html='';
      if (op==='correct'||op==='change') {
        html=op==='correct'?'<p>当时就记错了。旧文仅供追溯，原发生时间不变。</p>':
          '<p>当时记得对，后来发生了变化。留空表示现在生效。</p><label>发生时间（本地时间）<input type="datetime-local" data-mt-time></label>';
        html+=`<label>题目<input data-mt-title required maxlength="96" value="${h(old.title)}"></label>
          <label>新内容<textarea data-mt-content required rows="4" maxlength="16000">${h(old.content)}</textarea></label>`;
      } else if (op==='reclassify') {
        html=`<label>正确分类<select data-mt-part>${typeOptions(types.filter(k=>k!==row.part))}</select></label>`;
      } else if (op==='split_record') {
        html='<p>原文保留。拆出的资料来自同一个来源。</p>'+[1,2].map(i=>`<fieldset><legend>第 ${i} 份</legend>
          <label>用途<select data-mt-kind${i}>${typeOptions(types)}</select></label>
          <label>题目<input data-mt-label${i} required maxlength="96"></label>
          <label>内容<textarea data-mt-text${i} required rows="3" maxlength="16000"></textarea></label></fieldset>`).join('');
      } else if (op==='expire') {
        html='<p>过期后只保留历史。仍有其他资料引用时会先提醒你。</p>';
      } else {
        const others=records.filter(v=>v.id!==target&&v.area===row.area&&types.includes(v.part)&&v.part!=='plan'&&
          (row.area!=='session'||row.creator===v.creator)&&!find(v.matter)?.inactive&&
          (op!=='deduplicate'||v.matter===row.matter&&v.part===row.part));
        html=`<p>${op==='dispute'?'只在有明确反证时登记。双方暂停用作结论。':'保留上面的原件，归档重复项。请先对照原文。'}</p>
          <label>另一份资料<select data-mt-other required>
          <option value="">${others.length?'请选择一份资料':'没有可选的资料'}</option>
          ${others.map(v=>`<option value="${h(v.id)}">${h(find(v.matter)?.path||'')} · ${h(label(v))} · ${h(v.creator)} · ${h(new Date(v.occurred).toLocaleString())}</option>`).join('')}
          </select></label>`;
      }
      field('revision').innerHTML=html;
    };
    method.onchange();
    box.querySelector('form').onsubmit=event=>{
      event.preventDefault();
      const op=method.value;
      const change={operation:op,target,reason:field('reason').value.trim(),version:row.edition};
      if (op==='correct'||op==='change'){
        change.content=field('content').value;
        change.title=field('title').value;
        if (field('time')?.value) change.effective=new Date(field('time').value).toISOString();
      } else if(op==='reclassify') change.part=field('part').value;
      else if(op==='split_record') change.pieces=[1,2].map(i=>({
        part:field('kind'+i).value,title:field('label'+i).value,content:field('text'+i).value}));
      else if(op!=='expire') change.items=[field('other').value];
      preview(change).catch(fail);
    };
    box.scrollIntoView({block:'nearest'});
    method.focus();
  }
  /** 功能名：核对整理建议。适用条件：持有人主动打开事项整理提示。
   * 子功能：按原文和时间展示线索，联到原件或撤销入口。不适用条件：不因同题自行合并或判定冲突。
   */
  async function suggestions(){
    const id=++revision;
    const result=await request('directory',{kind:'review',limit:'local'});
    if(!active()||id!==revision) return;
    const box=field('editor');
    box.hidden=false;
    box.innerHTML=`<h2>待核对的资料</h2>${result.items.map(info=>`<section>
      <h3>${h(info.reason)}</h3>
      ${info.records.map(r=>`<p>${h(r.title)} · ${h(r.author)} · ${h(new Date(r.occurred).toLocaleString())}
        <button class="btn" data-mt-read="${h(r.edition)}" data-source="${h(r.id)}" ${r.known?`data-known="${h(r.known)}"`:''}>${r.historical_only?'回看当时原文':'核对原文'}</button>
        ${records.some(v=>v.id===r.id)&&!info.change_id?`<button class="btn" data-mt-correct="${h(r.id)}">纠错和整理</button>`:''}</p>`).join('')}
        ${info.change_id?`<button class="btn" data-mt-recover="${h(info.change_id)}">核对并撤销争议</button>`:''}
        </section>`).join('')||'<p>目前没有需要核对的线索。</p>'}
      <button class="btn" data-mt-close>关闭</button>`;
    box.scrollIntoView({block:'start'});
  }
  root.onchange=event=>{
    if(event.target.matches('[data-mt-check]')&&!field('editor').hidden){
      ++revision;
      const box=field('editor');
      box.replaceChildren();
      box.textContent='勾选的资料有变化，请重新点选要做的整理。';
    }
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
      } else if ('mtCorrect' in data) {
        field('alert').hidden=true;
        await revise(data.mtCorrect);
      } else if ('mtHints' in data) {
        await suggestions();
      } else if ('mtRecover' in data) {
        await preview({operation:'undo_correction',target:data.mtRecover,reason:'持有人核对后撤销资料整理'});
      } else if ('mtRead' in data) {
        const id=++revision;
        const version=data.known?{at:data.known,known:data.known}:{edition:data.mtRead,include_archived:true};
        const result=await request('directory',{kind:'history',target:data.source,...version});
        if (!active()||id!==revision||!button.isConnected) return;
        const source=document.createElement('span');
        source.className='mt-source';
        source.textContent=result.snapshot?.edition===data.mtRead?
          result.hint+'\n'+result.snapshot.content:'这条历史记录已不可用，请重新核对资料。';
        button.replaceWith(source);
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
          ${history.editions.map((r,i)=>`<p>原件第 ${i+1} 版 · ${h(r.author)} · 登记于 ${h(new Date(r.known).toLocaleString())}
            ${r.occurred?` · 发生于 ${h(new Date(r.occurred).toLocaleString())}${r.corrected?' · 已订正':''}
              <button class="btn" data-mt-read="${h(r.edition)}" data-source="${h(data.mtHistory)}">核对原文</button>`:''}</p>`).join('')}
          <button class="btn" data-mt-close>关闭</button>`;
        box.scrollIntoView({block:'nearest'});
      }
    } catch (error) {fail(error);}
  };
  await load();
  if(active()) await flow.start();
}
