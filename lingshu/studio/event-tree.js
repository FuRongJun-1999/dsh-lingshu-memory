import { esc as h, icon as i } from './icons.js';

const groups = {
  transport: ['出行安排', 'map'],
  tickets: ['票务', 'paper'],
  company: ['随行选择', 'contacts'],
};
const labels = { ride:'拼车', fare:'车费', order:'购票进度', price:'票价', offer:'请客意愿', bring:'是否带上' };
const effects = { conflict:'说法冲突', recheck:'改期前的说法，需重查', paused:'原安排暂停', check_refund:'需核对是否退票' };
/** 功能名：说明变化对分支的影响。适用条件：已知字段及变化类别。
 * 子功能：暂停时保留票价的历史含义，其他情况按影响翻译。不适用条件：不把过往报价当成现价。 */
const effect = f => f.field==='price'&&f.impact==='paused'?'保留原报价供查证':effects[f.impact];
const method = { owner:'已确认归属', anchor:'约定原话', named:'明确提到活动', pending:'归属待核' };
const stages = { planned:'原计划', rescheduled:'已提到改期', cancelled:'已提到取消' };
const verbs = {add:'确认并登记日历', change:'确认更新日历', close:'确认结案'};
const kind = {message:'消息',event:'事件',promise:'承诺',agreement:'约定',goal:'目标',claim:'陈述'};
const relations = { contains:'包含', requires:'需要', related:'相关', exclude:'排除' };
const incoming = { contains:'属于', requires:'被需要', related:'相关' };
const phases = {start:'载入出行示例', change:'模拟改期', cancel:'模拟取消'};
const registration = {
  pending: '核对会合时间与原话，确认后才会修改日历。',
  current: '日历已登记，当前时间与依据一致。',
  closed: '日历已经结案。票务和拼车仍按各自的原话核对。',
  unavailable: '日历部件未启用，仅核对原话。',
  unbound: '没有可直接更新的日历记录。请核对原有登记。',
};
const errors = {
  event_duplicate:'这两个版本之间已有关系，请先解除原登记。', event_cycle:'会形成循环，请核对上下级与前提。',
  event_parent:'这个子项已经有上级。可以用相关关系连接另一项。', event_version:'登记已变化，请刷新。',
  event_endpoint:'原件当前不可用，请重新选择。', event_capacity:'同一事项最多登记 128 条关系。',
  proposal:'候选已经变化，请重新核对。', event_target:'这份约定已不可用，请重新选择。',
};
const gaps = {
  unknown:'起点不可用，或约定时间已过。', limit:'超出扫描或引用范围，请缩小事项。',
  budget:'这份材料超过了整包预算，请按问题查找。', no_route:'没有匹配的分支。可问“怎么去”“票价”或“带谁”。',
  record:'这里显示已登记的关系。选择有日期的日记消息可重建约定。',
  incomplete:'原话还不足以确定活动与时间。可以先登记关系。', ambiguous:'时间、对象或变更有歧义。请核对原件。',
};
/** 功能名：标出约定时间。适用条件：已取得本地日期时间文本。子功能：组合月份、日期及时分，空值留空。不适用条件：不自行推算日期。 */
const when = (s) => s ? s.slice(5,10).replace('-','月')+'日 '+s.slice(11,16) : '';
/** 功能名：生成事件操作控件。适用条件：已知事件动作与可选编号。子功能：转义参数和标签，标记后续委派目标。不适用条件：不直接提交操作。 */
const cmd = (action, label, css = '', id = '') =>
  `<button type="button" class="btn ${css}" data-ev="${action}" data-key="${h(id)}">${h(label)}</button>`;
