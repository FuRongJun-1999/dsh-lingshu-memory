import { icon as i, esc as h } from './icons.js';

import {posts,levels,admits,identify,permitsLevel,notesOnly} from './duty.js';

const types = { human: '人类', ai: 'AI', designer: 'AI 设计者', service: '程序' };
const icons = { session: 'message', self: 'contacts', project: 'folder', shared: 'network' };
const names = { session: '本次会话', self: '个人库', project: '项目', shared: '共享' };
const verbs = { write: '写入', review: '复核', import: '迁入' };
const modes = { new: '新建账户', enroll: '首次接管', manage: '已签发' };

/** 功能名：区分会话角色。适用条件：编号和分类由已核视图或草案提供。子功能：配色和图形共同区分角色。不适用条件：证明真人在场。 */
function identity(id, kind, label) {
  const image = { human: 'contacts', ai: 'spark', designer: 'edit', service: 'plugin' }[kind] || 'duty';
  return `<div class="identity"><span class="tile ${h(kind)}">${i(image, 21)}</span>
    <div><span class="sub">${label}</span><strong>${h(id || '请指定')}<span class="tag">${types[kind] || '待登记'}</span></strong></div></div>`;
}

/** 功能名：展示持有人和授权版次。适用条件：本机页面已通过会话核验。
 * 子功能：分开固定的裁决人、账户、当前版和未送审变更。不适用条件：从页面改动持有人。 */
export function shell(state) {
  const intent = state.mode === 'manage' ? '更改先留在本页草稿中，持有人在本机终端确认后才生效。'
    : '先登记主体与执行人，再分配权限。持有人首次确认时将创建独立密钥。';
  return `<div class="heading">
      <div><h1>会话与权限</h1><p>${intent}</p></div>
      <div class="row actions"><button id="undo" class="quiet" data-act="reset" hidden>${i('undo',16)} 放弃更改</button>
        <button class="primary" id="preview" data-act="preview">预览变更 ${i('arrow')}</button></div>
    </div>
    <section class="authority" aria-label="裁决与账户">
      <span class="seal">${i('lock',23)}</span>
      <div><span class="sub">人类持有人 · 最终签发</span><strong>${h(state.holder)}</strong></div>
      <div><span class="sub">受管账户</span><strong>${h(state.account)}</strong></div>
      <div><span class="sub">当前授权</span><strong>${state.revision ? '第 ' + state.revision + ' 版' : '尚未签发'} <span class="status">${modes[state.mode]}</span></strong></div>
      <button class="link" data-act="explain">权责说明 ${i('right',15)}</button>
    </section>
    <div id="notice" role="status"></div>
    <div class="workspace">
      <aside class="card" aria-label="授权会话">
        <div class="line"><h2>会话 <span id="count"></span></h2><button class="link" data-act="add">${i('plus',16)} 登记会话</button></div>
        <label class="search">${i('search',17)}<input id="find" type="search" aria-label="查找会话、主体或执行人" placeholder="搜索会话、主体或执行人" autocomplete="off"></label>
        <nav id="list" aria-label="会话列表"></nav>
      </aside>
      <section class="card" id="editor" aria-label="会话权限详情"></section>
    </div>
    <footer>${i('lock',15)} 仅本机使用 · 页面不读取记忆正文 · ${state.withdrawals} 项撤回登记保持不变</footer>`;
}

/** 功能名：显示会话目录。适用条件：持有人筛选本页草稿。
 * 子功能：指出待补身份、未提交和待停用会话，允许撤销。不适用条件：替用户判断谁应得到权限。 */
export function directory(items, selected, pending, dropped) {
  let html = items.map(row => {
    const id = row.session;
    const tag = !row.operator ? '待登记' : pending.has(id) ? '已编辑' : '';
    return `<button class="item" data-act="choose" data-id="${h(id)}" aria-current="${id === selected}">
      <span class="bubble">${i('message',18)}</span><span class="item-label"><b>${h(id)}</b>
      <small>${h(row.subject)} · ${h(row.operator || '待指定执行人')}</small></span>
      ${tag ? `<span class="flag">${tag}</span>` : i('right',15)}</button>`;
  }).join('');
  if (!html) html = '<p class="blank">没有匹配的会话</p>';
  for (const row of dropped) {
    html += `<button class="restore" data-act="restore" data-id="${h(row.session)}"><span>待停用 · ${h(row.session)}</span>${i('undo',15)} 撤销</button>`;
  }
  return html;
}

