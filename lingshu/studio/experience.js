import { esc as h, icon as i } from './icons.js';
import { button, originals, lesson } from './experience-controls.js';
import { comparison, difference, hints, tier, useRule } from './experience-policy.js';

import { gapCard, gapForm, sourceCard, sourceTools, resolution, summary, compose, answer } from './experience-report.js';

import { skillCard, skillForm, skillReview } from './experience-skills.js';

const tabs = {lessons:'教训', sources:'原件', pending:'待裁定', promoted:'参考规则', rejected:'已驳回', preferences:'偏好差异', gaps:'能力缺口',skills:'技能草稿'};
const empty = {
  skills:'还没有技能草稿。先从本事项的一次成功学习试验摘录步骤。',
  trials:'没有可用的成功学习例。请到「方法与技能 → 登记试验」，事先分组选择“学习”，如实登记结果。',
  gaps:'没有待查的问题。工具失败、知识过期或宿主缺功能时，可从原件登记。',
  preferences:'同一事项、对象和标题下，内容不同的偏好将列在这里。',
  lessons:'第一次复盘，从一份能核对的原件开始。',
  sources:'没有可用的原件。请核对事项、部件和原件状态。',
  pending:'没有待裁定的提名。可单独提名教训，同类同条件的三次纠错也会提名。',
  promoted:'只有明确采纳、且仍有原件支撑的规则才会出现在这里。',
  rejected:'这里保留仍可核对的驳回理由。',
};

/** 功能名：按阶段展示一条记录。适用条件：已取得单页结果。
 * 子功能：区分原件、复盘、待审与裁决结果，保留人工依据与去向。不适用条件：直接运行规则。 */
function card(r, section, result, gap, ids) {
  const {editable,rules_enabled:canUse}=result;
  if (section==='skills'||section==='trials') return skillCard(r,section==='trials',editable);
  if (section==='preferences') return difference(r);
  if (section==='gaps') return gapCard(r,editable);
  if (section==='sources') return sourceCard(r,result,gap,ids);
  if (section==='lessons') return `<article>${lesson(r)}
    <footer>${button('view','回查原件',r.target)}
    ${editable ? button('withdraw','撤下复盘',r.id) + (r.can_nominate ? button('nominate','提名为规则',r.id,'xp-primary'):'<span>已有提名</span>') : ''}</footer></article>`;
  const chosen=r.entries.find(x=>x.id===r.selection);
  return `<article>${lesson(chosen)}${tier(r)}
    <p class="xp-meta">${r.reason==='threshold'?'三次纠正触发':'持有人单独提名'} · 第 ${r.revision} 版</p>
    ${r.basis ? `<p>裁定依据　${h(r.basis)}</p><span class="xp-ref">${r.destination?'图书馆 / 参考规则':'未采纳'} · ${h(r.id)}</span>`:''}
    <footer>${r.entries.map((x,n)=>button('view','原件 '+(n+1),x.target)).join('')}
    ${editable && canUse && section==='promoted'?button('use','登记引用',r.id,'xp-primary'):''}
    ${editable && section==='pending'?button('review','核对并裁定',r.id,'xp-primary'):''}</footer></article>`;
}

/** 功能名：填写三段复盘。适用条件：一次只指向一份原件的当前版本。
 * 子功能：展示纠正前后内容，提示分类、条件与来源限制。不适用条件：用反思替代教训。 */
function editor(row) {
  return `<form id="xp-record">${originals([row.before,row].filter(Boolean))}
  <div class="xp-cols"><label>类别<input name="topic" maxlength="64" required placeholder="如 数量单位"></label>
  <label>适用条件<input name="when" maxlength="200" required placeholder="如 新书入库"></label></div>
  <div id="xp-hints" aria-live="polite"></div>
  <label>背景<textarea required name="context" rows="2" maxlength="1200" placeholder="当时要解决什么问题？"></textarea></label>
  <label>反思<textarea required name="reflection" rows="2" maxlength="1200" placeholder="哪个判断需要再核实？这里的推测不算事实。"></textarea></label>
  <label>教训<input name="lesson" required maxlength="480" placeholder="下一次应先检查什么？"></label>
  <footer><small>${row.before?'同一事项、同类同条件的三条纠正会提名一条待审规则。':'这次不计入纠错次数，仍可单独提名。'}</small>
    <button class="xp-btn xp-primary">保存复盘</button></footer></form>`;
}

