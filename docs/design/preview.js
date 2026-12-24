const $=s=>document.querySelector(s), root=document.documentElement, q=new URLSearchParams(location.search), v=ui.views;
let layout=['A','B','C'].includes(q.get('view'))?q.get('view'):'B', id='delivery', shelf='atlas', search='', pinned=new Set(), theme=q.get('tone')||'light', glass=q.get('glass')!=='0', historyIds=[];
const note=key=>notes.find(n=>n.id===key),active=()=>note(id);
const tile=p=>'<span class="tagicon '+p+'">'+icon(p,18)+'</span>';
const circle=(action,label,shape,extra='')=>'<button data-cmd="'+action+'" class="circle '+extra+'" title="'+label+'" aria-label="'+label+'">'+icon(shape)+'</button>';
const navItems=[['atlas',v.atlas],['home',v.home],['map',v.map],['pin','已固定'],['diary',v.diary],['library',v.library],['contacts',v.contacts]];
const shelfNotes=()=>notes.filter(n=>shelf==='pin'?pinned.has(n.id):shelf==='home'?n.when.startsWith('12.24'):['atlas','map'].includes(shelf)||n.part===shelf).filter(n=>[n.title,n.body,n.event,...n.tags].join(' ').includes(search.trim())).sort((a,b)=>Number(b.id===id)-Number(a.id===id)||Number(b.event===active().event)-Number(a.event===active().event)||b.when.localeCompare(a.when));
const navigate=(to,back=true)=>{if(!note(to))return;if(id!==to&&back)historyIds.push(id);id=to;draw()};
const input=()=>'<label class="search">'+icon('search',17)+'<input type="search" aria-label="搜索练习记录" placeholder="搜索记忆" value="'+esc(search)+'"><kbd>Ctrl K</kbd></label>';
const sidebar=()=>'<aside><div class="brand">'+logo+'<span>灵枢<small>本机记忆</small></span></div>'+navItems.map(([k,label],idx)=>(idx===4?'<h3>资料库</h3>':'')+'<button data-shelf="'+k+'" title="'+label+'" aria-label="'+label+'" class="'+(shelf===k?'selected':'')+'">'+icon(k)+'<span>'+label+'</span>'+(idx>=4?'<b>'+notes.filter(n=>n.part===k).length+'</b>':'')+'</button>').join('')+'<div class="account">'+tile('box')+'<div>练习资料库<small><i class="dot"></i>仅存于预览</small></div></div></aside>';
function list(){
 const all=shelfNotes();
 return '<div class="stat"><span>'+esc(search?'检索结果':'当前范围')+'</span><span>'+all.length+' 条记录</span></div><div class="list">'+(all.map(n=>'<button class="row '+(n.id===id?'active':'')+'" data-note="'+n.id+'">'+tile(n.part)+'<div><strong>'+esc(n.title)+'</strong><small>'+esc(n.body)+'</small></div><time>'+n.when.slice(-5)+'</time></button>').join('')||'<p class="soft">这里还没有符合条件的记录。</p>')+'</div>';
}
function feed(){return '<section class="feed"><div class="bar"><h2>'+navItems.find(n=>n[0]===shelf)[1]+'</h2>'+circle('add','临时新建练习记录','plus','primary')+'</div>'+input()+'<div id="results">'+list()+'</div></section>'}
function reader(){
 const n=active(), refs=[...new Set(n.paths.flat())].map(note).filter(Boolean),related=refs.length?refs:notes.filter(o=>o.event===n.event&&o.id!==id).slice(0,5);
 const tools='<span class="tools">'+(historyIds.length?circle('back','返回上条记录','left'):'')+circle('pin',pinned.has(id)?'取消固定':'固定记录','pin',pinned.has(id)?'on':'')+circle('edit','编辑练习副本','edit')+'</span>';
 return '<article>'+(layout==='B'?'<div class="illustration">'+landscape()+'</div>':'')+'<div class="inside">'+(layout==='B'?'':'<div class="bar"><span>'+icon('folder',17)+v[n.part]+icon('right',14)+esc(n.event)+'</span>'+tools+'</div>')+
 '<div class="meta"><span>'+tile(n.part)+(ui.labels[n.kind]||v[n.part])+'</span>·<span>'+n.when+'</span>'+(layout==='B'?tools:'')+'</div><h1>'+esc(n.title)+'</h1><p class="copy">'+esc(n.body)+'</p><div class="links">'+n.tags.map(s=>'<button class="chip" data-filter="'+esc(s)+'"># '+esc(s)+'</button>').join('')+'</div>'+
 (related.length?'<div class="block"><h3>'+(refs.length?'引用原件':'同一事项')+'<small>'+related.length+' 条</small></h3>'+related.map(r=>'<button class="trace" data-note="'+r.id+'">'+tile(r.part)+esc(r.title)+'<span class="mini">'+r.when.slice(-5)+icon('right',15)+'</span></button>').join('')+'</div>':'')+
 '<div class="footer">'+icon('lock',15)+'练习资料库<button data-cmd="graph">'+(layout==='C'?'查看列表':'在画布中查看')+icon('arrow',15)+'</button></div></div></article>';
}
function graph(){
 const matches=shelfNotes(), base=matches.filter(n=>n.event===active().event), nodes=(base.length>=2?base:matches).slice(0,6);
 const pos=[[50,9],[80,28],[80,72],[50,91],[20,72],[20,28]];
 const spots=nodes.map((n,i)=>pos[Math.floor(i*6/nodes.length)]);
 const lines=spots.map(([x,y],i)=>'<path d="M50 50 Q'+(x>50?70:x===50?50:30)+' 50 '+x+' '+y+'" stroke="'+(nodes[i].id===id?'var(--accent)':'var(--sub)')+'" stroke-width="1.5" vector-effect="non-scaling-stroke" opacity="'+(nodes[i].id===id?1:.48)+'" '+(nodes[i].id===id?'':'stroke-dasharray="4 5"')+'/>').join('');
 return '<div class="graph"><div class="bar"><h2>'+v.map+'</h2>'+input()+circle('add','临时新建练习记录','plus','primary')+'</div><div class="orb"><svg viewBox="0 0 100 100" preserveAspectRatio="none" fill="none"><ellipse cx="50" cy="50" rx="34" ry="41" stroke="var(--edge)" stroke-width=".2"/>'+lines+'</svg><div class="node major" style="--x:50%;--y:50%">'+esc(base.length>=2?active().event:'检索结果')+'<small>'+nodes.length+' 条记录</small></div>'+nodes.map((n,i)=>'<button class="node '+(n.id===id?'on':'')+'" data-note="'+n.id+'" style="--x:'+spots[i][0]+'%;--y:'+spots[i][1]+'%">'+tile(n.part)+esc(n.title)+'</button>').join('')+'</div><div class="links">'+[...new Set(notes.map(n=>n.event))].reverse().slice(0,5).map(e=>'<button data-event="'+esc(e)+'" class="chip '+(e===active().event?'on':'')+'">'+esc(e)+'</button>').join('')+'</div></div>';
}
function draw(){
 root.dataset.layout=layout;root.classList.toggle('dark',theme==='dark');root.classList.toggle('glass',glass);
 $('#glass').setAttribute('aria-pressed',glass);
 document.querySelectorAll('#controls [data-id]').forEach(b=>b.setAttribute('aria-pressed',[theme,layout].includes(b.dataset.id)));
 $('#window').innerHTML=sidebar()+(layout==='C'?graph():feed())+reader();
}
const modal=$('dialog');
function install(){
 modal.innerHTML='<div class="modal"><div class="bar"><span class="appmark">'+logo+'</span>'+circle('close','关闭','close')+'</div><h2>安装灵枢</h2><p>在本机整理日记、图书馆与联系人。资料库与应用分开存放。</p><div class="block"><b>当前用户</b><p>%LOCALAPPDATA% / Programs / 灵枢</p><label><input type="checkbox" checked> 创建桌面快捷方式</label><label><input type="checkbox" checked> 添加到开始菜单</label></div><button class="primary" data-cmd="done">预览完成页 '+icon('arrow')+'</button><p><small>仅供选样，不安装文件或修改系统。</small></p></div>';modal.showModal();
}
function editor(add){
 modal.innerHTML='<form class="modal"><div class="bar"><h2>'+(add?'新建日记':'编辑练习副本')+'</h2></div><label>标题<input name="title" required maxlength="55" value="'+(add?'':esc(active().title))+'"></label><label>原文<textarea rows="5" name="body" required maxlength="2000">'+(add?'':esc(active().body))+'</textarea></label><small>仅本页临时保存，刷新即还原。</small><button class="primary">保存练习副本</button><button type="button" class="trace" data-cmd="close">取消</button></form>';
 modal.querySelector('form').onsubmit=e=>{e.preventDefault();const vals=Object.fromEntries(new FormData(e.target));if(!vals.title.trim()||!vals.body.trim())return;if(add){const key='temp'+notes.length;notes.unshift({id:key,part:'diary',kind:'message',paths:[],tags:[],event:'练习',when:'12.24  22:01',...vals});id=key;shelf='atlas';search=''}else Object.assign(active(),vals);modal.close();draw()};modal.showModal();
}
document.onclick=e=>{
 const b=e.target.closest('button');if(!b)return;const d=b.dataset;
 if(d.id){if(b.closest('#layout')){layout=d.id;shelf=layout==='C'?'map':'atlas'}else theme=d.id}
 else if(b.id==='glass')glass=!glass;
 else if(b.id==='install')return install();
 else if(d.note)return navigate(d.note);
 else if(d.filter){search=d.filter;shelf='atlas'}
 else if(d.event){search='';shelf='map';return navigate(notes.findLast(n=>n.event===d.event).id)}
 else if(d.shelf){shelf=d.shelf;search='';if(shelf==='map')layout='C';else if(layout==='C')layout='A';if(shelfNotes().length)return navigate(shelfNotes()[0].id)}
 else if(d.cmd==='back')return navigate(historyIds.pop(),false);
 else if(d.cmd==='pin')pinned.has(id)?pinned.delete(id):pinned.add(id);
 else if(d.cmd==='graph'){layout=layout==='C'?'A':'C';shelf=layout==='C'?'map':'atlas';search=''}
 else if(d.cmd==='close')return modal.close();
 else if(d.cmd==='edit'||d.cmd==='add')return editor(d.cmd==='add');
 else if(d.cmd==='done'){modal.innerHTML='<div class="modal"><div class="appmark">'+logo+'</div><h2>准备就绪</h2><p>首次打开时可选择练习、新建或打开资料库。</p><button class="primary" data-cmd="close">返回选样</button></div>';return}
 else return;draw()
};
document.oninput=e=>{if(!e.target.matches('[type=search]'))return;search=e.target.value;if(layout==='C'){const node=document.createElement('div');node.innerHTML=graph();$('.orb').replaceWith(node.querySelector('.orb'))}else $('#results').innerHTML=list()};
document.onkeydown=e=>{if(modal.open)return;if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();$('input[type=search]').focus()}if(e.key==='Enter'&&e.target.matches('[type=search]')&&shelfNotes().length)navigate(shelfNotes()[0].id)};
shelf=layout==='C'?'map':'atlas';draw();if(q.has('install'))install();
