import { icon as i, esc as h } from './icons.js';

// The server owns the proof. This layout only arranges its public, projected edges.
// A gate is one conjunction. Alternative paths never share a gate.
const LIMIT = 180,
  gap = 108;
const words = {
  ready: '有依据',
  missing: '待补依据',
  incomplete: '依赖未全',
  review: '须复核',
  clear: '齐全',
  challenged: '受挑战',
  superseded: '旧版',
  expired: '已到期',
  closed: '已结案',
};

// 功能名：把已授权的记忆和共同依据排成关系画布。
// 适用条件：工作台已经给出可见记录和当前聚焦项。
// 子功能：分列放置原件与判断框，保留列宽，跨列线需要绕行时在上下留出通道。
// 不适用条件：不计算授权或证据效力，不把集合外的原件补进图里。
function graph(records, rows, focus, whole, selected) {
  const near = new Map(records.map((r) => [r.id, new Set()]));
  const root = rows.get(focus);
  const numbered = (r) => r.paths.map((path, k) => ({ ...path, k }));
  const paths = numbered(root).filter((p) => selected === -1 || p.k === selected);
  function connect(id, dep) {
    if (!near.has(dep)) return;
    near.get(dep).add(id);
    near.get(id).add(dep);
  }
  for (const r of records) {
    for (const path of r.id === focus ? paths : r.paths) {
      for (const dep of path.refs) connect(r.id, dep);
    }
    for (const dep of r.objections) connect(r.id, dep);
  }
  const ids = new Set([focus]);
  for (const id of ids) for (const other of near.get(id)) ids.add(other);
  if (whole) for (const r of records) ids.add(r.id);
  const shown = new Set(Array.from(ids).slice(0, LIMIT)),
    points = new Map(),
    edges = [];
  let historyCount = 0;
  function add(id, kind, row, extra = {}) {
    const gate = kind === 'gate';
    points.set(id, {
      id,
      kind,
      row,
      w: gate ? 132 : 212,
      h: gate ? 68 : 94,
      from: [],
      to: [],
      rank: 0,
      ...extra,
    });
  }
  for (const id of shown) add(id, 'note', rows.get(id));
  function link(src, dst, type) {
    if (!points.has(src)) {
      const ref = rows.get(src);
      if (ref && ref.state !== 'live' && shown.size + historyCount < LIMIT) {
        // An authorized prior edition is a terminal inspection link. It must
        // never join the current graph, expand old paths or substitute a successor.
        add(src, 'history', ref);
        historyCount++;
      } else {
        const why = ref ? '超出显示上限' : type === 'against' ? '反证不可见' : '依据不可见';
        src = '?' + dst + '|' + why;
        if (points.has(src)) {
          points.get(src).count++;
          return;
        }
        add(src, 'gap', null, { why, count: 1 });
      }
    }
    const a = points.get(src),
      b = points.get(dst);
    a.to.push(b);
    b.from.push(a);
    edges.push({ a, b, type });
  }
  for (const id of shown) {
    const row = rows.get(id);
    for (const p of id === focus ? paths : numbered(row)) {
      const key = '@' + id + '|' + p.k;
      // Archiving preserves logical support but can prevent automatic retrieval.
      const restricted = p.state === 'clear' && !p.readable;
      const type = restricted ? 'restricted' : p.state;
      add(key, 'gate', row, { path: p, restricted });
      for (const ref of p.refs) link(ref, key, type);
      link(key, id, type);
    }
    for (const objection of row.objections) link(objection, id, 'against');
  }
  // Level by the longest visible proof. Cycles remain visible with back edges.
  const queue = [];
  for (const p of points.values()) {
    p.left = p.from.length;
    if (!p.left) queue.push(p);
  }
  for (const a of queue) {
    for (const b of a.to) {
      b.rank = Math.max(b.rank, a.rank + 1);
      if (!--b.left) queue.push(b);
    }
  }
  for (const p of points.values()) if (p.left && p.kind === 'gate') p.rank = Math.max(1, p.rank);
  const cols = new Map(),
    isolated = [];
  for (const p of points.values()) {
    if (!p.from.length && !p.to.length && p.id !== focus) {
      isolated.push(p);
      continue;
    }
    if (!cols.has(p.rank)) cols.set(p.rank, []);
    cols.get(p.rank).push(p);
  }
  const columns = [];
  const inset = edges.some(({ a, b }) => b.rank > a.rank + 1) ? 20 : 0;
  let w = 0,
    height = 0;
  for (const col of cols.values()) height = Math.max(height, col.length * 132 - 38);
  for (const [, col] of [...cols].sort(([a], [b]) => a - b)) {
    const width = Math.max(...col.map((p) => p.w));
    const mean = (p) => (p.to.length ? p.to.reduce((s, e) => s + (e.path?.k ?? 0), 0) / p.to.length : 0);
    col.sort((a, b) => mean(a) - mean(b));
    col.forEach((p, n) => {
      p.column = columns.length;
      p.x = w + (width - p.w) / 2;
      p.y = inset + height / 2 + ((n + 0.5) / col.length - 0.5) * (height + 38) - p.h / 2;
    });
    columns.push({ left: w, right: w + width, cards: col });
    w += width + gap;
  }
  height += inset * 2;
  w -= gap;
  if (isolated.length) {
    const perLine = Math.max(3, Math.round((w + 32) / 244));
    const off = height + 80;
    isolated.forEach((p, k) => {
      p.x = (k % perLine) * 244;
      p.y = off + Math.floor(k / perLine) * 122;
    });
    w = Math.max(w, Math.min(perLine, isolated.length) * 244 - 32);
    height = isolated.at(-1).y + 94;
  }
  // Use one focus and one focused route even if the same evidence serves other goals.
  return { root, paths, shown, points, edges, columns, w, height, historyCount, omitted: ids.size - shown.size };
}