/** 功能名：展示首次登记向导。适用条件：当前没有可编辑的会话。
 * 子功能：说明如何为人类、AI 和复核人分工。不适用条件：自动创建示例身份。 */
function empty() {
  return `<div class="blank start">
    <div class="sketch" aria-hidden="true"><span>${i('contacts',28)}</span>${i('link',21)}<span>${i('spark',27)}</span></div>
    <h2>从一个会话开始</h2>
    <p>先确认记忆属于谁、由谁操作。<br>新会话默认只能读取自己的会话记录。</p>
    <button class="primary" data-act="add">${i('plus',17)} 登记会话</button>
    <button class="link" data-act="explain">如何让 AI 代写、人类复核？</button></div>`;
}

/** 功能名：呈现单个范围的读写资格。适用条件：编辑当前会话的职责。
 * 子功能：固定读权，限制岗位与人工动作，为每项权限提供可访问名称。不适用条件：改变历史记录的原读者上限。 */
function permission(row, scope, human) {
  const kind = scope.split(':')[0];
  const title = names[kind];
  const group = ['project','shared'].includes(kind);
  const rights = row.grants[scope];
  return `<tr><th scope="row"><div class="scope">${i(icons[kind],17)}
      <span><b>${title}</b><code>${h(scope)}</code></span></div></th>
    <td><span class="read" aria-label="允许读取">${i('check',17)}</span></td>
    ${Object.entries(verbs).map(([key, label]) => {
      const blocked = (!human && key !== 'write') || !admits(row.duty?.role,key);
      const name = h(scope + ' ' + label);
      return `<td><label class="box" title="${blocked ? '该岗位或执行人类别不可获得此权' : name}">
        <input type="checkbox" data-change="right" data-scope="${h(scope)}" value="${key}"
          aria-label="${name}" ${rights.includes(key) ? 'checked' : ''} ${blocked ? 'disabled' : ''}></label></td>`;
    }).join('')}
    <td>${group ? `<button class="remove" data-act="remove" data-scope="${h(scope)}" aria-label="移除 ${h(scope)}" title="移除此范围">${i('minus',15)}</button>` : ''}</td></tr>`;
}

/** 功能名：绘制权限编辑区。适用条件：选定一个会话，或尚无会话。
 * 子功能：分开工作身份、归属和操作人，解释组联动、人工职责与不可逆停用。不适用条件：绕过签发器直接改写账本。 */
export function editor(row, original, count) {
  if (!row) return empty();
  const human = row.operator_kind === 'human';
  const fixed = Boolean(original?.operator);
  const self = Boolean(row.grants['self:' + row.subject]);
  const privateScope = 'session:' + row.session;
  const status = !original ? '新会话' : !row.operator ? '身份待补' : '在册会话';
  const same = Object.values(row.grants).some(rr => rr.includes('write') && rr.includes('review'));
  const lines = Object.keys(row.grants).sort((a,b) => {
    if (a === privateScope) return -1;
    if (b === privateScope) return 1;
    return a.localeCompare(b);
  });
  return `<div class="line top"><div><span class="eyebrow">${status}</span><h2>${h(row.session)}</h2></div>
      <button data-act="retire" class="danger">${i('minus',16)} ${original ? '停用会话' : '移除草稿'}</button></div>
    <div class="roles">
      ${identity(row.subject, row.subject_kind, '记忆主体')}
      <span class="split">${i('link',16)}</span>${identity(row.operator, row.operator_kind, '实际执行人')}
      ${fixed ? `<span class="fixed" title="主体和执行人已固定，换人请新建会话">${i('lock',15)} 已固定</span>` :
        `<button data-act="edit" class="link">${i('edit',15)} ${row.operator ? '编辑身份' : '补全身份'}</button>`}
    </div>
    <div class="post-summary">
      <div><b>${h(identify(row.duty))}</b><small>${row.duty ? posts[row.duty.role][1] : '可单独限定岗位、任务和可读密级。'}</small></div>
      <button class="quiet" data-act="duty">${row.duty ? '调整岗位' : '限定任务'}</button>
      ${row.duty && !original?.duty ? '<button data-act="unduty" class="link">取消本次限定</button>' : ''}
    </div>
    <div class="line title"><h3>读取范围与操作权</h3>
      <button class="quiet" data-act="group">${i('plus',16)} 添加项目或共享</button></div>
    <label class="personal"><input type="checkbox" role="switch" data-change="self" ${self ? 'checked' : ''}>
      <span><b>允许读取个人库</b><small>${self ? '已开启' : '已关闭'} · 受管账户内，切换影响同主体的 ${count} 个会话 · self:${h(row.subject)}</small></span></label>
    <div class="matrix"><table>
      <thead><tr><th scope="col">记忆范围</th><th scope="col">读取</th><th scope="col">写入</th><th scope="col">复核</th><th scope="col">迁入</th><th scope="col" aria-label="移除"></th></tr></thead>
      <tbody>${lines.map(s => permission(row,s,human)).join('')}</tbody>
    </table></div>
    <p class="help">${i('duty',16)} ${row.duty ? '任务内只可同级写入，受岗位限制。' : '写入包含订正与撤回。'}${human ? '复核包含核准与重开。' : '复核、迁入和维护仅限登记为人类的执行人。'}</p>
    ${same ? '<p class="warn">此会话可写入和复核同一范围。本人核准不能计作独立复核。</p>' : ''}
    <label class="maintain"><input type="checkbox" data-change="maintain" ${row.maintain ? 'checked' : ''} ${human && !row.duty ? '' : 'disabled'}>
      允许维护整户索引 <span class="sub">单独授权 · 不增加正文读权</span></label>`;
}

