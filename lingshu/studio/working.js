import { esc as h, icon as i } from './icons.js';
import { gaps as planGaps, outcomes } from './plan-editor.js';
import { editBrief, dispatch, collect, planning, roles, needs, errors, cancelJob } from './work-editor.js';

const labels = {
  ready: '可以继续',
  draft: '待填说明',
  waiting: '等待条件',
  handled: '本人已处理',
  recheck: '需重新核对',
  blocked: '暂缓',
  assigned: '已登记分工',
  submitted: '待复核',
  reviewed: '已登记实测',
  cancelled: '已收回',
  replaced: '原单失效',
  late: '迟报留档',
};
const gaps = {
  ...planGaps,
  brief: '待写理由与下一步',
  changed: '计划条件已变化，请重新确认说明',
  wait: '等待本人确认',
  handled: '已标记处理',
  need: '必要材料尚未齐备',
};
const reasons = {
  upstream: '前项缺条件', unlinked: '分工待复核',
  failed: '初测未通过', disagree: '复测有分歧', no_repeat: '缺复测', no_result: '缺初测',
};
const groups = { near: '未来七天及逾期', later: '后续计划', undated: '还没定日期', done: '已处理' };
const positive = ['matched', 'passed'];
const statuses = { met: '已核对', pending: '待验收', missing: '不可用' };

// 功能名：按当前原件显示同一事项下的工作选择。
// 适用条件：工作台已有准确的事项和任务短名。
// 子功能：分开本人进度与独立读数，有分支关系时标注上级，日期沿用东八区清单。
// 不适用条件：浏览其他任务只切换预览，不能变更固定位置。
function taskLine(c, item, nested = false) {
  const selected = item.id === c.data.detail?.task.id;
  const pinned = item.id === c.data.active;
  const parent = !nested && c.items.get(item.parent);
  const date = item.date ? item.date.slice(5).replace('-', '月') + '日' : '未定日';
  const job = item.assignment;
  const info = [
    item.date && item.due === item.date ? '截止 ' + date : date,
    item.owner || '未分配',
    item.assessment !== 'unset'
      ? (job ? '日历 ' : '') + outcomes[item.assessment]
      : item.status === 'handled'
        ? '未设验收'
        : '',
  ];
  return `<button class="wm-item ${selected ? 'is-selected' : ''}" ${item.kind === 'goal' ? 'data-view' : 'data-plan'}="${h(item.id)}"
    ${selected ? 'aria-current="true"' : ''}>
    <span class="wm-dot ${pinned ? 'is-pin' : item.status === 'handled' ? 'is-done' : ''}">${i(pinned ? 'pin' : item.status === 'handled' ? 'check' : item.kind === 'goal' ? 'target' : 'calendar', 14)}</span>
    <span>${parent ? `<small>${h(parent.title)} /</small>` : ''}
    <strong>${h(item.task_id?item.title:c.caption(item.id))}</strong><small>${h([item.tracking,...info].filter(Boolean).join(' · '))}</small>
    ${job ? `<small class="wm-track">第 ${job.number} 单 · ${h(job.person)} · ${job.assessment ? outcomes[job.assessment] : labels[job.status]}</small>` : ''}</span>
    ${pinned ? '<b>当前</b>' : i('right', 14)}</button>`;
}

// 功能名：按上下级关系展开从长期目标到当前任务的路径。
// 适用条件：服务端已查环和屏蔽不可用的上级。
// 子功能：显式栈遍历，优先展示所选路径，搜索保留祖先，折叠时保留同级分支。
// 不适用条件：显示缩进有上限，不以层数判断优先级或验收。
function hierarchy(c, matches, filtering) {
  const selected = new Set(matches.map((n) => n.id)),
    visible = new Set();
  for (const node of matches) {
    let n = node;
    while (n && !visible.has(n.id)) {
      visible.add(n.id);
      n = c.items.get(n.parent);
    }
  }
  const path = new Set((c.data.detail?.path || []).map((n) => n.id));
  if (c.data.detail) path.add(c.data.detail.task.id);
  const branches = new Map();
  for (const n of c.data.items) {
    if (!visible.has(n.id)) continue;
    const parent = visible.has(n.parent) ? n.parent : null;
    if (!branches.has(parent)) branches.set(parent, []);
    const list = branches.get(parent);
    if (path.has(n.id)) list.unshift(n);
    else list.push(n);
  }
  const more = c.state.limits.tree || 32;
  const pending = (branches.get(null) || []).map((n) => [n, 0]).reverse(),
    html = [];
  while (pending.length && html.length < more) {
    const [node, depth] = pending.pop(),
      children = branches.get(node.id) || [];
    const open = filtering || !c.state.folded.has(node.id);
    if (open) for (let j = children.length - 1; j >= 0; j--) pending.push([children[j], depth + 1]);
    const control =
      children.length && !filtering
        ? `<button data-collapse="${h(node.id)}" aria-expanded="${open}" aria-label="${open ? '收起' : '展开'}${h(node.title)}">${i(open ? 'down' : 'right', 14)}</button>`
        : '<span></span>';
    html.push(`<div role="listitem" class="wm-tree-row depth-${Math.min(depth, 4)} ${selected.has(node.id) ? '' : 'is-parent'}" aria-label="第 ${depth + 1} 层">
        ${control}${taskLine(c, node, true)}</div>`);
  }
  if (!html.length) return '<p class="wm-note">没有符合条件的计划。</p>';
  return `<div class="wm-tree" role="list" aria-label="任务层级">${html.join('')}</div>
    ${pending.length ? '<button class="wm-link" data-more="tree">继续展开任务</button>' : ''}`;
}