function disrupted(p, lost) {
  return p.kind === 'gate' && p.path.state === 'clear' && p.path.refs.some((k) => lost.has(k));
}

// 功能名：让跨列的正向连线避开沿途的卡片。
// 适用条件：连线从左向右，至少跨过一个中间列，上下各有 20 像素空白。
// 子功能：合并中间卡片占用的高度，在最近的空隙直行，最多在首尾各转一次弯。
// 不适用条件：不改动节点位置和端点，不解决回边或不同连线之间的交叉。
function acrossColumns(columns, a, b) {
  const startY = a.y + a.h / 2;
  const endY = b.y + b.h / 2;
  const obstacles = columns
    .slice(a.column + 1, b.column)
    .flatMap((col) => col.cards)
    .sort((p, q) => p.y - q.y);
  // 合并各列卡片占用的高度区间，只需要找到包含起点高度的那一段。
  let top = -Infinity,
    bottom = -Infinity;
  for (const card of obstacles) {
    const entry = card.y - 14;
    if (entry >= bottom) {
      if (entry >= startY) break;
      top = entry;
    }
    bottom = Math.max(bottom, card.y + card.h + 14);
  }
  const lane = bottom <= startY ? startY : startY - top < bottom - startY ? top : bottom;
  let path = `M${a.x + a.w} ${startY}`;
  if (lane !== startY) {
    const x = columns[a.column].right;
    const next = columns[a.column + 1].left;
    const mid = (x + next) / 2;
    path += ` H${x} C${mid} ${startY} ${mid} ${lane} ${next} ${lane}`;
  }
  const x = columns[b.column - 1].right;
  const left = columns[b.column].left;
  const mid = (x + left) / 2;
  return path + ` H${x} C${mid} ${lane} ${mid} ${endY} ${left - 8} ${endY} H${b.x - 4}`;
}

