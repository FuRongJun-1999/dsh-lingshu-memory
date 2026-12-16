// Labels are displayed as text. Only stable IDs and exact values enter filters.
import { esc as h, icon } from './icons.js';
import { ui } from './locale.js';

const t = ui.catalog;
const facets = ['collection', 'date', 'session', 'person', 'event', 'object', 'purpose', 'tag'];
const secondary = ['part', 'topic', 'kind', 'origin', 'status', 'role', 'source', 'filed'];
const multi = ['person', 'object', 'topic', 'collection', 'tag', 'purpose'];
const images = {
  collection: 'folder',
  date: 'calendar',
  person: 'contacts',
  event: 'atlas',
  session: 'message',
  object: 'box',
  purpose: 'target',
  tag: 'label',
  status: 'check',
  part: 'library',
};
const attr = (s) => h(s).replaceAll('\r', '&#13;').replaceAll('\n', '&#10;');
const copy = (a) => structuredClone(a);
const btn = (action, text, symbol, style = '') =>
  `<button type="button" data-cat="${action}" class="btn ${style}">${symbol ? icon(symbol, 15) : ''}${h(text)}</button>`;
const terms = (filters) =>
  ['include', 'exclude'].flatMap((side) =>
    Object.entries(filters[side] || {}).flatMap(([key, values]) =>
      values.map((value) => ({ side, key, value })),
    ),
  );
export const activeFilters = (f) => !!(f.since || f.through || terms(f).length);

export function inherited(page, { life, atlas, network, active, data }) {
  const f = { include: {} };
  const include = (field, value) => {
    if (value) f.include[field] = [value];
  };
  if (page === 'life' && life.start) {
    include('person', life.start);
    include('topic', life.topic);
    include('event', life.matter);
    if (!life.inference) f.exclude = { origin: ['inferred'] };
    if (life.since) f.since = life.since;
    if (life.through) f.through = life.through;
  } else if (page === 'atlas') {
    if (atlas.date) f.since = f.through = atlas.date;
    if (atlas.part === 'other')
      f.include.part = data.plugins
        .filter((p) => p.enabled && !['diary', 'library', 'contacts'].includes(p.id))
        .map((p) => p.id);
    else include('part', atlas.part);
    // Atlas auto-previews its first event. Only carry an explicit choice.
    if (atlas.explicit) include('event', atlas.key);
  } else if (page === 'network') {
    include('person', network.start);
    include('event', network.matter);
  } else if (active) include('part', active);
  return f;
}

function changeTerm(filters, key, value, side) {
  const next = copy(filters);
  const remove = next[side]?.[key]?.includes(value);
  for (const bucket of ['include', 'exclude']) {
    next[bucket] ||= {};
    const values = (next[bucket][key] || []).filter((x) => x !== value);
    if (side === bucket && !remove) values.push(value);
    if (values.length) next[bucket][key] = values;
    else delete next[bucket][key];
  }
  next.all = (next.all || []).filter((k) => next.include[k]);
  return next;
}

export function upgradeNote(data, pack = t) {
  return data.demo ? '' : '<p class="caution cat-upgrade">' + h(pack.upgrade) + '</p>';
}

export const shortCode = (value) => (value.length <= 12 ? value : value.slice(-6));

// A short code is only safe if unique among the available headings.
export function codeLabels(items) {
  const counts = new Map();
  for (const item of items) {
    const tail = shortCode(item.value);
    counts.set(tail, (counts.get(tail) || 0) + 1);
  }
  return (item) => {
    const tail = shortCode(item.value);
    return item.name + ' · #' + (counts.get(tail) === 1 ? tail : item.value);
  };
}

