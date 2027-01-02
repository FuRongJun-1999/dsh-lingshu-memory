import {esc as h} from './icons.js';
import {saves} from './save.js';

export const states={todo:'待办',active:'进行中',waiting:'等待中',blocked:'受阻',paused:'暂停',review:'待验收',done:'已完成',cancelled:'已取消'};
const checks={unset:'无需单独验收',matched:'独立读数符合',passed:'实际样件和读数符合',awaiting:'还没有独立实测',blocked:'依据不完整，请复核',
  unit:'实测单位不同',mismatch:'实测数量不符',content:'实测样件不符',dependent:'需要独立复核'};
const tips={stale_snapshot:'任务刚有变化。请保留输入，查看最新进展后再保存。',plan_blocker:'请写明卡在哪里。',plan_wait:'请说明还要等什么。',
  plan_source:'原记录已变更，请核对后取消旧任务，需要继续时按新资料重新建立。',
  plan_evidence:'请在下面选择仍然有效的独立成果或依据，不能用计划本身的摘要结案。',plan_dependency:'前置条件、子任务或分工还没处理完，请先核对。',
  plan_assessment:'尚未取得这组条件下的独立验收结果。请先在「计划日历」中核对。',plan_reopen:'请先重新开启任务再记录进展。',
  plan_quantity:'请核对已做数量和总数。',plan_fields:'请核对标题、日期和负责人。',matter_ambiguous:'有同名事项，请点选具体位置。',unchanged:'与已保存内容相同。',
  disabled:'当前未启用计划功能。请到设置中开启图书馆。',plan_parent:'请先核对上级任务是否仍然有效。'};

/** 功能名：按实据显示进展。适用条件：单项任务与历史记录。
 * 子功能：区分数量、子任务、估计及未登记。不适用条件：不把估计当实测。
 */
function amount(p){
  if (p.method==='estimate') return '估计 '+p.percent+'%';
  if (p.percent===null) return p.done==null?'未填进度':'已做 '+p.done+(p.unit||'');
  return (p.method==='children'?'子任务 ':'')+p.done+' / '+p.total+' '+(p.unit||'')+' · '+p.percent+'%';
}

/** 功能名：呈现任务时间线。适用条件：持有人已点开一项任务。
 * 子功能：显示本次和以前进展，区分合并上报的小步骤。不适用条件：不拿修改时间冒充完成时间。
 */
function timeline(row){
  const dates=row.schedule_history||[];
  const changes=dates.length?`<details class="tk-log" data-tk-dates><summary>排期历史 · ${dates.length} 次保存</summary>
    ${[...dates].reverse().map(v=>`<div><small>${h(new Date(v.at).toLocaleString())} · ${h(v.author)}</small>
      <p>${h(v.day||'未排日期')} ${h(v.time||'')}　${h(v.owner||'未指定经办人')}</p></div>`).join('')}</details>`:'';
  return changes+(row.history.length?`<details class="tk-log" data-tk-log><summary>进展历史 · ${row.history.length} 次保存</summary>
    ${[...row.history].reverse().map(v=>`<div><small>${h(new Date(v.at).toLocaleString())} · ${h(v.author)} · ${states[v.state]}</small>
        <p>${h(v.note||v.reason)}　${h(amount(v.progress))}</p>
        ${v.next?`<p>下一步　${h(v.next)}</p>`:''}
        ${v.steps.map(s=>`<small>${h(new Date(s.at).toLocaleString())} · ${h(s.note||states[s.state]||'阶段更新')} ${h(s.done??'')}</small>`).join('')}</div>`).join('')}</details>`
        :'<p>还没有单独上报进度。</p>');
}

/** 功能名：展示当前任务和阶段。适用条件：本机工作台选择任务页。
 * 子功能：一行新建，按需排期，续接进度、核对原件、撤销取消和重新开启。不适用条件：不触发助手，不处理待批申请。
 */
