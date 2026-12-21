import { esc, icon } from './icons.js';

const PAGE_SIZE = 8;
/** 功能名：取人物显示编号。适用条件：已有可见的人物卡。子功能：优先采用本轮编号，缺失时保留完整编号。不适用条件：不自行截取尾号。 */
const code = (p) => p.code || p.id;
/** 功能名：区分关系两端。适用条件：已选定一张人物卡。子功能：并列姓名和显示编号。不适用条件：不作认证。 */
const identify = (p) => `${p.name} #${code(p)}`;

/** 功能名：绘制人物按钮。适用条件：已知中心和可选终点。
 * 子功能：显示角色、姓名、附注和编号，提供切换提示。不适用条件：不由姓名确定中心。 */
function person(p, start, target) {
  const role = p.id === start ? '中心人物' : p.id === target ? '终点' : '';
  const title = [role, identify(p), p.caption].filter(Boolean).join(' · ');
  return `<button type="button" class="cl-person" data-contact-person="${esc(p.id)}"
       title="${esc(title)}&#10;双击或按 Shift + 回车切换中心">
    <span class="cl-name">${role ? icon(p.id === start ? 'target' : 'pin', 14) : ''}<bdi>${esc(p.name)}</bdi></span>
    <span class="cl-sub">${p.caption ? `<bdi class="cl-caption">${esc(p.caption)}</bdi>` : ''}<span class="cl-code">#${esc(code(p))}</span></span>
  </button>`;
}

/** 功能名：绘制关系按钮。适用条件：两端人物均可展示。子功能：按原方向或对称性标明两人和关系名称。不适用条件：不补画反向关系。 */
function relation(edge, left, right) {
  const description = edge.symmetric
    ? `${identify(left)} 与 ${identify(right)}，对称关系`
    : `${identify(left)} 指向 ${identify(right)}，单向关系`;
  const title = esc(`${edge.label}，${description}`);
  return `<button type="button" class="cl-link ${edge.symmetric ? 'cl-both' : ''}"
    data-contact-relation="${esc(edge.id)}" aria-label="${title}" title="${title}">
    <span class="cl-line" aria-hidden="true"></span><bdi class="cl-tag">${esc(edge.label)}</bdi>
  </button>`;
}

// Only the server's projected edges become rows. A path can traverse an edge
// backwards; the row always shows that edge's original left and right people.
/** 功能名：分行核对关系。适用条件：本轮已提供可显示的人物、关系与选择回调。
 * 子功能：排除自连和缺端点的行，每页八条，协调选择、定位与切换中心。不适用条件：不把列表末页当作已查完整个资料库。 */