// 功能名：依据实际依赖生成连线及箭头。
// 适用条件：图中已放置原件和判断框，试算移除集合可为空。
// 子功能：按状态选择线型和颜色，跨列时避开沿途卡片，保留原有的箭头方向。
// 不适用条件：只表示本次投影，不据此写入或改变事实。
function wires(g, lost) {
  const names = {
    clear: '#458876',
    challenged: '#b37b38',
    restricted: '#a36526',
    missing: '#929c99',
    against: '#bd5550',
  };
  const defs = Object.entries(names)
    .map(
      ([k, color]) =>
        `<marker id="tip-${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="${color}"/></marker>`,
    )
    .join('');
  // 功能名：绘制一条指向依赖方的线。
  // 适用条件：起点和终点都已排入画布。
  // 子功能：区分跨列、相邻列与回边，按试算结果更新缺失样式。
  // 不适用条件：不把路过的卡片当成新的依赖。
  const line = ({ a, b, type }) => {
    if ((type === 'clear' || type === 'restricted') && (lost.has(a.id) || disrupted(a, lost))) type = 'missing';
    const x = a.x + a.w,
      y = a.y + a.h / 2,
      x2 = b.x - 4,
      y2 = b.y + b.h / 2;
    const mid = (x + x2) / 2;
    const d =
      b.column > a.column + 1
        ? acrossColumns(g.columns, a, b)
        : x2 > x
          ? `M${x} ${y} C${mid} ${y} ${mid} ${y2} ${x2} ${y2}`
          : `M${x} ${y} C${x + 70} ${y} ${x + 70} ${y - 62} ${x} ${y - 62} L${x2} ${y - 62} Q${x2 - 64} ${y - 62} ${x2 - 36} ${y2} H${x2}`;
    return `<path class="edge ${type}" d="${d}" fill="none" stroke="${names[type]}" ${type === 'restricted' ? 'stroke-dasharray="3 5"' : ''} stroke-width="2" marker-end="url(#tip-${type})"/>`;
  };
  return `<svg class="wires" aria-hidden="true" width="${g.w}" height="${g.height}"><defs>${defs}</defs>${g.edges.map(line).join('')}</svg>`;
}

function gateStatus(p, lost) {
  const broken = disrupted(p, lost);
  const count = p.path.refs.length;
  return {
    type: broken ? 'missing' : p.restricted ? 'restricted' : p.path.state,
    title: `依据 ${p.path.k + 1} · ${broken ? '试算中断' : words[p.path.state]}`,
    note: !broken && p.restricted ? count + ' 项 · 调阅受限' : '需同时具备 ' + count + ' 项',
  };
}

function canOmit(r) {
  return r.state === 'live' && r.use === 'ready' && r.kind !== 'goal';
}

function noteStatus(r, removed, lost) {
  if (removed.has(r.id)) return '试算移去';
  if (lost.has(r.id)) return '试算失据';
  if (r.belief === 'conflict') return '有冲突';
  if (r.belief === 'refuted') return '有反证';
  if (r.use === 'ready' && !r.readable) return r.archived ? '调阅受限' : '有据 · 调阅受限';
  return words[r.use];
}

