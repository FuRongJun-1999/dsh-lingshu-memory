import { icon as i, logo, esc as h } from './icons.js';
import * as view from './access-view.js';

const root = document.querySelector('#root');
const modal = document.querySelector('#modal');
const tools = document.querySelector('#tools');
let token = location.hash.slice(1);
history.replaceState(null, '', location.pathname);
document.querySelector('#logo').innerHTML = logo;
document.querySelector('#lock').innerHTML = i('lock',15) + ' 锁定';
import {posts,admits,permitsLevel} from './duty.js';

const reasons = {
  duty: '请核对岗位、任务编号与密级。',
  duty_change: '已签发的任务不能移除或改派，请登记新会话。',
  duty_right: '请先取消与岗位冲突的写入、复核、迁入或维护权限。任务会话不能维护整户。',
  duty_ceiling: '请重新选择此岗位可用的密级。',
  audience: '已超过首批成员上限。请为新增的协作关系使用新范围。',
  principal: '请为所有旧会话补全主体和执行人类别，或明确停用。',
  kind_conflict: '同一编号的身份类别必须一致。持有人只能登记为人类。',
  human_required: '自动角色不能复核、迁入或维护。请重新核对执行人。',
  holder_key: '持有人密钥未通过核验。请回到终端检查。',
  key_exists: '密钥位置已有文件。请在终端检查账户和密钥，切勿覆盖。',
  pending: '已有待处理的提案，请先在原页面结清或等它到期。',
  expired: '提案已失效，请重新预览。',
  session_reuse: '已停用的编号不能复用，在册会话不能更换主体。',
  operator_change: '已登记的会话不能换执行人。请使用新的会话编号。',
  stale_access: '授权已经换版。请在终端核对新版本，重新打开私有链接。',
  import_pending: '有未完成的迁入。请先完成或回退迁入，再重新预览。',
  no_session: '请先登记至少一个会话。',
  duplicate_session: '会话编号已在使用，请填写其他编号。',
  self_scope: '同一主体的个人库读取范围必须一致。请核对该主体的全部会话。',
  unchanged: '没有需要签发的变化。',
  access_capacity: '授权表超出容量上限，请先核对容量及移交方案。',
  access: '每个会话最多参加 8 个额外读取范围，授权名单也有大小限制。',
  unavailable: '无法确认当前状态。请在终端核对账本与密钥，勿直接重试。',
  locked: '本页已锁定。请回到持有人终端重新启动授权台。',
  session: '请使用持有人终端打印的完整私有链接打开授权台。'
};

let base, selected, draft, retired, plan, end, due, ticker, polling, flash;
let busy = false;

/** 功能名：向独立本机服务提交表单。适用条件：从启动终端取得本页临时标记。
 * 子功能：只发送明示操作与必要字段，响应失败只用固定提示。不适用条件：签发、重试或存储访问凭据。 */
async function api(op, data={}) {
  const result = await fetch('/api', {
    method:'POST', credentials:'omit', cache:'no-store', redirect:'error',
    headers:{'Content-Type':'application/json','X-Lingshu':token},
    body:JSON.stringify({op, ...data})
  });
  const body = await result.json();
  if (!result.ok) throw new Error(body.error);
  return body;
}

/** 功能名：清除本机工作区。适用条件：主动锁定、超时或无法验证当前版。
 * 子功能：清空页面、表单、临时状态和定时器。不适用条件：撤销已经生效的授权。 */
function clear(reason) {
  clearInterval(ticker);
  clearTimeout(polling);
  clearTimeout(flash);
  token = '';
  base = draft = selected = retired = plan = null;
  modal.close();
  modal.replaceChildren();
  tools.hidden = true;
  document.querySelector('#toast').hidden = true;
  root.innerHTML = `<div class="card blank start">${i('lock',34)}<h2>授权台未连接</h2>
    <p>${h(reasons[reason] || reasons.unavailable)}</p></div>`;
}

/** 功能名：告知暂存结果。适用条件：某个本地编辑动作完成或被拒绝。
 * 子功能：即时读屏提示，不遮盖确认页。不适用条件：作为签发凭证。 */
function tell(text) {
  const el = document.querySelector('#toast');
  el.textContent = text;
  el.hidden = false;
  clearTimeout(flash);
  flash = setTimeout(() => { el.hidden = true; }, 4300);
}

/** 功能名：显示可纠正的输入问题。适用条件：页面请求或修改失败。
 * 子功能：允许修订草稿，失去访问资格时立即清屏。不适用条件：展示服务器原始异常。 */
