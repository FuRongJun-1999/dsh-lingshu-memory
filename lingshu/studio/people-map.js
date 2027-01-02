import {esc as h} from './icons.js';
import {personCode} from './person-labels.js';

/** 功能名：计算直接邻居和最短路径。适用条件：当前筛选的关系。子功能：保留沿途的原始边。不适用条件：不补出新的关系。 */
function walk(links, start, finish, depth) {
  const near=new Map(), reached=new Map([[start,0]]), previous=new Map(), queue=[start];
  for(const edge of links) {
    for(const [a,b] of [[edge.left,edge.right],[edge.right,edge.left]]){
      if(!near.has(a))near.set(a,[]);
      near.get(a).push({b,edge});
    }
  }
  for(let i=0;i<queue.length;i++){
    const current=queue[i], level=reached.get(current);
    if(!finish&&level>=depth)continue;
    for(const {b,edge} of near.get(current)||[])if(!reached.has(b)){
      previous.set(b,{from:current,edge});
      reached.set(b,level+1);
      queue.push(b);
    }
  }
  if(!finish)return {nodes:reached, links:links.filter(e=>reached.has(e.left)&&reached.has(e.right))};
  if(!reached.has(finish))return {nodes:new Map([[start,0]]),links:[],missing:true};
  const found=[], nodes=new Map();
  for(let id=finish;id!==start;){
    nodes.set(id,reached.get(id));
    found.unshift(previous.get(id).edge);
    id=previous.get(id).from;
  }
  nodes.set(start,0);
  return {nodes,links:found};
}

/** 功能名：绘制当前视角。适用条件：有可查看的节点。子功能：分层布局与无障碍换中心。不适用条件：不从节点布局推断亲疏。 */
function diagram(nodes, links, labels, center) {
  if(!nodes.size)return '';
  const groups=new Map(), pos=new Map(), cards=[], edges=[];
  for(const [id,depth] of nodes){
    const column=center?depth:groups.size<3?groups.size:[...groups].sort((a,b)=>a[1].length-b[1].length)[0][0];
    if(!groups.has(column))groups.set(column,[]);
    groups.get(column).push(id);
  }
  const max=Math.max(...[...groups.values()].map(v=>v.length)), height=max*86+36, width=Math.max(groups.size*230,320);
  for(const [col,ids] of groups){
    ids.forEach((id,i)=>{
      const x=groups.size===1?width/2:115+col*230, y=(height-20)/(ids.length+1)*(i+1)+10;
      const name=labels.get(id), short=name.length>11?name.slice(0,10)+'…':name;
      pos.set(id,{x,y});
      cards.push(`<g data-cg-node="${h(id)}" tabindex="0" role="button" aria-label="以${h(name)}为中心" transform="translate(${x},${y})" class="${id===center?'cg-focus':''}">
        <title>${h(name)} · 点击切换中心</title><rect x="-77" y="-23" width="154" height="46" rx="13"/><text y="5">${h(short)}</text></g>`);
    });
  }
  for(const edge of links){
    const a=pos.get(edge.left),b=pos.get(edge.right);
    if(!a||!b)continue;
    const offset=a.x===b.x?120:0;
    const direction=edge.symmetric?'↔':a.x<b.x?'→':'←';
    if(nodes.size<=8&&edge.label.length<=8&&Math.abs(a.x-b.x)===230&&links.filter(e=>e.left===edge.left&&e.right===edge.right).length===1){
      edges.push(`<text x="${(a.x+b.x)/2}" y="${(a.y+b.y)/2-9}" class="cg-caption">${h(edge.label)} ${direction}</text>`);
    }
    edges.push(`<path d="M${a.x} ${a.y} C${(a.x+b.x)/2+offset} ${a.y} ${(a.x+b.x)/2+offset} ${b.y} ${b.x} ${b.y}"><title>${h(labels.get(edge.left))} · ${h(edge.label)} · ${h(labels.get(edge.right))}</title></path>`);
  }
  return `<div class="cg-frame" tabindex="0"><svg class="cg-svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="group" aria-label="人物关系，逐条方向与依据见下方">${edges.join('')}${cards.join('')}</svg></div>`;
}

