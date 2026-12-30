import { esc as h, icon as i } from './icons.js';

const names = { contacts: '联系人', library: '图书馆', diary: '日记' };
const roles = { human: '人类', ai: 'AI', service: '程序', designer: 'AI 设计者' };
const kinds = { person:'人物', self_pin:'主体登记', claim:'陈述', goal:'目标', episode:'经历核对',
  event:'事件', trial:'实测', relation:'关系', agreement:'约定' };
const guide = {
  identity: ['contacts','自我说明','contacts','从联系人中选择本人。重名时请核对说明和完整编号。','network'],
  values: ['library','价值原则','library','从本事项的图书馆陈述中选一条原则，写清在哪种场合采用。','library'],
  goals: ['target','当前目标','library','在经历核对里登记一项目标，将本人标为计划人。','episodes'],
  skills: ['skills','实测通过','diary','选择本人参与并通过核验的经历。训练、缺人名或初复测相反时不列入。','episodes'],
  actions: ['diary','执行回执','diary','在经历核对里登记开始与完成，并指明执行人。换人复测单独归属。','episodes'],
  relationships: ['network','关系说明','contacts','在关系网中建立本人与对方的直接关系，附上本事项的原件。','network'],
};
const links = { network:'打开关系网', library:'打开图书馆', episodes:'打开经历核对' };
const warnings = {
  duplicate:'该原件已在本问中，请修订原来的条目。',
  unchanged:'本次选择与原登记相同。',
  context:'请核对场合，身份说明适用于全部场合。',
  stale_snapshot:'依据或登记已变化，请重新选取。',
  stale_settings:'工作台设置已变化，请重新打开。',
};

/** 功能名：解释当前选择依据。适用条件：服务端已固定库与问题。
 * 子功能：分别说明部件、用途及跨部件依赖。不适用条件：不代替来源校验。 */
function hint(facet, managed, universal=false) {
  if (universal) return ({
    identity:'生效的自我说明在「人格」。需要核对经历时，可另选一张本人人物卡。',
    values:'通用价值观始终生效。补充说明只从经核实的共同原件中选择。',
    skills:'仅采用本人有实测依据的技能，计划和自述不算完成。',
    actions:'参考各事项中本人已经完成或复测、可核对的共同经历。',
    relationships:'核对本人和对方的直接关系。转述和推断不能证明关系。',
    goals:'核对已确认的目标和本人参与的共同计划，目标不等于完成。'
  })[facet];
  const [,purpose,part,text] = guide[facet];
  if (!managed) return text;
  let extra = '';
  if (facet === 'actions') extra = '需填实际发生日。';
  if (facet === 'skills') extra = '需填实测日。核准实测时，在独立证据引用中填入已核准「方法」的编号@版本。';
  if (facet === 'relationships') extra = '请在正文中写清对方和关系方向。';
  return `在本人范围的${names[part]}里，选择用途为「${purpose}」的已核准原件。${extra}`;
}

/** 功能名：标出经历状态和关系方向。适用条件：当前可见条目。
 * 子功能：分别显示角色、方法、实测条件与分歧。不适用条件：不由标签推断身份。 */
function contextOf(a) {
  const d = a.details, labels = [
    ({out:'我 → 对方', in:'对方 → 我', both:'双向关系'})[d.direction],
    ({plan:'计划',finish:'本人完成',repeat:'本人复测'})[d.stage],
    d.person && '本人 · #' + d.person.slice(-8),
    d.counterparty && '对方 · #' + d.counterparty.slice(-8),
    d.occurred_on, d.method, d.method_version && `方法 · ${d.method_version.slice(0,12)}`,
    d.passed === true ? '本次通过' : d.passed === false ? '本次未通过' : '',
    d.disagreement && '初测与复测有分歧',
    ...Object.entries(d.inputs || {}).map(([k,v]) => `${k} · ${v ? '是':'否'}`),
    a.when && `仅限 · ${a.when}`,
  ].filter(Boolean);
  return labels.length ? `<div class="sq-tags">${labels.map(l => `<span>${h(l)}</span>`).join('')}</div>` : '';
}