function error(err) {
  const code = err.message;
  if (['locked','session','holder_key','stale_access','key_exists'].includes(code)) return clear(code);
  const line = reasons[code] || reasons.unavailable;
  if (!modal.open) return tell(line);
  const el = modal.querySelector('#error');
  el.textContent = line;
  el.hidden = false;
  el.scrollIntoView({block:'nearest'});
}

/** 功能名：打开本机编辑步骤。适用条件：本次只做一件变更或核对。
 * 子功能：重置旧表单，保持焦点和对话框边界。不适用条件：后台执行用户未选择的操作。 */
function show(content) {
  modal.innerHTML = content;
  if (!modal.open) modal.showModal();
  modal.querySelector('.content').scrollTop = 0;
  const first = modal.querySelector('input[type=text]:not([readonly])') || modal.querySelector('select');
  first?.focus();
}

/** 功能名：计算草案改动。适用条件：已加载可信账户视图。
 * 子功能：对照任务与原行，记录待停用、编辑及新增的不同编号。不适用条件：代替最终逐权比较。 */
function pending() {
  const ids = new Set(retired.keys());
  const prior = new Map(base.rows.map(r => [r.session, r]));
  for (const r of draft) {
    const original = prior.get(r.session);
    if (!original || ['task','level','role'].some(k=>original.duty?.[k]!==r.duty?.[k]) ||
      Object.keys(original).some(key => key !== 'grants' && key !== 'duty' && original[key] !== r[key]) ||
      Object.keys(original.grants).length !== Object.keys(r.grants).length ||
      Object.keys(r.grants).some(s => String(original.grants[s]) !== String(r.grants[s]))) ids.add(r.session);
  }
  return ids;
}

/** 功能名：刷新会话选择器。适用条件：目录搜索、选择或变更后。
 * 子功能：过滤主体、执行人与会话，标明草案数量。不适用条件：查找记忆内容。 */
function list() {
  const text = document.querySelector('#find').value.trim().toLowerCase();
  const rows = draft.filter(r => [r.session,r.subject,r.operator].some(s => s.toLowerCase().includes(text)));
  document.querySelector('#list').innerHTML = draft.length || retired.size ?
    view.directory(rows,selected,pending(),retired.values()) : '<p class="blank">还没有登记会话</p>';
  document.querySelector('#count').textContent = draft.length;
}

/** 功能名：渲染本地权限。适用条件：会话目录和草稿发生变化。
 * 子功能：分开处理选中项、在册原件和未登记的会话。不适用条件：自动授权或自动保存。 */
function render() {
  list();
  const changed = pending().size;
  const row = draft.find(r => r.session === selected);
  const original = base.rows.find(r => r.session === selected);
  const count = row ? draft.filter(r => r.subject === row.subject).length : 0;
  document.querySelector('#editor').innerHTML = view.editor(row, original, count);
  document.querySelector('#undo').hidden = !changed;
  document.querySelector('#preview').disabled = !changed && base.mode !== 'enroll';
  document.querySelector('#preview').innerHTML = '预览变更' + (changed ? ' · ' + changed : '') + i('arrow');
  const missing = draft.filter(r => !r.operator).length;
  document.querySelector('#notice').innerHTML = missing ? `<p class="warn">还有 ${missing} 个旧会话待登记。请逐个补全身份，或明确停用。</p>` : '';
}

/** 功能名：撤回本页全部修改。适用条件：首次进入、确认放弃或已取得新签发版。
 * 子功能：从已核对原表重建可编辑草案。不适用条件：回滚已经生效的授权版。 */
function reset() {
  draft = structuredClone(base.rows);
  retired = new Map();
  if (!draft.some(r => r.session === selected)) selected = draft[0]?.session;
  root.innerHTML = view.shell(base);
  document.querySelector('#find').addEventListener('input',list);
  render();
}

/** 功能名：加载当前生效授权。适用条件：私有页面首次连接或已获终端批准。
 * 子功能：校准剩余时限并恢复相应会话。不适用条件：复用上一页面的凭据。 */
async function load() {
  const data = await api('state');
  if (!token) return;
  base = data;
  end = Date.now() + data.ttl * 1000;
  tools.hidden = false;
  reset();
  clock();
}

/** 功能名：保存会话身份草案。适用条件：本地表单字段通过语法要求。
 * 子功能：拒绝重号，提示同主体联动，明确清除不适用的人工权利。不适用条件：代替后台核对身份连续性。 */
