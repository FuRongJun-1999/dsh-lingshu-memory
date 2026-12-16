import { esc as h, icon as i } from './icons.js';
import { mountRhythm } from './rhythm.js';

// An event is a user-supplied grouping key. Membership never creates a proof,
// a relationship or permission. Proof navigation always targets a real card.
const PAGE = 7,
  SLICE = 6;
const families = ['diary', 'library', 'contacts'];
const hue = (id) => 'var(--memory-' + id + ')';
const familiesOf = (row) => (families.includes(row.part) ? row.part : 'other');
const count = (rows) => {
  const result = new Map();
  for (const r of rows) {
    const k = familiesOf(r);
    result.set(k, (result.get(k) || 0) + 1);
  }
  return result;
};
const date = (s) => s.slice(0, 10).replaceAll('-', '.');
const status = (r) =>
  r.origin === 'inferred'
    ? '待核推断'
    : r.origin === 'imagined'
      ? '设想'
      : r.belief === 'conflict'
        ? '有分歧'
        : r.use !== 'ready'
          ? '待复核'
          : !r.readable
            ? '调阅受限'
            : '';
const typical = (rows) => rows.find((r) => r.paths.length || r.objections.length) || rows[0];
const arrange = (rows) => {
  const groups = new Map();
  for (const row of rows) {
    if (!groups.has(row.event)) groups.set(row.event, []);
    groups.get(row.event).push(row);
  }
  return [...groups]
    .map(([key, items]) => {
      const bins = count(items);
      const ids = [...families, 'other'].filter((id) => bins.has(id));
      const parts = new Map(ids.map((id) => [id, bins.get(id)]));
      const center = ids.reduce((a, id) => a + [...families, 'other'].indexOf(id), 0) / ids.length;
      return { key, items, parts, center };
    })
    .sort(
      (a, b) =>
        b.parts.size - a.parts.size ||
        Date.parse(b.items[0].time) - Date.parse(a.items[0].time) ||
        b.items.length - a.items.length,
    );
};

