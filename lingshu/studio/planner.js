import { esc as h, icon as i } from './icons.js';
import { editPlan, assess, gaps, outcomes, kinds, errors } from './plan-editor.js';

const options = {
  important: '只看重要',
  urgent: '只看紧急',
  late: '已超时',
  pending: '待处理',
  undated: '待排日期',
  gaps: '缺少条件',
  check: '有验收单',
  done: '已处理',
  promise: '约定与承诺',
  event: '日记事件',
};
const tabs = { month: '月历', agenda: '日程表', matrix: '四象限', tree: '工作树', handoff: '交接表' };
const names = ['全部', '重要且紧急', '重要不紧急', '紧急不重要', '不重要不紧急'];
const periods = {
  all: '全部日期',
  day: '所选当天',
  week: '从所选日起 7 天',
  month: '所选整月',
  from: '所选日及以后',
};
const advice = ['', '优先处理', '留出时间', '协调分工', '择时再做'];
const kindsOfTime = { plan: '计划', due: '截止', occurred: '发生', starts: '生效' };
const weekdays = '日一二三四五六';

// 功能名：移动公历日期或整月。
// 适用条件：东八区已确定的日历数字，月份可跨年。
// 子功能：用统一的日历坐标计算星期、邻日和月底截断。
// 不适用条件：不按浏览器时区解析截止瞬间。
function shift(day, months = 0, days = 0) {
  const d = new Date(day + 'T00:00:00Z');
  const n = d.getUTCDate();
  d.setUTCMonth(d.getUTCMonth() + months + 1, 0);
  d.setUTCDate(Math.min(n, d.getUTCDate()) + days);
  return d.toISOString().slice(0, 10);
}

// 功能名：给选中的日期加上中文星期。
// 适用条件：规范公历日期。
// 子功能：按月、日、星期组合可读标签。
// 不适用条件：不表示时间间隔。
function dayLabel(day) {
  return `${+day.slice(5, 7)} 月 ${+day.slice(-2)} 日 · 周${weekdays[new Date(day + 'T00:00:00Z').getUTCDay()]}`;
}

// 功能名：列出单条任务的所有时间来源。
// 适用条件：版本已通过后端投影。
// 子功能：保留发生、计划、预告、截止的独立文字和超期标记。
// 不适用条件：不把临近程度当作真实性。
function dates(row) {
  return (
    row.slots
      .map(
        (s) =>
          `<span class="pl-when ${row.late.includes(s.kind) ? 'is-late' : ''}">${kindsOfTime[s.kind]} ${s.day} ${s.time || '全天'}</span>`,
      )
      .join('') || '<span class="pl-when">待排日期</span>'
  );
}

// 功能名：显示可以打开的单条任务。
// 适用条件：日历侧栏、日程表和象限共享一条工作记录。
// 子功能：按指定时间节点显示时刻和含义，附优先级、负责人、进度和验收提示。
// 不适用条件：不让未来预告打开当前原件。
function entry(r, slot) {
  const p = r.settings;
  const line = [
    r.event,
    p.owner,
    r.status === 'record' ? '已发生' : kinds[r.kind],
    p.handled ? '已处理' : '',
    r.assessment !== 'unset' ? outcomes[r.assessment] : '',
    ...r.gaps.filter((k) => ['target', 'order', 'clock', 'parent'].includes(k)).map((k) => gaps[k]),
  ].filter(Boolean);
  const late = slot ? r.late.includes(slot.kind) : r.late.length;
  return `<button class="pl-entry q${r.quadrant}" data-edit="${h(r.id)}" ${r.status === 'upcoming' ? 'disabled' : ''}>
    ${slot ? `<span class="pl-hour"><strong>${slot.time || '全天'}</strong><small>${kindsOfTime[slot.kind]}</small></span>` : ''}
    <span class="pl-entry-body"><b>${h(r.title)}</b><small>${h(line.join(' · '))}</small>
    ${slot ? '' : dates(r)}
    ${late ? '<em class="pl-late">已超时</em>' : ''}</span>${i('right', 14)}</button>`;
}