// 功能名：构建按时间分组的工作树索引。
// 适用条件：本机选择一个事项，可以进一步按标题或责任人查找。
// 子功能：按任务树、日期或最新分工分组，可以按接手人查找，长列表分批显示。
// 不适用条件：过滤不会缩小后端验收范围。
function agenda(c, phrase = '') {
  const term = phrase.trim().toLowerCase();
  const tracking = c.state.layout === 'jobs';
  const sections = tracking
    ? { follow: '待复核与受阻', active: '等回报', checked: '已复核相符', past: '已收回或失效' }
    : groups;
  const byGroup = Object.fromEntries(Object.keys(sections).map((k) => [k, []]));
  for (const item of c.data.items) {
    const job = item.assignment;
    if (term && ![item.title, item.owner, item.id, job?.person].some((s) => s?.toLowerCase().includes(term)))
      continue;
    if (!tracking) byGroup[item.group].push(item);
    else if (job) {
      const bucket =
        job.status === 'assigned'
          ? 'active'
          : positive.includes(job.assessment)
            ? 'checked'
            : ['submitted', 'reviewed', 'blocked'].includes(job.status)
              ? 'follow'
              : 'past';
      byGroup[bucket].push(item);
    }
  }
  const host = c.host.querySelector('#wm-groups');
  c.host
    .querySelectorAll('[data-layout]')
    .forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.layout === c.state.layout)));
  if (c.state.layout === 'tree') {
    host.innerHTML = hierarchy(c, Object.values(byGroup).flat(), !!term);
    return;
  }
  host.innerHTML =
    Object.entries(sections)
      .map(([name, title]) => {
        const rows = byGroup[name];
        if (!rows.length) return '';
        const limit = c.state.limits[name] || 24;
        return `<details class="wm-group" ${!['done', 'past'].includes(name) || term || rows.some((t) => t.id === c.data.detail?.task.id) ? 'open' : ''}>
      <summary>${title}<span>${rows.length}</span></summary>
      ${rows
        .slice(0, limit)
        .map((item) => taskLine(c, item))
        .join('')}
      ${rows.length > limit ? `<button class="wm-link" data-more="${name}">再看 ${Math.min(24, rows.length - limit)} 项</button>` : ''}</details>`;
      })
      .join('') ||
    (tracking
      ? '<p class="wm-note">没有符合条件的分工。先在当前任务下添加候选，再登记分工。</p>'
      : '<p class="wm-note">没有符合条件的计划。</p>');
}

// 功能名：展示任务的必要条件和来源入口。
// 适用条件：已经按角色复核前置材料。
// 子功能：标出待验收、试验分歧和不可用，可读时提供本机跳转。
// 不适用条件：条件齐备不表示任务本身通过验收。
function requirements(c, w) {
  if (!w.needs.length) return '<p class="wm-note">未登记前提。继续前请确认是否还需要核对材料。</p>';
  const cards = new Map(c.data.episodes.map(item => [item.id, item.title]));
  return `<ul class="wm-needs">${w.needs
    .map(
      (n) => `
    <li><span>${needs[n.role]}</span>${n.id && cards.has(n.id) ? `<button class="wm-link" data-episode="${h(n.id)}">${i('episodes', 14)}${h(cards.get(n.id))} · ${h(n.id.slice(-8))}</button>` : n.id ? (['measure', 'sample'].includes(n.role) ? `<button class="wm-link" data-view="${n.id}">${i('working', 14)}${h(c.caption(n.id))}</button>` : c.jump(n.id)) : '<span>原件待重选</span>'}
    <small class="${n.state === 'met' ? 'wm-ok' : 'wm-alert'}">${reasons[n.reason] || statuses[n.state]}</small></li>`,
    )
    .join('')}</ul>`;
}

