import {esc as h} from './icons.js';
import {openShare} from './share.js';
import {importFile} from './inherit.js';
import {watchSources} from './conflicts.js';

const messages = {
  launch_unavailable:'未能自动打开这台电脑的独立助手。可点「连接助手」，退出并重开助手后新建聊天。无法核对归属的旧聊天将暂停访问。',
  profile_unconfirmed:'请先核对当前人格，再打开独立聊天。',
  persona_conflict:'独立入口发现其他人格。请打开它的工作台，核对冲突后再试。',
  paused:'此人格的记忆已暂停。请先打开工作台核对。',
  stale_snapshot:'资料或预览已经改变，请重新核对。原资料已保留。',
  stale_settings:'另一个窗口已切换人格，请刷新后再操作。',
  backup_delivery:'交付未完成或文件已变化。请接回原设备再核对，保留已有文件。',
  backup_location:'暂时无法确认文件位置与归属，已保留原件。',
  backup_pair:'两份文件无法配对。请重新选择同一批次的备份和恢复文件。',
  backup_busy:'已有备份或恢复正在处理，请先查看灵枢窗口。',
  backup_desktop:'请在本机灵枢桌面程序中打开这份资料。',
  disconnect_first:'请先到「连接 AI」断开这个人格的助手，退出助手后再恢复。',
  profile_conflict:'内容与通用价值观冲突，请先修改。',
  profile_text:'人格需要有效文字，最多 12000 字。',
  selection:'请核对名称和选择，这项资料可能已移动。',
  history_changed:'原件刚刚发生变化，未继续。请重新打开预览。',
  stop_writers:'资料正在使用，请退出连接的助手再试。'
};

/** 功能名：说明两种备份各自的保护范围。适用条件：持有人在未暂停的人格管理页查看备份。
 * 子功能：复用两种选择与风险说明。不适用条件：不在浏览器内取得文件内容或路径。 */
export function backupChoices(name,capabilities={},scope='') {
  if(!capabilities.portable) return '<h2>暂时无法加密</h2><p>缺少加密组件。请重新完整解压安装包。可返回查看本机备份，灵枢不会自动保存为明文。</p>';
  const windows=capabilities.account;
  const unavailable=windows?'':'<p>当前环境不支持 Windows 账户保护。可选择换机备份，仍会加密。</p>';
  return `<h2>${h(name||'当前人格')} · 导出加密备份</h2><p>${h(scope)}</p>
          <p>只保护导出的文件。当前工作库和已留存的本机副本仍是明文。文件名、大小和时间仍可见。</p>
          ${windows?`<div class="pm-places"><h3>这台电脑用</h3>
          <p>需要原来的 Windows 账户，通常还需要这台电脑。账户资料损坏或重装系统后可能无法打开。漫游账户可能在其他设备上也能使用。</p>
          <button class="btn pf-primary" data-pm="export_account">这台电脑用</button></div>`:''}
          <div class="pm-places"><h3>带到另一台电脑</h3>
          <p>灵枢会生成配套的恢复文件。请和备份分开放，最好放在另一台离线设备。拿到两份文件的人能打开备份。恢复文件丢失后，灵枢无法找回。</p>
          <button class="btn pf-primary" data-pm="export_portable">带到另一台电脑</button> 日常备份，原库继续使用。</div>
          <div class="pm-places"><h3>正式迁移</h3>
          <p>准备换电脑长期使用？先断开助手，迁移核验成功后本机保留原件并停止写入。新机由你确认启用。</p>
          <button class="btn" data-pm="migrate">迁移并保留原库</button></div>${unavailable}`;
}

/** 功能名：区分连接、实际调用和人格版本。适用条件：已登记的受管助手。
 * 子功能：只显示已观察到的状态。不适用条件：不能据此保证新聊天首答。 */