// 功能名：只绘制当前页，保留全范围命中数。
// 适用条件：已经先做完整筛选、排序、分组或展开。
// 子功能：按视图单独记页码、校正最后一页，提供前后翻页和指定页。
// 不适用条件：不改变底层读取量，分页不表示当前组已全部处理。
function pageWindow(c, group, items, size = 40) {
  const pages = Math.ceil(items.length / size);
  const current = Math.max(1, Math.min(c.state.pages[group] || 1, pages));
  c.state.pages[group] = current;
  const first = (current - 1) * size;
  const bar =
    pages > 1
      ? `<div class="pl-page" data-pager="${group}">
    <button data-step="-1" aria-label="上一页" ${current === 1 ? 'disabled' : ''}>${i('left', 14)}</button>
    <label>第 <input type="number" value="${current}" min="1" max="${pages}" aria-label="页码"> / ${pages} 页</label>
    <button data-step="1" aria-label="下一页" ${current === pages ? 'disabled' : ''}>${i('right', 14)}</button>
    </div>`
      : '';
  return { part: items.slice(first, first + size), bar };
}

// 功能名：生成周一起始的月历与选中日清单。
// 适用条件：月份、筛选结果和当前东八区日期已经确定。
// 子功能：按节点排入自然周，同日过多时显示余数，完整列出所选日与待排项目。
// 不适用条件：多节点不增加象限的任务总数。
function calendar(c, rows, slots) {
  const { day } = c.state,
    month = day.slice(0, 7),
    first = month + '-01';
  const start = shift(first, 0, -(new Date(first + 'T00:00Z').getUTCDay() + 6) % 7);
  const end = shift(first, 1);
  const groups = new Map();
  for (const pair of slots) {
    if (!groups.has(pair.s.day)) groups.set(pair.s.day, []);
    groups.get(pair.s.day).push(pair);
  }
  const cells = [];
  for (let d = start; d < end || cells.length % 7; d = shift(d, 0, 1)) {
    const today = d === c.data.today,
      current = d.startsWith(month),
      selected = d === day;
    const events = groups.get(d) || [];
    const top = events
      .slice()
      .sort((a, b) => a.r.quadrant - b.r.quadrant)
      .slice(0, 2);
    cells.push(`<button data-day="${d}" class="pl-date ${today ? 'is-today' : ''} ${current ? '' : 'outside'}"
      ${d < '1900-01-01' || d > '2199-12-31' ? 'disabled' : ''}
      tabindex="${selected ? 0 : -1}" ${today ? 'aria-current="date"' : ''}
      aria-label="${d}，${events.length} 个节点${h(top.map((x) => '，' + x.r.title).join(''))}" aria-pressed="${selected}">
      <span class="pl-num"><b>${+d.slice(-2)}</b>${events.length > 2 ? `<small>+${events.length - 2}</small>` : ''}</span>
      <span class="pl-points">${top.map(({ r, s }) => `<span class="pl-strip q${r.quadrant}" title="${h(kindsOfTime[s.kind] + ' · ' + r.title)}"><span>${s.kind === 'due' ? '截止 ' : s.kind === 'occurred' ? '记 ' : s.kind === 'starts' ? '预 ' : ''}${h(r.title)}</span></span>`).join('')}</span></button>`);
  }
  const chosen = (groups.get(day) || []).sort(
    (a, b) => Number(a.s.kind === 'occurred') - Number(b.s.kind === 'occurred'),
  );
  const undated = rows.filter((r) => !r.slots.length);
  const batch = pageWindow(c, 'day', chosen, 20);
  return `<div class="pl-layout"><section class="pl-calendar paper" aria-label="月历">
    <div class="pl-cal-top"><label title="选择月份" class="pl-month">${day.slice(0, 4)} 年 ${+month.slice(-2)} 月 ${i('down', 16)}
      <input type="month" aria-label="选择月份" min="1900-01" max="2199-12" value="${month}" id="pl-month"></label>
    <div class="pl-step"><button data-shift="-1" aria-label="上个月" ${month === '1900-01' ? 'disabled' : ''}>${i('left', 16)}</button>
      <button data-today>今天</button><button data-shift="1" aria-label="下个月" ${month === '2199-12' ? 'disabled' : ''}>${i('right', 16)}</button></div></div>
    <div class="pl-grid">${[...'一二三四五六日'].map((x) => `<span class="pl-week">${x}</span>`).join('')}${cells.join('')}</div>
    <div class="pl-tip">${i('clock', 14)}东八区 · 先显示优先级高的两项，点日期看全天</div></section>
    <aside class="pl-side"><section class="paper"><div class="pl-side-head"><div><small>${day === c.data.today ? '今天' : day.slice(0, 4) + ' 年'} · ${chosen.length} 个节点</small>
    <h2>${dayLabel(day)}</h2></div>${c.data.create.length ? `<button class="ib" data-add aria-label="在这一天新建">${i('plus')}</button>` : ''}</div>
    ${batch.bar}<div class="pl-day-list">${
      batch.part
        .map(
          ({ r, s }, j) =>
            (j && s.kind === 'occurred' && batch.part[j - 1].s.kind !== 'occurred'
              ? '<div class="pl-separator">当天实录</div>'
              : '') + entry(r, s),
        )
        .join('') || '<p class="pl-empty">这一天还没有符合条件的安排</p>'
    }</div></section>
    <section class="paper"><div class="pl-side-head"><h3>待排日期 <span>${undated.length}</span></h3>
    <button class="pl-link" data-unscheduled>查看全部 ${i('right', 12)}</button></div>
    ${
      undated
        .slice(0, 3)
        .map((r) => entry(r))
        .join('') || '<p class="pl-empty">没有待排条目</p>'
    }</section></aside></div>`;
}

