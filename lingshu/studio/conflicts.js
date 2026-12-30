import {esc as h} from './icons.js';

/** 功能名：按当前助手显示冲突。适用条件：受管配置和本机持有人工作台。
 * 子功能：按入口刷新独立提示，等待用户选择时保留原文。不适用条件：不代替用户作决定。 */
export function watchSources(root, request, active, load) {
  const panel=root.querySelector('[data-pm-alert]');
  /** 功能名：提交工作台操作。适用条件：持有已验证的当前目录。
   * 子功能：一次传送所选动作及参数。不适用条件：不向助手提供管理权限。 */
  const call=(action,extra={})=>request('personas',{action,...extra});
  let last='', busy=false;

  /** 功能名：同步状态。适用条件：有可见的提示栏。
   * 子功能：分开显示阻断、重新核对和恢复。不适用条件：不声明实际首答已经验证。 */
  async function refresh() {
    if(!active()||!panel) return;
    try {
      if(document.hidden||busy) return;
      const {links}=await call('connections');
      if(!active()||busy||last===JSON.stringify(links)) return;
      last=JSON.stringify(links);
      panel.innerHTML=links.filter(l=>l.conflict||l.waiting||l.chosen||l.private||l.switched||l.unknown||l.uncertain).map(l=>{
        const name=(l.host==='dsh'?'DSH':'Codex')+(l.label?' · '+l.label:'');
        if(!l.conflict&&!l.waiting&&!l.chosen) {
          const head=l.unknown||l.uncertain?'人格来源尚未核实':l.private?'独立入口':'已切换连接';
          const explain=l.unknown||l.uncertain?'未能核对所有来源，请在独立新聊天确认。':l.private?'这个入口只连接当前人格。首次使用可能需要登录。':
            l.host==='codex'?'这个入口用过多个人格。请到「人格管理」点「打开新聊天」，用独立 Codex 接收对应人格。':'请重开 DSH 并新建聊天。旧聊天需回到原人格才能继续。';
          const recall=l.private&&l.approval_stamp?`<p>${l.association_disabled?'独立 Codex 的自动联想已停用。仍可按需查记忆。':'独立 Codex 可在每次发送时将这句话交给本机灵枢查找相关记忆。结果会进入聊天，可能发往云端。重开助手生效。'}</p>
            <button class="btn" data-choice="${l.association?'silence':'associate'}" data-snapshot="${h(l.approval_stamp)}">${l.association?'停止':'允许'}独立 Codex 自动联想</button>`:'';
          return `<div class="pm-notice" data-link="${h(l.key||'')}"><div><b>${h(name)} · ${head}</b><p>${explain}</p>${recall}</div>
            ${l.private?'<button class="btn" data-choice="detach">断开独立入口</button>':''}</div>`;
        }
        return `<div class="pm-notice" data-link="${h(l.key)}" data-held="${!!l.conflict}">
          <div><b>${h(name)} · ${l.conflict?'人格冲突，已暂停这个助手':l.waiting?'已选择，等待新聊天核对':'已应用你的选择'}</b>
          <p>${l.conflict?'发现其他人格来源。请决定这个助手要使用哪一份，其他助手不受影响。':l.waiting?'请重开助手并新建聊天。核对完成前，记忆访问保持暂停。':'原文件保留。请在新聊天里核对首次回答。'}</p></div>
          ${l.conflict?'<button class="btn primary" data-choice="review">处理人格冲突</button>':'<button class="btn" data-choice="reset">重新选择</button>'}
          ${l.private?'<button class="btn" data-choice="detach">断开独立入口</button>':''}
        </div>`;
      }).join('');
    } catch(e) {
      if(active() && !busy) {
        last='';
        panel.textContent='暂时未能检查人格来源。请刷新后核对。';
      }
    } finally { if(active()) setTimeout(refresh,3200); }
  }
  panel.addEventListener('click',async event=>{
    const target=event.target.closest('[data-choice]');
    if(!target || busy || !active()) return;
    const key=target.closest('[data-link]').dataset.link;
    busy=true;
    try {
      if(['associate','silence'].includes(target.dataset.choice)) {
        if(target.dataset.choice==='associate'&&!window.confirm('仅信任独立 Codex 的 UserPromptSubmit 事件调用灵枢 recall，以这句话查找相关记忆？每次最多等 3 秒，不执行命令。')) return;
        const result=await call(target.dataset.choice,{key,stamp:target.dataset.snapshot});
        if(active()&&result.association_error) window.alert('独立 Codex 暂时无法启用自动联想，仍可按需查询。原设置已保留。');
        if(active()) await load();
        return;
      }
      if(target.dataset.choice==='detach') {
        if(!window.confirm('断开这个独立入口？由工作台打开的独立 DSH 网页将退出。所有资料和日常连接都保留。')) return;
        await call('detach',{key,confirmed:true});
        if(active()) await load();
        return;
      }
      if(target.dataset.choice==='reset') {
        if(!window.confirm('暂停这个入口的记忆访问，并重新选择人格？原文件和资料都将保留。')) return;
        await call('defer',{key});
      }
      const current=await call('conflict',{key});
      if(!active()) return;
      await choose(panel,call,key,current,active,load);
    } catch {if(active()) panel.textContent='连接状态已变化，请重新核对。';}
    finally {busy=false;last='';}
  });
  void refresh();
}