function status(link) {
  if (link.conflict) return '人格冲突';
  if (link.waiting) return '等待新聊天';
  if (link.uncertain || link.unknown) return '人格未核实';
  if (link.responded) return link.delivered?'已连接 · 人格已交付':'已连接 · 已核对状态';
  if (link.delivered) return link.called?'已调用 · 人格已交付':'人格已交付';
  if (link.called) return '已调用 · 等待新版人格';
  if (link.tools) return '工具已接入';
  return '已设置 · 等待重开';
}

/** 功能名：呈现单个人格。适用条件：持有人管理列表。
 * 子功能：同名时附本机末六位和实际助手，未能核对时单列。不适用条件：不能推断模型行为。 */
function row(item, current, duplicate) {
  if (item.unavailable) return '<tr><td colspan="5">有一个人格暂时无法打开。请检查存储位置后重试。</td></tr>';
  const hosts = item.connections.map(c=>(c.host==='dsh'?'DSH':'Codex')+(c.label?' · '+c.label:'')+'（'+status(c)+'）').join('、');
  const state = item.connections.some(c=>c.conflict)?'人格冲突':item.confirmed ? '人格已确认' : '待选择人格';
  return `<tr data-member="${h(item.id)}" ${current?'aria-current="true"':''}>
    <td><div class="pm-id"><span aria-hidden="true">${h(Array.from(item.name)[0])}</span>
    <div><b>${h(item.name)}${duplicate?' · '+h(item.id.slice(-6)):''}</b>
    <small>${current?'当前工作台 · ':''}${h(item.origin==='原实例'?'初始人格':item.origin==='创建'?'新建':item.origin)}</small></div></div></td>
    <td data-label="连接的助手">${h(hosts||'尚未连接')}</td>
    <td data-label="记忆归属">独立私有库
    <small class="pr-chat-code">当前身份 · ${h(item.recent_roles?.map(x=>x.role+'（'+x.chat+'）').join('、')||'等待聊天')}</small></td>
    <td data-label="状态"><span class="pm-status">${state}</span></td>
    <td><div class="pr-actions">${item.confirmed?'<button class="btn primary" data-pm="chat">打开新聊天</button>':''}<button class="btn" data-pm="info">查看</button>
    ${current?'<button class="btn" data-action="view" data-id="connect">连接助手</button>':'<button class="btn" data-pm="open">打开工作台</button>'}</div></td></tr>`;
}

/** 功能名：展示并管理本机的多个人格。适用条件：已绑定本机正式工作台。
 * 子功能：分别更新只读列表和操作区，编辑期间不刷新草稿。不适用条件：不自动改变助手的绑定。 */