/** 功能名：生成事件选择项。适用条件：候选有稳定编号。子功能：绑定编号并标示当前选择。不适用条件：不按显示名合并。 */
const option = (k,v,selected) => `<option value="${h(k)}" ${k===selected?'selected':''}>${h(v)}</option>`;
/** 功能名：显示分支值。适用条件：已知提取状态和字段。子功能：区分未知、争议及同行取舍，保留已提取值。不适用条件：不消解冲突。 */
const present = f => f.status==='unknown'?'未提取到':f.status==='conflict'?'需要核对':
  f.field==='bring'?(f.status==='leave'?'不带':'带上')+' '+f.value:f.value;

// 功能名：定位问题最直接涉及的原话。
// 适用条件：所选分支已由持有人入口核验。
// 子功能：优先显示票价、请客、车费或随行对应的证据。
// 不适用条件：不重新检索，不推断未返回的内容。
function focusField(query, branches) {
  const match = {price:/票价|多少钱|多少元|多少块/, offer:/谁请|请客/, fare:/车费|路费/,
    order:/买票|退票|票买|购票/, bring:/带|随行|同行/, ride:/拼车|顺风车/};
  const found = branches.flatMap(b=>b.items).findIndex(f=>match[f.field]?.test(query));
  return String(Math.max(found,0));
}

// 功能名：列出可见事项和确切版本。
// 适用条件：本次工作台已提供当前元数据。
// 子功能：允许从日记进入，保留同名条目的日期和编号以便复核。
// 不适用条件：不使用消息标题推断其所属活动或授权。
function picker(c, rows, selected) {
  const events=[...new Set(rows.map(r=>r.event))].sort((a,b)=>a.localeCompare(b,'zh'));
  const options=selected.map(r=>option(r.id,`${when(r.time)} · ${c.caption(r.id)}`,c.state.anchor)).join('');
  return `<div class="ev-choose"><label>事项<select id="ev-matter">${option('','选择事项',c.state.event)}
    ${events.map(v=>option(v,v,c.state.event)).join('')}</select></label>
    <label>起点原件<select id="ev-anchor" ${selected.length?'':'disabled'}>${option('','选择一条有日期的消息或任务',c.state.anchor)}${options}</select></label>
    <form id="ev-ask"><label>按问题查找<input name="question" value="${h(c.state.query)}" maxlength="256" placeholder="例如，门票买了吗？" ${c.state.anchor?'':'disabled'}></label>
    <button aria-label="查找相关分支" class="btn" ${c.state.anchor?'':'disabled'}>${i('search',16)}</button>
    ${c.state.query?cmd('all','全图'):''}</form></div>`;
}

// 功能名：以主约定和独立分支展示当前读数。
// 适用条件：本轮已得到一个完整的事件图或按问题取得的分支。
// 子功能：时间只标会合，区分条件缺口、已知说法和后续复查，状态同时用文字与颜色表达。
// 不适用条件：不推断未买票、未付款或实际同行。
function branches(c, tree) {
  const a=tree.appointment;
  const facts = tree.branches.flatMap(b=>b.items);
  const title = a.activity || tree.root?.title || c.caption(c.state.anchor);
  const scene = a.due ? [when(a.due)+' 碰面', a.place, a.person && '同伴称呼 '+a.person].filter(Boolean).join(' · ') :
    a.state==='cancelled'?'原碰面时间已停用':c.state.query?'已按问题选材':gaps[a.status];
  const root=`<button type="button" data-ev="show" data-key="root" class="ev-core" aria-pressed="${c.state.field==='root'}">
      <span>${i('events',17)} ${h(stages[a.state]||'原件关系')}</span><strong>${h(title)}</strong><small>${h(scene)}</small>
    </button>`;
  if(!tree.branches.length) return root;
  let index=0;
  const cards=tree.branches.map(b=>`<section class="ev-arm" data-group="${b.group}">
    <h3>${i(groups[b.group][1],18)}${groups[b.group][0]}</h3>
    ${b.items.map(f=>{
      const num=String(index++);
      return `<button type="button" class="ev-field" data-ev="show" data-key="${num}" data-state="${h(f.status)}"
       aria-pressed="${c.state.field===num}" aria-controls="ev-evidence">
       <span>${labels[f.field]}${i('right',13)}</span><b>${h(present(f))}</b>
       ${effect(f)?`<em>${h(effect(f))}</em>`:''}</button>`;
    }).join('')}</section>`).join('');
  const known=facts.filter(f=>f.history.length).length;
  return `<div class="ev-note">${i('link',15)}${known} 项有原话 · 各自核对状态</div>${root}
    <div class="ev-arms ev-count-${tree.branches.length}">${cards}</div>`;
}