// 功能名：按确切单号列出当前分工和迟到回报。
// 适用条件：有过分工，回报和复核都绑定本任务。
// 子功能：对原单开放留档，只有当前已交回且设有标准的单子可以单独复核。
// 不适用条件：不按姓名合并派单，不用历史验收替当前任务放行。
function jobLine(w, j) {
  const measurable = w.task.assessment !== 'unset';
  const verify = measurable && !w.gaps.length && ['submitted', 'reviewed'].includes(j.status);
  return `<article class="wm-job" data-number="${j.number}">
    <div class="wm-between"><b>第 ${j.number} 单 · ${h(j.person)}</b><span>${labels[j.status]}${j.assessment ? ' · ' + outcomes[j.assessment] : ''}</span></div>
    <p class="wm-note">${h(j.issued.slice(0, 16).replace('T', ' '))}　预算 ${j.minutes} 分钟</p>
    ${j.cancelled ? `<p>收回原因 · ${h(j.cancelled)}</p>` : ''}
    ${j.report ? `<p>${j.report.state === 'blocked' ? '受阻' : '交回'} · ${h(j.report.summary)}</p><small>来源 ${h(j.report.source)} · ${h(j.returned.slice(0, 16).replace('T', ' '))}</small>` : ''}
    <div class="wm-links">
    ${j.status === 'assigned' ? `<button class="wm-link" data-order="${j.id}">查看分工单</button>` : ''}
    ${!j.report && !j.cancelled && j === w.jobs[0] ? `<button class="wm-link" data-cancel="${j.id}">收回分工</button>` : ''}
    ${!j.report ? `<button class="wm-link" data-collect="${j.id}">${['replaced', 'cancelled'].includes(j.status) ? '登记迟报' : '登记回报'}</button>` : ''}
    ${verify ? `<button class="wm-link" data-review="${j.id}">${j.status === 'reviewed' ? '重新复核' : '独立复核'}</button>` : ''}
    ${!measurable && j.status === 'submitted' ? '<span class="wm-alert">本单未设独立验收</span>' : ''}
    </div></article>`;
}

// 功能名：呈现分工候选和最近一次交付。
// 适用条件：本人选择了一项已保存说明的任务。
// 子功能：显示可承担的具体工作和类型，区分计划负责人、接手人和复核人。
// 不适用条件：未固定、受阻或已处理时不提供新分工按钮。
function crew(c, w) {
  const people = w.brief.candidates,
    jobs = w.jobs;
  const assign = w.task.id === c.data.active && !w.gaps.length;
  return `<section class="wm-box paper">
    <div><h3>可以交给谁</h3><button class="wm-link" data-brief>${people.length ? '调整候选' : '添加候选'}</button></div>
    ${jobs.length ? jobLine(w, jobs[0]) : ''}
    ${
      people
        .map(
          (who, n) => `<div class="wm-person">
      <span class="wm-person-icon">${i({ person: 'contacts', program: 'box', agent: 'spark', workflow: 'map' }[who.kind])}</span>
      <span><b>${h(who.name)}</b> <small>${roles[who.kind]}</small><p>${h(who.skill)}</p></span>
      ${assign ? `<button class="btn" data-assign="${n}">${jobs.length ? '重新分工' : '登记分工'}</button>` : ''}
    </div>`,
        )
        .join('') || '<p class="wm-note">可登记协作者、程序、子代理或工作流。</p>'
    }
    ${
      jobs.length > 1
        ? `<details><summary>以往分工 · ${jobs.length - 1} 单</summary>${jobs
            .slice(1)
            .map((j) => jobLine(w, j))
            .join('')}</details>`
        : ''
    }
    <p class="wm-note">只在本机记录分工和回报，不会自动向外发送。</p></section>`;
}