/** 功能名：生成登记输入框。适用条件：会话、主体、执行人或分组编号。
 * 子功能：限制为可复核的稳定短编号，固定既有归属。不适用条件：收集密码或个人描述。 */
function field(name, label, value, sample, fixed=false) {
  return `<label>${label}<input name="${name}" type="text" required maxlength="96" value="${h(value)}"
    pattern="[a-zA-Z0-9][a-zA-Z0-9_.\\-]{0,95}" placeholder="${sample}" ${fixed ? 'readonly' : ''}></label>`;
}

/** 功能名：预览任务限制。适用条件：持有人在授权草稿选择一个会话。
 * 子功能：明确岗位、任务、密级以及对既有读权的影响。不适用条件：自动推断级别、迁移未分级旧件或自动签发。 */
export function dutyForm(row,original) {
  const v=row.duty || {role:'guest',task:'',level:'internal'};
  return panel('岗位与任务',`
    <p>本次只限定会话 <b>${h(row.session)}</b>，原有操作权仍需单独勾选。</p>
    ${field('task','任务编号',v.task,'例如 book-7',Boolean(original?.duty))}
    <div class="duty-pair">
      <label>工作岗位<select name="post" data-change="post">${Object.entries(posts).map(([k,[name]])=>`<option value="${k}" ${k===v.role?'selected':''}>${name}</option>`).join('')}</select></label>
      <label>可读上限及写入密级<select name="level" required>${Object.entries(levels).map(([k,name])=>`<option value="${k}" ${k===v.level?'selected':''} ${!permitsLevel(v.role,k)?'disabled':''}>${name}</option>`).join('')}</select></label>
    </div>
    <p id="duty-hint" class="tip" aria-live="polite">${posts[v.role][1]}</p>
    <p>仅能读取原范围内同任务、不高于所选密级的记录。公开级也受原读者名单限制。受限用于错误处置，只供查证。私人件仅原会话可读。</p>
    <p class="warn">本机明文保存，密级只限制应用内访问。签发后普通记录和自我六问不可见。换任务需新会话。</p>`,'duty','保存到草稿');
}

/** 功能名：选择登记类别。适用条件：由持有人明确分类。
 * 子功能：强制选择并提示未知类别。不适用条件：按名字推断类别。 */
function role(name, value) {
  return `<label>身份类别<select name="${name}" required
    aria-label="${name === 'subject_kind' ? '记忆主体' : '实际执行人'}的身份类别" aria-describedby="identity-help">
    <option value="">请选择</option>${Object.entries(types).map(([id, label]) =>
    `<option value="${id}" ${id === value ? 'selected' : ''}>${label}</option>`).join('')}</select></label>`;
}