export function mountContactList(
  host,
  { nodes, edges, start, target = null, selected = null, onSelect, onFocus },
) {
  const people = new Map(nodes.map((p) => [p.id, p]));
  const links = edges.filter(
    (e) => e.left !== e.right && people.has(e.left) && people.has(e.right),
  );
  const pages = Math.ceil(links.length / PAGE_SIZE);
  host.innerHTML = `<section class="cl-list" dir="ltr" aria-label="逐条核对直接关系">
    <div class="cl-header">
      <span class="cl-count" role="status" aria-atomic="true"></span>
      <div class="cl-pager" role="group" aria-label="关系分页" ${pages <= 1 ? 'hidden' : ''}>
        <button type="button" data-cl-page="prev" aria-label="上一页" title="上一页">${icon('left')}</button>
        <select data-cl-page="jump" aria-label="选择关系页码">${Array.from({ length: pages }, (_, i) => `<option value="${i + 1}">${i + 1} / ${pages}</option>`).join('')}</select>
        <button type="button" data-cl-page="next" aria-label="下一页" title="下一页">${icon('right')}</button>
      </div>
    </div>
    <ol class="cl-rows" aria-label="本页关系"></ol>
    <p class="cl-help">点选关系查看依据。双击姓名或按 Shift + 回车切换中心。</p>
  </section>`;
  const list = host.firstElementChild,
    rows = list.querySelector('.cl-rows');
  const count = list.querySelector('.cl-count'),
    prev = list.querySelector('[data-cl-page="prev"]'),
    next = list.querySelector('[data-cl-page="next"]'),
    jump = list.querySelector('select');
  let page = -1;
  /** 功能名：生成关系行。适用条件：两端都在当前人物表中。子功能：按原始左右端点拼接人物与关系。不适用条件：不按浏览方向对调。 */
  function row(e) {
    const left = people.get(e.left),
      right = people.get(e.right);
    return `<li class="cl-row">${person(left, start, target)}${relation(e, left, right)}${person(right, start, target)}</li>`;
  }
  /** 功能名：读出按钮所指对象。适用条件：使用本列表生成的按钮。子功能：按属性区分人物与关系，保留完整编号。不适用条件：不依赖按钮文字。 */
  function read(button) {
    const { contactPerson, contactRelation } = button.dataset;
    return contactPerson !== undefined
      ? { kind: 'person', id: contactPerson }
      : { kind: 'relation', id: contactRelation };
  }
  /** 功能名：同步本页选中状态。适用条件：当前页已绘制。子功能：按类型和编号设置按下状态及行样式。不适用条件：不切换页码。 */
  function highlight() {
    for (const button of rows.querySelectorAll('button')) {
      const value = read(button);
      const active = value.kind === selected?.kind && value.id === selected.id;
      button.setAttribute('aria-pressed', String(active));
      if (value.kind === 'relation') button.parentElement.classList.toggle('cl-active', active);
    }
  }
  /** 功能名：切换关系页。适用条件：已筛出可展示的关系。
   * 子功能：限制目标页，更新行号和数量，空表显示中心，翻页后处理焦点。不适用条件：不重新查询账本。 */
  function show(index) {
    const dest = Math.max(0, Math.min(index, pages - 1));
    if (dest !== page) {
      page = dest;
      const offset = page * PAGE_SIZE;
      const slice = links.slice(offset, offset + PAGE_SIZE);
      rows.start = offset + 1;
      const root = people.get(start);
      rows.innerHTML = links.length
        ? slice.map(row).join('')
        : `<li class="cl-empty">${root ? person(root, start, target) : ''}<span>暂无可核对的直接关系</span></li>`;
      count.textContent =
        pages > 1
          ? `${offset + 1}–${offset + slice.length} / ${links.length} 条`
          : `共 ${links.length} 条直接关系`;
      jump.value = String(page + 1);
      const focused = document.activeElement;
      prev.disabled = page === 0;
      next.disabled = page >= pages - 1;
      if ((focused === prev || focused === next) && focused.disabled)
        jump.focus({ preventScroll: true });
    }
    highlight();
  }
  /** 功能名：在列表定位选择。适用条件：传入人物、关系或空选择。
   * 子功能：优先保留可见人物所在页，否则转到第一条关联行。不适用条件：不改变关系归属。 */
  function select(value) {
    selected = value;
    // A person may occur on several pages. Keep the clicked instance in view.
    const index = links.findIndex((e) => {
      if (value?.kind === 'relation') return e.id === value.id;
      return value?.kind === 'person' && (e.left === value.id || e.right === value.id);
    });
    const visible =
      value?.kind === 'person' &&
      [...rows.querySelectorAll('[data-contact-person]')].some(
        (b) => b.dataset.contactPerson === value.id,
      );
    show(index < 0 || visible ? page : Math.floor(index / PAGE_SIZE));
  }
  prev.onclick = () => show(page - 1);
  next.onclick = () => show(page + 1);
  jump.onchange = () => show(Number(jump.value) - 1);
  rows.onclick = (e) => {
    const button = e.target.closest('button');
    if (!button) return;
    const value = read(button);
    select(value);
    onSelect?.(value);
  };
  /** 功能名：请求切换中心。适用条件：在人物按钮上双击或按组合键。子功能：取消默认动作并交付人物编号。不适用条件：不把关系按钮当作人物。 */
  function focus(e) {
    const button = e.target.closest('[data-contact-person]');
    if (!button) return;
    e.preventDefault();
    onFocus?.(button.dataset.contactPerson);
  }
  rows.ondblclick = focus;
  rows.onkeydown = (e) => {
    if (e.key === 'Enter' && e.shiftKey) focus(e);
  };
  select(selected);
  return {
    select,
    /** 功能名：卸下列表。适用条件：视图切换或退出。子功能：移除本次列表节点。不适用条件：不改动人物与关系。 */
    destroy() {
      list.remove();
    },
  };
}
