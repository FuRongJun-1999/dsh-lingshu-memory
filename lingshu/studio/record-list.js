import { icon as i } from './icons.js';

// 功能名：试取列表用的编号尾段。
// 适用条件：已知会话或物品的完整编号。
// 子功能：保留至多十二位的编号，长编号取最后六位供比对。
// 不适用条件：单独取尾号不能证明唯一，也不能用于提交。
const shortCode = (value) => (value.length <= 12 ? value : value.slice(-6));

// 功能名：区分同名的会话或物品。
// 适用条件：本次列表的同类选项已齐，每项都有名称和完整编号。
// 子功能：登记尾号归属，多个编号共用时取消缩写，表外编号也保留原样。
// 不适用条件：详情没有完整选项表，须直接展示完整编号。
export function codeLabels(items) {
  const owners = new Map();
  for (const { value } of items) {
    const tail = shortCode(value);
    if (!owners.has(tail)) owners.set(tail, value);
    else if (owners.get(tail) !== value) owners.set(tail, null);
  }
  return ({ name, value }) => {
    const tail = shortCode(value);
    return name + ' · #' + (owners.get(tail) === value ? tail : value);
  };
}

// 功能名：按本次卡片区分同名记录。
// 适用条件：调用方已取得本轮允许显示的卡片，每条有唯一编号。
// 子功能：一次扫描建立编号表和同名计数，返回与本表绑定的名称、批次和清空操作。
// 不适用条件：不保管跨快照索引，也不决定谁能读到原文。
export function indexRecords(records) {
  const byId = new Map(), titles = new Map();
  for (const record of records) {
    const { title, revision, id } = record;
    byId.set(id, record);
    if (!titles.has(title)) titles.set(title, new Map());
    const counts = titles.get(title);
    counts.set(revision, (counts.get(revision) || 0) + 1);
  }

  /** 功能名：区分同批同名条目。适用条件：引用与本轮编号及版本一致。
   * 子功能：先显示登记批次，仍重名时才列编号。不适用条件：不把批次当作事发日期。 */
  function batchLabel(record) {
    const r = byId.get(record.id);
    if (!r || r.revision !== record.revision || r.title !== record.title) return '依据不可用';
    const sameBatch = titles.get(r.title).get(r.revision) > 1;
    return `第 ${r.revision} 批` + (sameBatch ? ` · ${r.id}` : '');
  }
  /** 功能名：生成可辨别的引用名称。适用条件：编号来自当前引用。
   * 子功能：只为同名条目补充批次，缺少卡片时提示不可用。不适用条件：不从其他视图借标题。 */
  function caption(id) {
    const r = byId.get(id);
    if (!r) return '依据不可用';
    const counts = titles.get(r.title);
    return counts.size > 1 || counts.get(r.revision) > 1 ? `${r.title} · ${batchLabel(r)}` : r.title;
  }
  /** 功能名：停用旧索引。适用条件：替换、暂停或读取失败。
   * 子功能：同时清空编号表与同名计数，旧回调也只能看到空表。不适用条件：不删除账本记录。 */
  function clearIndex() {
    byId.clear();
    titles.clear();
  }
  return { byId, caption, batchLabel, clearIndex };
}

// 功能名：计算记录列表的分页区间。
// 适用条件：已排序的记录中同一争议组连续，建议页长为正整数。
// 子功能：按半开区间切分，页尾遇到争议组时收齐余下成员。
// 不适用条件：不重排散开的成员，不把建议页长当作取材上限。
export function pageRanges(entries, size) {
  if (!Number.isSafeInteger(size) || size < 1) throw new RangeError('每页记录数应为正整数');
  const pages = [];
  let start = 0;
  while (start < entries.length) {
    let end = Math.min(start + size, entries.length);
    const group = entries[end - 1].dispute;
    while (group && end < entries.length && entries[end].dispute === group) end++;
    pages.push([start, end]);
    start = end;
  }
  return pages;
}

/** 功能名：为记录列表分页。适用条件：已备好绘制函数，条目按序排列且同组相邻。
 * 子功能：无条目时撤下旧行，默认超过五十条时分页并同步上下控件。不适用条件：不改变读取范围，空结果说明由页面提供。 */
export function pageRows(host, entries, draw, size = 50) {
  if (!host) return;
  if (!entries.length) {
    host.replaceChildren();
    return;
  }
  const pages = pageRanges(entries, size);
  if (entries.length <= size) {
    host.innerHTML = entries.map((entry) => draw(entry)).join('');
    return;
  }
  const count = pages.length;
  const controls = `<div class="row-pages">
    <button type="button" class="ib" aria-label="上一页">${i('left', 15)}</button>
    <select aria-label="跳到记录范围">${pages.map(([from, to], index) => `<option value="${index}">第 ${from + 1}–${to} 条</option>`).join('')}</select>
    <small>共 ${entries.length} 条</small>
    <button type="button" class="ib" aria-label="下一页">${i('right', 15)}</button></div>`;
  host.innerHTML = controls + '<div class="paged-body"></div>' + controls;
  const bars = [...host.querySelectorAll('.row-pages')];
  const body = host.querySelector('.paged-body');
  let index = 0;
  /** 功能名：显示选定页。适用条件：已有各页起止位置。子功能：替换页内条目并同步两端按钮，主动切换时移动焦点。不适用条件：不重新排序。 */
  function show(idx, move = false) {
    index = idx;
    body.innerHTML = entries
      .slice(...pages[index])
      .map((entry) => draw(entry))
      .join('');
    for (const bar of bars) {
      bar.querySelector('select').value = String(index);
      bar.firstElementChild.disabled = index === 0;
      bar.lastElementChild.disabled = index === count - 1;
    }
    if (move) {
      bars[0].querySelector('select').focus({ preventScroll: true });
      bars[0].scrollIntoView({ block: 'start' });
    }
  }
  for (const bar of bars) {
    bar.firstElementChild.onclick = () => show(index - 1, true);
    bar.lastElementChild.onclick = () => show(index + 1, true);
    bar.querySelector('select').onchange = (e) => show(Number(e.target.value), true);
  }
  show(0);
}

/** 功能名：首次展开时绘制列表。适用条件：折叠区已绑定条目。子功能：第一次打开才分页，完成后取消监听。不适用条件：不在每次收起时重读。 */
export function onExpand(section, entries, draw) {
  if (!section) return;
  section.ontoggle = () => {
    if (section.open) {
      pageRows(section.lastElementChild, entries, draw);
      section.ontoggle = null;
    }
  };
}

/** 功能名：呈现原文及引文位置。适用条件：已有正文与可选的原始字符区间。
 * 子功能：按文字展示，区间和引文都相符时才标记并滚动到该处。不适用条件：不凭相同文字寻找其他位置。 */
export function renderOriginal(node, body, mark) {
  // textContent preserves CRLF. HTML parsing would change offsets after the first break.
  node.textContent = body;
  if (!mark) return;
  const chars = [...body];
  if (chars.slice(mark.start, mark.end).join('') !== mark.quote) return;
  const highlighted = document.createElement('mark');
  highlighted.textContent = mark.quote;
  node.replaceChildren(
    chars.slice(0, mark.start).join(''),
    highlighted,
    chars.slice(mark.end).join(''),
  );
  requestAnimationFrame(() => {
    if (highlighted.isConnected) highlighted.scrollIntoView({ block: 'center' });
  });
}