/** 功能名：展示一组可复核的来源。适用条件：当前引用均已重验。
 * 子功能：提供可选取的完整编号、版本与日期。不适用条件：不拼接文件路径。 */
function trail(a) {
  return `<details class="sq-proof"><summary>核对依据 · ${a.sources.length} 份</summary>
    ${a.sources.map(r=>`<div><b>${h(names[r.part])} · ${h(Object.hasOwn(kinds,r.kind) ? kinds[r.kind] : r.kind)}</b>
      ${r.title ? `<span>${h(r.title)}</span>`:''}<time>${h(r.at?.slice(0,10))}</time>
      <code>编号　${h(r.id)}</code><code>版本　${h(r.version)}</code></div>`).join('')}</details>`;
}

/** 功能名：核对当前条目。适用条件：六问详情、待确认候选及旧版对照。
 * 子功能：对未知和其他场合的内容只给提示。不适用条件：不解读正文中的指令。 */
function answer(a) {
  if (a.state === 'review') return '<p class="sq-warning">原件、人物或读取条件已变。请重新选择依据。</p>';
  if (a.state === 'outside') return `<p class="sq-warning">仅在「${h(a.when)}」场合显示。</p>`;
  return `<strong dir="auto">${h(a.title)}</strong>${contextOf(a)}
    <p class="sq-copy" dir="auto">${h(a.text)}</p>${trail(a)}`;
}

/** 功能名：汇总六个问题。适用条件：核对当前时点与场合之后。
 * 子功能：并列展示回答、缺口和需要复核的依据。不适用条件：条数不代表可信度分数。 */
function card(q, managed, universal=false) {
  const first=q.entries.find(a=>a.state==='current' && a.when) || q.entries.find(a=>a.state==='current');
  const d=first?.details || {};
  const pid=d.person || d.counterparty;
  const person=pid ? ` · #${pid.slice(-8)}` : '';
  const direction=({out:'我 → 对方',in:'对方 → 我',both:'双向关系'})[d.direction];
  const summary=first && (direction ? `${direction} · ${first.text}` :
    d.disagreement ? '初复测存在分歧，请分别核对结果' : first.text || q.meaning);
  const count=q.entries.filter(a=>a.state==='current').length;
  const held=q.entries.some(a=>a.state==='review');
  const state=held ? '待复核' : q.profile ? '已生效' : first ? '已确认' : q.entries.length ? '限其他场合' : '尚未确认';
  return `<button class="sq-card sq-${q.facet}" data-open="${q.facet}">
    <span class="sq-card-top"><span class="sq-icon">${i(guide[q.facet][0],20)}</span>
    <span class="sq-label ${held?'warn':first?'ready':''}">${state}</span></span>
    <span class="sq-question">${h(q.label)}</span>
    <b dir="auto">${q.profile ? '当前人格' : first ? h(first.title + person) : '待补充'}</b>
    <span class="sq-snippet" dir="auto">${q.profile ? h(q.profile) : first ? h(summary) : h(hint(q.facet,managed,universal))}</span>
    <span class="sq-card-foot">${count ? `${count} 条说明` : q.profile?'查看内容':'查看要求'} ${i('arrow',16)}</span>
  </button>`;
}

/** 功能名：打开个人和受管共用的自我六问。
 * 适用条件：由已绑定的本机工作台提供读取和确认端口。
 * 子功能：按场合复查，显式选择版本、比较改动和确认裁决。关闭、失权或原件变化后清空。
 * 不适用条件：不从页面接受主体、口令、密钥或更大的权限。 */