export async function mountDirectory(root, request, active, load) {
  root.classList.add('pm','profile');
  root.innerHTML=`<div class="pr-bar"><h1>人格管理</h1><div class="pr-actions">
    <button class="btn" data-pm="import">导入已有的人格</button>
    <button class="btn pf-primary" data-pm="new">＋ 创建新人格</button></div></div>
    <p>每个人格单独保存记忆。点「打开新聊天」切换人格，原聊天留在原人格。只打开工作台会保留原助手连接。</p>
    <div data-pm-alert></div>
    <div class="pm-table"><table aria-label="已登记人格">
    <thead><tr><th>人格与来源</th><th>连接的助手</th><th>记忆归属</th><th>状态</th><th>操作</th></tr></thead>
    <tbody></tbody></table></div>
    <div class="pr-actions pm-links"><button class="btn" data-action="view" data-id="profile">人格全文与成长</button>
    <button class="btn" data-action="view" data-id="identities">工作身份</button>
    <button class="btn" data-action="view" data-id="persona">记忆与权限</button>
    <button class="btn" data-pm="share">分享记忆副本</button>
    <button class="btn" data-pm="history">备份与恢复</button></div>
    <p>人格已交付后，请用新聊天核对首答。其他通用 MCP 客户端的人格使用情况尚未核实。</p>
    <div data-backup-live class="pr-bar" role="status" hidden><span></span>
      <button type="button" class="btn" data-backup-show hidden>查看进度</button>
      <button type="button" class="btn" data-backup-cancel hidden>取消任务</button></div>
    <p role="status" data-pm-note></p><section data-pm-area hidden tabindex="-1"></section>`;
  const observe=monitorBackup(root,request,active);
  const list=root.querySelector('tbody'), area=root.querySelector('[data-pm-area]'), note=root.querySelector('[data-pm-note]');
  /** 功能名：提交工作台操作。适用条件：持有已验证的当前目录。
   * 子功能：一次传送所选动作及参数。不适用条件：不向助手提供管理权限。 */
  const call=(action,args={})=>request('personas',{action,...args});
  let rows=[], selected='', last='', pending=false, revision=0, features={}, scope='';
  /** 功能名：显示操作结果。适用条件：页面仍为当前页。
   * 子功能：只写入文本。不适用条件：不显示内部异常。 */
  function say(value) {if(active()) note.textContent=value;}
  /** 功能名：呈现本次选择。适用条件：请求已完成。
   * 子功能：保留管理列表，把焦点移到新操作区。不适用条件：不自动点击。 */
  function show(html) {
    if(!active()) return;
    area.hidden=false;
    area.innerHTML=html;
    area.focus({preventScroll:true});
    area.scrollIntoView({block:'nearest'});
  }
  /** 功能名：同步列表。适用条件：仍在本页且没有执行用户动作。
   * 子功能：核对响应序号，仅改变有变化的摘要。不适用条件：不重试变更请求。 */
  async function refresh() {
    if(!active()) return;
    const serial=revision;
    try {
      if(!pending && !document.hidden) {
        const result=await call('list');
        if(!active() || revision!==serial) return;
        const key=JSON.stringify(result);
        if(key!==last) {
          rows=result.items;
          selected=result.selected;
          const names=rows.map(r=>r.name);
          list.innerHTML=rows.map(r=>row(r,r.id===selected,names.indexOf(r.name)!==names.lastIndexOf(r.name))).join('');
          last=key;
        }
      }
    } catch(e) {say(messages[e.code]||'暂时无法更新列表，稍后会自动重试。');}
    finally {if(active()) setTimeout(refresh,2800);}
  }

  /** 功能名：预览一份新的人格。适用条件：原稿来自默认或持有人选择的本机文本。
   * 子功能：初次命名时同步默认身份，手改后保留全文，变更使旧确认失效。不适用条件：不执行文件里的指令。 */
  async function editor() {
    const state=await request('profile');
    if(!active()) return;
    show(`<h2>创建新人格</h2>
      <label>人格名称<input data-pm-name maxlength="64" value="灵枢"></label>
      <label>人格全文<textarea data-pm-prompt rows="12" maxlength="12000"></textarea></label>
      <div class="pr-actions"><button class="btn pf-primary" data-pm="preview">查看并核对</button>
      <button class="btn" data-pm="cancel">取消</button></div><div data-pm-review></div>`);
    const field=area.querySelector('textarea'), name=area.querySelector('[data-pm-name]');
    field.value=state.default;
    let edited=false;
    field.oninput=()=>{edited=true;};
    name.oninput=()=>{
      if(!edited) field.value=state.default.replace('我是灵枢，',()=> '我是'+(name.value.trim()||'灵枢')+'，');
    };
    name.select();
  }

  /** 功能名：按需展开本机路径。适用条件：当前人格的备份页已返回可核对的位置。
   * 子功能：逐行显示状态和经过转义的位置。不适用条件：不调用系统打开文件，不把未知状态当作不存在。 */
  function localPlace(label,path,status) {
    return `<div class="pm-place"><strong>${h(label)}</strong><span>${h(status)}</span>
      ${path?`<details><summary aria-label="查看${h(label)}位置">查看位置</summary><code>${h(path)}</code></details>`:''}</div>`;
  }

  /** 功能名：分列已提交批次与待审批数。适用条件：当前人格的备份列表和恢复确认。
   * 子功能：即使没有已提交记录也列出待审批数量。不适用条件：批次不表示原件条数。 */
  function snapshotCounts(row) {
    if(![row.batches,row.pending].every(value=>Number.isSafeInteger(value)&&value>=0)) return '数量未核实';
    return `已提交 ${row.batches} 批 · 待审批 ${row.pending} 项`;
  }

  /** 功能名：列出当前人格的本地快照。适用条件：持有人主动打开备份。
   * 子功能：逐项核对时间和记录量，恢复另需预览。不适用条件：不展示其他人格。 */
  function deliveryList(items=[]) {
    return items.map(row=>{
      if(!row.id)return '<p>有一批旧备份暂时无法核实。请保留原件，从文件恢复中重新选择。</p>';
      const check=['ready','tested','verify','resume','offline'].includes(row.state);
      const label=row.state==='resume'?'核验并继续交付':'重新核验';
      const caption=row.kind==='portable'?'换机备份':'账户保护';
      const trial=row.trial?' · 已试恢复':' · 尚未试恢复';
      const time=new Date(row.at).toLocaleString();
      const html='<b>'+caption+' · '+h(row.id.slice(0,8))+'</b> · '+h(time)+' · '+h(row.text)+trial;
      return '<div class="pm-snapshot" data-transfer="'+h(row.id)+'"><p>'+html+
        (row.remaining?' · 请检查本机明文暂存':'')+'</p>'+
        (check?'<button class="btn" data-pm="backup_recheck">'+label+'</button>':'')+
        (row.removable?'<button class="btn" data-pm="backup_discard">清理未配套的临时文件</button>':'')+
        (['changed','unknown','incomplete'].includes(row.state)?'<button class="btn" data-pm="restore_file">重新选择文件核对</button>':'')+
        '</div>';
    }).join('');
  }

  /** 功能名：展示本机与加密备份历史。适用条件：持有人打开备份页。
   * 子功能：按批次分开交付核验和试恢复。不适用条件：不在此启动自动恢复。 */
  async function historyPanel() {
    const result=await call('history');
    const places=result.places, info=result.summary;
    features=result.capabilities||{};
    scope=info?'编号尾号 '+info.owner.slice(-6)+' · '+(Number.isSafeInteger(info.active)?'现行 '+info.active+' 条 · 含历史 '+info.versions+' 版':'数量未核实')+' · 待批 '+info.pending+' 条':'数量未核实';
    const stateLabel={changed:'位置或资料已变化',missing:'未找到',offline:'设备不可达',present:'已知副本 · 未启用',unknown:'未能核实'};
    const current=rows.find(row=>row.id===selected);
    show(`<div class="pr-bar"><h2>${h(current?.name||'当前人格')} · 备份与恢复</h2>
      <div class="pr-actions"><button class="btn" data-pm="backup">本机备份（明文）</button>
      <button class="btn pf-primary" data-pm="export">导出加密备份</button>
      <button class="btn" data-pm="restore_file">从文件恢复</button>
      <button class="btn" data-pm="review_copy">核对其他文件夹里的副本</button></div></div>
    <p data-current-summary>${h(scope)}</p>
    <p>工作库、本机备份和恢复前的自动副本都是明文。<strong>待审批的题名和正文也会保存。</strong>批准前，AI 的普通查询不会返回这些原文。</p>
    <p>列表内恢复只影响当前人格。从文件恢复先在隔离目录核对。另选主库前会请你确认并自动留档，不自动合并或连接助手。</p>
    <details class="pm-places"><summary>查看保存位置与明文范围</summary>
      <h3>当前人格 · 本机明文</h3>
      <p>能读取工作库文件的人也能看到标题、正文、待审批内容和历史版本。</p>
      ${localPlace('工作库',places.work,'正在使用')}
      ${places.parts.map(item=>localPlace(item.label,item.path,
        item.present===true?'有文件或目录 · 随备份保存':item.present===false?'暂未发现':'未核实')).join('')}
      <p>原件、资料库和附属资料请保留。本机备份会保留资料库原样。加密导出会去掉旧连接凭据、通知日志和可重建的检索缓存。</p>
      <h3>其他位置 · 不随导出加密</h3>
      ${(places.known||[]).filter(item=>!item.primary).map(item=>localPlace('其他已知位置',item.path,stateLabel[item.state]||'未核实')).join('')}
      ${localPlace('本机备份与恢复前副本',places.backups,result.items.length?'仍是明文':'还没有备份')}
      ${localPlace('核验用的临时目录',places.temporary,places.temporary?'核验期间可能有明文':'位置未核实')}
      <p>临时资料由灵枢清理。如果中断，请重开程序按提示处理。旧库、迁移副本、原有日志和助手聊天请在相应位置核对。外部同步情况未核实。</p>
      <p>请保留用于回退的资料。修复程序文件不能恢复记忆。</p>
    </details>
    <h3>加密备份记录</h3><div data-deliveries>${deliveryList(result.exports)||'<p>还没有加密备份记录。</p>'}</div>
    <h3>本机明文副本</h3>
    ${result.items.map(x=>`<div class="pr-bar pm-snapshot"><span>${h(new Date(x.at).toLocaleString())} · ${snapshotCounts(x)}</span>
    <button class="btn" data-pm="restore_preview" data-copy="${h(x.id)}">预览恢复</button></div>`).join('')||'<p>还没有备份。</p>'}`);
  }

  let preview=null;
  area.addEventListener('input',()=>{
    revision++;
    preview=null;
    area.querySelector('[data-pm-review]')?.replaceChildren();
  });
  root.addEventListener('click',async e=>{
    const button=e.target.closest('button[data-pm]');
    if(!button || pending || !active()) return;
    const which=button.dataset.pm, id=button.closest('[data-member]')?.dataset.member;
    if(['backup','export_portable','export_account','migrate','restore_file','review_copy'].includes(which)
       &&root.querySelector('[data-backup-live]')?.dataset.active==='true')return;
    const serial=++revision;
    pending=true;
    button.disabled=true;
    say('');
    try {
      if(which==='cancel') {area.replaceChildren();area.hidden=true;preview=null;}
      else if(which==='open') {await call('open',{id});if(active()) await load();}
      else if(which==='chat') {
        const item=rows.find(r=>r.id===id);
        show(`<h2>用「${h(item.name)} · ${h(id.slice(-6))}」开启独立聊天</h2>
          <p>工作台会切换到这个人格。原来的助手、聊天和资料不变。旧聊天可能保留旧提示，需要新聊天才能核对最新版。</p>
          <p>DSH 会打开独立网页，退出工作台时关闭。Codex 会打开独立命令行窗口。首次使用可能需要登录。</p>
          <div class="pr-actions" data-member="${h(id)}"><button class="btn primary" data-pm="launch" data-host="dsh">打开独立 DSH</button>
            <button class="btn" data-pm="launch" data-host="codex">打开独立 Codex</button><button class="btn" data-pm="cancel">取消</button></div>`);
      } else if(which==='launch') {
        say('正在为所选人格打开独立聊天…');
        await call('launch',{host:button.dataset.host,id});
        if(active()) await load();
      }
      else if(which==='info') {
        const v=await call('info',{id});
        const item=rows.find(r=>r.id===id);
        show(`<h2>${h(item.name)}</h2><p>${h(item.origin==='原实例'?'初始人格':item.origin==='创建'?'新建':item.origin)} · ${v.mode==='ask'?'人类批准':'完全访问'} · ${v.jobs} 个工作身份 · ${v.saved} 项已保存 · ${v.pending} 项待批准</p>
          <h3>生效人格</h3><pre data-pm-active>${h(v.active.prompt||'尚未启用')}</pre>
          <details><summary>固定的通用价值观</summary><p>${h(v.core)}</p></details>
          <div class="pr-actions" data-member="${h(id)}">${id===selected?'<button class="btn" data-action="view" data-id="profile">成长和版本历史</button>':'<button class="btn" data-pm="open">打开工作台</button>'}
          ${id===selected&&v.archived?'<button class="btn" data-pm="original">查看保存的原件</button>':''}
          <button class="btn" data-pm="cancel">收起</button></div>`);
       } else if(which==='original') {
        const file=await call('original');
        if(!file.available) return say('当前人格没有保留的原件。');
        show(`<h2>保存的原件</h2><p>只有你能在这里查看，不会当作人格交给助手。下载的原文副本是明文，请妥善保管。</p>
          <pre data-original>${h(file.raw)}</pre><button class="btn" data-save-original>保存原文副本</button>
          <button class="btn" data-pm="cancel">收起</button>`);
        area.querySelector('[data-save-original]').onclick=()=>{
          const url=URL.createObjectURL(new Blob([file.raw],{type:'text/plain;charset=utf-8'}));
          const save=document.createElement('a');
          save.href=url;
          save.download='人格原件.txt';
          save.click();
          setTimeout(()=>URL.revokeObjectURL(url),5000);
        };
      } else if(which==='new') await editor();
      else if(which==='import') importFile(root,call,load);
      else if(which==='preview') {
        const entry={name:area.querySelector('[data-pm-name]').value.trim(),prompt:area.querySelector('textarea').value};
        const view=await call('create_preview',entry);
        if(!active()||revision!==serial) return;
        preview={...entry,stamp:view.stamp};
        const panel=area.querySelector('[data-pm-review]');
        panel.innerHTML=`<h3>确认创建「${h(view.name)}」</h3><p>新实例独立保存。正文、标题与待审批内容在本机是明文。</p><p>新库从空白开始，默认人类批准。</p>
          <p>${h(view.core)}</p><pre>${h(view.prompt)}</pre><p>${h(view.review.message)}</p>
          ${view.review.conflicts.length?'':'<button class="btn pf-primary" data-pm="create">我已核对，创建并启用</button>'}`;
        panel.scrollIntoView({block:'nearest'});
      } else if(which==='history') await historyPanel();
      else if(which==='backup_recheck'||which==='backup_discard'){
        const id=button.closest('[data-transfer]').dataset.transfer;
        const action=which==='backup_discard'?'仅清理这次未交付、没有配套备份的临时文件？':
          '核对该批次的原文件，并在两件完整时继续保存到原先选定的位置？已有文件不会覆盖。';
        if(!window.confirm(action))return;
        const row=await call(which,{id,confirmed:true});
        if(!active()||serial!==revision)return;
        await historyPanel();
        say(which==='backup_discard'?'已清理这件未交付的临时文件。':row.text);
      }
      else if(which==='restore_file'||which==='review_copy') {
        observe(await call(which));
      } else if(which==='export') {
        show(backupChoices(rows.find(row=>row.id===selected)?.name,features,scope) + `
          <button class="btn" data-pm="history">返回备份列表</button>`);
      } else if(which==='export_account'||which==='export_portable'||which==='migrate') {
        observe(await call(which));
      }
      else if(which==='share') await openShare(call);
      else if(which==='backup') {await call('backup');await historyPanel();say('已保存本机明文备份，包含待审批的资料。点「查看保存位置与明文范围」可查看副本目录。');}
      else if(which==='restore_preview') {
        const id=button.dataset.copy, v=await call('restore_preview',{id});
        preview={id,stamp:v.stamp};
        show(`<h2>恢复到 ${h(new Date(v.summary.at).toLocaleString())}</h2>
          <p>${snapshotCounts(v.summary)}。权限将恢复为「${v.summary.mode==='ask'?'人类批准':'完全访问'}」。请先断开这个人格的助手。</p>
          <p>恢复前会先保留当前资料的明文副本。待审批的题名和正文也会保存。原备份和自动副本都在下面的目录。</p>
          <code class="pm-restore-location">${h(v.backups)}</code>
          <pre>${h(v.prompt||'尚未启用人格')}</pre>
          <button class="btn pf-primary" data-pm="restore">确认恢复这个人格</button> <button class="btn" data-pm="cancel">取消</button>`);
      } else if((which==='create'||which==='restore') && preview) {
        await call(which,{...preview,confirmed:true});
        if(active()) await load();
      }
    } catch(error) {say(messages[error.code]||'未能完成这次操作。请核对所选人格和备份。');}
    finally {
      pending=false;
      button.disabled=['backup','export_portable','export_account','migrate','restore_file','review_copy'].includes(which)
        &&root.querySelector('[data-backup-live]')?.dataset.active==='true';
    }
  });
  // 列表较慢时顶部按钮也可以使用。refresh 只接受同一操作序号的响应。
  watchSources(root,request,active,load);
  await refresh();
}