// 功能名：按工作位置解释当前该先看什么。
// 适用条件：有说明且系统已重查进度与必要条件。
// 子功能：先报具体的分歧或缺项，区分等待、实际回报和本人进度。
// 不适用条件：不把提醒文字用作自动执行指令。
function guidance(w) {
  if (w.status === 'ready') return ['下一步', w.brief.next];
  if (w.gaps.some(g => ['need', 'parent', 'changed'].includes(g))) {
    const missing = w.needs.filter(n => n.state !== 'met').map(n => {
      if (n.reason === 'disagree') return '初测与复测有分歧，请核对两份原件';
      if (n.state === 'missing') return '原件待重选，请重新确认必要条件';
      return reasons[n.reason] || gaps.need;
    });
    const issues = w.gaps.flatMap(k => k === 'need' && missing.length ? missing : [gaps[k]]);
    return ['先核对条件', [...new Set(issues)].join(' · ')];
  }
  if (w.status === 'waiting') return ['等到这个条件满足', w.brief.wait];
  if (w.status === 'handled') return ['处理进度', '已由本人标记处理，请另看独立验收。'];
  if (w.status === 'assigned')
    return ['等待回报', `第 ${w.jobs[0].number} 单已登记给 ${w.jobs[0].person}，可查看分工单或登记回报。`];
  if (w.status === 'submitted')
    return [
      '复核交付',
      w.task.assessment === 'unset' ? '本次未事先设置验收，回报仅作记录。' : '请由独立来源复核本单交付物。',
    ];
  if (w.status === 'reviewed') {
    const reading = w.jobs[0].assessment;
    return [
      '本单实测',
      outcomes[reading] +
        (positive.includes(reading)
          ? '。是否标记处理由你确认。'
          : '。请核对交付物与验收标准，再复核或重新分工。'),
    ];
  }
  if (!w.gaps.length && w.jobs[0]?.status === 'blocked') return ['接手方遇到阻碍', w.jobs[0].report.summary];
  return ['先核对条件', w.gaps.map((k) => gaps[k]).join(' · ')];
}

