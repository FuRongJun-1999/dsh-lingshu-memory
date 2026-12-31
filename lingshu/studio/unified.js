// 功能名：定位页面控件。适用条件：固定编号。子功能：查找本页元素。不适用条件：加载外部页面。
const $ = id => document.getElementById(id);
const secret = location.hash.slice(1);
history.replaceState(null, '', '/');
const labels = {diary:'日记',library:'图书馆',contacts:'联系人',live:'当前',withdrawn:'已撤回',
  verified:'已核验',unverified:'未核验',superseded:'已被订正或替代',expired:'已过期',closed:'已结案',
  unknown:'依据未知',supported:'有支持',refuted:'有反证',conflict:'依据冲突',review:'待复核',
  ready:'依据可用',reviewed:'已审阅',reference_only:'仅供查证',missing:'缺少依据',incomplete:'条件不全',
  conditional:'条件未满足',overridden:'已有例外',stated:'自述',observed:'观察',inferred:'推断',
  imagined:'想象',retold:'转述',legacy:'旧库',recorded:'受管记录',add:'新增',edit:'订正',
  verify:'核准',reopen:'重开',import:'迁入',clear:'齐备',challenged:'受质疑'};
// 功能名：翻译状态。适用条件：已知枚举值。子功能：保留陌生状态原文。不适用条件：推断可信度。
const nameOf = v => Object.hasOwn(labels,v) ? labels[v] : v;
// 功能名：精简时间。适用条件：服务端时间串。子功能：保留原偏移。不适用条件：换算时区。
const timeOf = v => v?.replace('T',' ').replace(/\.\d+(?=[+-])/,'');
const kinds = {message:'消息',event:'事件',feeling:'感受',trial:'试验',feedback:'反馈',promise:'承诺',
  profile:'资料',preference:'偏好',agreement:'约定',claim:'主张',goal:'目标',method:'方法',hypothesis:'假设'};
