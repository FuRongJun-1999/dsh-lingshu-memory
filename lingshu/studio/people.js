import {esc as h} from './icons.js';
import {personCode} from './person-labels.js';
import {saves} from './save.js';
import {contactMap} from './people-map.js';

const reason = {cannot_overwrite:'这份记忆不可覆盖。请先核对原件的保护设置。',protected:'这份资料受保护或是任务，请回原件核对。',correction_dependency:'其他资料还在使用这份原件。请先从事项中核对影响。',person_target:'这张卡或关联刚刚变化，请刷新后重新选择。',person_basis:'请在下方选择仍能查到、可共享的原件。私有记录不会作为人物依据。',
  ambiguous_target:'同一条记忆涉及多个人或多个主题，无法确定要改哪一条。没有保存，请先核对原件。',
  person_split:'请选择要调整的资料。关系双方不能调整为同一人。',person_undo:'直接撤销可能恢复已移除的资料、重复关系或覆盖后来的整理。没有改动，请点「查看关联变更」核对。',
  unrelated_basis:'所选原件与要整理的人物没有明确关联。请在下方选与当事人有关的原件。',
  person_info:'请写明主题和内容。推断还要写清理由。',person_link:'请选择不同的人物，写明关系和同一事项的依据。',aliases:'别名不能重复或与姓名相同，每行一个，最多 12 个。',
  duplicate_item:'这条材料已经关联，无需再添加。',duplicate_relation:'已保存相同关系，请先核对原记录。',stale_snapshot:'其他地方刚更新过。请刷新后重新核对，旧版本未覆盖新内容。',
  dependency_unknown:'有相关资料无法核对，可能已撤回、归档或暂不可见。本次没有改动，请先检查来源。',
  person:'请写 1 至 48 字的姓名和最多 64 字的备注，去掉首尾空格。',draft_unchanged:'内容没有变化。',disabled:'联系人已停用。请先到设置中启用联系人。'};
const kind={relation:'关系',experience:'经历',person_info:'资料'};
const actions={assign_contact:'核对归属',merge_people:'合并人物',split_person:'调整归属',edit_person:'修改人物卡',create_person:'建卡',undo_people:'撤销整理',
  change_relation:'登记关系变化',correct_relation:'更正关系',end_relation:'结束关系',withdraw_relation:'撤回关系',remove_person_info:'移除关联',...kind};

/** 功能名：查看本次整理及后来调整。适用条件：当前卡已获得的可见记录。
 * 子功能：提示暂停使用的依据、关联调整及撤销入口。不适用条件：不查找或重放无权读取的来源。
 */
function adjustments(changes) {
  return changes.map((x,index)=>{
    const subsequent=changes.slice(index+1).filter(r=>!r.reversed);
    const linked=subsequent.map(r=>`<p>${h(actions[r.operation])} · ${h(new Date(r.at).toLocaleString())} ${h(r.hint||r.reason||'')}</p>`).join('');
    return `<article><b>${h(actions[x.operation])}</b> · ${h(new Date(x.at).toLocaleString())}
      ${x.reversed?'已撤销':`${x.hint?`<p>${h(x.hint)}</p>`:''}
      <button class="btn" data-pc-undo="${h(x.id)}">核对并撤销</button>
      <details><summary>查看关联变更</summary>${linked||'<p>此人暂无后续可见的调整。撤销前还会核对原件及关系双方。</p>'}</details>`}</article>`;
  }).join('');
}

/** 功能名：展示人物沿革。适用条件：本次打开的人物或关系。
 * 子功能：显示登记、来源、角色与变化历史。不适用条件：不拿历史称谓代替当前记录。
 */
function history(row){
  return `<details><summary>查看沿革和依据</summary>
  ${row.editions.map(r=>`<p>${h(new Date(r.occurred).toLocaleString())} · ${h(r.name||r.label||r.topic||'资料')} ${h(r.caption||r.role||'')} ${h((r.aliases||[]).join('、'))}
  <small>登记于 ${h(new Date(r.at).toLocaleString())} · ${h(r.author)}</small></p>`).join('')}
  ${row.timeline.map(r=>`<p>${h(actions[r.action]||'变动')} · ${h(r.reason)}
    <small>${h(new Date(r.at).toLocaleString())} · ${h(r.author)}　${h(r.basis.map(s=>s.title).join('、'))}</small></p>`).join('')}</details>`;
}