// 功能名：把长期目标、当前任务和直接子任务连在同一分支上。
// 适用条件：当前事项下有可读任务，允许预览尚未固定的目标。
// 子功能：显示路径、动机、近期动作、剩余缺口和独立验收，提供原件与分工入口。
// 不适用条件：浏览其他分支不会自动保存或完成原先工作。
function branch(c, w) {
  const t = w.task,
    active = t.id === c.data.active;
  const children = c.data.items.filter((child) => child.parent === t.id);
  const done = children.filter((n) => n.status === 'handled').length;
  const checked = children.filter((n) => positive.includes(n.assessment)).length;
  const warn =
    (w.gaps.length && !['draft', 'handled'].includes(w.status)) ||
    w.status === 'blocked' ||
    (w.status === 'reviewed' && !positive.includes(w.jobs[0].assessment));
  const separate = w.jobs.length && positive.includes(t.assessment) && !w.jobs[0].assessment;
  const [cue, action] = w.brief
    ? guidance(w)
    : ['先留个位置', '写下为什么做和下一步，下次打开就能从这里继续。'];
  const crumbs = w.path.map((p) => `<button data-view="${p.id}">${h(p.title)}</button>${i('right', 13)}`);
  const path =
    crumbs.length <= 4
      ? crumbs.join('')
      : `${crumbs[0]}<details><summary>中间 ${crumbs.length - 2} 层</summary><div>${crumbs.slice(1, -1).join('')}</div></details>${crumbs.at(-1)}`;
  return `<div class="wm-content">
  <section class="paper wm-focus">
    <div class="wm-between"><span class="wm-active ${active ? 'is-current' : ''}">${i(active ? 'pin' : 'target', 15)}${active ? '当前任务' : '预览任务'}</span>
    <div class="wm-links">${
      active
        ? '<button class="wm-link" data-preview>续接资料</button><button class="wm-link" data-unpin>取消固定</button>'
        : c.data.active
          ? `<button class="wm-link" data-view="${c.data.active}">回到当前任务</button>`
          : ''
    }</div></div>
    ${path ? `<div class="wm-path" aria-label="上级目标">${path}<span>本项</span></div>` : ''}
    <div class="wm-title"><h2>${h(t.task_id?t.title:c.caption(t.id))}</h2><span class="wm-chip ${warn ? 'warn' : ''}">${labels[w.status]}</span></div>
    <p class="wm-meta">${i('calendar', 15)}${h([t.day || '待排日期', t.time || ''].join(' '))}　负责人 ${h(t.owner || '未定')}　·　日历 ${outcomes[t.assessment]}${separate ? '<span class="wm-alert">本次分工未获独立确认</span>' : ''}</p>
    ${w.brief ? `<div class="wm-why"><b>${w.brief.purpose ? '长期目的' : '旧版说明'}</b><span>${w.purpose_state === 'withheld' ? '请在调整说明时重新确认长期目的。' : h(w.brief.purpose || w.brief.why)}</span></div>` : ''}
    <div class="wm-next ${warn ? 'warn' : ''}">
      <b>${i('arrow', 18)}${cue}</b><p>${h(action)}</p>
      ${w.brief && w.status !== 'ready' && !w.gaps.some(g => ['need', 'parent', 'changed'].includes(g)) ? `<small>原计划 · ${h(w.brief.next)}</small>` : ''}
    </div>
    <div class="wm-links">
      ${!active && w.brief ? '<button class="btn primary" data-pin>切换到这里</button>' : ''}
      <button class="btn ${!w.brief || active ? 'primary' : ''}" data-brief>${i(w.brief ? 'edit' : 'pin', 15)}${!w.brief ? '填写并固定' : active ? '调整说明' : '修改并固定'}</button>
      <button class="btn" data-plan="${t.id}">${i('planner', 15)}调整安排</button>
      ${c.cancelTask && t.task_id ? '<button class="btn" data-task-cancel>取消任务</button>' : ''}
      <button class="btn" data-child="${t.id}">${i('plus', 15)}加子任务</button>
      <button class="wm-link" data-action="detail" data-id="${t.id}">查看原件</button>
    </div>
  </section>
  ${
    w.brief
      ? `<section class="wm-box paper">
      <div><h3>必要条件 <small>${w.needs.filter((n) => n.state === 'met').length} / ${w.needs.length}</small></h3>
        <button class="wm-link" data-brief>调整条件</button></div>
      ${requirements(c, w)}
      ${c.episode ? '<button class="wm-link" data-episode="">查看本事项的经历核对</button>' : ''}
      ${
        w.gaps.filter((k) => !['need', 'handled'].includes(k)).length
          ? `<p class="wm-alert">${h(
              w.gaps
                .filter((k) => !['need', 'handled'].includes(k))
                .map((k) => gaps[k])
                .join(' · '),
            )}</p>`
          : ''
      }
      </section>`
      : ''
  }
  ${
    children.length
      ? `<section class="wm-box paper">
    <div><h3>直接子项 · ${children.length}</h3><button class="wm-link" data-calendar>展开整棵树</button></div>
    <p class="wm-note">已处理 ${done} 项 · 日历实测符合 ${checked} 项，分别计算。</p>
    <div class="wm-children">${children
      .slice(0, c.state.visible || 12)
      .map((child) => taskLine(c, child))
      .join('')}</div>
    ${children.length > (c.state.visible || 12) ? '<button class="wm-link" data-all-children>更多子项</button>' : ''}</section>`
      : ''
  }
  ${w.brief ? crew(c, w) : ''}</div>`;
}

// 功能名：预览可以提供给主会话或接手人的实际资料。
// 适用条件：有固定位置或有效分工单，持有人主动点击。
// 子功能：读取确切绑定、列出状态与省略数，可由本人复制这一份资料。
// 不适用条件：不会更改宿主配置或发送到模型，不输出其他分工的回报。
async function preview(c, job) {
  const event = c.data.event;
  const request = job
    ? { action: 'read_order', event, job }
    : { action: 'resume_work', event, pin: c.data.pin };
  const result = await c.request(request);
  if (!c.active()) return;
  if (result.status === 'budget') return c.notice(`资料未完整交付，至少需要 ${result.required_bytes} 字节。`);
  if (['inactive', 'unavailable', 'unbound'].includes(result.status))
    return c.notice('当前绑定已不可用，请重新核对。');
  c.showPanel(
    c.panelHead(job ? '接手人可见的分工单' : '主会话可见的续接资料') +
      `<div class="panel-body wm-preview">
    <h3>${h(result.task.title)}</h3>
    <p>${
      job
        ? `第 ${result.number} 单 · ${h(result.executor.name)} · ${result.minutes} 分钟`
        : `${labels[result.status]} · 另有 ${result.omitted} 个子项未交付${result.omitted_ancestors ? '，路径中间略去 ' + result.omitted_ancestors + ' 层' : ''}`
    }</p>
    <p class="wm-note">以下为当前版本的只读资料。请先检查可分享范围，复制不会发送、执行或授予权限。</p>
    <details><summary>让 Codex 知道何时调阅</summary><p class="wm-note">在文件资料库上试用。先用下方绑定参数和 --preview 核对可分享范围，再用 --print-config 与 --print-guidance 分别查看连接配置和项目续接约定。复制约定前请检查现有项目规则。练习数据关闭后失效。</p></details>
    <label>只读绑定参数<input readonly value="${job ? '--work-job ' + job : '--work-pin ' + c.data.pin}"></label>
    <label>交接内容<textarea readonly rows="12" spellcheck="false">${h(JSON.stringify(result, null, 2))}</textarea></label>
    <button class="btn primary" type="button">复制交接内容</button></div>`,
    true,
  );
  const field = c.panel.querySelector('textarea');
  c.panel.querySelector('.wm-preview button').onclick = async () => {
    field.select();
    try {
      await navigator.clipboard.writeText(field.value);
      if (field.isConnected) c.notice('已复制到本机剪贴板');
    } catch {
      if (field.isConnected) c.notice('已选中，请使用系统复制快捷键。');
    }
  };
}