export async function mountTasks(root,request,notice,active){
  let tasks=[], matters=[], records=[], selected=null, epoch=0, archive=false, filter='', view;
  root.classList.add('tk');
  /** 功能名：限定检索区域。适用条件：本页已创建。
   * 子功能：只选择本页控件。不适用条件：不从其他表单读取值。
   */
  const field=key=>root.querySelector('[data-tk-'+key+']');
  const flow=saves({root,page:'tasks',request,notice,active,refresh:afterSave,restore:recover,advice:tips,reportFailure:fail});
  /** 功能名：给出操作失败的恢复办法。适用条件：服务器未确认保存。
   * 子功能：保留原有输入和重试入口。不适用条件：不自动覆盖变更。
   */
  function fail(error){
    if(!active()) return;
    const message=tips[error.code]||'还没确认保存，请检查任务内容和计划日期，查看最新进展后再试。';
    if(field('error')){field('error').hidden=false;field('error').textContent=message;}
    notice(message);
  }
  let stamp='', current, dateFilter='';
  const categories={overdue:'逾期',today:'今天',review:'待验收',future:'将来',unscheduled:'未排期'};
  const delivery={displayed:'Windows 已报告显示',unconfirmed:'系统未确认显示',failed:'发送失败，请核对系统通知设置',
    missed:'超过一天，已错过',pending:'尚未确认送达',stopped:'已停止',unsupported:'本机暂不支持'};
  /** 功能名：绘制当前安排与投递状态。适用条件：首次加载、设置更改或定时重读。
   * 子功能：只替换提示和列表，不替换输入、不显示通知正文。不适用条件：不依据开关宣称投递成功。
   */
  function report(data){
    current=data.notifications;
    tasks=data.items;
    stamp=data.stamp;
    const box=field('notifications');
    const label=!current.supported?'本系统仅使用页面提醒':current.running?'后台正在运行':
      current.enabled?'后台尚未运行，可点一下重试':'本机通知未开启';
    const enabled=current.enabled;
    box.innerHTML=`<div class="tk-tools"><b>${h(label)}</b>
      ${current.supported?`<button class="btn" data-tk-toggle>${enabled?'关闭本机提醒':'开启本机提醒'}</button>
        ${enabled&&!current.running?'<button class="btn" data-tk-retry>重试启动</button>':''}`:''}</div>
      <small>${current.supported?'只提示打开灵枢，关闭页面或启动窗口后仍可提醒。下次打开灵枢自动恢复。未填时间按东八区上午 9 点，离线一天内补发。':'请在这里查看到期安排。'}</small>
      ${current.recent.length?`<small data-tk-last>最近一次　${h(delivery[current.recent[0].result])} · ${h(new Date(current.recent[0].at).toLocaleString())}</small>
      <details><summary>查看最近投递</summary>${current.recent.map(r=>`<p>${h(new Date(r.at).toLocaleString())} · ${h(delivery[r.result])} · ${r.count} 项</p>`).join('')}</details>`:''}`;
    field('buckets').innerHTML=`<button class="btn" data-tk-bucket="" aria-pressed="${!dateFilter}">全部</button>`+
      Object.entries(categories).map(([key,label])=>`<button class="btn" data-tk-bucket="${key}" aria-pressed="${dateFilter===key}">${label} ${tasks.filter(t=>t.bucket===key).length}</button>`).join('');
    list();
    const chosen=tasks.find(v=>v.id===selected);
    if (view&&(!chosen||chosen.task_version!==view.task_version)){
      field('changed').hidden=false;
    }
  }
  /** 功能名：核对最新时间和任务。适用条件：页面停留或从后台返回。
   * 子功能：按最新回执版本刷新，保留输入及原版本，不让旧响应覆盖新选择。不适用条件：不轮询离开的页面。
   */
  async function refresh(force=false){
    const tag=epoch;
    const result=await request('agenda',force?{}:{since:stamp});
    if(!active()||tag!==epoch||!result.items) return;
    report(result);
  }
  /** 功能名：等待下一次检查。适用条件：任务页仍然打开。
   * 子功能：同页只保留一个定时请求，页面不可见时降频。不适用条件：不作为系统提醒的时钟。
   */
  function watch(){
    setTimeout(async()=>{
      if(!active()||flow.locked()) return;
      try{await refresh();}catch{if(!flow.busy() && !root.querySelector('[data-save-status]')) notice('进展暂未更新，将自动重读。');}
      if(active()) watch();
    },document.hidden?10000:3000);
  }
  /** 功能名：显示任务列表。适用条件：已按当前读者和日期取得任务。
   * 子功能：按完成状态和标题筛选，以稳定编号定位记录。不适用条件：不合并同名任务。
   */
  function list(){
    field('buckets').hidden=archive;
    const rows=tasks.filter(t=>(archive||!dateFilter||t.bucket===dateFilter)&&archive===['done','cancelled'].includes(t.state)&&
      [t.title,t.path,t.owner].some(v=>v?.toLowerCase().includes(filter.toLowerCase())));
    field('list').innerHTML=rows.map(t=>`<button class="tk-row" data-tk-open="${h(t.id)}" aria-current="${t.id===selected}">
        <span><b>${h(t.title)}</b><small>${h(t.path)} · ${h(t.owner||'未指定负责人')} · ${h([t.day||'未排日期',t.time].filter(Boolean).join(' '))}</small>
        ${t.next?`<small>下一步　${h(t.next)}</small>`:''}</span>
        <span class="tk-tag">${t.bucket==='overdue'?'逾期 · ':''}${states[t.state]}<small>${h(amount(t.progress))}</small></span></button>`).join('')||
        `<p>${filter?'没有找到匹配的任务。':archive?'还没有结束的任务。':'还没有待办。写一句要做的事即可添加。'}</p>`;
    field('past').setAttribute('aria-pressed',String(archive));
    field('current').setAttribute('aria-pressed',String(!archive));
  }
  /** 功能名：查看任务及可用操作。适用条件：选择实际保存的目标。
   * 子功能：附上级、前置、下一步、依据和验收状态。不适用条件：承诺等旧记录仍由原生页面维护。
   */
  async function open(key,changed){
    const tag=++epoch;
    const result=await request('directory',{kind:'plans',target:key});
    if(tag!==epoch||!active()||changed?.()) return;
    const t=result.items[0];
    if(!t) return fail({code:'stale_snapshot'});
    selected=key;
    view=t;
    field('changed').hidden=true;
    list();
    const closed=['done','cancelled'].includes(t.state);
    const info=[['上级任务',tasks.find(k=>k.id===t.parent)?.title],['前置任务',t.depends.map(id=>tasks.find(r=>r.id===id)?.title).filter(Boolean).join('、')],
      ['未完成的前置',t.not_ready.length||''],['目标',t.purpose],['目前进展',t.note],['受阻',t.blocker],['等待',t.wait],['下一步',t.next],
      ['交付和依据',[...new Set([...t.evidence,...t.deliverables,...t.tests])].map(id=>records.find(r=>r.edition===id)?.title).filter(Boolean).join('、')]];
    const box=field('detail');
    box.hidden=false;
    box.innerHTML=`<div class="tk-tools"><button class="btn" data-tk-close>收起</button>
      ${t.kind!=='goal'?'<button class="btn" data-action="view" data-id="planner">到计划日历查看</button>':
       t.gaps.includes('source')?(closed?'':'<button class="btn" data-tk-stop>取消任务</button>'):
       closed?'<button class="btn" data-tk-reopen>重新开启</button>':
       '<button class="btn tk-main" data-tk-edit>更新进展</button><button class="btn" data-tk-stop>取消任务</button>'}</div>
      <h2>${h(t.title)}</h2>
      <small>${h(t.path)} · ${states[t.state]} · ${h(amount(t.progress))}</small>
      ${t.content!==t.title?`<p>${h(t.content)}</p>`:''}
      <p class="tk-proof">${h(checks[t.assessment]||'请核对日历中的条件')}${t.measurement?' · 实测 '+h(t.measurement.value)+' '+h(t.measurement.unit):''}</p>
      ${t.gaps.includes('source')?'<p role="alert">拆出这项任务的原记录已变化。进度和历史已保留，请先核对。需要改用新资料时，取消旧任务后重新建立。</p>':''}
      ${t.gaps.some(g=>['evidence','changed','parent','depends','need'].includes(g))?'<p role="alert">来源、上级或验收条件已变化，请核对原件和最新结果。</p>':''}
      ${info.filter(([,v])=>v).map(([k,v])=>`<p><b>${k}</b>　${h(v)}</p>`).join('')}
      <div data-tk-editor hidden></div>${timeline(t)}`;
    box.scrollIntoView({block:'nearest'});
  }
  /** 功能名：读取最新任务与可选位置。适用条件：初次进入或一笔操作完成。
   * 子功能：排除等待批准的内容，选项仅显示可见位置。不适用条件：不按题名猜测资料归属。
   */
  async function load(changed){
    const tag=++epoch;
    const data=await request('agenda');
    const tree=await request('directory',{kind:'tree'});
    if(!active()) return;
    if(changed?.()) {report(data);return;}
    if(tag!==epoch)return;
    tasks=data.items;
    matters=tree.matters.filter(r=>!r.inactive&&!r.restricted);
    records=tree.records.filter(r=>tree.matters.some(m=>m.id===r.matter&&!m.inactive));
    selected=null;
    view=null;
    root.innerHTML=`<header class="pr-bar"><h1>任务</h1><div class="tk-tools">
      <button class="btn" data-tk-reload>查看最新进展</button>
      <button class="btn" data-action="view" data-id="planner">计划日历</button>
      <button class="btn" data-action="view" data-id="working">工作记忆</button></div></header>
      <form class="tk-add" data-tk-new><div class="tk-tools">
        <input name="title" maxlength="96" aria-label="要做的事" placeholder="写一句要做的事" required>
        <button type="submit" class="btn tk-main">添加待办</button></div>
        <details><summary>选择日期、事项或负责人</summary><div class="tk-grid">
          <label>计划日<input name="day" type="date"></label><label>时间（东八区）<input name="time" type="time"></label>
          <label>事项<select name="matter"><option value="">待整理</option>
             ${matters.map(m=>`<option value="${h(m.id)}">${h(m.path)}${matters.some(other=>other.path===m.path&&other.id!==m.id)?' · '+h(m.id.slice(-6)):''}</option>`).join('')}</select></label>
          <label>负责人<input name="owner" maxlength="48"></label></div></details></form>
      <div data-tk-notifications></div>
      <p role="alert" hidden data-tk-error></p>
      <p role="status" hidden data-tk-changed>这项任务刚刚有变化，已保留正在输入的内容。请先核对最新进展，旧版本不能覆盖新内容。</p>
      <div class="tk-tools"><button class="btn" data-tk-current>进行中的安排</button>
        <button class="btn" data-tk-past>已完成和已取消</button>
        <input aria-label="筛选任务" data-tk-search value="${h(filter)}" placeholder="搜索任务、事项或负责人"></div>
      <div class="tk-tools tk-buckets" data-tk-buckets></div>
      <section data-tk-detail hidden></section>
      <section data-tk-list></section>`;
    report(data);
    field('search').oninput=event=>{filter=event.target.value;list();};
    field('new').onsubmit=async event=>{
      event.preventDefault();
      const form=event.currentTarget;
      const fields=Object.fromEntries(new FormData(form));
      const title=fields.title.trim();
      if(!title) return notice('请写下要做的事。');
      const plan={};
      for(const k of ['day','time','owner']) if(fields[k]) plan[k]=fields[k].trim();
      if(plan.time&&!plan.day) return notice('请先选择日期。');
      await save({title,plan,...(fields.matter?{matter:fields.matter}:{})},form.querySelector('button[type=submit]'));
    };
  }
  /** 功能名：正式保存本次操作。适用条件：使用者主动点击创建、更新或确认。
   * 子功能：绑定当前所见版本，保存后重读原件，错误时保留输入。不适用条件：不重复确认过期版本。
   */
  async function save(params,button){
    if(button.disabled || flow.busy()) return;
    ++epoch;
    const place=matters.find(m=>m.id===params.matter)?.path;
    await flow.send('task',{...params,token:crypto.randomUUID()},button,place);
  }
  /** 功能名：定位原任务。适用条件：已保存或已取消。
   * 子功能：按回执定位，用户已在其他表单输入时只更新列表。不适用条件：不按标题定位。 */
  async function afterSave(saved,changed,body){
    if(!changed()) {
      archive=['done','cancelled'].includes(saved.state);
      filter=dateFilter='';
    }
    const other=body?.target ? new FormData(field('new')) : null;
    const expanded=field('new').querySelector('details').open;
    await load(changed);
    if(!changed()&&saved.task_id) {
      if(other) {
        for (const [k,v] of other) field('new').elements.namedItem(k).value=v;
        field('new').querySelector('details').open=expanded;
      }
      await open(saved.task_id,changed);
    }
  }
  /** 功能名：恢复尚未保存的任务输入。适用条件：重开或用户要求重新核对。
   * 子功能：按所选任务和字段还原，目标变化时显示差异。不适用条件：不自动提交或更改进展。 */
  async function recover(body,changed,review){
    if(!body||changed())return;
    if(review) await load(changed);
    if(changed()) return;
    let form=field('new');
    if(body.target) {
      await open(body.target,changed);
      if(changed()||view?.id!==body.target) return;
      if(body.version!==view.task_version) field('changed').hidden=false;
      if(body.plan.state==='cancelled' || ['cancelled','done'].includes(view.state)) return;
      edit();
      form=field('editor').querySelector('form');
    } else {
      form.elements.title.value=body.title;
      if(body.matter||Object.keys(body.plan).length) form.querySelector('details').open=true;
      if(body.matter) form.elements.matter.value=body.matter;
    }
    for(const [k,v] of Object.entries(body.plan)) {
      if(k==='evidence') {
        for(const input of form.querySelectorAll('[name=evidence]')) input.checked=v.includes(input.value);
      } else if(form.elements.namedItem(k)) form.elements.namedItem(k).value=v??'';
    }
    return form.querySelector('button[type=submit],[data-tk-commit]');
  }
  /** 功能名：选择进度和依据。适用条件：未结束的已生效目标。
   * 子功能：只提交本次调整的值，依据使用现行原件，保存交付与验收分开。不适用条件：不开放自行裁决。
   */
  function edit(){
    const t=view;
    const box=field('editor');
    const possible=records.filter(r=>['diary','library','contacts'].includes(r.part)&&r.edition!==t.edition);
    box.hidden=false;
    box.innerHTML=`<form><div class="tk-grid">
      <label>状态<select name="state">${Object.entries(states).filter(([k])=>k!=='cancelled').map(([k,label])=>`<option value="${k}" ${t.state===k?'selected':''}>${label}</option>`).join('')}</select></label>
      <label>负责人<input name="owner" value="${h(t.owner||'')}" maxlength="48"></label>
      <label>计划日<input type="date" name="day" value="${h(t.day||'')}"></label>
      <label>时间（东八区）<input type="time" name="time" value="${h(t.time||'')}"></label>
      <label>已做数量<input type="number" min="0" name="done" value="${t.progress.method==='quantity'?t.progress.done:''}"></label>
      <label>总数<input type="number" min="1" name="total" value="${t.progress.method==='quantity'?t.progress.total:''}"></label>
      ${[['wait','等待条件',160],['blocker','受阻原因',240],['next','下一步',240]].map(([k,title,n])=>
        `<label>${title}<input name="${k}" value="${h(t[k]||'')}" maxlength="${n}"></label>`).join('')}
      </div>
      <label>进展说明<textarea name="note" rows="2" maxlength="1024">${h(t.note||'')}</textarea></label>
      <details data-tk-proof><summary>选择完成依据</summary>${possible.map(r=>`<label>
        <input type="checkbox" name="evidence" value="${h(r.edition)}" ${t.evidence.includes(r.edition)?'checked':''}> ${h(r.title)} · ${h(r.occurred?.slice(0,10)||'')}</label>`).join('')||'<p>请先保存实际交付物或测试记录。</p>'}</details>
      <p>结案需要有依据。设有验收条件的任务还要取得独立验收结果。</p>
      <button class="btn tk-main" data-tk-commit>保存进展</button></form>`;
    const form=box.querySelector('form');
    const old=new FormData(form);
    form.onsubmit=async event=>{
      event.preventDefault();
      const values=new FormData(form);
      const patch={};
      for(const [k,v] of values) {
        if(k==='evidence'||old.get(k)===v) continue;
        patch[k]=v.trim()===''?null:['total','done'].includes(k)?Number(v):v.trim();
      }
      if(String(values.getAll('evidence'))!==String(old.getAll('evidence'))) patch.evidence=values.getAll('evidence');
      if(!Object.keys(patch).length) return notice('当前内容没有变化。');
      await save({target:t.id,version:t.task_version,plan:patch},field('commit'));
    };
    box.scrollIntoView({block:'nearest'});
  }
  root.onclick=async event=>{
    const button=event.target.closest('button');
    if(!button||button.disabled) return;
    const d=button.dataset;
    try{
      if ('tkReload' in d) return await load();
      if ('tkBucket' in d) {
        dateFilter=d.tkBucket;
        for (const b of root.querySelectorAll('[data-tk-bucket]')) b.setAttribute('aria-pressed',String(b===button));
        list();
        return;
      }
      if ('tkToggle' in d||'tkRetry' in d) {
        button.disabled=true;
        const enabled='tkRetry' in d||!current.enabled;
        try {
          await request('notifications',{enabled,revision:current.revision});
          await refresh(true);
        } finally {button.disabled=false;}
        return;
      }
      if ('tkOpen' in d) return await open(d.tkOpen);
      if (['tkClose','tkCurrent','tkPast'].some(k=>k in d)){
        if(!('tkClose' in d)) archive='tkPast' in d;
        ++epoch; selected=null; view=null;
        field('detail').hidden=field('error').hidden=true;
        field('detail').replaceChildren();
        list();
      } else if ('tkEdit' in d) edit();
      else if ('tkReopen' in d || 'tkStop' in d) {
        const reopen='tkReopen' in d;
        const t=view, box=field('editor');
        box.hidden=false;
        box.innerHTML=`<p>${reopen?'重新加入当前待办，保留上次结果。':'从活跃任务和日历中移除，保留所有历史，可重新开启。'}</p>
          <input aria-label="原因" data-tk-why placeholder="原因（选填）" maxlength="240">
          <button class="btn tk-main" data-tk-confirm>${reopen?'确认重新开启':'确认取消任务'}</button>`;
        field('confirm').onclick=()=>save({target:t.id,version:t.task_version,plan:{state:reopen?'todo':'cancelled'},
          reason:field('why').value.trim()||(reopen?'持有人重新开启':'持有人取消任务')},field('confirm'));
      }
    } catch(error){fail(error);}
  };
  await load();
  if(active()) await flow.start();
  if (active()) watch();
}