export function mountCatalog(host, content, ctx) {
  const { result, filters, phrase, state, change, data, edit, recipe, load, notice } = ctx;
  const { options, total, selected, saved, can_save: canSave } = result.catalog;
  const $ = (q) => host.querySelector(q);
  const has = activeFilters(filters);
  const practice =
    data.demo &&
    data.life &&
    data.examples.includes('life_example') &&
    data.at === data.now.slice(0, 10) &&
    data.known === data.at;
  const chosen = terms(filters);
  const conversation = data.notebook && data.at === data.now.slice(0,10) && data.known === data.at
    && filters.include?.session?.length === 1 && options.session.find(x => x.value === filters.include.session[0]);
  const labels = { object: codeLabels(options.object), session: codeLabels(options.session) };
  const format = (key, v) => {
    const raw = v.value;
    if (key === 'person') return [v.name, v.caption, '#' + v.code].filter(Boolean).join(' · ');
    if (['object', 'session'].includes(key)) return labels[key](v);
    if (key === 'part') return data.plugins.find((p) => p.id === raw)?.label || raw;
    if (key === 'origin') return ui.origins[raw];
    if (key === 'kind') return ui.labels[raw] || raw;
    if (key === 'role') return ui.marks[raw] || t.normal;
    if (key === 'status' || key === 'filed') return t[raw];
    return raw;
  };
  const title = (key, value) => {
    const v = options[key].find((x) => x.value === value);
    return v ? format(key, v) : t.unlink;
  };
  const chips = chosen.map(({ key, value, side }, j) => {
    const minus = side === 'exclude';
    const joined = !minus && filters.include[key].length > 1 && multi.includes(key);
    const rule = joined ? ' · ' + (filters.all?.includes(key) ? t.all : t.any) : '';
    const label = t[key] + rule + ' · ' + title(key, value);
    return `<button data-chip="${j}" class="cat-chip ${minus ? 'minus' : ''}"
      aria-label="${attr(t.remove + ' ' + t[side] + ' ' + label)}">${minus ? t.exclude + ' ' : ''}${h(label)}${icon('close', 13)}</button>`;
  });
  if (filters.since || filters.through) {
    const range =
      filters.since === filters.through
        ? filters.since
        : [filters.since || '…', filters.through || '…'].join(' — ');
    chips.unshift(
      `<button class="cat-chip" data-cat="undate">${icon('calendar', 14)}${h(range)}${icon('close', 13)}</button>`,
    );
  }
  const stats = [
    ['pool', total],
    ['selected', selected],
  ];
  if (result.ranked !== undefined) stats.push(['ranked', result.ranked]);
  stats.push(['results', result.ids.length]);
  state.open ??= !phrase || has;
  state.field ||= filters.include?.person
    ? 'person'
    : options.collection.length
      ? 'collection'
      : 'event';
  state.more ??= secondary.includes(state.field);
  host.innerHTML = `<div class="cat-bar paper">
    <div class="cat-top">
      <button type="button" class="btn" id="cat-toggle" aria-controls="cat-rail" aria-expanded="${state.open}" data-cat="toggle">
      ${icon('filter', 16)}${state.open ? t.close : t.open}</button>
      <ol class="cat-stats" aria-live="polite">${stats
        .map(([label, value]) => `<li><span>${t[label]}</span><b>${value}</b></li>`)
        .join('')}</ol>
      <div class="cat-tools">
        ${conversation ? `<button class="btn subtle" data-action="resume" data-id="${h(conversation.value)}" title="查看这场会话，不继承其他筛选条件">${icon('notebook',15)}${ui.notebook.resume}</button>` : ''}
        ${practice ? btn('example', t.example, 'spark', 'subtle') : ''}
        ${saved.length ? `<button class="btn subtle" data-cat="saved" aria-expanded="false">${icon('pin', 15)}${t.saved} · ${saved.length}</button>` : ''}
        ${canSave && (has || phrase) ? btn('save', t.save, 'plus', 'subtle') : ''}
      </div>
    </div>
    ${
      chips.length || phrase
        ? `<div class="cat-chips">${chips.join('')}
      ${has ? btn('clear', t.clear, 'undo', 'link') : ''}
      ${phrase ? btn('keyword', t.clearKeyword, 'close', 'link') : ''}</div>`
        : ''
    }
    <div id="cat-saved" hidden></div>
    <div id="cat-msg" role="alert"></div>
  </div><div class="cat-pane"><section class="cat-rail paper" id="cat-rail" aria-label="${t.filters}"></section>
  <div class="cat-results">${content}</div></div>`;
  const rail = $('#cat-rail');
  const savedBox = $('#cat-saved');
  let busy = false;
  const modify = async (input) => {
    if (busy) return;
    busy = true;
    try {
      await edit(input);
      if (!savedBox.isConnected) return;
      await load();
      notice(input.action === 'remember' ? t.saveDone : t.forgetDone);
    } catch (error) {
      busy = false;
      if (savedBox.isConnected) $('#cat-msg').textContent = error.message;
    }
  };
  const clearDates = () => {
    const f = copy(filters);
    delete f.since;
    delete f.through;
    change(f);
  };
  function showOptions(key, keep = false) {
    const list = $('#cat-list');
    let rows = options[key];
    const q = $('#cat-text').value.trim().normalize('NFKC').toLowerCase();
    if (q)
      rows = rows.filter((x) =>
        [format(key, x), x.value, ...(x.aliases || [])].some((s) =>
          s.normalize('NFKC').toLowerCase().includes(q),
        ),
      );
    if (key === 'collection') rows = [...rows].sort((a, b) => a.value.localeCompare(b.value, 'zh-CN'));
    const start = keep ? list.scrollTop : state.scroll || 0;
    const cap = state.cap || 40;
    list.innerHTML =
      rows
        .slice(0, cap)
        .map((x, idx) => {
          const plus = !!filters.include?.[key]?.includes(x.value);
          const minus = !!filters.exclude?.[key]?.includes(x.value);
          const label = format(key, x);
          const path = key === 'collection' && !q ? x.value.split('/') : null;
          const depth = path ? path.length - 1 : 0;
          const shown = path ? path.at(-1) : label;
          return `<div class="cat-option ${plus ? 'plus' : minus ? 'minus' : ''}" data-idx="${idx}" title="${attr(label)}">
        <button type="button" data-term="include" aria-pressed="${plus}" aria-label="${attr(t.include + ' ' + label)}" style="padding-left:${8 + depth * 12}px">
        ${plus ? icon('check', 15) : path ? icon('folder', 15) : ''}<bdi>${h(shown)}</bdi><span>${x.count}</span></button>
        <button type="button" data-term="exclude" title="${attr(t.exclude + ' ' + label)}" aria-label="${attr(t.exclude + ' ' + label)}" aria-pressed="${minus}">${icon(minus ? 'undo' : 'minus', 14)}</button></div>`;
        })
        .join('') + (rows.length > cap ? btn('moreRows', t.moreRows, 'down', 'link') : '');
    if (!rows.length) {
      list.innerHTML = `<p class="cat-note">${q ? t.none : t.empty}<br>${
        q
          ? ''
          : key === 'person'
            ? t.choosePeople
            : ['session', 'object', 'purpose', 'collection', 'tag'].includes(key)
              ? t.help
              : ''
      }</p>`;
    }
    list.scrollTop = start;
    list.onclick = (ev) => {
      if (ev.target.closest('[data-cat="moreRows"]')) {
        state.cap = cap + 40;
        showOptions(key, true);
      }
      const button = ev.target.closest('[data-term]');
      if (!button) return;
      const value = rows[Number(button.closest('[data-idx]').dataset.idx)].value;
      const next = changeTerm(filters, key, value, button.dataset.term);
      if ((next[button.dataset.term][key] || []).length > 32) return notice(ui.errors.filters);
      state.scroll = list.scrollTop;
      state.focus = { key, value, side: button.dataset.term };
      change(next);
    };
    if (state.focus?.key === key) {
      const idx = rows.findIndex((v) => v.value === state.focus.value);
      list
        .querySelector(`[data-idx="${idx}"] [data-term="${state.focus.side}"]`)
        ?.focus({ preventScroll: true });
      state.focus = null;
    }
  }
  function section(key) {
    const opened = key === state.field;
    const picked =
      key === 'date'
        ? Number(!!(filters.since || filters.through))
        : chosen.filter((v) => v.key === key).length;
    const heading = `<button type="button" class="cat-heading" data-field="${key}" aria-expanded="${opened}">
      ${icon(images[key] || 'label', 16)}<span>${t[key]}</span>${picked ? `<b>${picked}</b>` : ''}
      ${icon(opened ? 'down' : 'right', 14)}</button>`;
    if (!opened) return heading;
    if (key === 'date')
      return (
        heading +
        `<form id="cat-dates">
      ${['since', 'through'].map((k) => `<label>${t[k]}<input type="date" name="${k}" value="${attr(filters[k])}" min="1900-01-01" max="2199-12-31"></label>`).join('')}
      <small>${t.dateHint}</small><button type="submit" class="btn primary">${t.apply}</button>
      ${btn('undate', t.clearDate, '', 'link')}</form>`
      );
    return (
      heading +
      `<div class="cat-content"><input id="cat-text" type="search" autocomplete="off" maxlength="144" placeholder="${t.find}" aria-label="${t.find}" value="${attr(state.text)}">
      ${
        multi.includes(key) && filters.include?.[key]?.length > 1
          ? `<label class="check"><input type="checkbox" id="cat-every" ${filters.all?.includes(key) ? 'checked' : ''}>${t.all}</label>`
          : ''
      }
      <div id="cat-list"></div></div>`
    );
  }
  function draw() {
    $('.cat-pane').classList.toggle('has-rail', state.open);
    rail.hidden = !state.open;
    const toggle = $('#cat-toggle');
    toggle.setAttribute('aria-expanded', String(state.open));
    toggle.innerHTML = icon('filter', 16) + (state.open ? t.close : t.open);
    if (!state.open) return;
    rail.innerHTML = `<div class="cat-caption"><b>${t.filters}</b><small>${t.matchHint}</small></div>
      ${facets.map(section).join('')}
      <button type="button" data-cat="more" aria-expanded="${state.more}" class="cat-heading more">${icon('plugin', 16)}<span>${t.more}</span>${icon(state.more ? 'down' : 'right', 14)}</button>
      ${state.more ? secondary.map(section).join('') : ''}`;
    const key = state.field;
    if ($('#cat-dates'))
      $('#cat-dates').onsubmit = (e) => {
        e.preventDefault();
        const f = copy(filters);
        for (const k of ['since', 'through']) {
          const v = e.currentTarget.elements[k].value;
          if (v) f[k] = v;
          else delete f[k];
        }
        if (f.since && f.through && f.since > f.through) return notice(ui.errors.date);
        change(f);
      };
    if ($('#cat-text')) {
      $('#cat-text').oninput = (e) => {
        state.text = e.target.value;
        state.cap = 40;
        state.scroll = 0;
        showOptions(key);
      };
      showOptions(key);
    }
    if ($('#cat-every'))
      $('#cat-every').onchange = (e) => {
        const f = copy(filters);
        f.all = (f.all || []).filter((k) => k !== key);
        if (e.target.checked) f.all.push(key);
        change(f);
      };
  }
  function savedRows(confirm = -1) {
    savedBox.hidden = false;
    savedBox.innerHTML = saved
      .map(
        (entry, j) =>
          `<div class="cat-saved-row"><button class="btn link" data-recall="${j}">${icon('pin', 14)}<bdi>${h(entry.name)}</bdi></button>
      ${
        j === confirm
          ? btn('confirm', t.confirm, '', 'danger') + btn('cancel', t.cancel, '', 'link')
          : `<button class="btn subtle" data-forget="${j}">${t.forget}</button>`
      }</div>`,
      )
      .join('');
    const button = $('[data-cat=confirm]');
    if (button) button.onclick = () => modify({ action: 'forget', id: saved[confirm].id });
  }
  host.querySelector('.cat-bar').onclick = rail.onclick = (ev) => {
    const button = ev.target.closest('button');
    if (!button) return;
    const d = button.dataset;
    if (d.cat === 'example') {
      button.disabled = true;
      ctx.sample().finally(() => {
        button.disabled = false;
      });
    }
    if (d.field) {
      const rollback = button.getBoundingClientRect().top;
      state.field = state.field === d.field ? '-' : d.field;
      Object.assign(state, { text: '', cap: 40, scroll: 0 });
      draw();
      const next = $(`[data-field="${d.field}"]`);
      next.focus({ preventScroll: true });
      if (next.getBoundingClientRect().top < 70)
        window.scrollBy(0, next.getBoundingClientRect().top - rollback);
    }
    if (d.chip !== undefined) {
      const c = chosen[d.chip];
      change(changeTerm(filters, c.key, c.value, c.side));
    }
    if (d.cat === 'undate') clearDates();
    if (d.cat === 'keyword') change(filters, '');
    if (d.cat === 'clear') {
      Object.assign(state, { text: '', cap: 40, scroll: 0 });
      change({});
    }
    if (d.cat === 'toggle' || d.cat === 'more') {
      const k = d.cat === 'toggle' ? 'open' : 'more';
      state[k] = !state[k];
      draw();
    }
    if (d.cat === 'saved') {
      if (!savedBox.hidden && !$('#cat-save')) savedBox.hidden = true;
      else savedRows();
      button.setAttribute('aria-expanded', String(!savedBox.hidden));
    }
    if (d.cat === 'cancel') {
      savedBox.hidden = true;
      $('[data-cat=saved]')?.setAttribute('aria-expanded', 'false');
      $(savedBox.querySelector('form') ? '[data-cat=save]' : '[data-cat=saved]')?.focus();
    }
    if (d.forget !== undefined) savedRows(Number(d.forget));
    if (d.recall !== undefined) ctx.restore(copy(saved[d.recall]));
    if (d.cat === 'save') {
      $('[data-cat=saved]')?.setAttribute('aria-expanded', 'false');
      savedBox.hidden = false;
      savedBox.innerHTML = `<form id="cat-save"><label>${t.name}<input name="title" maxlength="48" required></label>
        <button class="btn primary" type="submit">${t.store}</button>${btn('cancel', t.cancel, '', 'link')}</form><small>${t.savedHint}</small>${upgradeNote(data)}`;
      $('#cat-save input').focus();
      $('#cat-save').onsubmit = (e) => {
        e.preventDefault();
        const name = e.currentTarget.elements.title.value.trim();
        if (name) modify({ action: 'remember', name, recipe });
      };
    }
  };
  draw();
}