/** 功能名：构造独立对话框。适用条件：页面请求一次本机编辑或核对。
 * 子功能：统一标题、取消与确认入口和错误提示。不适用条件：将按钮等同于最终批准。 */
export function panel(title, body, action='', label='知道了', cancel='取消') {
  return `<form autocomplete="off" data-form="${action}">
    <div class="line"><h2 id="dialog-title">${title}</h2>
    <button type="button" data-act="close" aria-label="关闭">${i('close')}</button></div>
    <section class="content">${body}<p role="alert" id="error" hidden></p></section>
    <div class="buttons">${action ? `<button type="button" class="quiet" data-act="close">${cancel}</button>` : ''}
      <button class="${action === 'retire' ? 'destructive' : 'primary'}" type="submit">${label}</button></div>
    </form>`;
}

/** 功能名：编辑会话与受托关系。适用条件：登记新会话或补齐旧版会话。
 * 子功能：会话归属和执行人分别选择，保存前说明固定条件。不适用条件：为在册操作者换号。 */
export function enrollment(row, fixed) {
  const same = Boolean(row?.operator && row.operator === row.subject);
  return panel(row ? '登记身份' : '登记会话', `
    <p>使用可信宿主提供的编号。只填字母、数字、点、短横线或下划线，首位为字母或数字。</p>
    ${field('session','会话编号',row?.session,'例如 dsh-notes',fixed)}
    <div class="fields">${field('subject','记忆主体 · 记忆属于谁',row?.subject,'例如 atlas',fixed)}
      ${role('subject_kind',row?.subject_kind)}</div>
    <p id="identity-help" class="sub">普通助手选 AI，负责设计的 AI 选「AI 设计者」。真人选人类，自动脚本选程序。类别由持有人登记，登录身份仍由宿主核实。</p>
    <label class="together"><input type="checkbox" name="same" data-change="same" aria-describedby="same-help" ${same ? 'checked' : ''}>主体亲自操作</label>
    <p id="same-help" class="sub">勾选后沿用主体的编号和类别。助手代写或由人复核时，请取消勾选并填写实际操作者。同一编号只能有一种类别。</p>
    <fieldset class="fields" id="delegate" ${same ? 'disabled hidden' : ''}>
      ${field('operator','实际执行人 · 谁来操作',row?.operator,'例如 designer-1')}
      ${role('operator_kind',row?.operator_kind)}</fieldset>
    <p class="help">签发后归属与执行人固定。换人要新建会话。独立复核请另选人类执行人，只给所需范围的复核权。</p>`,
    'enroll','保存到草稿');
}

/** 功能名：选择项目与共享库。适用条件：当前会话需要共同工作的范围。
 * 子功能：列出本次可选的同组范围，说明首次名单上限。不适用条件：扩充已签发的首批成员。 */
export function groupPicker(options) {
  return panel('添加项目或共享', `<p>同一范围可以分配不同的操作权。首版签发后不能再扩大成员名单。</p>
    ${options.length ? `<label>加入可用范围<select name="known" data-change="known"><option value="">新建范围</option>
    ${options.map(scope => `<option>${h(scope)}</option>`).join('')}</select></label>` : ''}
    <fieldset id="new-group" class="fields">
      ${field('group','范围编号','','例如 atlas')}
      <label>范围类别<select name="kind"><option value="project">项目</option><option value="shared">共享</option></select></label>
    </fieldset><p class="help">先登记各个会话，再为它们选择同一范围，最后一起预览并送审。</p>`,
    'group','添加到草稿');
}

/** 功能名：解释本机裁决链。适用条件：用户需要区分签发、复核和执行。
 * 子功能：给出人机协作步骤及接管约束。不适用条件：提供生产实名或宣称双人独立性。 */
