import { esc, icon } from './icons.js';

const dayMs = 86_400_000;
const beijing = 8 * 3_600_000;
const parts = ['diary', 'library', 'contacts', 'other'];
const labels = ['日记', '图书馆', '联系人', '其他部件'];

function partIndex(id) {
  const index = parts.indexOf(id);
  return index < 0 ? parts.length - 1 : index;
}

const displayDate = (iso) => iso.replaceAll('-', '.');
const localDate = (iso) => Number(iso.slice(5, 7)) + '月' + Number(iso.slice(8)) + '日';
const bucket = () => ({ total: 0, counts: [0, 0, 0, 0] });

// The host supplies visible cards. Its calendar uses a fixed UTC+08:00 offset,
// including historical dates. Never group by the machine clock or known time.
function calendar(records, at, size) {
  const start = Date.parse(at + 'T00:00:00Z') - (size - 1) * dayMs;
  const days = Array.from({ length: size }, (_, i) => ({
    ...bucket(),
    iso: new Date(start + i * dayMs).toISOString().slice(0, 10),
  }));
  const all = bucket();
  for (const row of records) {
    const stamp = row.time;
    if (typeof stamp !== 'string' || !/^\d{4}-\d\d-\d\d(?:T.+(?:Z|[+-]\d\d:?\d\d))?$/i.test(stamp))
      continue;
    const day = days[Math.floor((Date.parse(stamp) + beijing - start) / dayMs)];
    if (!day) continue;
    const part = partIndex(row.part);
    day.counts[part]++;
    day.total++;
    all.counts[part]++;
    all.total++;
  }
  return { days, all };
}

export function mountRhythm(
  host,
  { records, plugins, at, days = 7, selected = '', onPick, onSpan },
) {
  const size = days === 30 ? 30 : 7;
  const { days: rows, all } = calendar(records, at, size);
  const enabled = new Set(plugins.filter((p) => p.enabled).map((p) => partIndex(p.id)));
  const visible = parts
    .map((id, i) => ({ id, i }))
    .filter(({ i }) => all.counts[i] || enabled.has(i));
  const max = Math.max(1, ...rows.map((d) => d.total));
  const picked = rows.find((d) => d.iso === selected);
  const first = rows[0].iso;
  const end = first.slice(0, 4) === at.slice(0, 4) ? at.slice(5) : at;
  const tabs = [7, 30]
    .map(
      (n) =>
        `<button type="button" data-rhythm-span="${n}" aria-pressed="${size === n}">近 ${n} 天</button>`,
    )
    .join('');

  // Reserve the largest possible numeral widths so previewing a day
  // never pushes the legend or the following controls onto another row.
  const legend = visible
    .map(
      ({ id, i }) => `<span class="rh-item">
       <i class="rh-dot" data-rhythm-color="${id}"></i>${labels[i]}
       <b data-rhythm-count="${id}" style="min-width:${String(all.counts[i]).length}ch"></b>
    </span>`,
    )
    .join('');

  const columns = rows
    .map((d) => {
      const detail = visible.map(({ i }) => labels[i] + ' ' + d.counts[i] + ' 条');
      const caption = [
        d.iso.slice(0, 4) + '年' + localDate(d.iso),
        d.total + ' 条',
        ...detail,
      ].join('，');
      const bars = visible
        .filter(({ i }) => d.counts[i])
        .map(
          ({ id, i }) =>
            `<span data-rhythm-part="${id}" data-count="${d.counts[i]}" style="flex:${d.counts[i]}"></span>`,
        )
        .join('');
      const tick =
        size === 7 || d.iso.endsWith('-01')
          ? Number(d.iso.slice(5, 7)) + '/' + Number(d.iso.slice(8))
          : d.iso.slice(8);
      return `<button type="button" class="rh-day" data-rhythm-day="${d.iso}" data-total="${d.total}"
        aria-pressed="${d === picked}" tabindex="${d === (picked || rows.at(-1)) ? 0 : -1}">
      <span class="rh-track" aria-hidden="true">
        <span class="rh-value${d.total > 999 ? ' rh-many' : ''}">${d.total}</span>
        <span class="rh-stack" style="height:${(100 * d.total) / max}%">${bars}</span>
      </span>
      <time datetime="${d.iso}" aria-hidden="true">${tick}</time><span class="rh-sr">${caption}</span>
    </button>`;
    })
    .join('');

  host.innerHTML = `<section class="paper rh-card" aria-label="记忆分布">
    <div class="rh-body">
      <div class="rh-head">
        <h2>${icon('calendar', 19)}记忆分布</h2>
        <p class="rh-intro">${displayDate(first)} — ${esc(displayDate(end))} · ${all.total ? '共 ' + all.total + ' 条' : '没有可见记忆'}</p>
        <div class="toggle" role="group" aria-label="统计时段">${tabs}</div>
      </div>
      <div class="rh-plot rh-${size}${!all.total ? ' rh-empty' : ''}" role="toolbar" aria-label="查看某日的记忆，方向键移动，回车选择">${columns}</div>
      <div class="rh-key">
        <span class="rh-for"></span>
        <div>${legend}</div>
        <p class="rh-note">按北京时间的发生日统计，补记也归入原日。</p>
      </div>
    </div>
  </section>`;
  const root = host.firstElementChild;
  const plot = root.querySelector('.rh-plot');
  const buttons = [...plot.querySelectorAll('button')];
  const hint = root.querySelector('.rh-for');
  const values = root.querySelectorAll('[data-rhythm-count]');
  function show(d = picked || all) {
    hint.textContent = d.iso
      ? localDate(d.iso) + ' · ' + d.total + ' 条'
      : all.total
        ? '时段合计'
        : '共 0 条';
    values.forEach((el, j) => {
      el.textContent = d.counts[visible[j].i];
    });
  }
  function preview(button) {
    const i = buttons.indexOf(button);
    show(rows[i]);
  }
  show();
  plot.onpointerover = (e) => {
    if (e.pointerType === 'touch') return;
    const button = e.target.closest('button');
    if (!button?.contains(e.relatedTarget)) preview(button);
  };
  plot.onpointerleave = () => preview(document.activeElement);
  plot.addEventListener('focusin', (e) => {
    for (const button of buttons) button.tabIndex = button === e.target ? 0 : -1;
    preview(e.target);
  });
  plot.addEventListener('focusout', (e) => {
    if (!plot.contains(e.relatedTarget)) show();
  });
  plot.onkeydown = (e) => {
    if (e.altKey || e.metaKey || e.ctrlKey || e.shiftKey) return;
    const i = buttons.indexOf(e.target);
    const step = Number(getComputedStyle(plot).getPropertyValue('--rh-cols'));
    const next = {
      ArrowRight: i + 1,
      ArrowLeft: i - 1,
      ArrowUp: i - step,
      ArrowDown: i + step,
      Home: 0,
      End: size - 1,
    };
    if (!Object.hasOwn(next, e.key)) return;
    e.preventDefault();
    buttons[next[e.key]]?.focus();
  };
  root.onclick = (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    const { rhythmSpan, rhythmDay } = button.dataset;
    if (rhythmDay) onPick(rhythmDay);
    else if (Number(rhythmSpan) !== size) onSpan(Number(rhythmSpan));
  };
  return {
    destroy() {
      root.onclick = null;
      root.remove();
    },
  };
}
