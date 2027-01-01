/** 功能名：按写入回执说明实际结果。适用条件：工作台或同一操作的核对返回。
 * 子功能：取消、待批、已保存使用独立提示。不适用条件：不以列表是否可见判断写入结果。 */
export function outcome(result) {
  if(result.status==='cancelled'||result.state==='cancelled') return '已取消，历史保留。';
  if(result.status==='pending') return '已提交，等待批准。';
  return result.status==='saved'?'已保存。':'';
}

/** 功能名：按本次保存号跟踪结果。适用条件：人物、任务、事项页面主动提交。
 * 子功能：记录已点按的操作，断线只读核对，提交成功只重新读列表，明确未保存才允许人工重试。
 * 不适用条件：不在浏览器持久化资料，不代替人类确认变更，不以名字去重。 */
export function saves({root,page,request,notice,active,refresh,restore,advice,reportFailure}) {
  let policy, current, serial=0, reading=false, locked=false;
  const panel=document.createElement('aside');
  panel.className='pr-save';
  panel.setAttribute('role','status');
  panel.dataset.saveStatus='';
  /** 功能名：限制单次等待时间。适用条件：连接卡住没有返回。
   * 子功能：转入只读核对，迟到的原响应不能再次触发提交。不适用条件：超时不能证明没有保存。 */
  async function bounded(command,input) {
    let timer;
    try {
      return await Promise.race([request(command,input),new Promise((_,reject)=>{
        timer=setTimeout(()=>reject(new Error('等待响应超时')),6500);
      })]);
    } finally {clearTimeout(timer);}
  }
  const ready=bounded('save_status',{page}).catch(()=>null);
  /** 功能名：保留按下后新输入的文字。适用条件：重读期间继续操作。
   * 子功能：只在真正改动或转向其他表单时放弃自动跳转。不适用条件：不把后台刷新当成用户输入。 */
  function touched(event) {
    if(panel.contains(event.target)) return;
    if(event.type==='click' && !event.target.closest('button')) return;
    serial++;
    if(current?.button?.isConnected && event.type==='input' && event.target.closest('form')?.contains(current.button)) {
      current.edited=true;
      if(current.result) current.button.disabled=false;
    }
  }
  root.addEventListener('input',touched,true);
  root.addEventListener('click',touched,true);
  /** 功能名：在原页报告保存进度。适用条件：本页仍在前台。
   * 子功能：重绘列表后复用同一提示，按钮只执行明确动作。不适用条件：不渲染输入中的网页代码。 */
  function show(text,actions=[],details='') {
    if(!active()) return;
    const message=document.createElement('span');
    message.textContent=text;
    panel.replaceChildren(message);
    if (details) {
      const box=document.createElement('details'), head=document.createElement('summary');
      head.textContent='查看未保存的输入';
      const body=document.createElement('pre');
      body.textContent=details;
      box.append(head,body);
      panel.append(box);
    }
    for(const [name,action] of actions) {
      const button=document.createElement('button');
      button.type='button';
      button.className='btn';
      button.textContent=name;
      button.onclick=event=>{
        event.stopPropagation();
        if(button.disabled) return;
        button.disabled=true;
        Promise.resolve(action()).catch(()=>{ if(active()) button.disabled=false; });
      };
      panel.append(button);
    }
    if(!root.contains(panel)) root.prepend(panel);
  }
  /** 功能名：记录这个表单是否仍是当前表单。适用条件：操作可能还在路上。
   * 子功能：不依赖异步响应的先后。不适用条件：不能判断资料是否已保存。 */
  const valid=op=>active() && !locked && current===op;
  /** 功能名：拦住超出当前范围的旧提交。适用条件：切换人格或停用会话后再查回执。
   * 子功能：关闭旧表单，提示重新进入。不适用条件：不撤销任何已提交的记录。 */
  function inaccessible(op,info) {
    if(info?.status!=='restricted' && (!info?.policy || (info.policy.persona===op.policy.persona &&
       info.policy.access===op.policy.access)))return false;
    if(valid(op)){
      locked=true;
      op.body=null;
      op.busy=true;
      root.replaceChildren();
      show('当前人格或可用范围已变化。请重新打开页面核对，旧表单不会再次提交。');
    }
    return true;
  }
  /** 功能名：复核未保存表单的可见范围。适用条件：恢复的内容仍显示在当前页。
   * 子功能：只读人格和权限版次，不重取资料。撤权、换页或完成时结束。不适用条件：不对已保存和未打开的表单持续发请求。 */
  function monitor(op){
    if(op.watching)return;
    op.watching=true;
    /** 功能名：核对这次未完成提交的范围。适用条件：用户尚未提交或放弃。
     * 子功能：连接中断保留本地输入，服务明确拒绝时关闭旧表单。不适用条件：不修改权限、回执或资料。 */
    async function check(){
      if(!valid(op)||op.result||!root.isConnected)return;
      if(!op.busy){
        try{
          const info=await bounded('save_status',{page,policy_only:true});
          if(valid(op)&&!op.result&&inaccessible(op,info))return;
        }catch(error){
          if(valid(op)&&!op.result&&['stale_settings','paused','unauthorized','revoked'].includes(error.code)){
            inaccessible(op,{status:'restricted'});
            return;
          }
        }
      }
      if(valid(op)&&!op.result)setTimeout(check,3000);
    }
    setTimeout(check,2500);
  }
  /** 功能名：在恢复页概括已提交输入。适用条件：没有收到保存结果或明确未保存。
   * 子功能：只用当前实例返回的输入内容。不适用条件：不展示内部提交凭证或操作摘要。 */
  function describe(op) {
    const b=op.body?.change||op.body||{};
    return [b.title,b.name,b.caption,b.aliases?.join('\n'),b.plan?.note,b.plan?.owner,b.statement,
      b.label,b.topic,b.content,b.reason].filter(Boolean).join('\n');
  }
  /** 功能名：给列表恢复一次机会。适用条件：已取得最终回执。
   * 子功能：只读取资料，不再发送原写操作。刷新失败给出手工只读入口。不适用条件：不把未确认的操作显示为已保存。 */
  async function readList(op,tries=0) {
    if(!valid(op)) return;
    const text=outcome(op.result);
    /** 功能名：判断表单是否继续编辑。适用条件：保存后的列表正在回读。
     * 子功能：核对页面与输入序号，阻止迟到的结果覆盖新字。不适用条件：不判断保存是否成功。 */
    const changed=()=>!valid(op)||serial!==op.serial;
    try {
      await refresh(op.result,changed,op.body);
      if(valid(op)) show(text+(changed()?'列表已更新，继续编辑的内容已保留。':''));
    } catch {
      if(!valid(op)) return;
      if(tries<2) {
        show(text+'列表还没更新，正在自动刷新。');
        setTimeout(()=>readList(op,tries+1),[440,1200][tries]);
      } else {
        show(text+'列表暂时无法更新，无需再提交。',[['刷新列表',()=>readList(op)]]);
      }
    }
  }
  /** 功能名：锁定已确认操作。适用条件：收到了写入回执或核对成功。
   * 子功能：区分原表单与后续输入，回执独立于列表读取。不适用条件：不批准待批申请。 */
  async function complete(op,result) {
    if(!valid(op)) return;
    op.result=result;
    op.busy=false;
    if(op.button) op.button.disabled=!op.edited;
    show(outcome(result));
    notice(outcome(result));
    await readList(op);
  }
  /** 功能名：核对并清掉本人决定放弃的未保存输入。适用条件：已证实未写入。
   * 子功能：按原回执移除临时表单。不适用条件：不清理已保存或尚在途的请求。 */
  async function discard(op) {
    if(op.retry) await request('save_discard',{page,ref:op.ref,ticket:op.retry});
    if(valid(op)) {
      current=null;
      panel.remove();
      if(op.button) op.button.disabled=false;
    }
  }
  /** 功能名：说明未保存的原因并保留重试入口。适用条件：已确定本次没有落盘。
   * 子功能：改动表单或权限后先核对，重试保留原标记。不适用条件：禁止重试尚在核对的保存。 */
  function failed(op,info) {
    if(!valid(op)) return;
    op.busy=false;
    op.retry=info.ticket;
    if(op.retry)monitor(op);
    const reason=info.reason||op.reason;
    const guard=['save_destination','save_settings','stale_settings','stale_snapshot','request_conflict','person_target','ambiguous_target','disabled',
      'dependency_unknown','matter_archived','matter_missing','paused'].includes(reason);
    op.blocked=guard;
    const permissions=['save_settings','stale_settings','paused'].includes(reason);
    const policyText=info.policy?.mode==='ask'?'人类批准':'完全访问';
    const message=reason==='save_destination'?'原来选择的「'+(op.location||'事项')+'」已改名、移动或归档。请核对最新位置。':
      permissions?'权限或开关已变化'+(info.policy?'，当前为「'+policyText+'」':'')+'。请核对再提交。':
      (advice?.[reason]|| (guard?'原件或保存位置已变更，请核对最新内容。':'已保留输入。'));
    const actions=[];
    if(op.button) op.button.disabled=false;
    const reviewAgain=op.reopened && op.channel==='organize' && op.body?.change?.operation!=='create';
    if(!guard && !reviewAgain && (!op.reopened || op.button?.isConnected) && (!reason || ['delivery_expired','io','busy','unavailable','internal','write_failed'].includes(reason))) {
      actions.push(['重试保存',async()=>{
        if(serial!==op.serial) return show('输入或位置已经变化，请核对当前表单后再保存。');
        await submit(op);
      }]);
    }
    if(guard || !op.button?.isConnected) {
      actions.push(['重新核对',async()=>{
        const response=await request('save_status',{page,ref:op.ref});
        if(!valid(op)||inaccessible(op,response)) return;
        if(response.status==='saved') return complete(op,response.result);
        if(response.status==='checking') return probe(op);
        policy=response.policy;
        const button=await restore(op.body,()=>!valid(op)||serial!==op.serial,true);
        if(!valid(op))return;
        if(!button && serial===op.serial && page!=='tasks'){
          return show('原来选择的内容已变化或不可用。请重新选择，未提交的输入仍可查看。',[],describe(op));
        }
        op.blocked=false;
        show('已核对最新内容。请检查保存位置和输入，再决定是否提交。',[],describe(op));
      }]);
    }
    if(op.retry) actions.push(['放弃本次输入',()=>discard(op)]);
    show('这次没有保存。'+message,actions,describe(op));
    if(reason && advice?.[reason] && reportFailure) reportFailure({code:reason});
    else notice('这次没有保存。'+message);
  }
  /** 功能名：只查询本次保存状态。适用条件：连接中断、重开或用户手动核对。
   * 子功能：按提交号读取，不重复保存；送达时限尚未结束则继续等待。不适用条件：不把读失败当作原操作失败。 */
  async function probe(op,n=0) {
    if(!valid(op)) return;
    op.busy=true;
    show('正在核对保存结果，请勿重复提交。');
    let info;
    try { info=await bounded('save_status',{page,ref:op.ref}); } catch { /* 暂时无法读取 */ }
    if(!valid(op)||inaccessible(op,info)) return;
    if(info?.status==='saved') return complete(op,info.result);
    if(info?.status==='not_saved'||(info?.status==='absent'&&!op.sent)) {
      if (info.body) op.body=info.body;
      if(!op.button && info.body && serial===op.serial) {
        try { op.button=await restore(info.body,()=>!valid(op)||serial!==op.serial,false); }
        catch { /* 已保留的输入仍可从下方查看 */ }
      }
      return failed(op,info);
    }
    if(n<9) setTimeout(()=>probe(op,n+1),Math.min(1050,260+n*130));
    else show('暂时无法核对保存结果，输入已保留。请不要重复提交。',[['重新核对',()=>probe(op)]],describe(op));
  }
  /** 功能名：执行一次用户主动点击。适用条件：新表单或持有人对明确未保存的原表单重试。
   * 子功能：先绑定原表单、去向与回执，真正写操作只发一次。不适用条件：不自动重放超时写入。
   */
  async function submit(op) {
    if(!valid(op)||op.busy) return;
    op.busy=true;
    if(op.button) op.button.disabled=true;
    show('正在保存…');
    let result;
    try {
      const {ref,body,channel}=op;
      const ready=await bounded('save_begin',{ref,page,channel,body,policy:op.policy,retry:op.retry,location:op.location});
      if(!valid(op)) return;
      if(ready.status==='saved') return complete(op,ready.result);
      if(ready.status!=='ready') return probe(op);
      op.sent=true;
      result=await bounded(channel,{...body,_send:{page,ref,ticket:ready.ticket}});
    } catch(error) {
      op.reason=error.code;
      return probe(op);
    }
    return outcome(result)?complete(op,result):probe(op);
  }
  /** 功能名：接收当前表单。适用条件：持有人主动点保存或确认。
   * 子功能：相同未完成操作只核对一次，主动新建的同名记录独立判定。不适用条件：不在权限变化时替用户决定。
   */
  async function send(channel,body,button,location) {
    if(reading||current?.busy||button.disabled) return;
    if(current?.blocked && current.button===button) {
      notice('上次保存条件发生变化，请先点「重新核对」。');
      panel.scrollIntoView({block:'nearest'});
      return;
    }
    button.disabled=true;
    reading=true;
    try {
      if(!policy) policy=(await request('save_status',{page})).policy;
      if(!active()) return;
      if(current && !current.result) {
        const old=current;
        if(old.retry) await discard(old);
        else current=null;
      }
      if(!active()) return;
      const op={ref:crypto.randomUUID(),channel,body,button,policy,serial,location};
      current=op;
      await submit(op);
    } catch {
      if(active()) {
        show('暂时读不到当前状态，保留了输入。请重新核对。',[['重新核对',()=>start(true)]]);
        button.disabled=false;
      }
    } finally {reading=false;}
  }
  /** 功能名：重开时找回最近一次操作。适用条件：页面首次载入或连接恢复。
   * 子功能：只在当前人格内重查原回执，已保存时给出原件入口，未确认时恢复输入。不适用条件：不在打开页面时写资料。 */
  async function start(again=false) {
    const info=again?await request('save_status',{page}):await ready;
    if(!info || !active() || current) return;
    policy=info.policy;
    if(!info.ref) return;
    const op={...info,serial,sent:true,reopened:true};
    current=op;
    if(info.status==='saved') show('上次操作'+outcome(info.result),[['查看结果',()=>readList(op)]]);
    else await probe(op);
  }
  return {send,start,busy:()=>!!current?.busy,locked:()=>locked};
}