export function explain(state) {
  return panel('谁来做最后的决定？', `<div class="guide">
    <h3>授权由持有人裁决</h3>
    <p>${h(state.holder)} 在启动终端确认哪些会话可以操作。持有密钥不会自动获得正文读权。首次登记依赖受信的本机管理员。</p>
    <h3>记忆归主体，操作记在执行人名下</h3>
    <p>主体可以是人或 AI。AI 设计者可以受托整理记录，设计者身份本身不附带操作权。类别由持有人登记，不能单凭编号或画像验证真人。</p>
    <h3>事实核准另行授权</h3>
    <p>要让 AI 代写、另一位人类复核，可以在首次签发前登记两个会话，为两者添加同一个新项目。AI 只勾选写入，人类只勾选复核。新记录默认为未验证。</p>
    <p>会话私有记录只在原会话可读。个人库按主体联动。项目与共享库受首批名单和每条记录原有读者限制。移出再加入也不能扩大原记录的可见范围。</p>
    <h3>签发后重新绑定</h3>
    <p>授权换版会使旧连接失效，DSH 须重新办理连接审批。人类执行人不能作为模型写入通道。公共发布库独立管理，当前账户${state.public ? '已开放' : '未开放'}该读取资格。</p>
    </div>`);
}

/** 功能名：展开变更前后的完整权限。适用条件：后端已回传逐会话核对结果。
 * 子功能：列出岗位、任务、密级、个人库联动、写入、复核、迁入及索引维护。不适用条件：替用户概括掉未变化的关键权利。 */
function summary(row) {
  const operator = row.operator ?
    `${h(row.operator)}（${types[row.operator_kind]}）` : '未登记';
  return `<p>主体 ${h(row.subject)}（${types[row.subject_kind] || '待分类'}） · 执行人 ${operator}</p>${row.duty ? `<p class="tip">${h(identify(row.duty))} · ${posts[row.duty.role][1]} 只在本任务向下读、同级写。普通记录不带入。</p>` : ''}
    ${Object.entries(row.grants).map(([scope, rr]) =>
      `<div><code>${h(scope)}</code>　${['读取',...rr.map(r => r==='write' && notesOnly(row.duty) ? '仅追加日记' : verbs[r])].join('、')}</div>`).join('')}
    ${row.maintain ? '<div>维护整户索引</div>' : ''}`;
}

/** 功能名：复查服务端冻结的提案。适用条件：用户在提交终端前核对变动。
 * 子功能：显示受影响会话、永久停用、公共影响、换版与首次登记提示。不适用条件：页面单独批准。
 */
export function preview(plan) {
  const first = plan.mode !== 'manage';
  const chunks = plan.changes.map(c => `<article><h3>${h(c.session)}
    <span class="flag">${!c.after ? '永久停用' : c.before ? '变更' : '新增'}</span></h3>
    ${c.before ? `<div class="old"><b>当前</b>${summary(c.before)}</div>` : ''}
    ${c.after ? `<div class="new"><b>签发后</b>${summary(c.after)}</div>` :
      '<p class="warn">停用后此编号永久不可复用。记录保留，当前会话将无法读取。</p>'}</article>`).join('');
  return panel('核对第 ' + plan.revision + ' 版授权', `
    <p>账户 ${h(plan.account)} · 影响 ${plan.changes.length} 个会话 · 生效后在册 ${plan.total} 个</p>
    ${first ? `<p class="tip">首次绑定人类持有人 ${h(plan.holder)}，确认后创建独立密钥。请在私有位置妥善备份。</p>` : ''}
    ${plan.public ? '<p class="warn">在册会话同时获得独立公共发布库的读取资格。</p>' : ''}
    ${plan.notice !== 'normal' ? '<p class="warn">授权表接近容量边界，请先检查所有读取端版本和容量余量。</p>' : ''}
    ${chunks}
    <p class="help">换版后原连接全部失效，DSH 需要重新绑定。新权限不改变记录的核验状态。</p>
    <label class="together"><input type="checkbox" required name="ack">我已核对全部变更，交给持有人终端裁决</label>`,
    'submit','送往终端','返回编辑');
}

/** 功能名：指引持有人在原终端裁决。适用条件：待办已送出。
 * 子功能：核对本次唯一编号、剩余时间及拒绝路径。不适用条件：在网页中代输确认命令。
 */
export function waiting(plan) {
  return panel('等待持有人确认', `<p>请回到启动授权台的本机终端，核对完整变更及下方提案编号，再按终端提示批准或拒绝。</p>
    <div class="ticket"><span class="sub">提案编号</span><code>${h(plan.ticket)}</code><span id="countdown"></span></div>
    <p>账户 ${h(plan.account)} · 持有人 ${h(plan.holder)} · 第 ${plan.revision} 版</p>
    <p class="help">页面无法批准。到期或取消后，原授权保持不变。</p>`, '', '取消送审');
}