// 功能名：选择当前事项或显示尚未固定时的引导。
// 适用条件：持有人打开工作记忆，可能有多个项目分支。
// 子功能：展示确切的已固定位置、没有任务的情况、失效时的恢复操作。
// 不适用条件：不按最近一次浏览自动保存。
function firstSteps(c) {
  const d = c.data;
  if (!d.events.length)
    return `<section class="wm-welcome paper">${i('working', 34)}<h2>先选一件想接着做的事</h2><p>建一个任务，写下理由和下一步。下次打开工作台，就能回到这条分支。</p>
    <div class="wm-links"><button class="btn primary" data-new>新建任务</button>${c.example ? '<button class="btn" data-example>载入书展示例</button>' : ''}</div></section>`;
  if (!d.event)
    return `<section class="wm-welcome paper"><h2>要继续哪件事？</h2><p>每个事项可以分别记住一个位置。</p>
    <div class="wm-topics">${d.events
      .map(
        (e) => `<button data-topic="${h(e.event)}"><b>${h(e.event)}</b>
      <span>${e.pin ? h(e.title || '原任务待重选') : e.count + ' 个任务 · 未固定'}</span>${i('right', 16)}</button>`,
      )
      .join('')}</div></section>`;
  return `<section class="wm-welcome paper">${i('pin', 29)}<h2>${d.pin ? '原任务需要重选' : '从哪个任务继续？'}</h2>
    <p>${d.pin ? '原件不可用，不能接着使用上次的说明。可以选一条现行任务，或取消原固定位置。' : '先在计划中选一项，再填写理由和下一步。预览不会更改工作位置。'}</p>
    <div class="wm-links">${d.pin ? '<button class="btn" data-unpin>取消固定</button>' : ''}
    <button class="btn" data-new>新建任务</button></div></section>`;
}

// 功能名：显示当前事项下的任务路径和时间索引。
// 适用条件：本次读取得到服务端工作树，可在同一事项内本地筛选。
// 子功能：并列展示当前分支与计划清单，小屏将当前任务前置。
// 不适用条件：不从客户端重算独立验收或切换固定位置。
function draw(c) {
  const d = c.data;
  const recent = d.items.filter((r) => r.group === 'near').length;
  const done = d.items.filter((r) => r.group === 'done').length;
  const selector = d.events.length
    ? `<div class="wm-toolbar paper"><label>事项<select id="wm-event">
      <option value="">全部事项 · 选一个继续</option>${d.events
        .map(
          (e) =>
            `<option value="${h(e.event)}" ${d.event === e.event ? 'selected' : ''}>${e.pin ? '● ' : ''}${h(e.event)}</option>`,
        )
        .join('')}</select></label>
    ${
      d.event
        ? `<span>七天内及逾期 <b>${recent}</b>　已处理 <b>${done}</b></span>
      <button class="wm-link" data-calendar>${i('planner', 16)}计划日历</button>`
        : ''
    }</div>`
    : '';
  const body = d.detail ? branch(c, d.detail) : firstSteps(c);
  c.main.innerHTML = `<div id="wm">${c.heading(
    '工作记忆',
    '每个事项记住一个位置 · ' + d.today + ' · 东八区',
    d.events.length
      ? `<div class="wm-links">${c.example ? '<button class="btn" data-example>载入书展示例</button>' : ''}<button class="btn primary" data-new>${i('plus', 16)}新建任务</button></div>`
      : '',
  )}
    ${selector}
    ${
      d.event
        ? `<div class="wm-layout">
      <section class="wm-index paper" id="wm-index"><div class="wm-between"><h2>计划与进度</h2><small>${d.items.length} 项</small></div>
        <label>${i('search', 15)}<input aria-label="筛选计划" type="search" placeholder="任务、编号、负责人或接手人" value="${h(c.state.term)}"></label>
        <div class="wm-toggle" role="group" aria-label="计划排列方式"><button data-layout="tree">任务树</button><button data-layout="dates">按日期</button><button data-layout="jobs">分工跟进</button></div>
        <div id="wm-groups"></div></section>
      <div class="wm-stage"><button class="wm-link wm-small" data-index>${i('working', 16)}选择其他任务</button>${body}</div></div>`
        : body
    }
    </div>`;
  c.host = c.main.querySelector('#wm');
  const term = c.host.querySelector('#wm-index input');
  if (term) {
    term.oninput = () => {
      c.state.term = term.value;
      c.state.limits = {};
      agenda(c, term.value);
    };
    agenda(c, c.state.term);
  }
  const event = c.host.querySelector('#wm-event');
  if (event) event.onchange = () => select(c, event.value);
  c.host.onclick = (e) => {
    const b = e.target.closest('button');
    if (!b || b.disabled || !c.active() || b.dataset.action) return;
    act(c, b).catch(c.problem);
  };
}