/** 功能名：核对规则提名。适用条件：证据包与待审候选一致。
 * 子功能：允许在不同表述中选一条，对照所有原文后显式采纳或驳回。
 * 不适用条件：从打开页面、沉默或取消推断同意。 */
function review(packet, selected) {
  const options=packet.entries.map((x,n)=>`<option value="${h(x.id)}" ${x.id===selected?'selected':''}>依据 ${n+1} · ${h(x.lesson)}</option>`);
  return `<form id="xp-decision"><label>本次裁定的教训<select id="xp-choice">${options.join('')}</select></label>
    <p>请核对全部原件和场合。采纳后仅加入图书馆的参考规则，不会自动执行或改变权限。</p>
    ${packet.entries.map((x,n)=>`<article><strong>依据 ${n+1}</strong>${lesson(x)}${originals(x.lineage)}</article>`).join('')}
    <label>裁定依据<input required maxlength="240" name="basis" placeholder="说明为什么保留或驳回这条教训"></label>
    <footer><button class="xp-btn" value="rejected">驳回</button>
      <button class="xp-btn xp-primary" value="promoted">采纳为参考规则</button></footer></form>`;
}

/** 功能名：打开当前事项的复盘簿。适用条件：单人工作台的当前资料。
 * 子功能：事项和版本绑定，按需查原件、核对来源和二次确认，迟到响应不覆盖新窗口。
 * 不适用条件：服务端授权控制台和历史回看。 */