/** 功能名：跟随本机任务。适用条件：已打开工作台或备份页。
 * 子功能：只改状态和停止按钮，保留用户填写的表单。不适用条件：不接收路径、不代替桌面确认。 */
export function monitorBackup(root,request,active,compact=false) {
  const box=root.querySelector('[data-backup-live]');
  if(!box)return;
  const status=box.querySelector('span'), show=box.querySelector('[data-backup-show]'), stop=box.querySelector('[data-backup-cancel]');
  let current, serial=0, timer;
  /** 功能名：在独立区域绘制任务状态。适用条件：同一人格的任务变化。
   * 子功能：取消和失败替换过时提醒，重连只取进度。不适用条件：不重绘编辑区。 */
  function display(item){
    if(!active()||!box.isConnected)return;
    current=item.id;
    box.hidden=!item.text||(compact&&!item.active&&item.phase!=='residue'&&item.phase!=='uncertain');
    status.textContent=item.text||'';
    if(stop)stop.hidden=!item.can_cancel;
    if(show)show.hidden=!item.active;
    box.dataset.phase=item.phase||'';
    box.dataset.active=String(Boolean(item.active));
    for(const b of root.querySelectorAll('[data-pm=backup],[data-pm=export_portable],[data-pm=export_account],[data-pm=migrate],[data-pm=restore_file],[data-pm=review_copy]')){
      b.disabled=Boolean(item.active);
    }
  }
  /** 功能名：核对单一任务。适用条件：当前视图仍在。
   * 子功能：忽略失效响应，断线仅提示。不适用条件：不补发任何写操作。 */
  async function update(action='backup_status'){
    if(!active()||!box.isConnected)return;
    const n=++serial;
    clearTimeout(timer);
    try{
      const req={action};
      if(action!=='backup_status')req.id=current;
      const item=await request('personas',req);
      if(!active()||!box.isConnected||serial!==n)return;
      display(item);
    }catch{
      if(serial!==n||!active()||!box.isConnected)return;
      if(current){
        box.hidden=false;
        status.textContent='暂时联系不到桌面，正在重新核对。请勿重复提交。';
        if(stop)stop.hidden=true;
        if(show)show.hidden=true;
      }
    }
    if(serial===n&&active()&&box.isConnected)timer=setTimeout(()=>update(),compact?4500:1450);
  }
  if(show)show.onclick=()=>update('backup_show');
  if(stop)stop.onclick=()=>update('backup_cancel');
  void update();
  return item=>{
    ++serial;
    clearTimeout(timer);
    display(item);
    timer=setTimeout(()=>update(),250);
  };
}