function card(p, focus, testing, removed, lost, partName, caption) {
  const r = p.row,
    style = `left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px`;
  if (p.kind === 'gap') {
    const hint = p.why === '超出显示上限' ? '打开结论详情逐项查看' : '当前范围内无法查看原件';
    return `<div class="map-card gap" role="note" title="${hint}" style="${style}">${i('warn')}${p.count > 1 ? p.count + ' 项' : ''}${p.why}</div>`;
  }
  const label = caption(r.id),
    name = h(label);
  if (p.kind === 'gate') {
    const { type, title, note } = gateStatus(p, lost);
    return `<button class="gate ${type}" style="${style}" data-route="${p.path.k}" data-focus="${r.id}"
      aria-label="聚焦${name}的${title}，${note}" title="聚焦这组依据">
    <b>${title}</b><small>${note}</small></button>`;
  }
  if (p.kind === 'history') {
    return `<button class="map-card history-ref" style="${style}" data-action="detail" data-history-ref data-id="${r.id}" title="${name} · 只读回查">
    <span>${i('clock', 15)}${words[r.state] || '历史版本'}<small class="alert">只读回查</small></span>
    <strong>${name}</strong><small>查看原文 · 不作当前依据</small></button>`;
  }
  const select = testing && canOmit(r);
  const stamp = noteStatus(r, removed, lost);
  const press = select
    ? `data-mask="${p.id}" aria-pressed="${removed.has(p.id)}"`
    : 'data-action="detail"';
  const shortId = label === r.title ? '' : h(r.id.slice(-6)) + ' · ';
  return `<button class="map-card ${lost.has(p.id) ? 'sim-loss' : ''} ${select ? 'selectable' : ''} ${r.part} ${p.id === focus ? 'target' : ''}" style="${style}" ${press} data-id="${p.id}" title="${name}" ${p.id === focus ? 'aria-current="true"' : ''}>
  <span>${i(r.part, 15)}${h(partName(r))}${r.archived ? ' · 已归档' : ''} <small class="${r.use !== 'ready' || !r.readable ? 'alert' : ''}">${stamp}</small></span>
  <strong>${name}</strong><small>${shortId}${r.paths.length > 1 ? r.paths.length + ' 套替代依据 · ' : ''}${h(r.event)}</small></button>`;
}