// 功能名：按日期列出日程。
// 适用条件：选定日期可跨月，未定日的条目单列。
// 子功能：按日归组并分批展开，同一条目的计划与截止分别列出。
// 不适用条件：不以条目创建时间代替空缺的计划日。
function agenda(c, rows, slots) {
  const todo = rows.filter((r) => !r.slots.length).map((r) => ({ r, s: null }));
  const batch = pageWindow(c, 'agenda', [...slots, ...todo]);
  let last = '',
    block = '';
  for (const { r, s: slot } of batch.part) {
    if (!slot) {
      if (last !== 'todo') block += '<h3>待排日期</h3>';
      last = 'todo';
      block += entry(r);
      continue;
    }
    if (slot.day !== last) {
      last = slot.day;
      block += `<h3>${last.slice(0, 4)} 年 ${dayLabel(last)} ${last === c.data.today ? ' · 今天' : ''}</h3>`;
    }
    block += entry(r, slot);
  }
  return `${batch.bar}<section class="paper pl-agenda">${block}</section>`;
}

// 功能名：呈现重要和紧急两个维度。
// 适用条件：每项已经由服务端分入一个象限。
// 子功能：按优先区列举任务，明确计算依据和超期标记。
// 不适用条件：不让事件的多个节点重复占据象限。
function matrix(c, rows) {
  return `<p class="pl-explain">横向看紧急程度，纵向看重要程度。目标、约定、承诺默认重要。计划或期限进入 24 小时内自动提级。</p>
    <div class="pl-matrix">${[1, 2, 3, 4]
      .map((q) => {
        const group = rows.filter((r) => r.quadrant === q);
        const batch = pageWindow(c, 'matrix-' + q, group, 20);
        return `<section class="paper q${q}" data-quadrant="${q}"><div class="pl-zone">
        <b>${names[q]} · ${group.length}</b><span>${advice[q]}</span></div>
      ${batch.bar}<div class="pl-scroll">${batch.part.map((r) => entry(r)).join('') || '<p class="pl-empty">这个象限暂无条目</p>'}</div></section>`;
      })
      .join('')}</div>`;
}