// 功能名：保留问题内的原件回查入口。
// 适用条件：当前字段或待核线索引用一个可见版本。
// 子功能：全图显示题名，按问题查找时只显示打开原件的动作。
// 不适用条件：不把跨分支标题混入问题结果，打开原件仍回到工作台核对。
function original(c,id,caption='查看原件') {
  return c.state.query ? `<button class="jump" data-action="detail" data-id="${h(id)}">${i('link',14)}${h(caption)}</button>` : c.jump(id);
}

// 功能名：展示尚未确定归属的消息。
// 适用条件：一条原话紧跟有据的约定，且有同伴称呼线索。
// 子功能：允许整条归属、排除或保留待核，按问题查看时先回到完整原话。
// 不适用条件：不得据邻近关系认定事实，不代替日历确认。
function pending(c, batches) {
  return batches.map(lines=>{
    const {id, via}=lines[0];
    const text=[...new Set(lines.map(r=>r.quote))].join(' … ');
    return `<section class="ev-pending"><p><b>${i('link',16)} 归属待核</b> 同伴称呼相同，紧跟在 ${original(c,via,'前一句')} 之后</p>
      <blockquote>${h(text)}</blockquote>
      <div class="cluster">${original(c,id)}${c.state.query?cmd('all','查看完整关系'):
        cmd('contains','归入这件事','',id)+cmd('exclude','排除这条','subtle',id)}</div></section>`;
  }).join('');
}

// 功能名：按选中字段追溯来源。
// 适用条件：只显示服务器在本问题中交付的材料。
// 子功能：保留原话、发生时间、当前依据、变更前的历史和当次确认入口。
// 不适用条件：不能从独立分支确认主约定，也不根据称呼认证身份。
function evidence(c, tree) {
  const a=tree.appointment;
  const f=tree.branches.flatMap(b=>b.items)[Number(c.state.field)];
  /** 功能名：显示发言时刻。适用条件：证据给出时间戳。子功能：按上海时区显示月日时分。不适用条件：不代表约定生效时间。 */
  const phone = (stamp)=>new Date(stamp).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false});
  const rows=f?f.history:(a.timeline||[]);
  const hint=f?(effect(f)||'按发言时刻排列，仅代表记录中的说法。'):
    c.state.query?'只展示命中分支的原话。回到全图可核对主约定。':
    registration[a.registration]||'选择原件可查看详情。';
  const body=rows.map(r=>{
    const current=f?f.sources.includes(r.id):Object.values(a.sources).some(refs=>refs.includes(r.id));
    return `<li class="${current?'ev-direct':''}">
      <small>${h(phone(r.at||r.occurred))} · ${h(f?method[r.method]:r.change==='cancel'?'取消原话':r.change==='shift'?'改期原话':'本人原话')}</small>
      <p>${h(f?r.quote:r.body)}</p><div class="cluster">${original(c,r.id)}
      ${current?'<span class="ev-mark">当前依据</span>':''}</div>
      <small>第 ${h(r.revision)} 批 · ${h(phone(r.known||r.learned))} 获知</small></li>`;
  }).join('');
  const write=(!f&&!c.state.query&&a.operation) ? `<div class="ev-review">${cmd('confirm',verbs[a.operation],'primary')}
  <small>只处理主约定。请客不代表已付款。</small></div>` : '';
  return `<div class="spread"><h2>${f?h(labels[f.field]):'原话时间线'}</h2>${f?cmd('show','主约定','subtle','root'):''}</div>
    <p class="ev-caption">${h(hint)}</p>
    ${body?`<ol>${body}</ol>`:`<p class="ev-none">${f?'尚无匹配原话，未作判断。':c.jump(c.state.anchor)}</p>`}
    ${write}`;
}


