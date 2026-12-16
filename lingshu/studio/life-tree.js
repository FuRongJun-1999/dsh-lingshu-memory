import { esc, icon } from './icons.js';

const calendar = ['year', 'month', 'day'];
const symbols = {
  profile: 'paper',
  interaction: 'contacts',
  promise: 'duty',
  feeling: 'heart',
  trial: 'skills',
  inference: 'spark',
};

// The host has already chosen a time zone and ordered this slice. In particular,
// do not convert midnight to the browser's time zone or count absent pages.
function field(row, key) {
  if (key === 'year') return row.day.slice(0, 4);
  if (key === 'month') return row.day.slice(0, 7);
  return row[key];
}

function heading(rows, keys) {
  const row = rows[0];
  if (keys[0] === 'topic') {
    const category = rows.every((r) => r.category === row.category) ? row.category : null;
    const glyph = Object.hasOwn(symbols, category) ? symbols[category] : 'folder';
    return `${icon(glyph, 16)}<bdi>${esc(row.topic)}</bdi>`;
  }
  const [year, month, day] = row.day.split('-');
  const parts = { year: year + '年', month: Number(month) + '月', day: Number(day) + '日' };
  return esc(keys.map((k) => parts[k]).join(''));
}

function branch(items, levels, entry) {
  const groups = new Map();
  for (const row of items) {
    const key = field(row, levels[0]);
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  }
  return [...groups.values()]
    .map((rows) => {
      const first = rows[0];
      const topic = levels[0] === 'topic';
      // Merge dates only along a single branch of this page. Both the first
      // and last entry can be part of a group continued on another page.
      let length = 1;
      while (!topic && length < levels.length && levels[length] !== 'topic') {
        const next = levels[length];
        if (!rows.every((r) => field(r, next) === field(first, next))) break;
        length++;
      }
      const path = levels.slice(0, length);
      const tail = levels.slice(length);
      const children = tail.length
        ? `<div class="lt-children">${branch(rows, tail, entry)}</div>`
        : `<ul class="lt-children">${rows.map(entry).join('')}</ul>`;
      return `<details class="lt-branch ${topic ? 'lt-topic' : 'lt-date'}" data-life-branch="${path.join(' ')}" open>
      <summary><span class="lt-turn">${icon('right', 15)}</span>
        <span class="lt-heading">${heading(rows, path)}</span>
        <span class="lt-count">本页 ${rows.length} 条</span>
      </summary>${children}</details>`;
    })
    .join('');
}

function peerNames(rows, person) {
  const names = new Map();
  for (const p of [person, ...rows.flatMap((r) => r.peers)]) {
    if (!p) continue;
    const key = p.name.normalize('NFKC').toLowerCase();
    if (!names.has(key)) names.set(key, new Set());
    names.get(key).add(p.id);
  }
  return (p) => {
    const same = names.get(p.name.normalize('NFKC').toLowerCase())?.size > 1;
    const suffix = same ? ' #' + (p.code || String(p.id).slice(-6)) : '';
    return `<bdi>${esc(p.name + suffix)}</bdi>`;
  };
}

function record(row, name) {
  const source = esc(row.source);
  const inferred = row.category === 'inference' || row.origin === 'inferred';
  const origin = inferred
    ? '推断待核'
    : row.origin === 'observed'
      ? '直接观察'
      : row.origin === 'stated'
        ? '陈述记录'
        : '来源待核';
  const roleTotal = row.role_count ?? row.roles.length;
  const roles =
    row.roles
      .slice(0, 3)
      .map((r) => `<bdi>${esc(r)}</bdi>`)
      .join('、') + (roleTotal > 3 ? ` 等 ${esc(roleTotal)} 种` : '');
  const shown = row.peers.slice(0, 3);
  const total = row.peer_count ?? row.peers.length;
  const peers = shown.map(name).join('、') + (total > shown.length ? ` 等 ${esc(total)} 人` : '');
  return `<li class="lt-entry">
    <button type="button" class="lt-select" data-life-source="${source}">
      <span class="lt-stamp"><time datetime="${esc(row.day)}T${esc(row.time)}">${esc(row.time)}</time>
        <span class="lt-origin ${inferred ? 'lt-check' : ''}">${origin}</span></span>
      <span class="lt-event">
        <bdi class="lt-title">${esc(row.title)}</bdi>
        <span class="lt-context">
          ${roles ? `<span class="lt-role">${roles}</span>` : ''}
          ${peers ? `<span>${icon('contacts', 14)}<span class="lt-sr">涉及人物</span>${peers}</span>` : ''}
          ${row.matter ? `<span>${icon('folder', 14)}<span class="lt-sr">事项</span><bdi>${esc(row.matter)}</bdi></span>` : ''}
        </span>
      </span>
    </button>
    <button type="button" class="lt-open" data-life-open="${source}"
      aria-label="查看原文，${esc(row.title)}">原文${icon('right', 14)}</button>
  </li>`;
}

