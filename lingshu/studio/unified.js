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
  empty();
  $('scope').replaceChildren();
  $('identity').replaceChildren();
  document.querySelector('form').reset();
  query = ticket = null;
}
// 功能名：停用查阅。适用条件：身份失效或离开。子功能：清屏并停用控件。不适用条件：收回已复制文字。
function lock(text) {
  clearPage();
  status(text, true);
  closed = true;
  document.querySelectorAll('button,input,select').forEach(el => el.disabled=true);
}
// 功能名：串行查阅。适用条件：同一窗口。子功能：失效立即清屏，禁止把旧响应画到新窗口。不适用条件：重试写入。
async function run(fn) {
  if (busy || closed) return;
  busy = true;
  document.querySelectorAll('button,input,select').forEach(el=>el.disabled=true);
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
    if (!closed) document.querySelectorAll('button,input,select').forEach(el=>el.disabled=false);
    busy = false;
  }
}
// 功能名：请求本机服务。适用条件：持有临时入口凭据。子功能：校验返回来源。不适用条件：自动重试。
async function call(op, params={}) {
  const response = await fetch('/api', {method:'POST',headers:{'Content-Type':'application/json','X-Lingshu':secret},
    body: JSON.stringify(op==='open' ? {op,source} : {op,source,ticket,params})});
  const data = await response.json();
  if (closed || !response.ok || data.source!==source) throw new Error(data.error || 'session');
  return data;
}
// 功能名：选择当前库。适用条件：已绑定双库。子功能：申请新票并展示范围。不适用条件：替换账户。
async function choose(which) {
  clearPage();
  source=which;
  const personal = which==='personal';
  $('pFilters').hidden=!personal;
  $('mFilters').hidden=personal;
  for (const k of ['personal','managed']) $(k).setAttribute('aria-pressed',String(k===source));
  const info=await call('open');
  ticket=info.ticket;
  $('identity').textContent='持有人 '+info.operator+'　·　主体 '+info.subject+'　·　会话 '+info.session+
    (personal ? '　·　项目 '+info.project : '　·　账户 '+info.account);
  $('scope').add(new Option('全部已授权范围',''));
  for (const scope of info.scopes) $('scope').add(new Option(scopeOf(scope),scope));
  status(personal ? '按生效和获知时间查阅，留空表示现在。依据状态与受管核准分别显示。'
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
  const {item,material}=await call('get', original ? {ref,original} : {ref});
  badge(target,item);
  add(target,'h3',item.title || '旧库原件');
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
  if(item.origin==='legacy' && item.current) button(target,'查旧库原件',()=>detail(ref,true));
  const {original:bytes,version:v,evidence}=material;
  if(v.previous) add(meta,'small','前一版本　'+v.previous);
  if(evidence.reviewed_version) add(meta,'small','核准所依据的版本　'+evidence.reviewed_version);
  if(v.precision==='datetime') add(meta,'small','原记录发生时间　'+v.occurred);
  const label=bytes.form==='legacy_file'?'旧文件（含原始编码标记）':'正文（UTF-8）';
  add(meta,'small',label+' · '+bytes.size+' 字节 · SHA-256 '+bytes.sha256);
  add(meta,'small','摘要用于核对字节是否一致。能否采信，请查看本版依据和审阅状态。');
  target.append(meta);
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
for(const k of ['personal','managed']) $(k).onclick=()=>run(()=>choose(k));
document.querySelector('form').addEventListener('input',()=>{
  if(query) { query=null; empty(); status('条件已变化，请重新查找。'); }
});
document.querySelector('form').onsubmit=e=>{
  e.preventDefault();
  run(async()=>{
    if(!ticket) {status('请先重新选择记忆库。',true);return;}
    query={query:$('query').value};
    for(const k of source==='personal'?['at','known']:['scope','verification']) if($(k).value) query[k]=$(k).value;
    if(source==='personal') query.history=$('past').checked;
    await search();
  });
};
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