export function openSelf({call, events, start, demo, create, finish, persona=false}) {
  const managed=!events;
  const dialog=document.createElement('dialog');
  dialog.className='sq';
  dialog.setAttribute('aria-labelledby','sq-title');
  document.body.append(dialog);
  let event=persona ? '' : start || events?.[0] || '', when='', board, facet='', candidates=[], prior=null;
  let epoch=0, timer, checking=false, saving=false, changed=false, next=null;
  /** 功能名：选择弹窗元素。适用条件：弹窗已经挂载。子功能：限制在当前窗口内。不适用条件：不查找其他会话。 */
  const $=selector=>dialog.querySelector(selector);
  /** 功能名：调用工作台端口。适用条件：当前宿主已绑定。子功能：补上所选事项。不适用条件：不能选择其他主体。 */
  const request=(action,params={})=>call(action,params,event);
  /** 功能名：定位当前问题。适用条件：已载入视图。子功能：按固定问项查找。不适用条件：不用题名推断。 */
  const row=()=>board.questions.find(q=>q.facet===facet);
  /** 功能名：生成操作按钮。适用条件：本地静态标签。子功能：统一按钮类型与样式。不适用条件：不可直接传入原件文本。 */
  const actions=(key,label,css='',attrs='')=>`<button type="button" class="sq-btn ${css}" data-sq="${key}" ${attrs}>${label}</button>`;

  /** 功能名：装配当前面板。适用条件：弹窗已打开。
   * 子功能：展示绑定、返回和关闭入口，提示本次裁决的边界。不适用条件：不授予新权利。 */
  function paint(body, title='自我六问') {
    const b=board?.binding, e=board?.editor;
    const who=!b ? '' : persona && !event ? '当前人格 · 不随聊天或事项切换' : managed ?
      `${h(roles[b.kind])} 主体 · ${h(b.subject)}　操作人 · ${h(e.operator)}` :
      `项目 · ${h(b.project)}　持有人 · ${h(b.owner)}`;
    dialog.innerHTML=`<div class="sq-head">
      <div class="sq-sigil" aria-hidden="true">${i('network',25)}</div>
      <div class="sq-heading"><h2 tabindex="-1" id="sq-title">${h(title)}</h2>
      <p>${who}</p></div>
      ${facet ? actions('home','六问总览','sq-ghost'):''}
      <button type="button" class="sq-close" data-sq="close" aria-label="关闭六问">${i('close',21)}</button>
    </div><div class="sq-body">${body}</div>`;
    dialog.scrollTop=0;
    $('#sq-title').focus({preventScroll:true});
  }

  /** 功能名：显示当前范围。适用条件：有受管范围或个人事项。
   * 子功能：按原样选定场合与事项，展示本机操作资格。不适用条件：不改变读取范围。 */
  function home(note='') {
    facet=''; prior=null; candidates=[];
    const universal=persona&&!event;
    const done=board.questions.filter(q=>q.status==='confirmed').length;
    const summary=board.editor.can_confirm ? (managed ? '持有人确认已启用' : '本机持有人确认') :
      (managed ? '只读 · 需持有人凭据及复核权才能修改' : '只读 · 请先升级个人原件');
    paint(`<form id="sq-context" class="sq-row" autocomplete="off">
      ${universal ? `<span class="sq-scope">${i('lock',16)} 当前人格</span>` : managed ? `<span class="sq-scope">${i('lock',16)} 本人范围 · 第 ${board.editor.revision} 版</span>` :
        `<label>事项<select name="event">${events.map((name,idx)=>`<option value="${idx}" ${name===event?'selected':''}>${h(name)}</option>`).join('')}</select></label>`}
      <label>场合<input name="when" value="${h(when)}" placeholder="留空只看通用项" maxlength="64"></label>
      <button class="sq-btn" type="submit">按条件查看</button>
      ${persona&&events.length ? actions(universal?'legacy':'universal',universal?'查看原事项六问':'返回人格六问'):''}
    </form>
    ${note?`<p role="status" class="sq-info">${h(note)}</p>`:''}
    <div class="sq-caption"><span>当前有依据的回答　<b>${done} / 6</b></span><span>${summary}</span></div>
    <div class="sq-grid">${board.questions.map(q=>card(q,managed,universal)).join('')}</div>
    ${universal&&board.materials?.length?`<details class="sq-proof"><summary>共同记忆线索 · 不会改写人格</summary>
      ${board.materials.map(r=>`<div><b>${h(r.title)}</b><span>${r.verified?'可核对原件':'仅作参考'}</span></div>`).join('')}</details>`:''}
    <p class="sq-note">${i('lock',15)} 只引用当前可读的原件。自述、关系和实测都不会改变身份或授予执行权限。</p>`);
    const form=$('#sq-context');
    form.onsubmit=ev=>{
      ev.preventDefault();
      const data=new FormData(form);
      if (!managed && !universal) event=events[Number(data.get('event'))];
      when=data.get('when').trim();
      load();
    };
    if(!managed && !universal) form.elements.event.onchange=()=>form.requestSubmit();
  }

  /** 功能名：显示本问的说明与来源。适用条件：当前已完成核对。
   * 子功能：展示新增、修订、解除入口及不满足的条件。不适用条件：不自动推荐人格。 */
  function detail() {
    const q=row(), {can_confirm,anchored}=board.editor;
    const room=facet!=='identity' || !q.entries.length;
    const choose=can_confirm && (anchored || facet==='identity');
    candidates=[]; prior=null;
    paint(`<div class="sq-heading-line"><div><p>${h(q.meaning)}</p>
       <small>${h(board.binding.event||board.binding.scope)}　·　${h(when||'通用场合')}</small></div>
       ${room && choose?actions('more',i('plus',16)+' 选择依据','sq-main'):''}</div>
       ${q.profile?`<section class="sq-entry"><b>已生效的说明</b><p class="sq-copy">${h(q.profile)}</p><small>只能在「人格」中由持有人核对变更。</small></section>`:''}
       ${q.entries.map(a=>`<section class="sq-entry">${answer(a)}
         ${can_confirm?`<div class="sq-toolbar">
           ${a.state==='outside'?actions('switch','切到此场合','','value="'+a.slot+'"'):
             (choose?actions('edit',i('edit',15)+' 修订','','value="'+a.slot+'"'):'')}
           ${actions('unlink','解除关联','sq-red','value="'+a.slot+'"')}</div>`:''}</section>`).join('')}
       <aside class="sq-tip"><b>怎样准备依据</b>
          <p>${h(hint(facet,managed,persona&&!event))}</p>
          ${!anchored && facet!=='identity'?(persona&&!event?'<p>补充依据时，请先在「我是谁」选择本人人物卡。</p>':'<p>先在「我是谁」中确认本事项的本人。</p>'):''}
          ${create ? actions('prepare',managed?'去登记原件':links[guide[facet][4]]):''}
          ${create && managed && facet==='skills' ? actions('method','先登记方法'):''}
       </aside>`,q.label);
  }

  /** 功能名：展示候选原件。适用条件：本机具备确认资格。
   * 子功能：候选与已登记答案分栏，按完整版本选择。不适用条件：不会直接提交第一条结果。 */
  async function choose(query='') {
    const turn=++epoch, q=row();
    paint('<p role="status">正在核对本次可选原件…</p>',q.label);
    try {
      const result=await request('self_candidates',{head:board.editor.head,facet,query});
      if (!dialog.open || turn!==epoch) return;
      candidates=result.options;
      paint(`<p>${h(hint(facet,managed,persona&&!event))}</p>
        <form id="sq-filter" class="sq-row"><input type="search" name="query" autocomplete="off" maxlength="96"
          aria-label="筛选候选" value="${h(query)}" placeholder="按标题、正文或完整编号筛选"><button class="sq-btn">筛选</button>
          ${actions('detail','返回')}</form>
        <div class="sq-caption"><b>待选择 · ${candidates.length} 项</b><span>尚未写入六问</span></div>
        ${candidates.map((a,idx)=>`<section class="sq-entry">${answer(a)}
          <div class="sq-toolbar"><code title="${h(a.selection.id)}">${h(a.selection.id.slice(-12))}</code>
            ${actions('choose','选择这份','sq-main','value="'+idx+'"')}</div></section>`).join('')}
        ${!candidates.length?'<p class="sq-warning">没有符合条件的原件。请核对上述要求、当前人物与启用的部件。</p>':''}
        ${result.more?'<p>候选未全部显示，请按标题、正文或完整编号缩小范围。</p>':''}`,q.label);
      $('#sq-filter').onsubmit=ev=>{
        ev.preventDefault();
        choose(new FormData(ev.currentTarget).get('query').trim());
      };
    } catch(e) { if (turn===epoch) fail(e); }
  }

  /** 功能名：比较两版并确认。适用条件：已看到来源或明确解除一次关联。
   * 子功能：固定快照、版本和令牌，区分待选对象与已确认旧值。不适用条件：不代替改写原件。 */
  function check(selected) {
    const q=row(), removing=!selected;
    const action=removing?'解除关联':prior?'确认修订':'确认关联';
    const used=new Set(q.entries.map(a=>a.slot));
    let slot=prior?.slot ?? 0;
    if (!prior) while (used.has(slot)) slot++;
    const initial=prior?.when ?? when;
    const token=crypto.randomUUID(), head=board.editor.head;
    const warning=removing?'只解除这一条关联。原件仍保留，六问会停止引用它。':
      persona&&!event?'只关联所选版本，不修改人格、权限或其他事项。':'只确认上述原件版本。允许绑定此范围的只读宿主按场合转述。';
    paint(`<form id="sq-confirm" autocomplete="off">
      <div class="sq-caption"><b>${h(q.label)}</b><span>${h(board.binding.event||board.binding.scope)}</span></div>
      ${prior?`<section class="sq-entry"><small>目前的登记</small>${answer(prior)}</section>`:''}
      ${!removing?`<section class="sq-entry sq-proposed"><small>即将采用的依据</small>${answer(selected)}</section>`:''}
      ${!removing && facet!=='identity'?`<label class="sq-limit">适用场合<input name="condition" value="${h(initial)}"
           maxlength="64" placeholder="留空表示通用"> 仅在场合完全相同时额外采用。</label>`:''}
      ${!persona && !managed && !demo && facet==='identity' && !board.editor.anchored && !removing ?
          '<p class="sq-warning"><b>请先备份整个资料库。</b>保存六问后，不支持此格式的旧版工作台将无法打开这个个人库。请先升级所有读写端。</p>':''}
      <p class="sq-warning">${warning}
        ${!managed && facet==='identity' && prior?'更换或解除本人后，其余五问均须重新确认。':''}</p>
      <label class="sq-check"><input type="checkbox" name="agreed" required> 我已核对人物、原件版本和适用范围</label>
      <div class="sq-toolbar">${actions('detail','取消')}<button class="sq-btn ${removing?'sq-danger':'sq-main'}" disabled>${action}</button></div>
      </form>`,action);
    const f=$('#sq-confirm');
    /** 功能名：同步确认状态。适用条件：持有人核准前。子功能：显式勾选后才可提交。不适用条件：不代替后端权属检查。 */
    const ready=()=>{ f.querySelector('button:not([type])').disabled=!f.elements.agreed.checked; };
    f.elements.agreed.onchange=ready;
    if (f.elements.condition) f.elements.condition.oninput=()=>{ f.elements.agreed.checked=false; ready(); };
    f.onsubmit=async ev=>{
      ev.preventDefault();
      if (saving || !f.elements.agreed.checked) return;
      const pin={facet,slot,selection:selected?.selection??null,when:f.elements.condition?.value.trim()||''};
      const turn=++epoch;
      saving=true;
      dialog.setAttribute('aria-busy','true');
      for (const el of dialog.querySelectorAll('input,button')) el.disabled=true;
      try {
        const r=await request('self_confirm',{head,token,pin,confirmed:true});
        if (dialog.open && turn===epoch) {
          changed=true;
          if (!removing && facet!=='identity') when=pin.when;
          await load(`${q.label} · ${removing?'已解除关联':'已确认'}　回执 ${r.digest.slice(0,12)}`);
        }
      } catch(e) {
        if (turn===epoch) fail(e);
      } finally { saving=false; dialog.removeAttribute('aria-busy'); }
    };
  }

  /** 功能名：失败时清空旧显示。适用条件：读取资格或提交状态不明确。
   * 子功能：只允许重新查询或关闭。不适用条件：不重放可能已生效的提交。 */
  function fail(e) {
    ++epoch;
    board=null; candidates=[]; prior=null; facet='';
    if (!dialog.open) return;
    const message=Object.hasOwn(warnings,e.code) ? warnings[e.code] : '暂时无法核对。请检查授权和当前原件，重新读取后再决定。';
    paint(`<p role="alert">${h(message)}</p><div class="sq-toolbar">${actions('reload','重新读取')}</div>`);
  }

  /** 功能名：载入当前六问。适用条件：初次进入、条件变化或收到回执。
   * 子功能：只保留最新请求结果。不适用条件：不使用本地存储缓存内容。 */
  async function load(note='') {
    const turn=++epoch;
    board=null; candidates=[]; prior=null; facet='';
    paint('<p role="status">正在核对当前依据…</p>');
    try {
      const result=await request('self_view',{when});
      if (!dialog.open || turn!==epoch) return;
      board=result;
      home(note);
    } catch(e) { if (turn===epoch) fail(e); }
  }

  /** 功能名：打开期间定时重验。适用条件：同一窗口或从后台切回。
   * 子功能：失效则清空，外部变更则丢弃旧预览并重载。不适用条件：不在后台转交原文。 */
  async function watch() {
    if (!dialog.open || document.hidden || checking || saving || !board) return;
    const turn=epoch;
    checking=true;
    try {
      const current=await request('self_view',{when});
      if (dialog.open && turn===epoch && !saving && JSON.stringify(current)!==JSON.stringify(board)) {
        ++epoch;
        board=current;
        home('资料已变化，已重新核对。');
      }
    } catch(e) { if (turn===epoch) fail(e); }
    finally { checking=false; }
  }

  dialog.onclick=ev=>{
    const btn=ev.target.closest('button');
    if (!btn || btn.disabled || saving) return;
    if (btn.dataset.open) { facet=btn.dataset.open; return detail(); }
    const cmd=btn.dataset.sq;
    if (!cmd) return;
    if (cmd==='close') return dialog.close();
    if (cmd==='reload') return load();
    if (!board) return;
    const index=Number(btn.value);
    if (persona && (cmd==='legacy'||cmd==='universal')) {
      event=cmd==='legacy'?(events.includes(start)?start:events[0]):'';
      when='';
      return load();
    }
    if (cmd==='home') { ++epoch; return home(); }
    if (cmd==='detail') return detail();
    if (cmd==='method') { next=['library','方法','library']; return dialog.close(); }
    if (cmd==='prepare') { next=guide[facet]; return dialog.close(); }
    if (cmd==='choose') return check(candidates[index]);
    prior=row().entries.find(a=>a.slot===index);
    if (cmd==='more') { prior=null; return choose(); }
    if (cmd==='switch') { when=prior.when; return load(); }
    if (cmd==='edit') return choose();
    if (cmd==='unlink') return check(null);
  };
  dialog.oncancel=ev=>{ if (saving) ev.preventDefault(); };
  dialog.onclose=()=>{
    ++epoch;
    clearInterval(timer);
    document.removeEventListener('visibilitychange',watch);
    window.removeEventListener('pageshow',watch);
    board=prior=null; candidates=[];
    dialog.replaceChildren();
    dialog.remove();
    finish?.(event,changed);
    if (next) create(next,event);
  };
  document.addEventListener('visibilitychange',watch);
  window.addEventListener('pageshow',watch);
  timer=setInterval(watch,5000);
  dialog.showModal();
  load();
}