// 功能名：切换浏览的事项与任务。
// 适用条件：本人在当前页选择清单项或返回固定任务。
// 子功能：清除不再适用的筛选，重新按版本加载，切换后回到页面顶部。
// 不适用条件：不写浏览轨迹，不能代替固定动作。
function select(c, event, target) {
  if (event !== c.state.event) Object.assign(c.state, { term: '', limits: {} });
  Object.assign(c.state, { event, target, visible: 12 });
  c.redraw();
  window.scrollTo(0, 0);
}

// 功能名：分派工作记忆中的显式操作。
// 适用条件：当前页的按钮被触发，动作取自固定名称和当前可见编号。
// 子功能：处理筛选、预览、经历回查、分解任务、计划修改、分工、回报与独立验收。
// 不适用条件：按钮不会提交外部指令，用户文本不可指定调用接口。
async function act(c, b) {
  const d = b.dataset,
    w = c.data.detail,
    event = c.data.event;
  if ('topic' in d) return select(c, d.topic);
  if ('view' in d) return select(c, event, d.view);
  if ('calendar' in d) return c.calendar(event);
  if ('episode' in d && c.episode) return c.episode(event, d.episode);
  if ('brief' in d) return editBrief(c);
  if ('plan' in d) return planning(c, { target: d.plan });
  if ('child' in d) return planning(c, { parent: d.child });
  if ('new' in d) return planning(c);
  if ('assign' in d) return dispatch(c, +d.assign);
  if ('cancel' in d)
    return cancelJob(
      c,
      w.jobs.find((j) => j.id === d.cancel),
    );
  if ('collect' in d)
    return collect(
      c,
      w.jobs.find((j) => j.id === d.collect),
    );
  if ('review' in d) return planning(c, { target: w.task.id, review: w.jobs.find((j) => j.id === d.review) });
  if ('order' in d || 'preview' in d) return preview(c, d.order);
  if ('index' in d) {
    const field = c.host.querySelector('#wm-index input');
    field.focus();
    field.scrollIntoView({ block: 'center' });
    return;
  }
  if ('layout' in d) {
    c.state.layout = d.layout;
    agenda(c, c.state.term);
    return;
  }
  if ('collapse' in d) {
    const folded = c.state.folded;
    if (folded.has(d.collapse)) folded.delete(d.collapse);
    else folded.add(d.collapse);
    agenda(c, c.state.term);
    c.host.querySelector(`[data-collapse="${CSS.escape(d.collapse)}"]`)?.focus({ preventScroll: true });
    return;
  }
  if ('more' in d) {
    const s = c.state;
    s.limits[d.more] = (s.limits[d.more] || (d.more === 'tree' ? 32 : 24)) + 24;
    agenda(c, s.term);
    return;
  }
  if ('allChildren' in d) {
    c.state.visible = (c.state.visible || 12) + 12;
    draw(c);
    return;
  }
  if ('taskCancel' in d && c.cancelTask && w.task.task_id) {
    c.showPanel(c.panelHead('取消任务')+`<div class="panel-body wm-preview">
      <p>把「${h(w.task.title)}」从待办、工作记忆和日历中移除。历史仍在「任务」中，可以重新开启。</p>
      <label>原因（选填）<input id="wm-reason" maxlength="160"></label>
      <button class="btn primary" id="wm-task-stop">确认取消任务</button></div>`);
    c.panel.querySelector('#wm-task-stop').onclick=async e=>{
      e.target.disabled=true;
      try {
        await c.cancelTask({target:w.task.task_id, version:w.task.task_version,plan:{state:'cancelled'},
          reason:c.panel.querySelector('#wm-reason').value.trim()||'在工作记忆中取消任务',token:crypto.randomUUID()});
        if (!c.active()) return;
        delete c.state.target;
        c.dismiss();
        await c.load();
        c.notice('任务已取消。需要时可以在「任务」中重新开启。');
      } catch(error) {
        e.target.disabled=false;
        if(error.code==='plan_dependency') c.notice('还有未结束的子任务，请先逐项核对。');
        else c.problem(error);
      }
    };
    return;
  }
  if ('unpin' in d) {
    c.showPanel(
      c.panelHead('取消固定位置') +
        `<div class="panel-body wm-preview"><p>下次打开“${h(event)}”会重新选择任务。已有说明、日程与分工记录仍保留。取消固定不会收回分工。</p>
    <button class="btn primary" id="wm-clear">确认取消固定</button></div>`,
    );
    c.panel.querySelector('#wm-clear').onclick = (e) => {
      e.target.disabled = true;
      c.commit({ action: 'unpin_work', event, pin: c.data.pin }, '已取消固定').catch(c.problem);
    };
    return;
  }
  if ('pin' in d || 'example' in d) {
    b.disabled = true;
    try {
      if ('pin' in d)
        return await c.commit(
          { action: 'pin_work', event, target: w.task.id, previous: c.data.pin },
          '已切换工作位置',
        );
      await c.practice(crypto.randomUUID());
      if (!c.active()) return;
      Object.assign(c.state, { event: '山海书展', target: 'book-proof', term: '', limits: {} });
      await c.load();
      c.notice('已选中核对样书数量，点“填写并固定”试用');
    } finally {
      b.disabled = false;
    }
  }
}