export function drawMap({
  main,
  partName,
  records,
  byId,
  caption,
  past,
  focus,
  mapAll,
  setFocus,
  setAll,
  empty,
  btn,
  mini,
  heading,
  omit,
  fail,
}) {
  const title = heading(
    '关系画布',
    (past ? '历史回看，' : '') + '从左向右读。每组条件须同时满足，多组之间可替代。',
    records.length ? btn('reading', '按预算复核', 'paper') : '',
  );
  if (!records.length) {
    main.innerHTML = title + empty('还没有可画的记忆', '启用一个部件或新建记忆。');
    return () => {};
  }
  const ranked = [...records].sort(
    (a, b) => b.paths.length - a.paths.length || b.objections.length - a.objections.length,
  );
  if (!records.some((r) => r.id === focus)) focus = ranked[0].id;
  setFocus(focus);
  main.innerHTML =
    title +
    `<section class="paper board">
  <div class="map-tools"><label>聚焦<select id="map-topic" aria-label="聚焦记忆">${ranked.map((r) => `<option value="${r.id}" ${r.id === focus ? 'selected' : ''}>${h(caption(r.id))} · ${h(r.event)}${r.archived ? ' · 已归档' : ''}</option>`).join('')}</select></label>
   <div class="cluster"><button type="button" class="btn" id="whatif" aria-controls="simulation world map-near" aria-pressed="false">${i('undo', 16)}试算遗忘</button>
   <div class="toggle" id="map-mode"><button type="button" data-all="0">只看关联</button><button type="button" data-all="1">全部记忆</button></div></div>
  </div>
  <div id="simulation" hidden aria-live="polite"></div>
  <div id="map-near"></div>
  <div id="map-viewport" role="region" aria-label="记忆关系图，方向键可平移，加减号可缩放" aria-describedby="map-hint" tabindex="0"><div id="world"></div></div>
  <div class="map-overlay"><div id="map-routes"></div>
   <div class="zoom">${mini('zoom-out', 'minus', '缩小')}<output id="level"></output>${mini('zoom-in', 'plus', '放大')}${mini('fit', 'fit', '适应画布')}${mini('center', 'target', '定位当前记忆')}</div>
  </div>
  <div class="map-info"><div class="map-key"><span>条件齐全</span><span>待核或受限</span><span>反证</span></div><span id="map-count" aria-live="polite"></span></div>
 </section><p class="tiny map-hint" id="map-hint">点记录看原文，点判断框聚焦一组依据。拖动平移，滚轮或双指缩放，按 0 适应画布，Home 定位当前条目。历史引用仅供回查。</p>`;
  const $ = (s) => main.querySelector(s),
    plane = $('#map-viewport'),
    world = $('#world'),
    level = $('#level');
  let scale = 1,
    x = 0,
    y = 0,
    g,
    route = -1;
  let testing = false,
    removed = new Set(),
    lost = new Set(),
    seq = 0;
  const feedback = $('#simulation');
  function paint() {
    const active = world.contains(document.activeElement) && document.activeElement.dataset.mask;
    world.innerHTML =
      wires(g, lost) +
      Array.from(g.points.values(), (p) => card(p, focus, testing, removed, lost, partName, caption)).join('');
    if (active) world.querySelector(`[data-mask="${active}"]`)?.focus({ preventScroll: true });
    syncNearby();
  }
  function syncNearby() {
    for (const label of main.querySelectorAll('[data-gate-status]')) {
      const point = g.points.get('@' + focus + '|' + label.dataset.gateStatus);
      const { title, note } = gateStatus(point, lost);
      label.textContent = title + ' · ' + note;
    }
    // The narrow view can run the same trial without zooming into the graph.
    for (const b of main.querySelectorAll('#map-near .trial-source')) {
      const selected = removed.has(b.dataset.id);
      if (testing) {
        delete b.dataset.action;
        b.setAttribute('aria-pressed', String(selected));
      } else {
        b.dataset.action = 'detail';
        b.removeAttribute('aria-pressed');
      }
      b.querySelector('span').textContent = !testing ? '' : selected ? '还原' : '移去';
    }
  }
  function resetTest() {
    seq++;
    removed.clear();
    lost.clear();
    feedback.hidden = !testing;
    feedback.textContent = testing
      ? '点虚线框或速览中的“移去”，试算推导是否中断。不会改动记忆。'
      : '';
    main.querySelector('[data-action=reading]').disabled = testing || g.root.archived;
    $('#whatif').setAttribute('aria-pressed', String(testing));
    $('#whatif').innerHTML = i('undo', 16) + (testing ? '退出试算' : '试算遗忘');
    paint();
  }
  async function toggle(id) {
    if (!testing) return;
    const ticket = ++seq;
    if (removed.has(id)) removed.delete(id);
    else removed.add(id);
    if (!removed.size) {
      resetTest();
      return;
    }
    feedback.textContent = '正在重算各组依据…';
    try {
      const { impact } = await omit([...removed]);
      if (ticket !== seq || !world.isConnected) return;
      lost = new Set(impact.lost);
      const others = impact.lost.filter((k) => !removed.has(k)),
        names = others
          .slice(0, 3)
          .map((k) => (byId.has(k) ? caption(k) : null))
          .filter(Boolean);
      const result = others.length
        ? '另有 ' +
          others.length +
          ' 条失去依据（' +
          names.join('、') +
          (others.length > names.length ? '等' : '') +
          '）'
        : '其他可用结论仍有依据';
      feedback.innerHTML = `<span>移去 ${removed.size} 条 · ${h(result)} · 涉及 ${impact.duties.length} 项责任 · 保留这些材料的已知净节省 ${Number(impact.minutes.toFixed(2))} 分钟。只试算推导，反证和调阅标记保持不变。</span>${btn('clear-omit', '清空试算', 'undo', 'link')}`;
      paint();
    } catch (err) {
      if (ticket === seq && world.isConnected) {
        resetTest();
        fail(err);
      }
    }
  }
  function show() {
    world.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
    level.textContent = Math.round(100 * scale) + '%';
  }
  function fit() {
    scale = Math.min(
      1.12,
      Math.max(0.08, (plane.clientWidth - 68) / g.w),
      Math.max(0.08, (plane.clientHeight - 104) / g.height),
    );
    x = (plane.clientWidth - scale * g.w) / 2;
    y = (plane.clientHeight - scale * g.height) / 2 - 16;
    show();
  }
  function center(p = g.points.get(focus)) {
    scale = Math.max(0.9, scale);
    x = plane.clientWidth / 2 - (p.x + p.w / 2) * scale;
    y = plane.clientHeight / 2 - 18 - (p.y + p.h / 2) * scale;
    show();
  }
  function zoom(factor, px = plane.clientWidth / 2, py = plane.clientHeight / 2) {
    const target = Math.min(3, Math.max(0.05, scale * factor));
    x = px - ((px - x) * target) / scale;
    y = py - ((py - y) * target) / scale;
    scale = target;
    show();
  }
  function draw() {
    g = graph(records, byId, focus, mapAll, route);
    const here = g.root;
    function jumps(ids, kind) {
      const buttons = [];
      let hidden = 0;
      for (const id of ids) {
        const record = byId.get(id);
        if (!record) {
          hidden++;
          continue;
        }
        const label = caption(id);
        if (record.state !== 'live') {
          const state = words[record.state] || '历史版本';
          buttons.push(`<button type="button" class="btn jump" data-action="detail" data-history-ref data-id="${id}">${i('clock', 16)}${h(label)} · ${state} · 只读回查</button>`);
        } else {
          const title = h(label) + (record.archived ? ' · 已归档' : '');
          const selectable = canOmit(record);
          buttons.push(`<button type="button" class="btn jump ${selectable ? 'trial-source' : ''}" data-action="detail" data-id="${id}">${i('link', 16)}${selectable ? '<span></span>' : ''}${title}</button>`);
        }
      }
      if (hidden) buttons.push(`<span class="tag amber">${hidden} 项${kind}不可见</span>`);
      return buttons.join('');
    }
    const count = g.paths.reduce((n, path) => n + path.refs.length, here.objections.length);
    const folded = count > 8;
    const scope = route < 0 ? '' : `仅看依据 ${route + 1}，结论按全部依据判断`;
    // A large adjacent list must not push the phone canvas several screens down.
    $('#map-near').innerHTML = `<details ${folded ? '' : 'open'}><summary>关系速览 · ${h(caption(here.id))}${folded ? ' · 共 ' + count + ' 项引用' : ''}</summary></details>`;
    const details = $('#map-near details');
    function fill() {
      const lines = g.paths
        .map(
          (p) => `<div class="tiny" data-gate-status="${p.k}"></div><div class="cluster">${jumps(p.refs, '依据')}</div>`,
        )
        .join('');
      details.insertAdjacentHTML(
        'beforeend',
        `
        ${scope ? `<p class="tiny">${scope}</p>` : ''}
        ${lines || '<p class="tiny">这条记忆没有登记前提。</p>'}
        ${here.objections.length ? `<p class="danger-text">反证</p>${jumps(here.objections, '反证')}` : ''}
        ${btn('detail', '查看聚焦条目', 'paper', 'link', here.id)}`,
      );
    }
    if (!folded) fill();
    else {
      details.ontoggle = () => {
        if (!details.open || !details.isConnected) return;
        details.ontoggle = null;
        fill();
        syncNearby();
      };
    }
    resetTest();
    $('#map-count').textContent =
      (scope ? scope + ' · ' : '') +
      `已显示 ${g.shown.size} / ${records.length} 条` +
      (g.historyCount ? ' · 另有 ' + g.historyCount + ' 条历史引用' : '') +
      (g.omitted ? ' · 还有 ' + g.omitted + ' 条超出画布上限' : '');
    $('#map-routes').innerHTML = route < 0 ? '' : btn('reset-route', '返回全部依据', 'undo');
    $('#map-mode')
      .querySelectorAll('button')
      .forEach((b) => b.setAttribute('aria-pressed', String(Boolean(+b.dataset.all) === mapAll)));
    fit();
  }
  function choose(id, which = -1) {
    focus = id;
    route = which;
    setFocus(focus);
    $('#map-topic').value = id;
    draw();
  }
  $('#map-topic').onchange = (e) => choose(e.target.value);
  main.querySelector('.board').onclick = (ev) => {
    const el = ev.target.closest('button');
    if (!el) return;
    const a = el.dataset.action;
    if (el.id === 'whatif') {
      testing = !testing;
      resetTest();
      return;
    }
    if (a === 'clear-omit') {
      resetTest();
      if (ev.detail === 0) $('#whatif').focus({ preventScroll: true });
      return;
    }
    if (el.dataset.mask || (testing && el.classList.contains('trial-source'))) {
      toggle(el.dataset.id);
      return;
    }
    if (a === 'zoom-in') zoom(1.25);
    if (a === 'zoom-out') zoom(0.8);
    if (a === 'fit') fit();
    if (a === 'center') center();
    if (a === 'reset-route') {
      choose(focus);
      if (ev.detail === 0) world.querySelector('.target').focus({ preventScroll: true });
    }
    if (el.dataset.all !== undefined) {
      mapAll = Boolean(+el.dataset.all);
      setAll(mapAll);
      choose(focus);
    }
    if (el.dataset.route !== undefined) {
      mapAll = false;
      setAll(false);
      choose(el.dataset.focus, +el.dataset.route);
      if (ev.detail === 0) $('#map-routes button').focus({ preventScroll: true });
    }
  };
  plane.onwheel = (e) => {
    e.preventDefault();
    const r = plane.getBoundingClientRect();
    zoom(Math.exp(-0.0016 * e.deltaY), e.clientX - r.left, e.clientY - r.top);
  };
  plane.onkeydown = (e) => {
    const offsets = { ArrowUp: [0, 40], ArrowDown: [0, -40], ArrowLeft: [40, 0], ArrowRight: [-40, 0] };
    if (Object.hasOwn(offsets, e.key)) {
      e.preventDefault();
      x += offsets[e.key][0];
      y += offsets[e.key][1];
      show();
    }
    if (e.key === '+' || e.key === '=') zoom(1.25);
    if (e.key === '-') zoom(0.8);
    if (e.key === '0') fit();
    if (e.key === 'Home') {
      e.preventDefault();
      world.querySelector('.target').focus({ preventScroll: true });
      center();
    }
  };
  plane.onfocusin = (e) => {
    if (e.target === plane || !e.target.matches(':focus-visible')) return;
    const area = plane.getBoundingClientRect(),
      r = e.target.getBoundingClientRect();
    if (r.x < area.x || r.y < area.y || r.right > area.right || r.bottom > area.bottom || scale < 0.48) {
      const box = e.target;
      center({ x: box.offsetLeft, y: box.offsetTop, w: box.offsetWidth, h: box.offsetHeight });
    }
  };
  const pointers = new Map();
  plane.onpointerdown = (e) => {
    if (e.button || e.target.closest('button')) return;
    plane.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, e);
    plane.classList.add('panning');
  };
  plane.onpointermove = (e) => {
    const last = pointers.get(e.pointerId);
    if (!last) return;
    if (pointers.size === 1) {
      x += e.clientX - last.clientX;
      y += e.clientY - last.clientY;
      show();
    }
    if (pointers.size === 2) {
      const other = [...pointers.values()].find((p) => p.pointerId !== e.pointerId);
      const dist = (p) => Math.hypot(other.clientX - p.clientX, other.clientY - p.clientY);
      const r = plane.getBoundingClientRect();
      if (dist(last) > 0)
        zoom(
          dist(e) / dist(last),
          (other.clientX + e.clientX) / 2 - r.x,
          (other.clientY + e.clientY) / 2 - r.y,
        );
    }
    pointers.set(e.pointerId, e);
  };
  plane.onlostpointercapture = (e) => {
    pointers.delete(e.pointerId);
    if (!pointers.size) plane.classList.remove('panning');
  };
  draw();
  const observer = new ResizeObserver(fit);
  observer.observe(plane);
  return () => {
    seq++;
    observer.disconnect();
  };
}