// 功能名：把工作树按事项有序展开。
// 适用条件：上级引用已经按精确版本核过。
// 子功能：保留命中项的祖先作上下文，以栈遍历实现展开和收起，断链项独立展示。
// 不适用条件：不把归属关系当成前提或共同验收。
function tree(c, rows) {
  const all = new Map(c.data.items.map((r) => [r.id, r])),
    chosen = new Set(rows.map((r) => r.id));
  const visible = new Set();
  for (const r of rows) {
    let at = r;
    while (at && !visible.has(at.id)) {
      visible.add(at.id);
      at = all.get(at.settings.parent);
    }
  }
  const branches = new Map(),
    groups = new Map();
  for (const r of all.values()) {
    if (!visible.has(r.id)) continue;
    const parent = r.settings.parent,
      list = parent && visible.has(parent) ? branches : groups;
    const key = list === branches ? parent : r.event;
    if (!list.has(key)) list.set(key, []);
    list.get(key).push(r);
  }
  const ordered = [];
  for (const [name, roots] of groups) {
    const pending = roots.map((r) => [r, 0]).reverse();
    while (pending.length) {
      const [r, depth] = pending.pop(),
        children = branches.get(r.id) || [];
      const open = !c.state.fold.has(r.id);
      if (open) for (let j = children.length - 1; j >= 0; j--) pending.push([children[j], depth + 1]);
      ordered.push({ name, r, children, open, depth });
    }
  }
  const sections = new Map();
  const batch = pageWindow(c, 'tree', ordered);
  const inPage = new Set(batch.part.map((x) => x.r.id));
  for (const { name, r, children, open, depth } of batch.part) {
    if (!sections.has(name)) sections.set(name, []);
    const parent = r.settings.parent;
    const prefix =
      parent && !inPage.has(parent) && all.has(parent) ? '上级 · ' + all.get(parent).title + ' ／ ' : '';
    sections.get(name).push(`<div class="pl-branch q${r.quadrant}" data-level="${depth}">
        <span class="pl-indent">${'<span></span>'.repeat(Math.min(7, depth))}${depth > 7 ? '第' + (depth + 1) + '层' : ''}</span>
        ${children.length ? `<button class="ib" data-fold="${h(r.id)}" aria-label="${open ? '收起' : '展开'}${h(r.title)}" aria-expanded="${open}">${i(open ? 'down' : 'right', 15)}</button>` : '<span class="pl-leaf"></span>'}
        <button class="pl-node" data-edit="${h(r.id)}" ${r.status === 'upcoming' ? 'disabled' : ''}>
        <span>${prefix ? `<small>${h(prefix)}</small>` : ''}<b>${h(r.title)}</b> ${children.length ? ' · ' + children.length + ' 项' : ''}
        <small>${chosen.has(r.id) ? names[r.quadrant] : '上级任务'} · ${h(r.settings.owner || '待定')} · ${r.gaps.includes('parent') ? '上级待核' : outcomes[r.assessment]}</small></span>
        <span>${dates(r)}</span>${i('right', 14)}</button></div>`);
  }
  return `<p class="pl-explain">按事项与上级任务分组。每项单独验收，筛选时保留上级便于定位。</p>${batch.bar}${[
    ...sections,
  ]
    .map(
      ([name, lines]) =>
        `<section class="pl-tree paper"><h3>${i('life', 17)} ${h(name)}</h3>${lines.join('')}</section>`,
    )
    .join('')}`;
}