export function mountAtlas({
  main,
  data,
  records,
  selection: s,
  past,
  dates,
  timeChoice,
  caption,
  kindLabel,
  btn,
  empty,
  heading,
}) {
  // Only visible, current, non-archived records reach this component.
  const ordered = records.sort((a, b) => Date.parse(b.time) - Date.parse(a.time));
  const plugins = data.plugins.filter((p) => p.enabled);
  const shelves = families
    .filter((id) => plugins.some((p) => p.id === id))
    .map((id) => ({
      id,
      label: plugins.find((p) => p.id === id).label,
      color: hue(id),
    }));
  if (plugins.some((p) => !families.includes(p.id)))
    shelves.push({ id: 'other', label: '其他部件', color: hue('other') });
  const $ = (q) => main.querySelector(q);
  const chars = new Map(shelves.map((p) => [p.id, p]));
  const palette = (row) => chars.get(familiesOf(row)).color;
  if (!chars.has(s.part)) s.part = '';
  s.days = s.days === 30 ? 30 : 7;
  s.sheet = s.sheet || 0;
  s.start = s.start || 0;
  let rhythm,
    active = [],
    events = [],
    current,
    totals,
    shown = [];
  const overview = `<span class="atlas-context">${ordered.length} 条记忆　·　${new Set(ordered.map((r) => r.event)).size} 个事项</span>`;
  main.innerHTML =
    heading(
      '记忆全景',
      '按事项找回原文，从依据看结论。',
      `<div class="atlas-date">${dates()}${timeChoice()}</div>`,
    ) +
    `<section id="atlas-scope" class="paper" aria-label="记忆流向">
      <div class="atlas-top"><h2>${i('atlas', 19)}记忆流向</h2>${overview}<div id="atlas-filters"></div></div>
      <div class="atlas-body${ordered.length ? '' : ' atlas-empty'}">
        <div class="atlas-drawing">
          <div id="atlas-flows"></div>
          <div id="atlas-foot"></div>
        </div>
        <section id="atlas-notes" aria-label="事项中的记忆" tabindex="-1" ${ordered.length ? '' : 'hidden'}></section>
      </div>
    </section>
    <div id="atlas-rhythm"></div>
    <div class="atlas-bottom">
      ${btn('view', '今日回顾', 'home', '', 'home')}
      ${data.life ? btn('view', '按人物读日记', 'life', '', 'life') : ''}
      ${data.network ? btn('view', '查看联系人关系', 'network', '', 'network') : ''}
      ${btn('view', '查看全部记忆', 'folder', '', 'all')}
    </div>`;
  const host = $('#atlas-flows'),
    notes = $('#atlas-notes');
  // Two independent types of time. The workspace date controls the snapshot.
  // A chart click only filters occurrences within it and never changes rights.
  function chart() {
    rhythm?.destroy();
    rhythm = mountRhythm($('#atlas-rhythm'), {
      records: ordered,
      plugins,
      at: data.at,
      days: s.days,
      selected: s.date,
      onPick(day) {
        s.locate = '';
        s.explicit = false;
        s.date = s.date === day ? '' : day;
        s.part = '';
        s.key = null;
        s.sheet = 0;
        render();
        chart();
        const button = $('#atlas-filters button');
        button?.focus({ preventScroll: true });
        $('#atlas-scope').scrollIntoView({ block: 'start' });
      },
      onSpan(span) {
        s.days = span;
        if (s.date && Date.parse(data.at) - Date.parse(s.date) >= span * 86400000) {
          s.explicit = false;
          s.date = '';
          s.sheet = 0;
          s.key = null;
          render();
        }
        chart();
        $(`[data-rhythm-span="${span}"]`)?.focus({ preventScroll: true });
      },
    });
  }
  function inspector() {
    if (!current) {
      notes.innerHTML = ordered.length ? empty('暂无可选事项', '放宽筛选或选择其他日期。') : '';
      return;
    }
    const rows = current.items;
    const target = rows.find((r) => r.id === s.locate) || typical(rows);
    const size = rows.length;
    if (s.start >= size) s.start = 0;
    const selected = rows.slice(s.start, s.start + SLICE);
    const span =
      date(rows.at(-1).time) +
      (date(rows[0].time) === date(rows.at(-1).time) ? '' : ' — ' + date(rows[0].time));
    notes.innerHTML = `<div class="atlas-title">
       <div><span>所选事项 · ${size} 条</span>
          <button type="button" data-atlas-back>回到图中 ${i('left', 13)}</button></div>
       <h3 aria-live="polite"><bdi>${h(current.key)}</bdi></h3><p>${h(span)}</p>
      </div>
      <div class="atlas-list">
      ${selected
        .map((row) => {
          const label = status(row);
          const title = caption(row.id);
          return `<button type="button" class="atlas-note" ${s.locate === row.id ? 'aria-current="true"' : ''} data-action="detail" data-id="${h(row.id)}" title="${h(title)}" style="--accent:${palette(row)}">
          <span class="atlas-node">${i(row.part, 15)}</span>
          <span class="grow"><bdi>${h(title)}</bdi>
            <small>${date(row.time).slice(5)} ${h(row.time.slice(11, 16))}　${h(kindLabel(row.part, row.kind))}${label ? ' · <em>' + h(label) + '</em>' : ''}</small></span>
          ${i('right', 14)}
        </button>`;
        })
        .join('')}
      </div>
      ${size > SLICE ? turn('notes', s.start, SLICE, size, '条') : ''}
      <div class="atlas-jump">
        ${btn('focus', target.paths.length ? '在画布核对依据' : '在画布查看联系', 'map', '', target.id)}
      </div>`;
  }
  function turn(kind, at, step, length, unit) {
    return `<div class="atlas-turn">
        <button type="button" data-atlas-page="${kind}" value="-1" aria-label="上一页${kind === 'notes' ? '记忆' : '事项'}" ${at === 0 ? 'disabled' : ''}>${i('left', 15)}</button>
        <span>${at + 1}–${Math.min(at + step, length)} / ${length} ${unit}</span>
        <button type="button" data-atlas-page="${kind}" value="1" aria-label="下一页${kind === 'notes' ? '记忆' : '事项'}" ${at + step >= length ? 'disabled' : ''}>${i('right', 15)}</button>
      </div>`;
  }
  function draw() {
    const left = [...host.querySelectorAll('[data-atlas-part]')];
    const right = [...host.querySelectorAll('[data-atlas-event]')];
    const lines = $('.atlas-bands');
    if (!left.length || !right.length || !lines) return;
    const area = lines.getBoundingClientRect();
    if (!area.width || !area.height) return;
    const paths = [];
    // Count only visible memberships. A link's width is bounded; exact numbers
    // are repeated in the text so that neither color nor line width is needed.
    for (const [index, x] of left.entries()) {
      const part = shelves[index],
        a = x.getBoundingClientRect();
      const links = right
        .map((y, k) => ({
          row: shown[k],
          n: shown[k].parts.get(part.id) || 0,
          b: y.getBoundingClientRect(),
        }))
        .filter((x) => x.n);
      for (const [t, { row, n, b }] of links.entries()) {
        const x1 = a.right - area.left - 1,
          x2 = b.left - area.left + 1;
        const y1 = a.top - area.top + (a.height * (t + 1)) / (links.length + 1);
        const y2 =
          b.top -
          area.top +
          (b.height * ([...row.parts.keys()].indexOf(part.id) + 1)) / (row.parts.size + 1);
        const mid = (x1 + x2) / 2;
        paths.push({
          active: row === current,
          svg: `<path data-atlas-link="${part.id}" data-count="${n}" d="M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}" stroke="${part.color}" stroke-width="${Math.min(13, 2.6 + Math.sqrt(n) * 2.4)}" opacity="${row === current ? 0.9 : 0.28}"/>`,
        });
      }
    }
    lines.innerHTML = paths
      .sort((a, b) => a.active - b.active)
      .map((p) => p.svg)
      .join('');
  }
  function mark() {
    for (const [index, el] of [...host.querySelectorAll('[data-atlas-event]')].entries()) {
      el.setAttribute('aria-pressed', String(shown[index] === current));
    }
    draw();
    inspector();
  }
  function render() {
    const base = s.date ? ordered.filter((r) => r.time.slice(0, 10) === s.date) : ordered;
    totals = count(base);
    active = s.part ? base.filter((r) => familiesOf(r) === s.part) : base;
    events = arrange(active);
    const pageIndex = events.findIndex((e) => e.key === s.key);
    if (pageIndex >= 0) s.sheet = pageIndex - (pageIndex % PAGE);
    else if (s.sheet >= events.length) s.sheet = 0;
    shown = events.slice(s.sheet, s.sheet + PAGE);
    current = shown.find((e) => e.key === s.key) || shown[0];
    if (s.key !== current?.key) {
      s.start = 0;
      s.explicit = false;
    }
    s.key = current?.key;
    // Separate page membership from geometry. Order the drawn subjects by
    // their contributing lanes to keep unrelated lines from crossing.
    shown.sort((a, b) => a.center - b.center);
    if (s.locate) {
      const anchor = current?.items.findIndex((r) => r.id === s.locate) ?? -1;
      if (anchor < 0) s.locate = '';
      else s.start = anchor - (anchor % SLICE);
    }
    const condition = [s.date ? date(s.date) : '', chars.get(s.part)?.label]
      .filter(Boolean)
      .join(' · ');
    $('#atlas-filters').innerHTML =
      `<span role="status">${condition ? h(condition) + ' · ' + active.length + ' 条' : '按部件和事项归组'}</span>
      <button type="button" data-atlas-reset ${condition ? '' : 'hidden'}>清除筛选 ${i('close', 14)}</button>`;
    if (!ordered.length) {
      host.innerHTML = empty(
        !plugins.length ? '尚未启用记忆部件' : past ? '这一天还没有可见记忆' : '记下第一件事',
        !plugins.length
          ? '在插件管理中开启日记、图书馆或联系人。'
          : past
            ? '选择另一天，或回到今天查看。'
            : '把有关的记录填在同一个事项下，图上就能看到它们从哪里来。',
        !plugins.length
          ? btn('view', '插件管理', 'plugin', '', 'plugin')
          : past
            ? btn('today', '回到今日全景', 'home')
            : btn('new', '记下第一笔', 'plus', 'primary'),
      );
    } else {
      const left = shelves
        .map(
          (
            part,
          ) => `<button type="button" data-atlas-part="${part.id}" style="--accent:${part.color}" aria-pressed="${s.part === part.id}">
        <span class="atlas-emblem">${i(part.id, 21)}</span><span><bdi>${h(part.label)}</bdi><small>${totals.get(part.id) || 0} 条</small></span>
      </button>`,
        )
        .join('');
      const right = shown
        .map((event, k) => {
          const summary = [...event.parts]
            .map(([p, n]) => chars.get(p).label + ' ' + n + ' 条')
            .join('，');
          return `<button type="button" data-atlas-event="${k}" title="${h(event.key + ' · ' + summary)}">
          <bdi>${h(event.key)}</bdi><span class="atlas-dots" aria-hidden="true">${[...event.parts].map(([p]) => `<b style="--accent:${chars.get(p).color}"></b>`).join('')}</span>
          <small>${event.items.length} 条</small>
          <span class="atlas-sr">${h(summary)}</span>${i('right', 14)}
        </button>`;
        })
        .join('');
      host.innerHTML = `<svg class="atlas-bands" fill="none" aria-hidden="true"></svg>
         <div class="atlas-left">${left}</div>
         <div class="atlas-right">${right || '<p>此范围没有记录</p>'}</div>`;
    }
    $('#atlas-foot').innerHTML = ordered.length
      ? `<span>连线表示归组，点部件筛选，点事项读原文。</span>${events.length > PAGE ? turn('events', s.sheet, PAGE, events.length, '项') : ''}`
      : '';
    mark();
  }
  const board = $('#atlas-scope');
  const observer = new ResizeObserver(draw);
  function highlight() {
    const button = host.querySelector('[data-atlas-event][aria-pressed=true]');
    button?.focus({ preventScroll: true });
    button?.scrollIntoView({ block: 'nearest' });
  }
  board.onclick = (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    const d = button.dataset;
    if (d.atlasEvent !== undefined || d.atlasPage || d.atlasReset !== undefined || d.atlasPart)
      s.locate = '';
    if (d.atlasEvent !== undefined) {
      current = shown[Number(d.atlasEvent)];
      s.explicit = true;
      s.key = current.key;
      s.start = 0;
      mark();
      if (notes.getBoundingClientRect().top >= host.getBoundingClientRect().bottom) {
        notes.focus({ preventScroll: true });
        notes.scrollIntoView({ block: 'start' });
      }
    } else if (d.atlasBack !== undefined) highlight();
    else if (d.atlasReset !== undefined) {
      s.explicit = false;
      s.part = '';
      s.date = '';
      s.sheet = 0;
      s.start = 0;
      s.key = null;
      render();
      chart();
      highlight();
    } else if (d.atlasPart) {
      s.explicit = false;
      s.part = s.part === d.atlasPart ? '' : d.atlasPart;
      s.key = null;
      s.sheet = 0;
      s.start = 0;
      render();
      $(`[data-atlas-part="${d.atlasPart}"]`)?.focus({ preventScroll: true });
    } else if (d.atlasPage) {
      const step = Number(button.value);
      if (d.atlasPage === 'notes') {
        s.start += SLICE * step;
        inspector();
      } else {
        s.sheet += PAGE * step;
        s.key = null;
        s.start = 0;
        render();
      }
      const controls = `[data-atlas-page="${d.atlasPage}"]`;
      ($(controls + `[value="${step}"]:enabled`) || $(controls + ':enabled'))?.focus({
        preventScroll: true,
      });
    }
  };
  render();
  chart();
  observer.observe(host);
  if (s.locate) $('.atlas-note[aria-current]')?.scrollIntoView({ block: 'nearest' });
  return () => {
    observer.disconnect();
    rhythm?.destroy();
    board.onclick = null;
  };
}