/** 功能名：显示人物卡、参与经历和关系。适用条件：本机持有人，当前时点。
 * 子功能：按编号核对同名人物，点选原件，支持预览合并、拆分和撤销。不适用条件：不确认人格或代表其他人决定。
 */
export async function mountPeople(root,request,notice,active,initial){
  let people=[],evidence=[],selected,epoch=0;
  root.classList.add('pc');
  root.innerHTML=`<div class="pc-toolbar pc-tabs"><h2>联系人</h2><button class="btn" data-pc-back aria-pressed="true">联系人名录</button><button class="btn" data-pc-map aria-pressed="false">打开关系网</button><button class="btn" data-action="view" data-id="contact-notes">原始记录</button></div>
    <p data-pc-error role="alert" hidden></p><p data-pc-progress aria-live="polite"></p>
    <section data-pc-graph hidden></section><section data-pc-directory><div class="pc-toolbar"><input data-pc-search aria-label="找人物" placeholder="搜索姓名、别名、备注或卡号">
    <button class="btn primary" data-pc-new>补充联系人</button><button class="btn" data-pc-refresh>刷新</button></div>
    <details data-pc-clues hidden></details><div class="pc-body"><section data-pc-list></section>
    <div><section data-pc-detail></section><section data-pc-edit hidden></section></div></div></section>`;
  /** 功能名：定位人物页控件。适用条件：当前渲染范围。
   * 子功能：按固定属性查找。不适用条件：不拼接人物输入。
   */
  const find=k=>root.querySelector('[data-pc-'+k+']');
  const detail=find('detail'),box=find('edit');
  const mapPanel=find('graph'), directory=find('directory');
  const graph=contactMap(mapPanel,request,active,openLine,fail);
  let stamp='', newest=0;
  /** 功能名：切换名录和关系网。适用条件：工作台联系人。子功能：保留筛选和未保存输入。不适用条件：不重建工作台。 */
  async function view(network,center){
    directory.hidden=network;mapPanel.hidden=!network;
    find('back').setAttribute('aria-pressed',String(!network));
    find('map').setAttribute('aria-pressed',String(network));
    if(network)await graph.show(center);
  }
  /** 功能名：从关系追溯。适用条件：图中有可见来源。子功能：定位相应条目和原件。不适用条件：不静默丢弃编辑。 */
  async function openLine(person,id){
    if(!box.hidden){await view(false);return notice('已保留编辑内容，请保存或取消后再查看另一条依据。');}
    await view(false);
    await open(person);
    if(!active())return;
    const button=[...detail.querySelectorAll('[data-pc-original]')].find(b=>b.dataset.pcOriginal===id);
    if(!button)return notice('这条关联刚有变化，请刷新后核对。');
    await original(button);
    button.scrollIntoView({block:'center'});
  }
  /** 功能名：以当前原件为准显示进度。适用条件：可见范围。子功能：说明自动整理与暂留线索。不适用条件：不把未核对内容当成事实。 */
  function progress(rows){
    const s=rows.organizing;
    find('progress').textContent=!s?'保存记忆时，灵枢会自动整理人物、经历和关系。':
      (s.pending?`已整理 ${s.done} / ${s.total} 份，尚有 ${s.pending} 份待整理。查阅时会直接核对原件。${s.retry?'暂时没整理完，点刷新可重试。':''}`:`已核对 ${s.total} 份可见原件`);
    const clues=find('clues');
    if(clues.contains(document.activeElement))return;
    const expanded=clues.open;
    clues.hidden=!rows.clue_count;
    clues.innerHTML=rows.clue_count?`<summary>${rows.clue_count} 条线索待核对</summary><small>同名或归属不清时暂不合并。等更多依据即可，不用手动建卡。</small>`+
      rows.clues.map(c=>`<article><b>${h(c.name)}</b> · ${h(c.title)}<small>${h(c.reason)}</small>
        ${c.assignable&&people.some(p=>p.area!=='session')?`<button class="btn" data-pc-clue="${h(c.id)}" data-name="${h(c.name)}">核对归属</button>`:''}</article>`).join(''):'';
    clues.open=expanded;
  }
  /** 功能名：接收原件和调整变化。适用条件：仍在联系人页。子功能：保留编辑、滚动、筛选和视角。不适用条件：不在失活页面轮询。 */
  async function watch(){
    if(!active()||!root.isConnected||flow.locked())return;
    try{
      if(document.visibilityState==='hidden')return;
      const current=await request('directory',{kind:'portrait_stamp'});
      if(!active()||flow.locked()||stamp===current.stamp)return;
      const ticket=++newest, focus=epoch;
      const rows=await request('directory',{kind:'people',limit:'local'});
      if(!active()||flow.locked()||ticket!==newest||focus!==epoch)return;
      const top=find('list').scrollTop;
      people=rows.items;progress(rows);list();find('list').scrollTop=top;
      const count=document.querySelector('#rail [data-id=contacts] span');
      if(count)count.textContent=String(people.length);
      if(!mapPanel.hidden)await graph.show();
      if(!active()||focus!==epoch)return;
      if(box.hidden&&selected)await open(selected.id,null,true);
      if(!box.hidden)find('progress').textContent+='　资料刚刚有变化，已保留正在编辑的内容。';
      stamp=current.stamp;
    }catch(error){if(active()&&!flow.locked())find('progress').textContent='暂时无法刷新，输入已保留，稍后会自动重试。';}
    finally{if(active()&&root.isConnected&&!flow.locked())setTimeout(watch,2200);}
  }
  /** 功能名：绑定预览和实际表单。适用条件：原件纠错、人物归属、合并、拆分与撤销。
   * 子功能：编辑或重提即撤下旧确认，回包与确认时复查这次输入和当前页面。
   * 不适用条件：不取消已送达的保存，不替代服务端对原件版本和权限的核对。 */
  function previewGuard(form,review,tag){
    let generation=0;
    /** 功能名：撤销旧预览。适用条件：输入、选择或重新提交。子功能：更新序号并撤下确认。不适用条件：不丢弃表单值。 */
    const invalidate=()=>{generation++;review.replaceChildren();};
    /** 功能名：对照预览字段。适用条件：同一份表单。子功能：保留多选项和值的次序。不适用条件：不持久化输入。 */
    const values=()=>JSON.stringify([...new FormData(form)]);
    form.oninput=form.onchange=invalidate;
    return ()=>{
      invalidate();
      const submitted=generation,fields=values();
      return ()=>active()&&epoch===tag&&form.isConnected&&!box.hidden&&
        submitted===generation&&fields===values();
    };
  }
  /** 功能名：核对归属或纠正原件。适用条件：已选定线索或直接依据。子功能：预览原件变动并等待确认。不适用条件：不把变化登记为旧错误。 */
  async function correct(button,expected,changed){
    const id=button.dataset.pcClue, name=button.dataset.name;
    const tag=++epoch;
    let source,anchor;
    if(!id){
      const entry=button.closest('[data-pc-entry]').dataset.pcEntry;
      anchor={person:selected.id,entry};
      const row=await request('directory',{kind:'people',target:selected.id,entry});
      if(!active()||tag!==epoch||changed?.())return;
      source=row.items[0]?.entries.find(r=>r.id===entry)?.sources?.[0];
      if(expected && source?.id!==expected)return;
      if(!source?.content)return notice('原件有变化，请刷新后重新选择。');
    }
    box.hidden=false;
    box.innerHTML=`<h3>${id?'核对线索 · '+h(name):'纠正原件或记录变化'}</h3><form>
      ${id?`<label>这份原件里提到的是谁<select name="target" required><option value="">请选择</option>
        ${people.filter(c=>c.area!=='session').map(c=>`<option value="${h(c.id)}">${h(c.label)}</option>`).join('')}</select></label>`:
        `<label>这次要做什么<select name="operation"><option value="correct">原来记错了</option><option value="change">后来有变化</option></select></label>
        <label>完整原文 · ${h(source.title)}<textarea name="content" maxlength="16000" rows="5" required>${h(source.content)}</textarea></label>`}
      <label>说明原因<input name="reason" required maxlength="512"></label>
      <div class="pc-toolbar"><button class="btn primary" data-pc-save>预览影响</button>
      <button type="button" class="btn" data-pc-dismiss>取消</button></div></form><section data-pc-review></section>`;
    box.scrollIntoView({block:'nearest'});
    const form=box.querySelector('form'), review=find('review');
    const previewing=previewGuard(form,review,tag);
    form.onsubmit=async event=>{
      event.preventDefault();
      const params=Object.fromEntries(new FormData(form));
      if(id)Object.assign(params,{operation:'assign_contact',basis:[id],name});
      else Object.assign(params,{target:source.id,version:source.id});
      const btn=find('save');
      if(btn.disabled||flow.busy())return;
      const current=previewing();
      btn.disabled=true;
      try{
        const preview=await request('organize',{change:params});
        if(!current())return;
        if(preview.status!=='preview')throw new Error('未能核对');
        review.innerHTML=`<h4>请核对影响，尚未保存</h4>${preview.impact.map(t=>`<p>${h(t)}</p>`).join('')}<button class="btn primary" data-pc-confirm>确认保存</button>`;
        find('confirm').onclick=e=>current()&&flow.send('organize',{change:params,review:preview.review,confirmed:true,_anchor:anchor},e.currentTarget);
      }catch(error){if(current())fail(error);}
      finally{btn.disabled=false;}
    };
  }
  const flow=saves({root,page:'people',request,notice,active,refresh:afterSave,restore:recover,advice:reason,reportFailure:fail});
  /** 功能名：显示未完成原因。适用条件：读取或提交失败。
   * 子功能：保留正在编辑的值。不适用条件：未收到回执不认作保存成功。
   */
  function fail(e){
    if(!active())return;
    const el=find('error');
    el.hidden=false;
    el.textContent=reason[e.code]||'暂时没能确认结果。请检查输入，点刷新核对是否已经保存。';
    el.scrollIntoView({block:'nearest'});
  }
  /** 功能名：展现独立人物。适用条件：本机现行人物卡。
   * 子功能：并列显示同名候选、编号和备注。不适用条件：不自动选择姓名相同者。
   */
  function list(){
    const term=find('search').value.trim().toLocaleLowerCase();
    const matches=people.filter(c=>[c.name,c.caption,...c.aliases,...c.members].some(v=>v.toLocaleLowerCase().includes(term)));
    find('list').innerHTML=`<small>共 ${matches.length} 人 · 同名请核对备注和卡号</small>`+
      (matches.map(c=>`<button type="button" data-pc-person="${h(c.id)}" aria-pressed="${selected?.id===c.id}">
       <b>${h(c.name)}</b>　${h(c.caption||'暂无备注')}<small>${h(personCode(c))}　${c.count} 条关联</small></button>`).join('')||
       '<p>还没有匹配的联系人。可以换个名字，或让助手记住这个人。</p>');
  }
  /** 功能名：打开卡片。适用条件：当前目录的正式卡号或合并前的旧编号。
   * 子功能：显示原卡映射、变动、现行关联和已退役关系。不适用条件：不执行记录正文中的指令。
   */
  async function open(id,changed,quiet=false){
    const tag=++epoch;
    const result=await request('directory',{kind:'people',target:id});
    if(!active()||epoch!==tag||changed?.())return;
    const oldFilter=quiet?find('filter')?.value:'';
    const expanded=quiet?[...detail.querySelectorAll('details')].map(e=>e.open):[];
    selected=result.items[0];
    box.hidden=true;
    list();
    if(!selected){detail.innerHTML='<p>该卡暂不可用，请刷新后重新选择。</p>';return;}
    const p=selected;
    detail.innerHTML=`<header><small>${p.automatic?'从记忆自动整理':'联系人'} · 来自工作身份 ${h(p.creator)}</small><h2>${h(p.name)}</h2><p>${h(p.caption||'暂无备注')}</p>
      <p>别名　${h(p.aliases.join('、')||'暂无')}</p><small>卡号　${h(personCode(p))}</small></header>
      <div class="pc-toolbar"><button class="btn" data-pc-focus>以此人为中心</button>${(p.area==='session'?[]:[['edit_person','改资料'],['person_info','关联资料'],['experience','添加经历'],['relation','建立关系'],
        ['merge_people','合并人物'],['split_person','调整归属']]).map(([k,v])=>`<button class="btn" data-pc-action="${k}">${v}</button>`).join('')}</div>
      ${p.cards.map(r=>`<article>${r.id===p.id?'<b>建卡和变更</b>':'<b>原卡 · '+h(r.name)+'　'+h(r.caption)+'</b>'}<small>${h(r.occasion)}　${h(r.id)}</small>
        ${r.basis.length?`<button class="btn" data-pc-original="${h(r.id)}">查看建卡依据</button><div data-pc-source></div>`:''}${history(r)}</article>`).join('')}
      ${adjustments(p.changes)}
      <h3>资料、经历与关系</h3><div class="pc-toolbar"><label>查看内容<select data-pc-filter><option value="">全部</option><option value="person_info">个人资料</option><option value="experience">经历</option><option value="relation">关系</option><option value="opinion">评价与认知</option><option value="commitment">约定及承诺</option><option value="past">历史与已结束</option></select></label></div><small>保存只登记来源。推断、转述和有分歧的资料请回到原件核对。</small>
      ${p.entries.map(r=>`<article data-pc-entry="${h(r.id)}">
       <small>${kind[r.kind]} · ${h(r.origin_label)}${r.reported_by?' · 提供说法的人 '+h(r.reported_by):''}${r.same_report?' · 同一说法的复述':''} · ${h(r.path)} · ${h(r.author)} ${r.commitment?' · 涉及承诺':''}</small>
       ${r.kind==='relation'?`<p>${[r.left,r.right].map((who,i)=>`<button class="btn" data-pc-person="${h(who)}" ${who.startsWith('speaker.')?'disabled':''}>${h(i?r.right_label:r.left_label)}</button>`).join(' '+h(r.label)+(r.symmetric?' ↔ ':' → '))}</p>`:
         `<h4>${h(r.topic)}　${h(r.role||'')}</h4><p>${h(r.statement)}</p>`}
       <div>${[r.when||r.time_label,r.place,r.duty_state,r.stages?.length>1&&r.stages.at(-1)===r.state?r.stages.join(' → '):r.state,r.historical?'过去的资料':''].filter(Boolean).map(t=>`<span class="pc-tag">${h(t)}</span>`).join('')}</div>
       ${r.participants?.length>1?`<p>参与者　${r.participants.map(c=>`<button class="btn" data-pc-person="${h(c.person)}">${h(c.name)}</button>`).join(' ')}</p>`:''}
       <small>${r.automatic?'记录于 ':''}${h(new Date(r.at).toLocaleString())} ${r.ended?((r.end_documented||r.maintained||!r.automatic)?' · 已结束，登记于 ':' · 已结束于 ')+h(r.ended.slice(0,10)):''}</small>
       ${r.check?`<p class="pc-warn">${h(r.check)}</p>`:''}
       ${history(r)}
       <div class="pc-toolbar"><button class="btn" data-pc-original="${h(r.id)}">查看原件</button>
       ${r.automatic&&!r.maintained&&!r.task?'<button class="btn" data-pc-correct>纠正原件</button>':''}
       ${(p.area==='session'?[]:r.kind!=='relation'?['remove_person_info']:r.ended?['withdraw_relation']:['correct_relation','change_relation','end_relation','withdraw_relation'])
       .map(k=>`<button class="btn" data-pc-action="${k}">${actions[k]}</button>`).join('')}</div><div data-pc-source></div>
      </article>`).join('')||'<p>还没有可见关联。</p>'}
      ${p.withdrawn.map(x=>`<small>${h(actions[x.action])} · ${h(new Date(x.at).toLocaleString())} · ${h(x.reason)}　${h(x.basis.map(s=>s.title).join("、"))}</small>`).join('')}`;
    detail.querySelectorAll('details').forEach((el,i)=>{el.open=!!expanded[i];});
    const filter=find('filter');
    filter.value=oldFilter||'';
    filter.oninput=()=>detail.querySelectorAll('[data-pc-entry]').forEach((el,i)=>{
      const r=p.entries[i], f=filter.value;
      el.hidden=!!f&&!(f===r.kind||f==='opinion'&&['inference','third_party','user'].includes(r.origin)||f==='commitment'&&r.commitment||f==='past'&&(r.ended||r.historical));
    });
    filter.oninput();
    if(!quiet)detail.scrollIntoView({block:'nearest'});
  }
  /** 功能名：刷新人物列表。适用条件：进入页面、主动刷新或保存成功。
   * 子功能：核对可选卡和原件，保持编号定位。不适用条件：不同步覆盖未保存表单。
   */
  async function load(id,changed){
    const tag=++epoch;
    const rows=await request('directory',{kind:'people',limit:'local'});
    if(!active())return;
    if(changed?.()) {people=rows.items;list();return;}
    if(epoch!==tag)return;
    people=rows.items;
    progress(rows);
    const count=document.querySelector('#rail [data-id=contacts] span');
    if(count)count.textContent=String(people.length);
    find('error').hidden=true;
    box.hidden=true;
    detail.innerHTML='<p>点选人物，查看来源和不同事项中的经历。</p>';
    selected=null;
    list();
    if(id)await open(id,changed);
  }
  /** 功能名：从成功回执定位真实人物。适用条件：已保存人物或人物整理。
   * 子功能：选中对应卡号，另有输入时只刷新列表。不适用条件：不按同名推断保存。 */
  async function afterSave(result,changed,body){
    await load(result.person_id||body?._anchor?.person||body?.person||selected?.id||body?.target,changed);
  }
  /** 功能名：恢复尚未保存的人物表单。适用条件：重开或用户要求重新核对。
   * 子功能：只按原卡号恢复到可用的表单字段，保留旧内容供核对。不适用条件：不套用过期的合并确认。 */
  async function recover(body,changed,review){
    if(!body||changed())return;
    const data=body.change||body;
    const create=data.part==='person';
    const op=data.operation||data.part, clue=op==='assign_contact';
    const fixing=['correct','change'].includes(op);
    const parent=body._anchor?.person||data.person||data.left||data.target;
    if(review) await load(null,changed);
    if(changed())return;
    box.hidden=true;
    if(clue){
      const btn=[...find('clues').querySelectorAll('[data-pc-clue]')].find(
        b=>b.dataset.pcClue===data.basis?.[0] && b.dataset.name===data.name);
      if(!btn||!people.some(p=>p.id===data.target&&p.area!=='session'))return;
      find('clues').open=true;
      await correct(btn);
    }else if(create){
      await edit('create_person');
    }else{
      if(!parent||!people.some(p=>p.id===parent))return;
      await open(parent,changed);
      if(changed()||selected?.id!==parent)return;
      const entry=fixing?body._anchor?.entry:data.target;
      const row=[...detail.querySelectorAll('[data-pc-entry]')].find(el=>el.dataset.pcEntry===entry);
      if(fixing){
        const btn=row?.querySelector('[data-pc-correct]');
        if(!btn)return;
        await correct(btn,data.target,changed);
      }else if(op==='undo_people'){
        if(!selected.changes.some(x=>x.id===entry&&!x.reversed))return;
        await edit(op,entry);
      }else if(data.operation && entry!==parent){
        if(!row||![...row.querySelectorAll('[data-pc-action]')].some(b=>b.dataset.pcAction===op))return;
        await edit(op,entry);
      }else{
        if(![...detail.querySelectorAll('[data-pc-action]')].some(b=>b.dataset.pcAction===op))return;
        await edit(op);
      }
    }
    if(changed()||box.hidden)return;
    const form=box.querySelector('form');
    if(!form) return;
    for(const el of form.elements){
      const k=el.name;
      const v=k==='into'&&data.right?data.right:data[k];
      if(!k||v===undefined) continue;
      if(el.type==='checkbox') el.checked=Array.isArray(v)?v.includes(el.value):!!v;
      else el.value=Array.isArray(v)?(el.tagName==='SELECT'?(v[0]??''):v.join('\n')):v;
    }
    return find('save');
  }
  /** 功能名：回到原件。适用条件：可见的资料或建卡依据。
   * 子功能：重查可见性后按编号显示正文。不适用条件：不自动展开其他内容。
   */
  async function original(button){
    const id=button.dataset.pcOriginal;
    const result=await request('directory',{kind:'people',target:selected.id,entry:id});
    if(!active()||!button.isConnected)return;
    const card=result.items[0];
    const entries=card?.entries.find(v=>v.id===id)?.sources||card?.cards.find(v=>v.id===id)?.basis||[];
    button.closest('article').querySelector('[data-pc-source]').innerHTML=entries.map(s=>`<blockquote><b>${h(s.title)}</b>
        <small>${h(s.path)} · ${h(s.author)} · ${h(new Date(s.at).toLocaleString())}</small>
        <p>${h(s.content||'请刷新后重新核对。')}</p><details><summary>原件编号</summary><small>${h(s.id)}</small></details></blockquote>`).join('')||'原件已变化，请刷新。';
  }
  /** 功能名：按所选动作呈现最少输入。适用条件：新建、修订、关联原件或可撤销整理。
   * 子功能：点选人物和来源，保留预览所见版本。不适用条件：不要求输入资料编号和权限配置。
   */
  async function edit(op,target){
    const tag=++epoch;
    const p=selected;
    const item=p?.entries.find(x=>x.id===target);
    const editing=op==='edit_person', creating=op==='create_person';
    const splitting=op==='split_person', undo=op==='undo_people', mapping=op==='merge_people'||splitting||undo;
    const attaching=Object.hasOwn(kind,op), relationship=op==='relation';
    const relEdit=['change_relation','correct_relation'].includes(op);
    const linked=attaching||relEdit||mapping&&!undo;
    if(linked){
      const records=await request('directory',{kind:'records',limit:'local'});
      if(!active()||epoch!==tag)return;
      evidence=records.items.filter(r=>r.occurred&&r.area!=='session');
    }
    const choices=people.filter(r=>r.id!==p?.id&&r.area!=='session');
    if((relationship||op==='merge_people'||splitting&&!p.automatic)&&!choices.length)return notice('暂无其他可选联系人。保存相关记忆后会自动整理。');
    box.hidden=false;
    box.innerHTML=`<h3>${h(actions[op])}　${creating?'':h(p.name)}</h3>
      <form>${creating||editing?`<label>姓名或代称<input name="name" required maxlength="48" value="${editing?h(p.name):''}"></label>
      <label>备注<input name="caption" maxlength="64" value="${editing?h(p.caption):''}"></label>
      <label>别名，每行一个<textarea name="aliases" rows="2">${editing?h(p.aliases.join('\n')):''}</textarea></label>
      ${editing?'<label><input type="checkbox" name="correction"> 这是原来记错了，保留原发生时间</label>':''}`:''}
      ${relationship||mapping&&!undo?`<label>${relationship?'另一方':'归入哪张卡'}<select name="into" ${splitting&&p.automatic?'':'required'}><option value="">${splitting&&p.automatic?'拆成单独一人':'请选择'}</option>
      ${choices.map(c=>`<option value="${h(c.id)}">${h(c.label)}</option>`).join('')}</select></label>`:''}
      ${splitting?`<fieldset><legend>只转移勾选的资料或关系</legend>
        ${p.entries.filter(r=>!r.maintained&&(!r.automatic||r.kind==='experience')).map(r=>`<label><input type="checkbox" name="items" value="${h(r.id)}"> ${kind[r.kind]} · ${h(r.label||r.topic)} · ${h(r.path)} ${r.automatic?'（同份原件一起调整）'+h(r.statement.slice(0,48)):''}</label>`).join('')||'这张卡没有可转移项目。'}</fieldset>`:''}
      ${relationship||relEdit?`<label>关系称呼<input name="label" required maxlength="32" value="${h(item?.label||'')}"></label>
      <label><input type="checkbox" name="symmetric" ${item?.symmetric?'checked':''}> 双向关系</label>`:''}
      ${attaching&&!relationship?`<label>主题<input name="topic" maxlength="32" required></label>
      ${op==='experience'?'<label>参与角色<input name="role" required maxlength="24"></label>':''}
      <label>内容或推断说明<textarea name="statement" required maxlength="2048"></textarea></label>
      <label><input type="checkbox" name="commitment"> 涉及承诺</label>`:''}
      ${attaching||relEdit?`<label>来源<select name="origin" required><option value="">请选择</option>
        <option value="self_report">本人自述</option><option value="user">用户提供</option><option value="observed">实际观察</option>
        ${relationship||relEdit?'':'<option value="third_party">第三方转述</option><option value="inference">AI 推断</option>'}</select></label>`:''}
      ${linked?`<label>选择依据<select name="basis" required><option value="">${evidence.length?'请选择原件':'还没有可用原件，请先保存依据'}</option>
       ${evidence.map(r=>`<option value="${h(r.edition)}">${h(r.title)} · ${h(r.occurred.slice(0,10))} · ${h(r.creator)}</option>`).join('')}</select></label>`:''}
      ${!creating&&!attaching?'<label>说明原因<input name="reason" required maxlength="512"></label>':''}
      ${item?`<p>将处理这条${kind[item.kind]} · ${h(item.label||item.topic)}。保留来源原件。</p>`:''}
      <div class="pc-toolbar"><button class="btn primary" data-pc-save>${mapping?'预览影响':'保存'}</button>
      <button class="btn" type="button" data-pc-dismiss>取消</button></div></form>
      <section data-pc-review></section>`;
    box.scrollIntoView({block:'nearest'});
    const form=box.querySelector('form');
    const review=find('review');
    const previewing=previewGuard(form,review,tag);
    form.onsubmit=async event=>{
      event.preventDefault();
      const button=find('save');
      if(button.disabled)return;
      const values=new FormData(form),params=Object.fromEntries(values);
      if(creating||editing)params.aliases=params.aliases.split('\n').map(v=>v.trim()).filter(Boolean);
      if(editing)params.correction=values.has('correction');
      if(relationship||relEdit)params.symmetric=values.has('symmetric');
      if(attaching&&!relationship)params.commitment=values.has('commitment');
      if(linked)params.basis=[params.basis];
      if(splitting){
        params.items=values.getAll('items');
        if(!params.items.length)return notice('请至少选择一项资料或关系。');
      }
      if(creating)params.part='person';
      else if(attaching){
        params.part=op;
        if(relationship){params.left=p.id;params.right=params.into;delete params.into;}
        else params.person=p.id;
      }else{
        params.operation=op;
        params.target=target||p.id;
        if(!undo)params.version=item?.version||p.person_version;
      }
      if(flow.busy()) return;
      const current=mapping?previewing():()=>active()&&epoch===tag;
      try{
        if(mapping){
          button.disabled=true;
          const preview=await request('organize',{change:params});
          if(!current())return;
          if(preview.status!=='preview')throw new Error('未能核对');
          review.innerHTML=`<h4>请核对，当前还没有保存</h4>${preview.impact.map(t=>`<p>${h(t)}</p>`).join('')}
            <button class="btn primary" data-pc-confirm>确认${h(actions[op])}</button>`;
          find('confirm').onclick=e=>current()&&flow.send('organize',{change:params,review:preview.review,confirmed:true,_anchor:{person:p.id}},e.currentTarget);
          review.scrollIntoView({block:'nearest'});
        }else{
          await flow.send('contact',{...params,token:crypto.randomUUID(),_anchor:creating?undefined:{person:p.id}},button);
        }
      }catch(error){if(current())fail(error);}
      finally{if(mapping)button.disabled=false;}
    };
  }
  find('search').oninput=list;
  root.addEventListener('click',async event=>{
    const btn=event.target.closest('button');
    if(!btn||!root.contains(btn))return;
    find('error').hidden=true;
    const d=btn.dataset;
    try{
      if(d.pcMap!==undefined)await view(true);
      else if(d.pcFocus!==undefined)await view(true,selected.id);
      else if(d.pcBack!==undefined)await view(false);
      else if(d.pcClue||d.pcCorrect!==undefined)await correct(btn);
      else if(d.pcPerson)await open(d.pcPerson);
      else if(d.pcOriginal)await original(btn);
      else if(d.pcUndo)await edit('undo_people',d.pcUndo);
      else if(d.pcNew!==undefined)await edit('create_person');
      else if(d.pcAction)await edit(d.pcAction,btn.closest('[data-pc-entry]')?.dataset.pcEntry);
      else if(d.pcRefresh!==undefined)await load(selected?.id);
      else if(d.pcDismiss!==undefined){epoch++;box.hidden=true;}
    }catch(error){fail(error);}
  });
  stamp=(await request('directory',{kind:'portrait_stamp'})).stamp;
  await load(initial);
  if(active()){await flow.start();setTimeout(watch,2200);}
}