// 功能名：交叉核对责任、期限、条件与实测。
// 适用条件：当前选中的同一批条目。
// 子功能：分别标注已处理、缺口、验收和实测入口，突出单位或数值差异。
// 不适用条件：不把材料齐全视为已经独立验收。
function handoff(rows) {
  return `<p class="pl-explain">点击标题调整负责人和日期。只有预先设置了验收条件的任务，才可另行登记独立实测。</p>
    <section class="paper pl-table"><div class="pl-line pl-th"><b>事项与任务</b><b>责任人</b><b>日期节点</b><b>交接条件</b><b>独立验收</b></div>
    ${rows
      .map((r) => {
        const p = r.settings;
        const status =
          r.status === 'upcoming'
            ? '待生效'
            : r.status === 'record'
              ? '事件原件'
              : p.handled
                ? r.kind === 'promise'
                  ? '已处理 · 承诺未结'
                  : '已处理'
                : '待处理';
        return `<div class="pl-line q${r.quadrant}" data-row="${h(r.id)}">
        <button class="pl-name" data-edit="${h(r.id)}" ${r.status === 'upcoming' ? 'disabled' : ''}>
          <small>${h(r.event)} · ${kinds[r.kind]}</small><strong>${h(r.title)}</strong>
          <span>${names[r.quadrant]} · ${status}</span></button>
        <div data-label="负责人">${h(p.owner || '—')}</div><div data-label="日期节点">${dates(r)}</div>
        <div data-label="交接条件" class="${r.gaps.length ? 'pl-warning' : ''}">${r.gaps.map((k) => gaps[k]).join('、') || (r.status === 'record' || r.status === 'upcoming' ? '—' : '已填齐')}</div>
        <div data-label="独立验收"><strong class="pl-outcome o-${r.assessment}">${outcomes[r.assessment]}</strong>
          ${p.check ? `<small>目标 ${p.check.value} ${h(p.check.unit)}</small>` : ''}
          ${r.result ? `<small>${h(r.result.reviewer)} · ${r.result.value} ${h(r.result.unit)}</small>` : ''}
          ${p.check && !r.gaps.length ? `<button class="pl-link" data-assess="${h(r.id)}">登记实测 ${i('right', 12)}</button>` : ''}
        </div></div>`;
      })
      .join('')}</section>`;
}

// 功能名：检查一个日期节点是否在所选范围。
// 适用条件：视图时间已换算为东八区公历日。
// 子功能：支持当天、连续七天、整月与此后，月历始终保留相邻日期。
// 不适用条件：空日期不能命中限定日期的检索。
function includesDay(state, day) {
  if (state.mode === 'month' || state.period === 'all') return true;
  if (state.period === 'day') return day === state.day;
  if (state.period === 'week') return day >= state.day && day < shift(state.day, 0, 7);
  if (state.period === 'month') return day.slice(0, 7) === state.day.slice(0, 7);
  return day >= state.day;
}