function enroll(data) {
  const id = data.get('session');
  const prior = draft.find(r => r.session === selected);
  const editing = modal.dataset.editing === 'yes';
  if (retired.has(id) || draft.some(r => r.session === id && (!editing || prior !== r))) throw new Error('duplicate_session');
  const subject = data.get('subject');
  const subject_kind = data.get('subject_kind');
  const operator = data.has('same') ? subject : data.get('operator');
  const operator_kind = data.has('same') ? subject_kind : data.get('operator_kind');
  const people = new Map([[base.holder,'human']]);
  for (const r of [...draft.filter(x => !editing || x !== prior), {subject,subject_kind,operator,operator_kind}]) {
    for (const [person,kind] of [[r.subject,r.subject_kind],[r.operator,r.operator_kind]]) {
      if (!kind) continue;
      if (people.has(person) && people.get(person) !== kind) throw new Error('kind_conflict');
      people.set(person,kind);
    }
  }
  const grants = editing ? structuredClone(prior.grants) : {};
  if (editing && prior.session !== id) {
    grants['session:' + id] = grants['session:' + prior.session];
    delete grants['session:' + prior.session];
  }
  grants['session:' + id] ??= [];
  if (editing && subject !== prior.subject) delete grants['self:' + prior.subject];
  const self = 'self:' + subject;
  if (draft.some(r => r.grants[self]) && !grants[self]) {
    grants[self] = [];
    tell('该主体已开启个人库。新增会话也将可读，请在预览中核对。');
  }
  if (operator_kind !== 'human') {
    if ((editing && prior.maintain) || Object.values(grants).some(rr => rr.includes('review') || rr.includes('import'))) {
      tell('当前执行人不能保留人工权限。草稿已移除复核、迁入和维护权，请核对预览。');
    }
    for (const scope of Object.keys(grants)) grants[scope] = grants[scope].filter(k => k === 'write');
  }
  const next = {session:id,subject,subject_kind,operator,operator_kind,grants,...(editing && prior.duty ? {duty:prior.duty} : {}),maintain:Boolean(editing && prior.maintain && operator_kind === 'human')};
  if (editing) draft[draft.indexOf(prior)] = next;
  else draft.push(next);
  selected = id;
  document.querySelector('#find').value = '';
}

/** 功能名：确定可加入的分组。适用条件：为当前会话选择项目或共享范围。
 * 子功能：列出本批建立或初始名单允许的组。不适用条件：扩大已签发的上限。 */
function options(row) {
  const all = new Set([...Object.keys(base.ceilings), ...draft.flatMap(r => Object.keys(r.grants))]);
  return [...all].filter(s => /^(shared|project):/.test(s) && !row.grants[s] &&
    (!base.ceilings[s] || base.ceilings[s].includes(row.session))).sort();
}

/** 功能名：结清已送审提案。适用条件：终端裁决已到达或原案失效。
 * 子功能：签发后重载并展示版次回执，拒绝后保留编辑草稿。不适用条件：替 DSH 自动更新连接。 */
async function finish(result) {
  const previous = plan;
  clearTimeout(polling);
  plan = null;
  modal.close();
  if (result.status === 'issued') {
    await load();
    if (!base) return;
    if (base.stamp !== result.stamp) return clear('stale_access');
    show(view.panel('第 ' + result.revision + ' 版授权已生效', `
      <p>持有人 ${h(base.holder)} 已批准提案 ${h(result.ticket)}，当前有 ${base.rows.length} 个会话。</p>
      ${previous.mode !== 'manage' ? '<p class="tip">密钥已写入启动时指定的独立位置。下次用同一文件启动，去掉首次登记选项。</p>' : ''}
      <p>请为仍需使用的 DSH 会话重新准备绑定，在宿主侧单独确认连接。原连接与旧游标已失效。此处不会切换运行中的 DSH。</p>
      <p class="help">签发摘要</p><code>${h(result.stamp)}</code>`));
  } else if (result.status === 'denied') tell('持有人已拒绝。权限未变，草稿已保留。');
  else if (result.status === 'failed') error(new Error(result.reason));
  else if (result.status !== 'cancelled') tell(reasons.expired);
}

/** 功能名：读取提案结果。适用条件：用户已主动送审，等待终端返回。
 * 子功能：按唯一编号查询，忽略撤销后的旧应答。不适用条件：代答或重复送审。 */
