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
};

function graph(records, focus, whole, selected) {
  const rows = new Map(records.map((r) => [r.id, r]));
  const near = new Map(records.map((r) => [r.id, new Set()]));
  function groups(r) {
    return r.paths
      .map((path, k) => ({ ...path, k }))
      .filter((p) => r.id !== focus || selected === -1 || p.k === selected);
  }
  for (const r of records) {
    for (const dep of [...groups(r).flatMap((p) => p.refs), ...r.objections]) {
      if (rows.has(dep)) {
        near.get(dep).add(r.id);
        near.get(r.id).add(dep);
      }
    }
  }
  const ids = new Set([focus]);
  for (const id of ids) for (const other of near.get(id)) ids.add(other);
  const relevant = ids.size;
  if (whole) for (const r of records) ids.add(r.id);
  const shown = new Set(Array.from(ids).slice(0, LIMIT)),
    points = new Map(),
    edges = [];
  const root = rows.get(focus);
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
      const why = !src ? '依据不可见' : rows.has(src) ? '超出显示上限' : '原依据已不可用';
      src = '?' + dst + '|' + why;
      if (!points.has(src)) add(src, 'gap', null, { why });
    }
    const a = points.get(src),
      b = points.get(dst);
    a.to.push(b);
    b.from.push(a);
    edges.push({ a, b, type });
  }
  for (const id of shown) {
    const row = rows.get(id);
    for (const p of groups(row)) {
      const key = '@' + id + '|' + p.k;
      add(key, 'gate', row, { path: p });
      for (const ref of p.refs) link(ref, key, p.state);
      link(key, id, p.state);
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
  let w = 0,
    height = 0;
  for (const col of cols.values()) height = Math.max(height, col.length * 132 - 38);
  for (const [, col] of [...cols].sort(([a], [b]) => a - b)) {
    const width = Math.max(...col.map((p) => p.w));
    const mean = (p) => (p.to.length ? p.to.reduce((s, e) => s + (e.path?.k ?? 0), 0) / p.to.length : 0);
    col.sort((a, b) => mean(a) - mean(b));
    col.forEach((p, n) => {
      p.x = w + (width - p.w) / 2;
      p.y = height / 2 + ((n + 0.5) / col.length - 0.5) * (height + 38) - p.h / 2;
    });
    w += width + gap;
  }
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
  return { root, shown, points, edges, w, height, relevant, omitted: ids.size - shown.size };
}

function disrupted(p, lost) {
  return p.kind === 'gate' && p.path.state === 'clear' && p.path.refs.some((k) => lost.has(k));
}
function wires(g, lost) {
  const names = { clear: '#458876', challenged: '#b37b38', missing: '#929c99', against: '#bd5550' };
  const defs = Object.entries(names)
    .map(
      ([k, color]) =>
        `<marker id="tip-${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0L10 5L0 10z" fill="${color}"/></marker>`,
    )
    .join('');
  const line = ({ a, b, type }) => {
    if (type === 'clear' && (lost.has(a.id) || disrupted(a, lost))) type = 'missing';
    const x = a.x + a.w,
      y = a.y + a.h / 2,
      x2 = b.x - 4,
      y2 = b.y + b.h / 2;
    const mid = (x + x2) / 2;
    const d =
      x2 > x
        ? `M${x} ${y} C${mid} ${y} ${mid} ${y2} ${x2} ${y2}`
        : `M${x} ${y} C${x + 70} ${y} ${x + 70} ${y - 62} ${x} ${y - 62} L${x2} ${y - 62} Q${x2 - 64} ${y - 62} ${x2 - 36} ${y2} H${x2}`;
    return `<path class="edge ${type}" d="${d}" fill="none" stroke="${names[type]}" stroke-width="2" marker-end="url(#tip-${type})"/>`;
  };
  return `<svg class="wires" aria-hidden="true" width="${g.w}" height="${g.height}"><defs>${defs}</defs>${g.edges.map(line).join('')}</svg>`;
}

function card(p, focus, testing, removed, lost, partName) {
  const r = p.row,
    style = `left:${p.x}px;top:${p.y}px;width:${p.w}px;height:${p.h}px`;
  if (p.kind === 'gap') return `<div class="map-card gap" style="${style}">${i('warn')}${p.why}</div>`;
  if (p.kind === 'gate') {
    const path = p.path,
      broken = disrupted(p, lost);
    return `<button class="gate ${broken ? 'missing' : path.state}" style="${style}" data-route="${path.k}" data-focus="${r.id}" title="聚焦这组依据">
    <b>依据 ${path.k + 1} · ${broken ? '试算中断' : words[path.state]}</b><small>需同时具备 ${path.refs.length} 项</small></button>`;
  }
  const select = testing && r.use === 'ready' && r.kind !== 'goal';
  const stamp = removed.has(p.id)
    ? '试算移去'
    : lost.has(p.id)
      ? '试算失据'
      : r.belief === 'conflict'
        ? '有冲突'
        : words[r.use];
  const press = select
    ? `data-mask="${p.id}" aria-pressed="${removed.has(p.id)}"`
    : 'data-action="detail"';
  return `<button class="map-card ${lost.has(p.id) ? 'sim-loss' : ''} ${select ? 'selectable' : ''} ${r.part} ${p.id === focus ? 'target' : ''}" style="${style}" ${press} data-id="${p.id}" title="${h(r.title)}">
  <span>${i(r.part, 15)}${h(partName(r))}${r.archived ? ' · 已归档' : ''} <small class="${r.use !== 'ready' ? 'alert' : ''}">${stamp}</small></span>
  <strong>${h(r.title)}</strong><small>${r.paths.length > 1 ? r.paths.length + ' 套替代依据 · ' : ''}${h(r.event)}</small></button>`;
}

export function drawMap({
  main,
  partName,
  records,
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
    '从左向右读。每组内的条件须同时满足，多组之间可替代。',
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
  <div class="map-tools"><label>聚焦<select id="map-topic" aria-label="聚焦记忆">${ranked.map((r) => `<option value="${r.id}" ${r.id === focus ? 'selected' : ''}>${h(r.title)} · ${h(r.event)}</option>`).join('')}</select></label>
   <div class="cluster"><button type="button" class="btn" id="whatif" aria-pressed="false">${i('undo', 16)}试算遗忘</button>
   <div class="toggle" id="map-mode"><button type="button" data-all="0">只看关联</button><button type="button" data-all="1">全部记忆</button></div></div>
  </div>
  <div id="simulation" hidden aria-live="polite"></div>
  <div id="map-near"></div>
  <div id="map-viewport" role="region" aria-label="记忆关系图，方向键可平移，加减号可缩放" tabindex="0"><div id="world"></div></div>
  <div class="map-overlay"><div id="map-routes"></div>
   <div class="zoom">${mini('zoom-out', 'minus', '缩小')}<output id="level"></output>${mini('zoom-in', 'plus', '放大')}${mini('fit', 'fit', '适应画布')}${mini('center', 'target', '定位当前记忆')}</div>
  </div>
  <div class="map-info"><div class="map-key"><span>条件齐全</span><span>待核或缺失</span><span>反证</span></div><span id="map-count"></span></div>
 </section><p class="tiny map-hint">拖动空白处平移，滚轮或双指缩放。点开节点查看原话，点判断框单看一组依据。</p>`;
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
    world.innerHTML =
      wires(g, lost) +
      Array.from(g.points.values(), (p) => card(p, focus, testing, removed, lost, partName)).join('');
  }
  function resetTest() {
    seq++;
    removed.clear();
    lost.clear();
    feedback.hidden = !testing;
    feedback.textContent = testing
      ? '点选虚线框中的依据，试着同时拿掉它们。目标保持不变，试算不改动记忆。'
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
          .map((k) => records.find((r) => r.id === k)?.title)
          .filter(Boolean);
      const result = others.length
        ? '另有 ' +
          others.length +
          ' 条失去依据（' +
          names.join('、') +
          (others.length > names.length ? '等' : '') +
          '）'
        : '其他可用结论仍有依据';
      feedback.innerHTML = `<span>移去 ${removed.size} 条 · ${h(result)} · 涉及 ${impact.duties.length} 项责任 · 保留这些材料的已知净节省 ${Number(impact.minutes.toFixed(2))} 分钟</span>${btn('clear-omit', '清空试算', 'undo', 'link')}`;
      paint();
      world.querySelector(`[data-mask="${id}"]`)?.focus({ preventScroll: true });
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
    g = graph(records, focus, mapAll, route);
    const here = g.root;
    const node = (id) => records.find((r) => r.id === id);
    const jump = (id) =>
      node(id)
        ? btn('detail', node(id).title + (node(id).archived ? ' · 已归档' : ''), 'link', 'jump', id)
        : '<span class="tag amber">依据不可见</span>';
    const lines = here.paths
      .map(
        (p, k) =>
          `<div class="tiny">依据 ${k + 1} · ${words[p.state]} · 需同时具备</div><div class="cluster">${p.refs.map(jump).join('')}</div>`,
      )
      .join('');
    $('#map-near').innerHTML = `<details open><summary>关系速览 · ${h(here.title)}</summary>
   ${lines || '<p class="tiny">这条记忆没有登记前提。</p>'}
   ${here.objections.length ? `<p class="danger-text">反证</p>${here.objections.map(jump).join('')}` : ''}
   ${btn('detail', '查看聚焦条目', 'paper', 'link', here.id)}</details>`;
    resetTest();
    $('#map-count').textContent =
      `已显示 ${g.shown.size} / ${records.length} 条${g.omitted ? ' · 还有 ' + g.omitted + ' 条超出画布上限' : ''}`;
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
      return;
    }
    if (el.dataset.mask) {
      toggle(el.dataset.mask);
      return;
    }
    if (a === 'zoom-in') zoom(1.25);
    if (a === 'zoom-out') zoom(0.8);
    if (a === 'fit') fit();
    if (a === 'center') center();
    if (a === 'reset-route') choose(focus);
    if (el.dataset.all !== undefined) {
      mapAll = Boolean(+el.dataset.all);
      setAll(mapAll);
      choose(focus);
    }
    if (el.dataset.route !== undefined) {
      mapAll = false;
      setAll(false);
      choose(el.dataset.focus, +el.dataset.route);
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