/** 功能名：管理关系网。适用条件：持有人进入名录或个人页。子功能：切换中心、时间、路径、分组、经历和来源。不适用条件：不在浏览器追加或修改人物。 */
export function contactMap(panel,request,active,source,fail) {
  let model, labels=new Map(), depth=1, serial=0, limit=36;
  panel.innerHTML=`<div class="pc-toolbar"><h3>关系网</h3>
    <button class="btn" type="button" data-cg-overview>全部概览</button><button class="btn" type="button" data-action="view" data-id="network">核实关系与原始登记</button></div>
    <div class="cg-controls">
      <label>视图<select data-cg-mode><option value="map">关系图</option><option value="list">关系列表</option><option value="events">共同经历</option></select></label>
      <label>以谁为中心<select data-cg-center></select></label>
      <label>查到谁的路径<select data-cg-goal></select></label>
      <label>回到哪一天<input type="date" data-cg-at></label>
      <label>关系类型<select data-cg-type></select></label>
      <label>事项<select data-cg-matter></select></label>
      <label>地点<input type="search" placeholder="不限" data-cg-place></label>
      <label>分组<select data-cg-group><option value="label">按类型</option><option value="path">按事项</option><option value="time">按时间</option></select></label>
    </div>
    <div class="pc-toolbar"><button type="button" class="btn" data-cg-less>收起一层</button><span data-cg-depth></span><button class="btn" type="button" data-cg-more>展开一层</button>
      <label><input type="checkbox" data-cg-old> 包含已结束</label>
      <button class="btn" data-cg-reset>清除筛选</button>
    </div><div data-cg-body></div>`;
  /** 功能名：定位图控件。适用条件：当前组件。子功能：限定查找区域。不适用条件：不跨工作台。 */
  const el=k=>panel.querySelector('[data-cg-'+k+']');
  /** 功能名：保存选项。适用条件：收到新视图。子功能：刷新后只保留可见选择。不适用条件：不复用已失效编号。 */
  function options(key,pairs,title) {
    const pick=el(key), was=pick.value;
    pick.innerHTML=`<option value="">${h(title)}</option>`+[...pairs].map(([id,name])=>`<option value="${h(id)}">${h(name)}</option>`).join('');
    if([...pick.options].some(o=>o.value===was))pick.value=was;
  }
  /** 功能名：格式化路径节点。适用条件：查看关系。子功能：直接切换中心。不适用条件：不自动打开来源。 */
  function person(id) {
    return `<button type="button" class="btn" data-cg-node="${h(id)}">${h(labels.get(id))}</button>`;
  }
  /** 功能名：重绘关系。适用条件：现有筛选或名录变动。子功能：按实际时间和明确状态过滤。不适用条件：不使用记录时间冒充实际日期。 */
  function draw(){
    if(!model)return;
    const center=el('center').value, mode=el('mode').value, at=el('at').value, what=el('type').value;
    const events=mode==='events', matter=el('matter').value, place=el('place').value.trim().toLocaleLowerCase();
    const goal=events?'':el('goal').value;
    el('type').disabled=events;el('goal').disabled=!center||events;el('old').disabled=events;
    const expandable=center&&!events&&!goal;
    el('depth').textContent=expandable?`第 ${depth} 层内`:goal?'正在查看路径':events?'按共同经历查看':'选择中心可逐层查看';
    el('less').disabled=!expandable||depth<=1;
    el('more').disabled=!expandable||depth>=labels.size;
    /** 功能名：筛选时间地点。适用条件：当前材料。子功能：没有明确发生时间时标明登记时间。不适用条件：不估算模糊日期。 */
    const matches=r=>(!matter||r.path===matter)&&(!place||r.place.toLocaleLowerCase().includes(place))&&(!at||(r.when||r.at.slice(0,10))<=at);
    let rows, graph='', tip='';
    if(events){
      rows=model.events.filter(r=>matches(r)&&(!center||Object.hasOwn(r.people,center)));
      tip='同场经历不代表已建立关系。';
    }else{
      const filtered=model.links.filter(r=>matches(r)&&(!what||r.label===what)&&(el('old').checked||!r.ended||at&&r.ended.slice(0,10)>at));
      const ids=new Set(filtered.flatMap(r=>[r.left,r.right]));
      const overview=!at&&!what&&!matter&&!place;
      const found=center?walk(filtered,center,goal,depth):{nodes:new Map([...labels.keys()].filter(k=>ids.has(k)||overview).map(k=>[k,0])),links:filtered};
      rows=found.links;
      if(goal)tip=found.missing?'当前范围内没有可核对的路径。':`沿途 ${rows.length} 段关系，路径不表示两人有直接关系。`;
      else tip='点击人物切换中心。连线只取明确关系，方向和依据见下方。';
      if(mode==='map'){
        const shown=new Map([...found.nodes].slice(0,limit));
        graph=diagram(shown,rows,labels,center)+(found.nodes.size>limit?`<button class="btn" data-cg-next>再显示 ${Math.min(36,found.nodes.size-limit)} 人</button>`:'');
      }
    }
    const groups=new Map(), by=el('group').value;
    for(const row of rows){
      const group=goal?'路径顺序':by==='time'?(row.when||row.at).slice(0,4)+' 年':by==='path'?row.path:events?(row.state||'共同经历'):row.label;
      if(!groups.has(group))groups.set(group,[]);
      groups.get(group).push(row);
    }
    const html=[];
    for(const [title,items] of groups){
      html.push(`<h4>${h(title)} · ${items.length}</h4>`);
      for(const r of items)html.push(`<article data-cg-entry="${h(r.entry)}">
        <small>${h(r.when||'登记于 '+r.at.slice(0,10))}　${h(r.place)}　${h(r.path)} ${r.ended?(r.end_documented?' · 已结束，登记于 ':' · 已结束于 ')+h(r.ended.slice(0,10)):''}</small>
        <div class="pc-toolbar">${events?Object.entries(r.people).map(([k,role])=>person(k)+' '+h(role)).join('　'):
        person(r.left)+' '+h(r.label)+(r.symmetric?' ↔ ':' → ')+person(r.right)+(r.reverse&&!r.symmetric?'　反向称呼 '+h(r.reverse):'')}</div>
        <small>依据　${r.proof.map(h).join('、')}</small>
        <button type="button" class="btn" data-cg-source="${h(r.source)}">查看依据与纠错</button></article>`);
    }
    el('body').innerHTML=`<p>${rows.length} ${events?'次共同经历':'条关系'}　${h(tip)}</p>
      ${at?'<small>没有明确发生时间时按登记日显示。模糊日期保留原精度。</small>':''}
      ${graph}${html.join('')||'<p>当前没有匹配的资料。可以清除筛选，或返回名录查看线索。</p>'}`;
  }
  /** 功能名：切换中心。适用条件：选择可见节点。子功能：重置路径和深度。不适用条件：不清空地点和日期。 */
  function focus(id) {
    el('center').value=id;el('goal').value='';depth=1;limit=36;draw();
  }
  /** 功能名：获取同一权限视图。适用条件：打开或收到变化。子功能：按编号保留现有筛选和展开状态。不适用条件：不应用迟到响应。 */
  async function show(center) {
    panel.hidden=false;
    const turn=++serial;
    const value=await request('directory',{kind:'portrait_map'});
    if(!active()||serial!==turn||panel.hidden)return;
    model=value;
    const names=new Map();
    for(const c of value.nodes)names.set(c.name,(names.get(c.name)||0)+1);
    labels=new Map(value.nodes.map(c=>[c.id,c.name+(names.get(c.name)>1?' · '+(c.caption?c.caption+' · ':'')+personCode(c):'')]));
    options('center',labels,'所有人');options('goal',labels,'不指定');
    options('type',new Map(value.links.map(r=>[r.label,r.label])),'所有关系');
    options('matter',new Map([...value.links,...value.events].map(r=>[r.path,r.path])),'所有事项');
    if(center!==undefined)focus(center);
    else draw();
  }
  panel.addEventListener('input',e=>{
    if(e.target===el('center'))focus(e.target.value);
    else {if(el('goal').value===el('center').value)el('goal').value='';draw();}
  });
  panel.addEventListener('keydown',e=>{
    if(e.target.matches('g[data-cg-node]')&&['Enter',' '].includes(e.key)){e.preventDefault();focus(e.target.dataset.cgNode);}
  });
  panel.addEventListener('click',async e=>{
    const b=e.target.closest('button,[data-cg-node]');
    if(!b)return;
    try{
      if(b.dataset.cgNode)focus(b.dataset.cgNode);
      else if(b.dataset.cgSource)await source(b.dataset.cgSource,b.closest('article').dataset.cgEntry);
      else if(b===el('overview'))focus('');
      else if(b===el('reset')){
        for(const k of ['type','matter','place','at','goal'])el(k).value='';
        el('old').checked=false;draw();
      }else if(b===el('more')){depth++;draw();}
      else if(b===el('less')){depth=Math.max(1,depth-1);draw();}
      else if(b===el('next')){limit+=36;draw();}
    }catch(error){if(active())fail(error);}
  });
  return {show};
}