async function poll(ticket) {
  if (ticket !== plan?.ticket) return;
  try {
    const result = await api('result', {ticket});
    if (ticket !== plan?.ticket) return;
    if (result.status !== 'waiting') return await finish(result);
    polling = setTimeout(() => poll(ticket), 680);
  } catch (err) {
    if (ticket === plan?.ticket) clear(err.message);
  }
}

/** 功能名：退出弹窗并结清预览。适用条件：取消按钮或按下 Esc。
 * 子功能：撤销服务端待办，处理终端恰好签发的情况。不适用条件：用关窗回滚已签发版。 */
async function close() {
  if (!plan) return modal.close();
  const ticket = plan.ticket;
  let result;
  try { result = await api('cancel', {ticket}); }
  catch (err) {
    if (err.message !== 'expired') throw err;
    result = await api('result', {ticket});
  }
  if (plan?.ticket === ticket) await finish(result);
}

/** 功能名：响应授权页按钮。适用条件：已加载当前版，用户选择会话或发起有明确范围的操作。
 * 子功能：隔离登记、任务、移除、停用和送审前预览。不适用条件：直接批准或构造后台签发参数。 */
async function act(button) {
  const {act, id, scope} = button.dataset;
  const row = draft.find(r => r.session === selected);
  const before = base.rows.find(r => r.session === selected);
  if (act === 'lock') {
    try { await api('lock'); } finally { clear('locked'); }
    return;
  }
  if (act === 'close') return close();
  if (act === 'duty') return show(view.dutyForm(row,before));
  if (act === 'unduty' && !before?.duty) {delete row.duty; return render();}
  if (act === 'explain') return show(view.explain(base));
  if (act === 'reset') return show(view.panel('放弃本页全部更改？','<p>还原到上次签发版，未送审的编辑将丢失。</p>','reset','放弃更改'));
  if (act === 'add' || act === 'edit') {
    modal.dataset.editing = act === 'edit' ? 'yes' : 'no';
    return show(view.enrollment(act === 'edit' ? row : null, Boolean(act === 'edit' && before)));
  }
  if (act === 'retire') {
    const note = before ? '签发后会话将失去全部权限，编号不能再使用。记录不会删除。送审前可以撤销。' : '只会移除这份未签发的草稿。';
    return show(view.panel(before ? '停用此会话？' : '移除会话草稿？',
      `<p>${h(selected)}</p><p>${note}</p>`,'retire',before ? '列为待停用' : '移除草稿'));
  }
  if (act === 'choose') selected = id;
  if (act === 'restore') {
    draft.push(retired.get(id));
    retired.delete(id);
    selected = id;
    syncSelf(draft.find(r => r.session === id));
  }
  if (act === 'group') return show(view.groupPicker(options(row)));
  if (act === 'remove') delete row.grants[scope];
  if (act === 'preview') {
    const data = await api('preview', {stamp:base.stamp,draft:{rows:draft,retire:[...retired.keys()]}});
    if (!token) return;
    plan = data;
    due = Date.now() + data.ttl * 1000;
    return show(view.preview(data));
  }
  render();
}

/** 功能名：恢复同主体联动。适用条件：撤销待停用操作时其他会话可能已编辑。
 * 子功能：按当前同主体设置重新核对个人库，不新增人工操作权。不适用条件：恢复已永久停用的编号。 */
function syncSelf(row) {
  const other = draft.find(r => r !== row && r.subject === row.subject);
  if (!other) return;
  const scope = 'self:' + row.subject;
  if (other.grants[scope]) row.grants[scope] ??= [];
  else delete row.grants[scope];
}

/** 功能名：处理本次编辑和送审。适用条件：必填字段通过浏览器初检。
 * 子功能：明确更新任务及授权草稿或送交服务端已冻结提案的编号。不适用条件：传递密钥和终端决定。 */
async function submit(form) {
  const data = new FormData(form);
  const row = draft.find(r => r.session === selected);
  switch (form.dataset.form) {
    case 'duty': {
      const role=data.get('post'),level=data.get('level');
      if(!level) throw new Error('duty_ceiling');
      if(row.maintain || Object.values(row.grants).flat().some(k=>!admits(role,k))) throw new Error('duty_right');
      row.duty={task:data.get('task'),role,level};
      break;
    }
    case 'enroll': enroll(data); break;
    case 'reset': reset(); break;
    case 'group': {
      const scope = data.get('known') || data.get('kind') + ':' + data.get('group');
      if (row.grants[scope]) {
        modal.querySelector('#error').textContent = '该会话已具备此读取范围。';
        modal.querySelector('#error').hidden = false;
        return;
      }
      if (base.ceilings[scope] && !base.ceilings[scope].includes(selected)) throw new Error('audience');
      row.grants[scope] = [];
      tell('已添加到草稿。需要协作的其他会话也要加入此范围。');
      break;
    }
    case 'retire':
      draft = draft.filter(r => r !== row);
      if (base.rows.some(r => r.session === selected)) retired.set(selected, row);
      selected = draft[0]?.session;
      break;
    case 'submit': {
      const ticket = plan.ticket;
      await api('submit',{ticket});
      if (!token) return;
      show(view.waiting(plan));
      clock();
      return poll(ticket);
    }
    default: return close();
  }
  modal.close();
  render();
}