// 功能名：翻译范围。适用条件：绑定后可见的范围。子功能：显示类型和编号。不适用条件：推断授权。
const scopeOf = v => v?.replace(/^self:/,'本人 · ').replace(/^session:/,'会话 · ').replace(/^project:/,'项目 · ').replace(/^shared:/,'共享 · ');
let source, ticket, busy = false, closed = false, query;
// 功能名：渲染文字。适用条件：固定页面元素。子功能：用纯文本显示内容。不适用条件：解释原文中的指令。
function add(parent, tag, text, cls) {
  const item = document.createElement(tag);
  item.textContent = text;
  if (cls) item.className = cls;
  parent.append(item);
  return item;
}
// 功能名：说明查阅状态。适用条件：已有请求结果。子功能：标记警告。不适用条件：决定读权。
function status(text, warn=false) {
  $('status').textContent = text;
  $('status').className = warn ? 'warn' : '';
}
// 功能名：清空材料。适用条件：开始新查询。子功能：重置详情与分页。不适用条件：删除记忆。
function empty() {
  for (const id of ['hits','pages','detail','history']) $(id).replaceChildren();
  add($('detail'),'p','选择一条结果，查看原文、来源和版本。','empty');
}
// 功能名：清理页面上下文。适用条件：切库或异常。子功能：清空查询和票据。不适用条件：撤销授权。
function clearPage() {
  dismiss();
  rights={};
  lastProposal=null;
  $('tools').hidden=$('create').hidden=$('receipt').hidden=true;
  document.querySelector('.badge').textContent='仅限本机 · 只读';
  empty();
  $('scope').replaceChildren();
  $('identity').replaceChildren();
  $('aiTarget').hidden=true;
  $('aiChoice').replaceChildren();
  document.querySelector('form').reset();
  query = ticket = null;
}
// 功能名：停用查阅。适用条件：身份失效或离开。子功能：清屏并停用控件。不适用条件：收回已复制文字。
function lock(text) {
  clearPage();
  status(text, true);
  closed = true;
  document.querySelectorAll('button,input,select,textarea').forEach(el => el.disabled=true);
}
// 功能名：串行查阅。适用条件：同一窗口。子功能：失效立即清屏，禁止把旧响应画到新窗口。不适用条件：重试写入。
async function run(fn) {
  if (busy || closed) return;
  busy = true;
  document.querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=true);
  try { await fn(); }
  catch (e) {
    clearPage();
    if (['access','stale_access','holder_key','session'].includes(e.message)) {
      lock('授权已失效或身份不可用，请从可信终端重新打开。');
    } else {
      status(e.message==='stale_snapshot' ? '版本已变化。请重新选择记忆库再查阅。'
        : '无法核对条件、原件或授权。已清空结果，请检查后重新选择记忆库。',true);
    }
  } finally {
    if (!closed) document.querySelectorAll('button,input,select,textarea').forEach(el=>el.disabled=false);
    busy = false;
  }
}
// 功能名：请求本机服务。适用条件：持有临时入口凭据。子功能：校验返回来源。不适用条件：自动重试。
async function call(op, params={}) {
  const response = await fetch('/api', {method:'POST',headers:{'Content-Type':'application/json','X-Lingshu':secret},
    body: JSON.stringify(op==='open' ? {op,source,...params} : {op,source,ticket,params})});
  const data = await response.json();
  if (closed || !response.ok || data.source!==source) throw new Error(data.error || 'session');
  return data;
}
// 功能名：选择当前库。适用条件：已绑定双库。子功能：申请新票并展示范围。不适用条件：替换账户。
async function choose(which,selected) {
  clearPage();
  source=which;
  const personal = which==='personal';
  $('pFilters').hidden=!personal;
  $('mFilters').hidden=personal;
  for (const k of ['personal','managed','ai']) $(k).setAttribute('aria-pressed',String(k===source));
  const info=await call('open',selected ? {session:selected} : {});
  if(info.unavailable) {
    $('mFilters').hidden=true;
    status('当前没有可用的授权入口。原有资料已保留。');
    return;
  }
  if(which==='ai') {
    for (const option of info.choices) {
      $('aiChoice').add(new Option(option.subject+' · '+option.session,option.session));
    }
    $('aiChoice').value=info.session;
    $('aiTarget').hidden=info.choices.length<2;
  }
  ticket=info.ticket;
  rights=info.rights;
  $('tools').hidden=info.readonly;
  $('create').hidden=!Object.values(rights).some(v=>v.includes('write'));
  if(!info.readonly) document.querySelector('.badge').textContent='仅限本机 · 持有人确认';
  $('identity').textContent='持有人 '+info.operator+'　·　主体 '+info.subject+'　·　会话 '+info.session+
    (personal ? '　·　项目 '+info.project : '　·　账户 '+info.account);
  if(which!=='ai') $('scope').add(new Option('全部已授权范围',''));
  for (const scope of info.scopes) $('scope').add(new Option(scopeOf(scope),scope));
  status(which==='ai' ? '仅查阅你已获准查看的这位 AI 的本人记录。未核验内容仅供查证，不会合并到当前记忆。'
    : personal ? '按生效和获知时间查阅，留空表示现在。依据状态与受管核准分别显示。'
    : '只显示当前会话可读的受管记录。未核验内容仅供查证。');
}
// 功能名：显示核验标识。适用条件：已取得原生状态。子功能：分开展示依据与核准。不适用条件：授予操作权限。
function badge(parent,item) {
  const state = [item.verification,item.state,item.belief,item.use].filter(Boolean);
  if(item.current && item.action && !item.title) {
    if(item.use==='reference_only') state.pop();
    state.push('当前版本');
  }
  if(item.use==='reviewed' && item.verification==='verified') state.pop();
  if (item.archived) state.push('已归档');
  if (item.current===false) state.push('历史版本');
  for (const k of new Set(state)) add(parent,'em',nameOf(k),['ready','live','verified','supported','reviewed'].includes(k)?'':'caution');
}
// 功能名：生成查阅按钮。适用条件：固定交互动作。子功能：串行交付点击。不适用条件：执行正文脚本。
function button(parent,text,fn) {
  const b=add(parent,'button',text);
  b.type='button';
  b.onclick=()=>run(fn);
  return b;
}
// 功能名：展示原始资料。适用条件：本轮返回的定位符。子功能：原文、原话、版本与核验依据分开。不适用条件：执行原文或自动采信。
async function detail(ref, original=false) {
  const target=$('detail');
  target.replaceChildren();
  $('history').replaceChildren();
  const request=source==='personal' ? {ref,importance:true} : original ? {ref,original} : {ref};
  const {item,material,importance,allowed=[]}=await call('get',request);
  badge(target,item);
  add(target,'h3',item.title || '旧库原件');
  if(importance) {
    const grade=['未定','常规','有用','重要','关键'][importance.priority];
    add(target,'small','事项重要度 · '+grade+'（仅供调度，可信状态另见上方）');
  }
  add(target,'pre',item.content);
  if (item.utterance!=null) {
    add(target,'strong','原话');
    add(target,'pre',item.utterance);
  }
  const meta=document.createElement('details');
  add(meta,'summary','查看记录编号、版本与来源');
  for (const [k,label] of Object.entries({id:'记录',version:'版本',revision:'提交序号',source:'来源',origin:'类型',
    event:'所属事项',kind:'种类',scope:'范围',time:'发生',occurred_on:'发生日',known:'获知',known_at:'记录于',
    until:'有效至',due:'到期',operator:'操作者',purpose:'用途',reason:'重开原因',old_id:'旧编号'}))
    if(item[k]!=null && !(k==='version' && item.id===item.version)) {
      let value=item[k];
      if(k==='origin') value=nameOf(value);
      if(k==='kind') value=kinds[value]||value;
      if(k==='scope') value=scopeOf(value);
      if(['time','known','known_at','until','due'].includes(k)) value=timeOf(value);
      add(['id','version','source','revision'].includes(k)?meta:target,'small',label+'　'+value);
    }
  if(item.classification) add(target,'small','任务与密级　'+item.classification.task+' · '+item.classification.level);
  if(item.attribution==='unknown') add(target,'em','旧件归属未明','caution');
  if(item.legacy_session_incomplete || item.legacy?.history_gaps?.length) add(target,'em','旧来源有缺口','caution');
  if(item.retention) add(target,'small','原件保护　'+item.retention);
  if(item.complete===false) add(target,'small','必要条件尚不完整');
  if(item.tags?.length) add(target,'small','标签　'+item.tags.join(' · '));
  if(item.objections?.length) add(target,'small','反证　'+item.objections.map(x=>x||'不可见').join(' · '));
  for (const p of item.paths||[]) add(target,'small','依据　'+nameOf(p.state)+' · '+p.refs.map(x=>x||'缺失').join(' + '));
  if(item.review) add(target,'small','核验依据　'+item.review.basis+' · '+item.review.evidence);
  if(source!=='ai' && item.origin==='legacy' && item.current) button(target,'查旧库原件',()=>detail(ref,true));
  const {original:bytes,version:v,evidence}=material;
  if(v.previous) add(meta,'small','前一版本　'+v.previous);
  if(evidence.reviewed_version) add(meta,'small','核准所依据的版本　'+evidence.reviewed_version);
  if(v.precision==='datetime') add(meta,'small','原记录发生时间　'+v.occurred);
  const label=bytes.form==='legacy_file'?'旧文件（含原始编码标记）':'正文（UTF-8）';
  add(meta,'small',label+' · '+bytes.size+' 字节 · SHA-256 '+bytes.sha256);
  add(meta,'small','摘要用于核对字节是否一致。能否采信，请查看本版依据和审阅状态。');
  target.append(meta);
  for(const action of allowed) button(target,nameOf(action),()=>compose(action,ref,item));
  if(original) button(target,'返回受管记录',()=>detail(ref));
  button(target,source==='personal'?'查看订正与变化链':'查看版本历史',()=>versions(ref));
  if(innerWidth<760) target.scrollIntoView({block:'start'});
}
// 功能名：翻阅修订。适用条件：持有本轮引用。子功能：分别处理定位符和偏移量。不适用条件：跨库查历史。
async function versions(ref, extra={}) {
  const box=$('history');
  if(!Object.keys(extra).length) box.replaceChildren();
  const data=await call('history',{ref,...extra});
  for(const v of data.versions) {
    const row=button(box,'',()=>detail(v.ref));
    row.className='row';
    add(row,'strong',v.title || nameOf(v.action));
    const short=v.version.length>18 ? v.version.slice(0,10)+'…' : v.version;
    add(row,'small',timeOf(v.at||v.known_at)+' · '+short).title=v.version;
    badge(row,v);
  }
  if(data.truncated) {
    const more=button(box,'更早版本',async()=>{
      more.remove();
      await versions(ref,source==='personal'?{offset:(extra.offset||0)+12}:{before:data.versions.at(-1).version});
    });
  }
}
// 功能名：执行选库检索。适用条件：查询条件已确认。子功能：显示缺口与可读结果。不适用条件：未命中时跨库重试。
async function search(offset=0) {
  empty();
  status('正在核对原件和权限…');
  const data=await call('search',offset?{...query,offset}:query);
  const gaps=[];
  if(data.ambiguous) gaps.push('对象有歧义，请补充线索');
  if(data.omitted || data.review_limited || data.review_outside || data.failed?.length) gaps.push('材料未全部交付，请缩小范围');
  if(data.disputed) gaps.push('存在冲突，需核对双方依据');
  if(data.legacy_index) gaps.push('旧件索引待重建');
  if(data.truncated) gaps.push('还有下一页');
  status(['本页 '+data.hits.length+' 条',...gaps].join('　·　'),gaps.length>0);
  if(!data.hits.length) add($('hits'),'p',gaps.length?'本次未能交付材料':'当前可读范围内没有匹配项','empty');
  for(const hit of data.hits) {
    const row=button($('hits'),'',async()=>{
      document.querySelectorAll('#hits .current').forEach(el=>el.classList.remove('current'));
      row.classList.add('current');
      await detail(hit.ref);
    });
    row.className='row';
    add(row,'strong',hit.title);
    add(row,'small',[nameOf(hit.part),scopeOf(hit.scope),timeOf(hit.known_at)].filter(Boolean).join(' · '));
    badge(row,hit);
    if(hit.excerpt) add(row,'small',hit.excerpt);
  }
  if(offset) button($('pages'),'上一页',()=>search(offset-12));
  if(data.truncated) button($('pages'),'下一页',()=>search(offset+12));
}
$('aiChoice').onchange=()=>run(()=>choose('ai',$('aiChoice').value));
for(const k of ['personal','managed','ai']) $(k).onclick=()=>run(()=>choose(k));
document.querySelector('form').addEventListener('input',()=>{
  if(query) { query=null; empty(); status('条件已变化，请重新查找。'); }
});
document.querySelector('form').onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
    if(!ticket) {status('请先重新选择记忆库。',true);return;}
    query={query:$('query').value};
    for(const k of source==='personal'?['at','known']:['scope','verification']) if($(k).value) query[k]=$(k).value;
    if(source==='personal') {
      query.history=$('past').checked;
      const filters={},include={};
      for(const k of ['person','purpose']) if($(k).value.trim()) include[k]=[$(k).value.trim()];
      for(const k of ['since','through']) if($(k).value) filters[k]=$(k).value;
      if(Object.keys(include).length) filters.include=include;
      if(Object.keys(filters).length) query.filters=filters;
    }
    await search();
  });
};
let rights={}, lastProposal;
const effects={personal_entry:'仅记入个人库，条件尚不完整，不视为已核验。',unverified:'保存后为未核验，仅供查证。原核准不沿用。',verified:'核准只针对下方版本。后续订正需重新核验。'};
// 功能名：清空审批窗口。适用条件：退出、拒绝或切库。子功能：移除输入和原文。不适用条件：撤销提交。
function dismiss() {
  $('editor').close();
  $('editor').replaceChildren();
}
// 功能名：打开独立步骤。适用条件：持有人编辑模式。子功能：标明库、步骤和主体。不适用条件：切换身份。
function step(title, caption) {
  const box=$('editor');
  box.replaceChildren();
  add(box,'small',(source==='personal'?'个人库':'受管库')+'　/　'+caption,'crumb');
  add(box,'h2',title).id='stepTitle';
  if(!box.open) box.showModal();
  box.scrollTop=0;
  return box;
}
// 功能名：填写变更。适用条件：窗口允许的动作。子功能：区分个人事件、受管范围和复核材料。不适用条件：直接提交。
function compose(action, ref, item) {
  const box=step(nameOf(action)+'记忆','1 填写　·　2 核对　·　3 回执');
  const edit=action==='edit', personal=source==='personal';
  const fields={};
  // 功能名：添加必填项。适用条件：固定字段。子功能：限制长度并关联标签。不适用条件：替代后端检查。
  function field(key, label, max, options) {
    const wrap=add(box,'label',label);
    const el=add(wrap,options?'select':max>512?'textarea':'input','');
    if(options) for(const k of options) el.add(new Option(key==='scope'?scopeOf(k):nameOf(k),k));
    else {
      el.maxLength=max;
      el.autocomplete='off';
      if(edit) el.value=item[key];
    }
    el.id='entry-'+key;
    el.required=true;
    fields[key]=el;
  }
  if(action==='add') {
    if(personal) field('event','所属事件',96);
    else field('scope','写入范围',0,Object.keys(rights).filter(s=>rights[s].includes('write')));
    field('part','分类',0,['diary','library','contacts']);
  } else add(box,'p',item.title+' · '+(personal?item.event:scopeOf(item.scope)));
  if(action==='add'||edit) {
    field('title','标题',96);
    field('content','正文',16000);
    add(box,'small',personal?'作为本人自述记账。订正保留原事件和发生时间。':'保存后仍需单独核验。');
  } else {
    add(box,'pre',item.content);
    field('basis',action==='verify'?'核验依据':'重开原因',1024);
    if(action==='verify') field('evidence','独立证据出处',512);
  }
  const bar=add(box,'div','','bar');
  const warning=add(box,'p','','error');
  button(bar,'取消',dismiss);
  button(bar,'预览差异',async()=>{
    const args=ref?{action,ref}:{action};
    for(const [k,el] of Object.entries(fields)) {
      el.disabled=false;
      if(!el.reportValidity()||!el.value.trim()) {el.focus();return;}
      args[k]=edit && el.value===item[k].replace(/\r\n?/g,'\n') ? item[k] : el.value;
      el.disabled=true;
    }
    if(edit && args.title===item.title && args.content===item.content) {
      warning.textContent='请修改标题或正文后再预览。';
      return;
    }
    preview(await call('propose',args));
  }).className='primary';
}
// 功能名：核对冻结版本。适用条件：服务端返回完整候选。子功能：并列前后内容与核验后果。不适用条件：修改待批正文。
function preview(d) {
  const box=step('核对'+nameOf(d.action)+'内容','1 填写　·　2 核对　·　3 回执');
  add(box,'p',[scopeOf(d.scope),nameOf(d.part),d.event].filter(Boolean).join('　·　'));
  add(box,'p',effects[d.effect],'notice');
  const pair=add(box,'div','','pair');
  if(d.before) {
    const old=add(pair,'section','');
    add(old,'small','当前版本　'+nameOf(d.before.verification||''));
    add(old,'strong',d.before.title);
    add(old,'pre',d.before.content);
    add(old,'small','版本 '+d.before.version);
  }
  const next=add(pair,'section','');
  if(d.after.content) {
    add(next,'small','待保存');
    add(next,'strong',d.after.title);
    add(next,'pre',d.after.content);
  } else {
    add(next,'small',d.action==='verify'?'核验依据':'重开原因');
    add(next,'pre',d.after.basis);
    if(d.after.evidence) add(next,'p','出处　'+d.after.evidence);
  }
  add(box,'small','仅本次预览有效。五分钟内确认，驳回不会写入。');
  const bar=add(box,'div','','bar');
  for(const choice of ['reject','approve']) {
    const b=button(bar,choice==='reject'?'驳回':'确认'+nameOf(d.action),async()=>{
      const data=await call('decide',{proposal:d.proposal,decision:choice});
      empty();
      query=null;
      lastProposal=d.proposal;
      $('receipt').hidden=false;
      showReceipt(data.receipt);
    });
    if(choice==='approve') b.className='primary';
  }
}
// 功能名：展示本次裁定。适用条件：当前窗口的最近回执。子功能：区分记账与核准。不适用条件：代替重新读取。
function showReceipt(r) {
  const ok=r.decision==='approve';
  const title=ok?nameOf(r.action)+'已完成':'已驳回，未写入';
  const box=step(title,'3 操作回执');
  status(title+'。需要查看当前状态时请重新查找。');
  if(ok) {
    add(box,'p',effects[r.committed_state],'notice');
    add(box,'small','记录　'+r.id);
    add(box,'small','版本　'+r.version);
  }
  add(box,'small','提案　'+r.proposal);
  add(box,'small','在当前窗口保留最近一张回执，切换记忆库后清空。');
  button(add(box,'div','','bar'),'完成',dismiss).className='primary';
}
$('editor').oncancel=e=>{
  if(busy||$('editor').querySelector('.pair')) e.preventDefault();
  else dismiss();
};
$('create').onclick=()=>run(()=>compose('add'));
$('receipt').onclick=()=>run(async()=>showReceipt((await call('receipt',{proposal:lastProposal})).receipt));
window.addEventListener('pagehide',()=>lock('页面已离开，请重新启动。'));
if(/^[a-f0-9]{64}$/.test(secret)) {
  run(()=>choose('personal'));
  let watching=false;
  setInterval(async()=>{
    if(!ticket || closed || busy || watching) return;
    const previous=ticket;
    watching=true;
    try { await call('watch'); }
    catch(e) {
      if(previous===ticket) lock('授权已失效或版本已变化，请重新打开本机查阅页。');
    } finally { watching=false; }
  },3000);
} else lock('请从本机终端提供的完整地址进入。');