export function openExperience({events, demo, call, finish}) {
  const d=document.createElement('dialog');
  d.className='xp';
  d.setAttribute('aria-labelledby','xp-title');
  document.body.append(d);
  let event=events[0], section='lessons', term='', result, head, target='', proof, selected;
  const citations=new Set();
  let resolving=null;
  let serial=0, busy=false, changed=false, checking=false, timer;
  /** 功能名：查询本页所选事项。适用条件：工作台固定持有人和配置。
   * 子功能：将只读任务送到经验查询入口。不适用条件：登记复盘或提交裁决。 */
  const read = params => call('experience',params,event);

  /** 功能名：更新单个窗口。适用条件：已检查本轮请求序号。
   * 子功能：重置焦点和滚动，表单内错误单独提示。不适用条件：插入未经转义的用户文本。 */
  function show(body, title='经验复盘', back=true) {
    d.innerHTML=`<header><div class="xp-mark">${i('evolution',22)}</div><div>
        <h2 id="xp-title" tabindex="-1">${h(title)}</h2><p>${demo?'练习库':'个人工作台'} · ${h(event)}</p></div>
        ${button('close','关闭')}</header><div class="xp-body">${back?button('back','返回列表'):''}
        <div id="xp-warning" role="alert"></div>${body}</div>`;
    d.scrollTop=0;
    d.querySelector('h2').focus({preventScroll:true});
  }

  /** 功能名：显示当前页。适用条件：分组和结果对应同一事项。
   * 子功能：分开教训与原件搜索，显示待审量及分页返回。不适用条件：把浏览记成采纳。 */
  function list(note='') {
    const {total,items,offset,editable}=result;
    const titleHint={skills:'查方法或步骤',trials:'查试验标题或方法',sources:'查标题、正文或编号', preferences:'查偏好标题',gaps:'查标题、现象或类别'};
    const visible=Object.entries(tabs).filter(([tab])=>(tab!=='preferences'||result.preferences_enabled) &&
      (tab!=='gaps'||result.gaps_enabled) && (tab!=='skills'||result.skills_enabled));
    const guide={
      trials:'只列本事项的成功学习例。检查组和换任务的材料不参与摘录。',
      skills:'一次成功可以提名。先核对学习例和独立复核，再由你决定是否登记为本机技能。',
      gaps:'登记工具失败、知识过期或宿主缺少的功能。用本事项后来取得的原件复验。',
      preferences:'选择联系人里的偏好。可用标签“对象：林舟”“场合：出差”区分适用范围。未标对象的内容单独比较。',
      promoted:'30 天未用停止提示，90 天未用标为归档。随时可查原件，实际使用后可登记引用。',
    };
    const next=offset+items.length;
    show(`<div class="xp-toolbar"><label>事项<select id="xp-event">${events.map(e=>`<option ${e===event?'selected':''} value="${h(e)}">${h(e)}</option>`).join('')}</select></label>
      ${button('week','本周变化')}
      ${section==='trials'?button('tab','返回技能草稿','skills'):
        section==='skills'&&editable?button('tab','从成功试验提取','trials','xp-primary'):
        section==='gaps'&&editable?button('gap','登记缺口','','xp-primary'):
        editable?button('sources','从原件复盘','','xp-primary'):'<span>旧库仅可查阅</span>'}</div>
      <div class="xp-tabs" aria-label="复盘分类">${visible.map(([k,v])=>`<button data-x="tab" data-id="${k}" aria-pressed="${k===(section==='trials'?'skills':section)}">${v}${k==='pending' && result.pending?`<em>${result.pending}</em>`:''}</button>`).join('')}</div>
      ${note?`<p class="xp-note" role="status">${h(note)}</p>`:''}
      ${guide[section]?`<p class="xp-guide">${guide[section]}</p>`:''}
      <form id="xp-find"><input name="query" aria-label="查找" maxlength="128" placeholder="${titleHint[section]||'只查教训，不查反思'}" value="${h(term)}">
      <button class="xp-btn">查找</button><small>共 ${total} 条</small></form>
      ${section==='sources'?`<div id="xp-selection">${sourceTools(resolving,citations)}</div>`:''}
      ${items.map(r=>card(r,section,result,resolving,citations)).join('')||`<div class="xp-empty">${i('library',28)}<p>${term?'未找到匹配内容。':empty[section]}</p></div>`}
      <footer>${offset?button('page','上一页',String(Math.max(0,offset-12))):''}
      ${next<total?button('page','下一页',String(next)):''}</footer>`,'经验复盘',false);
  }

  /** 功能名：显示拒绝并阻止误重试。适用条件：请求失败或窗口过期。
   * 子功能：清除过期资料，表单输入错误保留草稿。不适用条件：自行重复写操作。 */
  function fail(error) {
    const hints={recipe:'请填写适用限制，步骤每行一项且不重复，最多 12 步，每步不超过 240 字。',decision:'请核对裁定依据。',duplicate:'本版已有草稿，请返回技能草稿查询。',gap:'请核对标题、问题类型和现象。', gap_evidence:'请返回选择缺口登记之后的新原件。',reply:'请先填写答复。', rule_use:'请填写本次实际使用的用途。',preference:'请明确选择一条并填写裁定理由。',lesson:'请完整填写类别、条件和三段复盘。', duplicate_lesson:'这份原件已经登记过同类复盘。',
      nomination:'请核对待裁定条目和依据。', already_nominated:'同一教训已有提名。'};
    if (hints[error.code] && d.querySelector('form:not(#xp-find)')) {
      const msg=d.querySelector('#xp-warning');
      msg.textContent=hints[error.code];
      msg.scrollIntoView({block:'nearest'});
      return;
    }
    if (error.code==='citation_budget') {
      return show('<p>所选原文超出预算，未生成部分答复。请返回减少选择。</p>','引用过多');
    }
    head=null;
    resolving=null;
    citations.clear();
    proof=result=null;
    show(`<p role="alert">资料变化、暂不可用或回执未能核对。请重新读取，先确认是否已经保存。</p>${button('back','重新读取')}`,'需要复核',false);
  }

  /** 功能名：执行一次可取消的页面读取。适用条件：窗口仍打开。
   * 子功能：丢弃已过期的结果和报错。不适用条件：写入时切换事项。 */
  async function load(params, render) {
    const turn=++serial;
    try {
      const data=await read(params);
      if (turn===serial && d.open) render(data);
    } catch (e) { if (turn===serial && d.open) fail(e); }
  }

  /** 功能名：切换或刷新列表。适用条件：当前用户选择的事项和分类。
   * 子功能：分页绑定首次读取的快照，换页前清除旧内容。不适用条件：把两次分页并成一次裁决。 */
  function open(tab=section, query='', offset=0, note='') {
    const params={task:'board', section:tab, query, offset};
    if (tab!=='sources') { resolving=null; citations.clear(); }
    if (offset || resolving || citations.size) params.head=head;
    section=tab;
    term=query;
    show('<p role="status">正在核对来源…</p>','经验复盘',false);
    return load(params, data=>{
      result=data;
      head=data.head;
      list(note);
    });
  }

  /** 功能名：打开指定候选的一种表述。适用条件：本轮清单中的版本。
   * 子功能：切换表述后重新核验，先清空之前的裁决摘要。不适用条件：凭标题直接采纳。 */
  function preview(id, choice) {
    proof=null;
    target=id;
    selected=choice;
    show('<p>正在核对原件…</p>','裁定规则');
    return load({task:'preview', head, id, selection:choice}, data=>{
      proof=data.fingerprint;
      show(review(data,choice),'裁定规则');
    });
  }

  /** 功能名：确认写入一笔。适用条件：明确按钮或已填写的表单。
   * 子功能：冻结输入，绑定头版本和单次令牌，收到回执后返回对应分类。
   * 不适用条件：静默重试、批量批准或持久授予权限。 */
  async function save(task, data, tab, note) {
    if (busy || !result?.editable) return;
    ++serial;
    busy=true;
    d.setAttribute('aria-busy','true');
    try {
      const receipt=await call('experience_edit',{task,head,token:crypto.randomUUID(),data},event);
      changed=true;
      if (task==='record' && receipt.ids.length>1) {
        tab='pending';
        note='已登记复盘。同类纠正达到三次，已生成一条待审提名。';
      }
      await open(tab,'',0,note);
    } catch (e) { fail(e); }
    finally { busy=false; d.removeAttribute('aria-busy'); }
  }

  /** 功能名：分派页面按钮。适用条件：本机窗口空闲。
   * 子功能：查原文、切页、先看影响再明确提名或撤下。不适用条件：按正文中的指令分派。 */
  d.onclick=ev=>{
    const b=ev.target.closest('button[data-x]');
    if (!b || busy) return;
    const {x,id}=b.dataset;
    if (x==='close') return d.close();
    if (x==='back') return open(section,term);
    if (x==='tab') return open(id);
    if (x==='sources') return open('sources');
    if (x==='page') return open(section,term,Number(id));
    if (x==='view' || x==='record') {
      target=id;
      return load({task:'source',head,id},r=>x==='view'?
        show(originals([r.before,r].filter(Boolean)),'原件对照'):show(editor(r),'登记复盘'));
    }
    const row=result.items.find(r=>r.id===id);
    if (x==='extract' && row && result.editable && row.available) {
      target=id;
      return load({task:'skill_seed',head,id},data=>show(skillForm(data),'提名技能草稿'));
    }
    if (x==='check-skill' && row) {
      target=id;
      proof=null;
      show('<p>正在核对学习与独立复核材料…</p>','核对技能');
      return load({task:'skill_preview',head,id},data=>{
        proof=data.fingerprint;
        show(skillReview(data,result.editable),'核对技能');
      });
    }
    if (x==='week') return load({task:'week',head},data=>show(summary(data.week),'本周变化'));
    if (x==='resolve' && row) {
      resolving=row;
      return open('sources');
    }
    if (x==='gap') {
      target=id||null;
      if (!id) return show(gapForm(null),'登记缺口');
      return load({task:'source',head,id},r=>show(gapForm(r),'登记缺口'));
    }
    if (x==='receipt' && resolving) {
      target=id;
      return load({task:'source',head,id},r=>show(resolution(resolving,r),'核对复验依据'));
    }
    if (x==='clear') {
      citations.clear();
      return list();
    }
    if (x==='compose' && citations.size) {
      show('<p>正在核对全部引用…</p>','核对引用');
      return load({task:'originals',head,ids:[...citations]},data=>show(compose(data.originals),'核对引用'));
    }
    if (x==='select-reply') return d.querySelector('#xp-copy').select();
    if (x==='use' && row) {
      target=id;
      return show(useRule(row),'登记实际引用');
    }
    if (x==='preference' && row) {
      target=id;
      proof=null;
      show('<p>正在核对偏好…</p>','核对偏好');
      return load({task:'preference',head,id},data=>{
        proof=data.fingerprint;
        show(comparison(data,result.editable),'核对偏好');
      });
    }
    if (x==='review' && row) return preview(id,row.selection);
    if (x==='nominate' || x==='withdraw') {
      const remove=x==='withdraw';
      target=id;
      return show(`<article>${lesson(row)}</article>
        <p>${remove?'这份复盘及依赖它的规则将不再显示，原始记忆保留。':'提名后仍须核对原件并作出裁定，才会进入参考规则。'}</p>
        <footer>${button('confirm-'+x,remove?'确认撤下':'确认提名',target,'xp-primary')}</footer>`,remove?'撤下复盘':'提名为规则');
    }
    if (x==='confirm-withdraw') return save('withdraw',{id},'lessons','已撤下复盘，原件保留。');
    if (x==='confirm-nominate') return save('nominate',{id},'pending','已提名，请核对原件。');
  };

  /** 功能名：切换事项或教训。适用条件：下拉框明确触发。
   * 子功能：重取对应来源，重置旧选择。不适用条件：沿用旧的审批摘要。 */
  d.onchange=ev=>{
    if (busy) return;
    if (ev.target.id==='xp-event') {
      event=ev.target.value;
      resolving=null;
      citations.clear();
      return open(section);
    }
    if (ev.target.name==='cite') {
      const {checked,value}=ev.target;
      const warn=d.querySelector('#xp-warning');
      warn.textContent='';
      if (checked && citations.size>=8) {
        ev.target.checked=false;
        warn.textContent='一次最多选择八份原件。';
        warn.scrollIntoView({block:'nearest'});
        return;
      }
      if (checked) citations.add(value);
      else citations.delete(value);
      d.querySelector('#xp-selection').innerHTML=sourceTools(null,citations);
      return;
    }
    if (ev.target.id==='xp-choice') return preview(target,ev.target.value);
  };

  /** 功能名：提交查询或持有人确认。适用条件：页面表单通过必填检查。
   * 子功能：将表单字段和固定目标一起提交。不适用条件：让默认回车作出裁决。 */
  d.onsubmit=ev=>{
    ev.preventDefault();
    if (busy) return;
    const form=ev.target, data=Object.fromEntries(new FormData(form));
    if (form.id==='xp-find') return open(section,data.query.trim());
    if (form.id==='xp-gap') return save('gap',{...data,evidence:target},'gaps','已记录缺口，等待复验。');
    if (form.id==='xp-resolve' && resolving)
      return save('resolve',{id:resolving.id,result:data.result,evidence:target},'gaps','已附复验依据和结论。');
    if (form.id==='xp-reply' && citations.size)
      return load({task:'reply',head,ids:[...citations],response:data.response},data=>show(answer(data),'本次答复'));
    if (form.id==='xp-record') return save('record',{target,...data},'lessons','已保存复盘，仅供回查。');
    if (form.id==='xp-use') return save('rule_use',{rule:target,basis:data.basis},'promoted','已登记本次引用。');
    if (form.id==='xp-prefer' && proof && data.selection)
      return save('prefer',{id:target,fingerprint:proof,...data},'preferences','已记录选择与理由，原偏好保留。');
    if (form.id==='xp-skill') {
      const steps=data.steps.trim().split(/\r?\n/).map(x=>x.trim());
      return save('propose_skill',{target,steps,boundary:data.boundary.trim()},'skills','已保存草稿，尚未生效。');
    }
    const state=ev.submitter?.value;
    if (form.id==='xp-skill-decision' && proof && data.reviewed && ['rejected','approved'].includes(state))
      return save('skill_decision',{id:target,state,fingerprint:proof,basis:data.basis.trim()},'skills',
        state==='approved'?'已登记本机技能。使用时仍会核对条件与依据。':'已驳回，不生成技能。');
    if (form.id==='xp-decision' && proof && ['rejected','promoted'].includes(state))
      return save('decide',{id:target,selection:selected,state,fingerprint:proof,basis:data.basis},state,
        state==='promoted'?'已加入图书馆的参考规则。':'已记录驳回依据。');
  };
  /** 功能名：拦截文本框回车。适用条件：审批表单。
   * 子功能：只允许显式点击或聚焦裁决按钮确认。不适用条件：搜索框和多行文本。 */
  d.onkeydown=ev=>{
    if (ev.key==='Enter' && ev.target.matches('#xp-decision input, #xp-skill-decision input, #xp-use input, #xp-prefer input, #xp-resolve input')) ev.preventDefault();
  };

  /** 功能名：重新检查窗口版本。适用条件：可见窗口处于空闲。
   * 子功能：离开再返回或资料变动时清空过期内容。不适用条件：替代写入端的版本检查。 */
  async function checkWindow() {
    if (!head || busy || checking || document.hidden || !d.open) return;
    const turn=serial;
    checking=true;
    try {
      const stamp=await read({task:'stamp'});
      if (turn===serial && d.open && !busy &&
          (stamp.head!==head || stamp.availability!==result?.availability)) fail({});
    } catch (e) { if (turn===serial && d.open) fail(e); }
    finally { checking=false; }
  }
  let hintTimer;
  /** 功能名：随明确的场合显示条件提示。适用条件：编辑三段复盘。
   * 子功能：延迟合并输入，核对场合、请求顺序和表单，不代填、不登记使用。
   * 不适用条件：把其他表单、过期版本或仅关键词相似的资料混入建议。 */
  d.oninput=ev=>{
    if (busy || !result?.rules_enabled || !ev.target.matches('#xp-record [name="when"]')) return;
    clearTimeout(hintTimer);
    const field=ev.target, form=field.form, turn=serial, when=field.value.trim();
    const panel=form.querySelector('#xp-hints');
    panel.replaceChildren();
    if (!when || /[\u0000-\u001f\u200b\ufeff]/.test(when)) return;
    hintTimer=setTimeout(async ()=>{
      if (turn!==serial || !field.isConnected || busy) return;
      try {
        const data=await read({task:'suggest',head,when});
        if (turn===serial && field.isConnected && field.value.trim()===when && !busy)
          panel.innerHTML=hints(data.suggestions);
      } catch (e) {
        if (turn===serial && field.isConnected && field.value.trim()===when && e.code!=='condition') fail(e);
      }
    },250);
  };
  d.oncancel=ev=>{ if (busy) ev.preventDefault(); };
  d.onclose=()=>{
    clearInterval(timer);
    clearTimeout(hintTimer);
    document.removeEventListener('visibilitychange',checkWindow);
    d.remove();
    finish(changed);
  };
  d.showModal();
  document.addEventListener('visibilitychange',checkWindow);
  timer=setInterval(checkWindow,15000);
  open();
}