// 功能名：在共享条件下重绘五个视图。
// 适用条件：已取得当前排期快照，筛选条件只在本页内有效。
// 子功能：按事项、责任、日期状况和象限选取行，区分节点数与项目数。
// 不适用条件：筛选不修改记录，也不掩盖当前筛选范围。
function draw(c) {
  const state = c.state;
  const term = state.term?.trim().toLowerCase();
  const subset = c.data.items.filter((r) => {
    if (state.event && r.event !== state.event) return false;
    if (
      state.mode !== 'month' &&
      state.period !== 'all' &&
      !r.slots.some((s) => includesDay(state, s.day))
    )
      return false;
    if (term && ![r.title, r.event, r.settings.owner].some((v) => v?.toLowerCase().includes(term)))
      return false;
    switch (state.filter) {
      case 'important':
        return r.important;
      case 'urgent':
        return r.urgent;
      case 'late':
        return r.late.length;
      case 'pending':
        return r.status === 'pending';
      case 'undated':
        return !r.slots.length;
      case 'gaps':
        return r.gaps.length;
      case 'check':
        return r.settings.check;
      case 'done':
        return r.settings.handled;
      case 'promise':
        return ['promise', 'agreement'].includes(r.kind);
      case 'event':
        return r.kind === 'event';
      default:
        return true;
    }
  });
  const rows = subset.filter((r) => !state.quad || r.quadrant === state.quad);
  const slots = (['month', 'agenda'].includes(state.mode) ? rows : [])
    .flatMap((r) => r.slots.filter((s) => includesDay(state, s.day)).map((s) => ({ s, r })))
    .sort(
      (a, b) =>
        a.s.day.localeCompare(b.s.day) ||
        (a.s.time || '').localeCompare(b.s.time || '') ||
        a.r.quadrant - b.r.quadrant,
    );
  for (const k of c.root.querySelectorAll('[data-tab]'))
    k.setAttribute('aria-pressed', String(k.dataset.tab === state.mode));
  c.root.querySelector('#pl-count').textContent = `${rows.length} / ${c.data.items.length} 项`;
  c.root.querySelector('#pl-reset').hidden =
    !state.quad &&
    !state.filter &&
    !state.term &&
    !state.event &&
    (state.mode === 'month' || state.period === 'all');
  c.root.querySelector('#pl-periods').hidden = state.mode === 'month';
  c.root.querySelector('#pl-from').value = state.day;
  c.root.querySelector('#pl-period').value = state.period;
  c.root.querySelector('#pl-span').textContent =
    state.mode === 'agenda'
      ? `${slots.length} 个日期节点 · ${rows.filter((r) => !r.slots.length).length} 项待排`
      : '按日期节点筛选，同一项只计一次';
  c.root.querySelector('#pl-legend').innerHTML = [1, 2, 3, 4]
    .map(
      (n) =>
        `<button class="q${n}" data-priority="${n}" aria-pressed="${n === state.quad}"><span class="pl-dot"></span>${names[n]}
    <b>${subset.filter((r) => r.quadrant === n).length}</b></button>`,
    )
    .join('');
  c.root.querySelector('#pl-body').innerHTML =
    !rows.length && state.mode !== 'month'
      ? '<div class="paper pl-empty">未找到符合条件的条目，请调整筛选或新建安排。</div>'
      : {
          month: () => calendar(c, rows, slots),
          agenda: () => agenda(c, rows, slots),
          matrix: () => matrix(c, rows),
          tree: () => tree(c, rows),
          handoff: () => {
            const batch = pageWindow(c, 'handoff', rows);
            return batch.bar + handoff(batch.part);
          },
        }[state.mode]();
}