/** 功能名：比较两份人格及实际影响。适用条件：持有人主动打开指定助手的核对窗口。
 * 子功能：核对原文、暂缓、确认选用、转入继承流程。不适用条件：关闭和预览不改变任何已确认内容。 */
async function choose(panel,call,key,state,active,load) {
  const modal=document.createElement('dialog');
  modal.className='pm-dialog';
  modal.setAttribute('aria-label','选择助手人格');
  const incoming=state.sources.map(s=>`<h3>${h(s.label)}</h3><pre>${h(s.body||'无法安全读取。现有设置保留。')}</pre>`).join('');
  const accept=state.supported && state.active.confirmed;
  const inherit=state.sources.length===1 && state.sources[0].body && state.supported;
  modal.innerHTML=`<div class="pr-bar"><h2>${state.host==='dsh'?'DSH':'Codex'} 使用哪份人格？</h2>
    <button class="btn" data-pick="close">关闭</button></div>
    <p>${h(state.label||'当前入口')} · 冲突处理前，这个助手不能访问灵枢记忆。原文件和两份资料都将保留。</p>
    <div class="pm-compare"><article><h3>原有人格</h3><p>原有资料尚未迁入</p>
        ${incoming||'<p>未找到可单独核对的旧人格。请确认原来源是否已停用。</p>'}
        ${inherit?'<button class="btn" data-pick="old">使用原有人格</button>':''}</article>
      <article><h3>灵枢 · 当前人格</h3><p>使用当前独立私有库</p>
        <pre>${h(state.active.prompt||'请先到「当前人格」核对并启用。')}</pre>
        <details><summary>固定约束 · 始终保留</summary><pre>${h(state.core)}</pre></details>
        ${accept?'<button class="btn primary" data-pick="use">使用新版人格</button>':''}</article></div>
    ${state.supported?'<p>选择新版后，灵枢仅在这个助手停止已核对的旧灵魂文件注入，不改动原件和独立的工作规则。</p>':'<p>无法单独停用这个来源。原连接保持暂停，可另用独立入口。</p>'}
    <div class="pr-actions">
      ${inherit && accept?'<button class="btn" data-pick="both">分别保留两个独立人格</button>':''}
      ${!state.supported&&state.active.confirmed?'<button class="btn" data-pick="independent">用当前人格打开独立聊天</button>':''}
      <button class="btn" data-pick="defer">暂不处理</button>
    </div><div data-confirm></div><p role="status"></p>`;
  panel.append(modal);
  const end=new Promise(resolve=>modal.addEventListener('close',()=>{modal.remove();resolve();},{once:true}));
  modal.showModal();
  let saving=false;
  modal.addEventListener('cancel',e=>{if(saving)e.preventDefault();});
  modal.addEventListener('click',async e=>{
    const button=e.target.closest('[data-pick]');
    if(saving||!button || !active()) return;
    const action=button.dataset.pick;
    if(action==='close') {modal.close();return;}
    if(action==='use') {
      const review=modal.querySelector('[data-confirm]');
      review.innerHTML='<p>确认使用灵枢的当前人格？核对前请保留这个窗口，继续后需要新建聊天。</p><button class="btn primary" data-pick="confirm">已核对，使用新版人格</button>';
      review.scrollIntoView({block:'nearest'});
      return;
    }
    saving=true;
    button.disabled=true;
    try {
      if(action==='old'||action==='both') {
        const {inherit}=await import('./inherit.js');
        await inherit(modal,call,key,action,load);
        return;
      }
      if(action==='independent') await call('launch',{id:state.id,host:state.host});
      if(action==='defer') await call('defer',{key});
      if(action==='confirm') await call('use',{key,confirmed:true,stamp:state.stamp});
      modal.close();
      if(active()) await load();
    } catch(e) {
      modal.querySelector('[role=status]').textContent=e.code==='launch_unavailable'?
        '此电脑无法自动打开独立助手，原入口仍暂停。请在「人格管理」选择其他已安装的助手。':e.code==='stale_snapshot'?
        '内容已发生变化，请关闭并重新核对。':'本次选择未完成，请核对来源。助手将保持暂停。';
    } finally {saving=false;button.disabled=false;}
  });
  return end;
}