// 功能名：绘制已登记的层次路径。
// 适用条件：当前是完整视图，且至少有一条可管理的关系。
// 子功能：按来源连接下级、前提或相关项。相同子树只画一次，较深时允许换起点继续看。
// 不适用条件：不可越过不可读端点，相关和反向关系不传递，不据此推断因果或完成。
function paths(c, tree) {
  if (!tree.links?.length) return '';
  const next = new Map(), expanded = new Set();
  for (const edge of tree.links) {
    if(!next.has(edge.source)) next.set(edge.source, []);
    next.get(edge.source).push(edge);
  }
  // 功能名：从指定原件绘制一层。
  // 适用条件：原件与当前树在同一授权视图内。
  // 子功能：区分上级与子项，按最短路径展开，保留其他入边。
  // 不适用条件：不从展示名称猜测两条记录是否相同。
  function layer(id,depth) {
    if(expanded.has(id) || !next.has(id)) return '';
    const edges=next.get(id).filter(e=>e.depth===depth);
    if(!edges.length) return '';
    expanded.add(id);
    return `<ul class="ev-path">${edges.map(edge=>{
      const {target,relation}=edge;
      const follow=target&&!edge.incoming&&['contains','requires'].includes(relation);
      const title=target?c.caption(target):'原件已变化或不可用';
      const more=follow&&depth>=4&&next.has(target);
      const caption=(edge.incoming?incoming:relations)[relation];
      return `<li data-relation="${h(relation)}"><div>
          <span>${h(caption)}</span>${target?cmd('open',title+(more?' · 继续展开':''),'subtle',target):`<em>${h(title)}</em>`}
        </div>${follow&&depth<4?layer(target,depth+1):''}</li>`;
    }).join('')}</ul>`;
  }
  const count=tree.links.filter(edge=>edge.state==='missing').length;
  const label=count?` · ${count} 项待重选`:'';
  return `<details class="ev-paths" ${tree.branches.length?'':'open'}>
    <summary>登记路径 · ${tree.links.length} 条${label}</summary>
    <p>选择节点可从它继续查看。前提仍需单独验收。</p>
    <div class="ev-start">${h(tree.appointment.activity||tree.root.title)}</div>
    ${layer(tree.root.id,1)}</details>`;
}

// 功能名：按层列出持有人登记的关系。
// 适用条件：当前原件可读且查看的是全图。
// 子功能：展示上级和前提，允许跳到下一层或单独解除关系，失效端点隐藏原名。
// 不适用条件：前提条目可读不代表任务已经验收。
function registered(c,tree,selected) {
  const links=tree.links;
  const options=selected.filter(r=>r.id!==c.state.anchor).map(r=>
    option(r.id,`${kind[r.kind]} · ${c.caption(r.id)}`,'')).join('');
  return `<section class="ev-links"><div class="spread"><h2>已登记的关系 <small>${links.length}</small></h2>
      <span class="ev-caption">可读只说明能找到原件</span></div>
    ${links.map(link=>{
      const role=(link.incoming?incoming:relations)[link.relation];
      const subject=link.source===c.state.anchor?'当前起点':c.caption(link.source);
      return `<div class="ev-edge"><span>${link.incoming?'上级或相关':`第 ${link.depth} 层`}</span>
        <span>${h(subject)}</span><b>${h(role)} ${i('right',12)}</b>
        <div>${link.target?c.jump(link.target):'<em>原件已变化或暂不可用</em>'}</div>
        <div class="cluster">${link.target?cmd('open','展开','subtle',link.target):''}
        ${cmd('remove','解除','subtle',link.id)}</div></div>`;
    }).join('')}
    <form id="ev-link">
      <label>当前起点<select name="relation">${Object.entries(relations).map(([k,v])=>option(k,v,'contains')).join('')}</select></label>
      <label>同事项原件<select name="target" required>${option('','选择另一条记录','')}${options}</select></label>
      <button class="btn" ${options?'':'disabled'}>${i('plus',15)}登记关系</button></form>
    <p class="ev-caption">“包含”可把这条原话归入当前出行分支。“需要”标明前提，“相关”只连一层，“排除”只阻止原话参与分支判断。更换关系可在这里重新选择同一目标。</p>
  </section>`;
}