// 功能名：初始化筛选、日期和操作入口。
// 适用条件：当前页面仍持有同一个快照。
// 子功能：保留跨视图选日，区分检索与编辑，支持跨月、回到今天及示例载入。
// 不适用条件：回看和暂停时不开放写入。
function controls(c) {
  const { root, state: s, data } = c;
  const events = [...new Set(data.items.map((r) => r.event))].sort();
  root.innerHTML = `<div class="pl-tools">
    <div class="pl-tabs" aria-label="切换视图">${Object.entries(tabs)
      .map(([id, label]) => `<button data-tab="${id}">${label}</button>`)
      .join('')}</div>
    <div class="pl-filters">
      <label>${i('search', 15)}<input type="search" id="pl-find" value="${h(s.term)}" aria-label="在日程内搜索" placeholder="标题或负责人"></label>
      <select id="pl-event" aria-label="按事项筛选"><option value="">全部事项</option>${events.map((e) => `<option value="${h(e)}">${h(e)}</option>`).join('')}</select>
      <select id="pl-filter" aria-label="按状态筛选"><option value="">全部条目</option>${Object.entries(
        options,
      )
        .map(([k, n]) => `<option value="${k}">${n}</option>`)
        .join('')}</select>
    </div></div>
    <div class="pl-key"><div id="pl-legend"></div><div><span id="pl-count" role="status"></span><button id="pl-reset" class="pl-link" hidden>清空筛选</button></div></div>
    <div id="pl-periods" class="pl-bar" hidden>
      <input type="date" id="pl-from" aria-label="选定日期" min="1900-01-01" max="2199-12-31" value="${s.day}">
      <button class="btn" data-today>今天</button>
      <select id="pl-period" aria-label="选择日期范围">${Object.entries(periods)
        .map(([k, n]) => `<option value="${k}">${n}</option>`)
        .join('')}</select>
      <small id="pl-span"></small>
    </div>
    <div id="pl-body"></div>`;
  root.querySelector('#pl-event').value = s.event || '';
  root.querySelector('#pl-filter').value = s.filter || '';
  root.onkeydown = (e) => {
    const day = e.target.dataset.day;
    if (!day || e.altKey || e.metaKey || e.ctrlKey) return;
    const step = {
      ArrowLeft: [0, -1],
      ArrowRight: [0, 1],
      ArrowUp: [0, -7],
      ArrowDown: [0, 7],
      PageUp: [-1, 0],
      PageDown: [1, 0],
    };
    if (!Object.hasOwn(step, e.key) && e.key !== 'Home') return;
    e.preventDefault();
    const next = e.key === 'Home' ? data.today : shift(day, ...step[e.key]);
    if (next < '1900-01-01' || next > '2199-12-31') return;
    s.day = next;
    s.pages = {};
    draw(c);
    root.querySelector('.pl-date[aria-pressed=true]').focus();
  };
  root.oninput = (e) => {
    if (e.target.id !== 'pl-find') return;
    s.term = e.target.value;
    s.pages = {};
    s.fold.clear();
    draw(c);
  };
  root.onchange = (e) => {
    const el = e.target;
    if (el.closest('[data-pager]')) {
      const group = el.closest('[data-pager]').dataset.pager;
      if (el.value && el.validity.valid) s.pages[group] = Number(el.value);
      draw(c);
      return;
    }
    if (el.id === 'pl-event') s.event = el.value;
    else if (el.id === 'pl-filter') {
      s.filter = el.value;
      if (['late', 'event', 'undated'].includes(s.filter)) {
        s.period = 'all';
        if (s.mode === 'month') s.mode = 'agenda';
      }
    } else if (el.id === 'pl-from' && el.validity.valid && el.value) {
      s.day = el.value;
      if (s.period === 'all') s.period = 'day';
    } else if (el.id === 'pl-period') s.period = el.value;
    else if (el.id === 'pl-month' && el.validity.valid && /^[0-9]{4}-[0-9]{2}$/.test(el.value)) {
      s.day = el.value === data.today.slice(0, 7) ? data.today : el.value + '-01';
    } else return;
    s.pages = {};
    s.fold.clear();
    draw(c);
  };
  c.host.onclick = (e) => {
    const button = e.target.closest('button');
    if (!button || !c.active() || button.disabled) return;
    const d = button.dataset;
    if ('edit' in d) return editPlan(c, c.rows.get(d.edit));
    if ('assess' in d) return assess(c, c.rows.get(d.assess));
    if ('add' in d) return editPlan(c);
    if ('example' in d) {
      button.disabled = true;
      c.commit(null, '已载入书展示例').catch((error) => {
        button.disabled = false;
        c.problem(error);
      });
      return;
    }
    if ('step' in d) {
      const group = button.closest('[data-pager]').dataset.pager;
      s.pages[group] += Number(d.step);
      draw(c);
      const pager = root.querySelector('[data-pager="' + group + '"]');
      pager?.querySelector('input')?.focus({ preventScroll: true });
      return;
    }
    if (!('fold' in d)) s.pages = {};
    if ('tab' in d) {
      s.mode = d.tab;
      if (s.mode === 'month') s.period = 'all';
    } else if ('priority' in d) s.quad = s.quad === +d.priority ? 0 : +d.priority;
    else if ('fold' in d) {
      if (s.fold.has(d.fold)) s.fold.delete(d.fold);
      else s.fold.add(d.fold);
    } else if ('day' in d) {
      s.day = d.day;
      draw(c);
      root.querySelector('.pl-date[aria-pressed=true]').focus({ preventScroll: true });
      return;
    } else if ('shift' in d) s.day = shift(s.day, +d.shift);
    else if ('today' in d) {
      s.day = data.today;
      if (s.mode !== 'month') s.period = 'day';
    } else if ('unscheduled' in d || button.id === 'pl-reset') {
      Object.assign(s, { quad: 0, filter: '', term: '', event: '', period: 'all', pages: {} });
      if ('unscheduled' in d) {
        s.filter = 'undated';
        s.mode = 'agenda';
      }
      s.fold.clear();
      controls(c);
      return;
    } else return;
    draw(c);
  };
  draw(c);
}