/** 功能名：响应权限勾选。适用条件：用户明确选择本页范围、身份与动作。
 * 子功能：显示岗位限制，同步同主体个人库读取，关闭时去除对应操作权，并保留键盘焦点。不适用条件：静默修改其他主体。 */
function change(el) {
  const {change, scope} = el.dataset;
  if (!change) return;
  if (change === 'post') {
    const field=el.form.elements.level;
    for(const option of field.options) option.disabled=!permitsLevel(el.value,option.value);
    if(!permitsLevel(el.value,field.value)) field.selectedIndex=-1;
    modal.querySelector('#duty-hint').textContent=posts[el.value][1];
    return;
  }
  if (change === 'same' || change === 'known') {
    const field = document.querySelector(change === 'same' ? '#delegate' : '#new-group');
    field.hidden = field.disabled = change === 'same' ? el.checked : Boolean(el.value);
    return;
  }
  const row = draft.find(r => r.session === selected);
  if (change === 'maintain') row.maintain = el.checked;
  if (change === 'right') {
    const set = new Set(row.grants[scope]);
    if (el.checked) set.add(el.value);
    else set.delete(el.value);
    row.grants[scope] = ['write','review','import'].filter(k => set.has(k));
  }
  if (change === 'self') {
    const own = 'self:' + row.subject;
    for (const r of draft.filter(r => r.subject === row.subject)) {
      if (el.checked) r.grants[own] = [];
      else delete r.grants[own];
    }
  }
  render();
  const next = [...document.querySelectorAll('#editor input')].find(n =>
    n.dataset.change === change && n.dataset.scope === scope && n.value === el.value);
  next?.focus({preventScroll:true});
}

/** 功能名：提示本次操作时限。适用条件：本机授权台已打开。
 * 子功能：到期自动清屏，送审不延长时限。不适用条件：代替持有人进程检查有效期。 */
function clock() {
  if (!end) return;
  const now = Date.now();
  if (now >= end) return clear('locked');
  const time = Math.ceil((end - now)/1000);
  document.querySelector('#timer').innerHTML = i('clock',15) + ' ' +
    String(Math.floor(time/60)).padStart(2,'0') + ':' + String(time%60).padStart(2,'0');
  const countdown = document.querySelector('#countdown');
  if (countdown) countdown.textContent = '剩余 ' + Math.max(0, Math.ceil((due-now)/1000)) + ' 秒';
}

/** 功能名：串行操作本页。适用条件：有效页面内请求编辑或送审。
 * 子功能：防止快速重复提交，共用固定错误提示。不适用条件：隐式重试不确定的签发结果。 */
async function once(work) {
  if (busy || !base) return;
  busy = true;
  try { await work(); } catch (err) { error(err); } finally { busy = false; }
}

/** 功能名：在原标签页重新打开终端链接。适用条件：未连接时浏览器只改变地址片段。
 * 子功能：重新载入并核对本机服务，已连接时清除新片段并保留草稿。不适用条件：解除服务端锁定或恢复过期提案。 */
function reopenLink() {
  if (!token && /^#[a-f0-9]{64}$/.test(location.hash)) {
    location.reload();
    return;
  }
  history.replaceState(null, '', location.pathname);
}

window.addEventListener('hashchange', reopenLink);
document.addEventListener('click', e => {
  const button = e.target.closest('button[data-act]');
  if (button) once(() => act(button));
});
modal.addEventListener('cancel', e => { e.preventDefault(); once(close); });
modal.addEventListener('submit', e => { e.preventDefault(); once(() => submit(e.target)); });
document.addEventListener('change', e => { if (base) change(e.target); });

if (/^[a-f0-9]{64}$/.test(token)) {
  ticker = setInterval(clock,1000);
  load().catch(err => clear(err.message));
} else clear('session');