export function mountLifeTree(host, { rows, group, person, selected = null, onSelect, onOpen }) {
  const byTopic = group === 'topic';
  const levels = byTopic ? ['topic', ...calendar] : [...calendar, 'topic'];
  const name = peerNames(rows, person);
  const route = byTopic ? ['类型', '日期'] : ['日期', '类型'];
  const tree = branch(rows, levels, (r) => record(r, name));
  host.innerHTML = `<section class="lt-tree" aria-label="${esc(person?.name)}的经历树">
    ${
      tree
        ? `<div class="lt-tools">
      <span class="lt-path">${route[0]}${icon('right', 14)}${route[1]}</span>
      <div><button type="button" data-life-fold="expand">全部展开</button>
        <button type="button" data-life-fold="collapse">全部收起</button></div>
    </div><div class="lt-roots">${tree}</div>`
        : '<p class="lt-empty">当前范围内没有可展示的经历。</p>'
    }
  </section>`;
  const root = host.firstElementChild;
  const groups = root.querySelectorAll('details');
  const choices = root.querySelectorAll('[data-life-source]');
  const stops = root.querySelectorAll('summary, [data-life-source]');

  function select(source) {
    for (const button of choices) {
      const active = source === button.dataset.lifeSource;
      button.setAttribute('aria-pressed', String(active));
      button.parentElement.classList.toggle('lt-picked', active);
      if (active) {
        let group = button.closest('details');
        while (group && root.contains(group)) {
          group.open = true;
          group = group.parentElement.closest('details');
        }
      }
    }
  }
  root.onclick = (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    const { lifeFold, lifeSource, lifeOpen } = button.dataset;
    if (lifeFold) {
      for (const item of groups) item.open = lifeFold === 'expand';
    } else if (lifeSource !== undefined) {
      select(lifeSource);
      onSelect?.(lifeSource);
    } else if (lifeOpen !== undefined) onOpen?.(lifeOpen);
  };
  root.onkeydown = (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey || e.shiftKey) return;
    const item = e.target.closest('summary, [data-life-source]');
    if (!item) return;
    if (e.key === 'ArrowUp' || e.key === 'ArrowDown') {
      // A collapsed branch still has a focusable summary. Tab also
      // reaches each record's independent original-text action.
      const visible = [...stops].filter((el) => !el.closest('details:not([open]) > .lt-children'));
      visible[visible.indexOf(item) + (e.key === 'ArrowUp' ? -1 : 1)]?.focus();
    } else if (e.key === 'ArrowLeft' || e.key === 'ArrowRight') {
      const current = item.closest('details');
      const heading = item.matches('summary');
      if (e.key === 'ArrowRight') {
        if (!heading) return;
        if (!current.open) current.open = true;
        else current.lastElementChild.querySelector('summary, [data-life-source]')?.focus();
      } else if (heading && current.open) current.open = false;
      else {
        const parent = heading ? current.parentElement.closest('details') : current;
        if (parent && root.contains(parent)) parent.querySelector('summary').focus();
      }
    } else return;
    e.preventDefault();
  };
  select(selected);
  return {
    select,
    destroy() {
      root.remove();
    },
  };
}
