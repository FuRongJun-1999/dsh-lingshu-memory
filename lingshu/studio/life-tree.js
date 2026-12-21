import { personCodes, shortName } from './person-labels.js';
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

// 宿主已经按选定的时区排好本页。不能按浏览器的时区改动分组日期。
/** 功能名：取经历分组键。适用条件：已指定年、月、日或类型。
 * 子功能：从日期截取年或年月，其他层读取相应字段。不适用条件：不重新划分日期。 */
function field(row, key) {
  if (key === 'year') return row.day.slice(0, 4);
  if (key === 'month') return row.day.slice(0, 7);
  return row[key];
}

/** 功能名：标注经历分组。适用条件：当前组有记录。
 * 子功能：类型一致时选用相应图标，日期组按合并后的层级显示。不适用条件：不推断事件之间的关系。 */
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

/** 功能名：展开一层经历分组。适用条件：层次由日期和类型的固定顺序给出。
 * 子功能：按首键分组，合并只有一个分支的日期，再处理余下的层次和条目。不适用条件：只计本页条数，不代表跨页总量。 */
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

/** 功能名：准备同篇人物的显示名。适用条件：已取得当前人物及本页各条经历的同伴。
 * 子功能：按本页所有可见人物计算重名，再转义紧凑标签。不适用条件：同一人出现多次不算重名。 */
function peerNames(rows, person) {
  const people = [person, ...rows.flatMap((r) => r.peers)].filter(Boolean);
  const codes = personCodes(people);
  return (p) => `<bdi>${esc(shortName(p, codes))}</bdi>`;
}

/** 功能名：绘制一条经历。适用条件：有一条可展示的原文摘要。
 * 子功能：标记来源、角色、同篇人物、事项和回读入口，长列表提示总数。不适用条件：不把推断显示为观察。 */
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

/** 功能名：挂载经历树。适用条件：已收到一页记录和分组顺序。
 * 子功能：生成分支，支持方向键、折叠、选择和查看原文。不适用条件：不负责请求下一页或判定资格。 */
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

  /** 功能名：选择一条经历。适用条件：已知原文编号。子功能：更新按下状态，展开到选中项的路径。不适用条件：不打开原文。 */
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
    /** 功能名：卸载经历树。适用条件：容器准备重绘或页面退出。子功能：移除本轮挂载的根节点。不适用条件：不更改人物记录。 */
    destroy() {
      root.remove();
    },
  };
}
