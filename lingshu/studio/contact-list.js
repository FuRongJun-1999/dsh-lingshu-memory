import { esc, icon } from './icons.js';

const PAGE_SIZE = 8;
const code = (p) => p.code || String(p.id).slice(-6);
const identify = (p) => `${p.name} #${code(p)}`;

function person(p, start, target) {
  const role = p.id === start ? '中心人物' : p.id === target ? '终点' : '';
  const title = [role, identify(p), p.caption].filter(Boolean).join(' · ');
  return `<button type="button" class="cl-person" data-contact-person="${esc(p.id)}"
       title="${esc(title)}&#10;双击或按 Shift + 回车切换中心">
    <span class="cl-name">${role ? icon(p.id === start ? 'target' : 'pin', 14) : ''}<bdi>${esc(p.name)}</bdi></span>
    <span class="cl-sub">${p.caption ? `<bdi class="cl-caption">${esc(p.caption)}</bdi>` : ''}<span class="cl-code">#${esc(code(p))}</span></span>
  </button>`;
}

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
  function row(e) {
    const left = people.get(e.left),
      right = people.get(e.right);
    return `<li class="cl-row">${person(left, start, target)}${relation(e, left, right)}${person(right, start, target)}</li>`;
  }
  function read(button) {
    const { contactPerson, contactRelation } = button.dataset;
    return contactPerson !== undefined
      ? { kind: 'person', id: contactPerson }
      : { kind: 'relation', id: contactRelation };
  }
  function highlight() {
    for (const button of rows.querySelectorAll('button')) {
      const value = read(button);
      const active = value.kind === selected?.kind && value.id === selected.id;
      button.setAttribute('aria-pressed', String(active));
      if (value.kind === 'relation') button.parentElement.classList.toggle('cl-active', active);
    }
  }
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
    destroy() {
      list.remove();
    },
  };
}
