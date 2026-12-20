import { esc, icon } from './icons.js';

const dayMs = 86_400_000;
const beijing = 8 * 3_600_000;
const parts = ['diary', 'library', 'contacts', 'other'];
const labels = ['日记', '图书馆', '联系人', '其他部件'];

/** 功能名：定位部件计数栏。适用条件：提供部件代号。子功能：按预设顺序查栏，扩展部件用末栏。不适用条件：不登记新类别。 */
function partIndex(id) {
  const index = parts.indexOf(id);
  return index < 0 ? parts.length - 1 : index;
}

/** 功能名：显示年月日。适用条件：日期格式已统一。子功能：用点分隔。不适用条件：不换时区。 */
const displayDate = (iso) => iso.replaceAll('-', '.');
/** 功能名：显示月日。适用条件：给出年月日。子功能：去掉年份和前导零。不适用条件：不比较年份。 */
const localDate = (iso) => Number(iso.slice(5, 7)) + '月' + Number(iso.slice(8)) + '日';
/** 功能名：初始化计数。适用条件：准备一天或整段的统计。子功能：分开总量和四个部件栏。不适用条件：不在日期间共享数组。 */
const bucket = () => ({ total: 0, counts: [0, 0, 0, 0] });

// The host supplies visible cards. Its calendar uses a fixed UTC+08:00 offset,
// including historical dates. Never group by the machine clock or known time.
/** 功能名：汇总时段内的材料。适用条件：收到可见记录、截止日期和天数。
 * 子功能：按东八区发生日计入所属部件并合计，跳过无效时间和越界记录。不适用条件：不按录入日归属。 */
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

/** 功能名：装配记忆节律图。适用条件：已有容器、记录和选日回调。
 * 子功能：呈现七天或三十天计数，支持指针、键盘和时段切换。不适用条件：不自行读取正文或扩大快照。 */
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
  /** 功能名：显示统计说明。适用条件：图例已生成。子功能：按预览日、选中日或整段总计更新各栏数字。不适用条件：不改变选中日期。 */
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
  /** 功能名：预览按钮所在日期。适用条件：指针悬停或键盘焦点变化。
   * 子功能：用按钮位置找到当日行，未命中时恢复常规说明。不适用条件：不提交日期筛选。 */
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
    /** 功能名：移除节律图。适用条件：换图或退出全景。子功能：清除根点击处理并移除节点。不适用条件：不清空宿主其余内容。 */
    destroy() {
      root.onclick = null;
      root.remove();
    },
  };
}