// 功能名：挂接本人计划页。
// 适用条件：已经绑定本机部件、配置、当前日期和账本版本。
// 子功能：丢弃迟到回应，提交后重读，载入当前计划或从原件直达编辑。
// 不适用条件：不对模型开放，不在后台自动写入。
export async function mountPlanner(c) {
  const s = c.state;
  c.main.innerHTML = '<p class="muted">正在核对日程与依据…</p>';
  const data = await c.request({ action: 'planner' });
  if (!c.active()) return;
  c.data = data;
  c.rows = new Map(data.items.map((r) => [r.id, r]));
  s.mode ??= 'month';
  s.period ??= 'all';
  if (!s.day || (s.today && s.day === s.today)) s.day = data.today;
  s.today = data.today;
  s.pages ??= {};
  s.fold ??= new Set();
  if (s.event && !data.items.some((r) => r.event === s.event)) s.event = '';
  c.main.innerHTML = `<div id="planner">${c.heading(
    '计划日历',
    `${dayLabel(data.today)}　·　${data.items.filter((r) => r.status === 'pending').length} 项待处理　·　${data.items.filter((r) => r.late.length).length} 项已超时`,
    `<div class="pl-actions">${c.demo ? '<button class="btn" data-example>载入书展示例</button>' : ''}
      ${data.create.length ? `<button class="btn primary" data-add>${i('plus', 16)}新建安排</button>` : ''}</div>`,
  )}
    <div id="pl-view"></div></div>`;
  c.host = c.main.querySelector('#planner');
  c.root = c.host.querySelector('#pl-view');
  // 功能名：报告当前排期请求遇到的错误。
  // 适用条件：返回时仍持有原页面。
  // 子功能：将排期拒绝码翻译给持有人，配置或版本冲突交给工作台同步。
  // 不适用条件：不对迟到的报错弹窗。
  c.problem = (error) => {
    if (!c.active()) return;
    if (errors[error.code]) c.notice(errors[error.code]);
    else c.fail(error);
  };
  // 功能名：把一次本人确认的变更带回原视图。
  // 适用条件：已生成完整表单或练习请求，原配置仍在。
  // 子功能：按唯一操作标记写入，跟到新日期或验收表，重新调阅当前状态。
  // 不适用条件：不从旧视图直接推算验收结果。
  c.commit = async (input, message) => {
    const token = crypto.randomUUID();
    await (input ? c.request({ ...input, token }) : c.example(token));
    if (!c.active()) return;
    if (input?.settings?.day) s.day = input.settings.day;
    else if (input?.action === 'new_plan' && input.due) s.day = input.due.slice(0, 10);
    if (input?.action === 'new_plan' || !input) {
      s.pages = {};
      Object.assign(s, { quad: 0, filter: '', term: '', event: '', mode: 'month', period: 'all' });
      if (!input) s.day = data.today;
      if (input && !input.settings.day && !input.due) {
        s.mode = 'agenda';
        s.period = 'all';
      }
    }
    if (input?.action === 'assess_plan') {
      s.mode = 'handoff';
      s.pages = {};
      s.filter = 'check';
      s.period = 'all';
      s.term = '';
      s.quad = 0;
    }
    c.showPendingView();
    c.dismiss();
    await c.load();
    c.notice(message);
  };
  controls(c);
  if (s.edit) {
    const row = c.rows.get(s.edit);
    delete s.edit;
    if (row) editPlan(c, row);
    else c.notice('原件已变化，请重查日程');
  }
  c.watch(data.refresh);
}

export { options, tabs, names, periods, advice, kindsOfTime, weekdays };