// 功能名：挂接当前工作记忆。
// 适用条件：本机工作台处于今天并启用图书馆。
// 子功能：按需加载一个事项，把日历和工作记忆操作交给同一入口，失效的预览回到当前任务。
// 不适用条件：不跨版本复用任务正文，不代替调度器申请执行权限。
export async function mountWork(c) {
  const s = c.state;
  s.limits ??= {};
  s.term ??= '';
  s.layout ??= 'tree';
  s.folded ??= new Set();
  c.main.innerHTML = '<p class="muted">正在核对任务和工作位置…</p>';
  const input = {
    action: 'work_tree',
    ...(s.event ? { event: s.event } : {}),
    ...(s.target ? { target: s.target } : {}),
  };
  try {
    c.data = await c.request(input);
  } catch (error) {
    if (!c.active() || !s.target || error.code !== 'work_target') throw error;
    delete s.target;
    delete input.target;
    c.data = await c.request(input);
  }
  if (!c.active()) return;
  if (s.event === '') {
    c.data = { ...c.data, event: null, pin: null, active: null, detail: null, items: [], sources: [] };
  } else s.event = c.data.event;
  c.data.detail?.path.forEach((node) => s.folded.delete(node.id));
  c.items = new Map(c.data.items.map((t) => [t.id, t]));
  // 功能名：报告当前请求中的拒绝原因。
  // 适用条件：响应仍属于这一步操作。
  // 子功能：翻译字段错误，配置过期交给主页面刷新。
  // 不适用条件：不让旧请求替换当前资料。
  c.problem = (error) => {
    if (!c.active()) return;
    if (errors[error.code]) c.notice(errors[error.code]);
    else c.fail(error);
  };
  // 功能名：记录持有人一次决定。
  // 适用条件：已经打开相应表单或确认更换位置。
  // 子功能：每次用唯一操作标记，重读当前账本，保留刚建立的任务供预览。
  // 不适用条件：读取不进入提交路径，不自动重试冲突。
  c.commit = async (input, message) => {
    const receipt = await c.request({ ...input, token: crypto.randomUUID() });
    if (!c.active()) return;
    if (input.action === 'new_plan') {
      s.event = input.event;
      s.target = input.kind === 'goal' ? receipt.ids[0] : undefined;
      s.term = '';
    } else if (input.action === 'pin_work' || input.action === 'unpin_work') {
      delete s.target;
    }
    c.dismiss();
    await c.load();
    c.notice(message);
  };
  draw(c);
  c.watch();
}