// 功能名：把原件关系挂接到本机工作台。
// 适用条件：当前持有人已选择日记部件，工作台处于当前视图。
// 子功能：按需查证、装入示例、预览关系、核对待定消息，变更绑定头摘要和会话配置。
// 不适用条件：页面切换后不再展示旧答复，不允许在历史视图或正式空间写入示例。
export async function mountEvents(c) {
  const st=c.state;
  const rows=c.records.filter(r=>r.readable&&r.state==='live'&&!r.archived&&r.complete&&
    (r.kind!=='message'||(r.role==='normal'&&r.origin==='stated'))&&
    ({diary:['message','event'],contacts:['promise','agreement'],library:['goal','claim']})[r.part]?.includes(r.kind));
  if (!rows.some(r=>r.id===st.anchor&&r.event===st.event)) st.anchor='';
  if (!rows.some(r=>r.event===st.event)) st.event='';
  st.field ||= 'root';
  const selected=rows.filter(r=>r.event===st.event);
  const action=c.phase?cmd('example',phases[c.phase],c.phase==='start'?'primary':''):'';
  c.main.innerHTML=c.heading('事件关系','从一条原话出发，分别核对相关安排。',action)+
    `<div id="ev-view">${picker(c,rows,selected)}<div id="ev-content" aria-live="polite"></div></div>`;
  const area=c.main.querySelector('#ev-content');
  const anchor=st.anchor, event=st.event;
  const root={event,message_id:anchor};
  let tree=null, busy=false;
  // 功能名：切换原件。
  // 适用条件：版本仍在列表。
  // 子功能：重置问题和字段。
  // 不适用条件：不更改登记。
  function select(id) {
    st.anchor=id; st.query=''; st.field='root'; st.large=false; c.redraw();
  }
  // 功能名：提交一个已点选动作。
  // 适用条件：页面仍有效。
  // 子功能：防止连击并按回执刷新。
  // 不适用条件：不自动重试。
  async function save(input) {
    if (busy||!c.active()) return;
    busy=true;
    const token=crypto.randomUUID();
    try {
      if(input==='example') {
        await c.example(c.phase,token);
        st.event='周末看展'; st.anchor='outing-meet';
      } else {
        await c.request({...input,token});
      }
      if(!c.active()) return;
      st.query='';st.field='root';st.large=false;
      await c.load();
      c.notice(input==='example'?'已载入本次练习的合成消息':'已按本次选择更新');
    } catch(error) {
      if(c.active()){
        if(Object.hasOwn(errors,error.code)) error.message=errors[error.code];
        c.fail(error);
      }
    } finally {busy=false;}
  }
  // 功能名：登记原件之间的关系。
  // 适用条件：持有人选择类型和目标。
  // 子功能：复用关系写入口。
  // 不适用条件：不代替任务验收。
  const link=(relation,target,previous=null)=>save({action:'save_event_link',event,source:anchor,target,relation,previous});
  // 功能名：定位某个字段的依据。
  // 适用条件：同一快照。
  // 子功能：同步选中状态和证据栏。
  // 不适用条件：不发起新检索。
  function show(field) {
    st.field=field;
    area.querySelectorAll('[data-ev="show"][aria-pressed]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.key===field)));
    const el=area.querySelector('#ev-evidence');
    el.innerHTML=evidence(c,tree);
    if(window.innerWidth<850) el.scrollIntoView({block:'nearest'});
  }
  c.main.querySelector('#ev-matter').onchange=e=>{st.event=e.target.value; select('');};
  c.main.querySelector('#ev-anchor').onchange=e=>select(e.target.value);
  const clear=c.main.querySelector('#ev-ask [data-ev="all"]');
  if(clear) clear.onclick=()=>select(anchor);
  c.main.querySelector('#ev-ask').onsubmit=e=>{
    e.preventDefault(); st.large=false; st.query=e.target.elements.question.value.trim(); st.field='root'; c.redraw();
  };
  const example=c.main.querySelector('[data-ev="example"]');
  if (example) example.onclick=()=>save('example');
  area.onclick=e=>{
    const b=e.target.closest('button[data-ev]');
    if(!b||!c.active()||busy) return;
    const {ev,key}=b.dataset;
    if(ev==='example') return save('example');
    if(ev==='open') return select(key);
    if(ev==='all') return select(anchor);
    if(ev==='larger') {st.large=true; return c.redraw();}
    if(ev==='show') return show(key);
    if(ev==='contains'||ev==='exclude') return link(ev,key);
    if(ev==='remove') {
      if(!b.dataset.armed) {
        b.dataset.armed='yes'; b.textContent='确认解除'; return;
      }
      return save({action:'remove_event_link',event,id:key});
    }
    if(ev==='confirm'){
      const a=tree.appointment;
      return save({action:'confirm_event',...root,replace_id:a.replace_id||null,
        max_bytes:262144,fingerprint:a.fingerprint});
    }
  };
  if(!anchor){
    area.innerHTML=c.empty('选择起点原件','先选事项，再选择日记消息、目标或约定。也可从原件详情直接进入。');
    return;
  }
  area.innerHTML='<p class="ev-none">正在核对当前可读的原件…</p>';
  tree=await c.request({action:'event_tree',...root,...(st.large?{max_bytes:262144}:{}),...(st.query?{question:st.query}:{})});
  if(!c.active()) return;
  if(tree.status!=='ok') {
    area.innerHTML=c.empty('暂时没有可展示的关系',gaps[tree.status]||'请重新核对起点原件。',(st.query?cmd('all','回到全图'):'')+(tree.status==='budget'&&!st.large?cmd('larger','本次改用 256 KiB 重查'):''));
    return;
  }
  if(st.query&&tree.branches[0]) st.field=focusField(st.query, tree.branches);
  area.innerHTML=`<div class="ev-board">
    <div class="ev-graph">${branches(c,tree)}${pending(c,tree.pending)}${paths(c,tree)}</div>
    <aside id="ev-evidence" aria-live="polite">${evidence(c,tree)}</aside>
    </div>${st.query?'':registered(c,tree,selected)}`;
  const form=area.querySelector('#ev-link');
  if(form) {
    const {target, relation}=form.elements;
    /** 功能名：查找原有事件关系。适用条件：已选起点与目标。
     * 子功能：在本图匹配同向的既有出边。不适用条件：不把反方向关系当作本次要修改的版本。 */
    const prior = () => tree.links.find(row=>!row.incoming&&row.source===anchor&&row.target===target.value);
    target.onchange=()=>{
      const row=prior();
      form.querySelector('button').textContent=row?'更新关系':'登记关系';
      if (row) relation.value=row.relation;
    };
    form.onsubmit=e=>{
      e.preventDefault();
      const row=prior();
      if(row&&row.relation===relation.value) return c.notice('关系未变化，请先选择新的关系类型。');
      link(relation.value,target.value,row?.id||null);
    };
  }
}

// 编译桌面版时共用同一份状态、分支、操作与拒绝原因。
export { groups, labels, effects, method, stages, verbs, relations, incoming, phases, registration, errors, gaps };
