import { icon, esc } from './icons.js';
import { personCodes } from './person-labels.js';
import { COMPACT, curve, positionContacts } from './contact-view.js';

/** 功能名：生成关系连线图形。适用条件：端点和标签已定位。
 * 子功能：画出二次曲线与点击区域，按方向加箭头或端点。不适用条件：不改变端点顺序。 */
function wire(link, index) {
  const { first, last, cx, cy } = curve(link);
  const { symmetric } = link;
  const angle = (Math.atan2(last.y - cy, last.x - cx) * 180) / Math.PI;
  const d = `M${first.x} ${first.y} Q${cx} ${cy} ${last.x} ${last.y}`;
  /** 功能名：绘制端点。适用条件：坐标由布局计算得出。子功能：按固定半径生成圆点。不适用条件：不表示权重。 */
  const dot = (p) => `<circle cx="${p.x}" cy="${p.y}" r="3.3"/>`;
  return `<g class="cm-wire ${symmetric ? 'cm-symmetric' : ''}" data-cm-wire="${index}">
    <path class="cm-hit" d="${d}"/><path class="cm-line" d="${d}"/>${dot(first)}
    ${symmetric ? dot(last) : `<path transform="translate(${last.x} ${last.y}) rotate(${angle})" d="M1 0 -11 -5 -9 0 -11 5Z"/>`}
  </g>`;
}

/** 功能名：生成人物卡按钮。适用条件：已给出人物显示资料与角色。
 * 子功能：显示姓名、消歧编号或头像，并在提示中保留完整附注。不适用条件：不读取未展示的人物。 */
function personCard(p) {
  const title = [p.role, p.name, p.caption, p.number].filter(Boolean).join(' · ');
  return `<button type="button" class="cm-card ${p.roleClass} ${p.number.length > 6 ? 'cm-long' : ''}" data-contact-person="${esc(p.id)}"
    title="${esc(title)}&#10;双击或按 Shift + 回车键以此人为中心">
    ${p.role ? `<span class="cm-sr">${p.role}</span>` : ''}
    ${p.number ? '' : `<span class="cm-avatar" aria-hidden="true">${p.role ? icon(p.roleClass === 'cm-root' ? 'target' : 'pin', 18) : esc(Array.from(p.name)[0])}</span>`}
    <span class="cm-copy"><span class="cm-name"><span>${esc(p.name)}</span>${p.number ? `<span class="cm-code">${esc(p.number)}</span>` : ''}</span>
      <span class="cm-caption">${esc(p.caption || p.role || '联系人')}</span></span>
    </button>`;
}

/** 功能名：显示关系标签。适用条件：两端卡片和关系已绑定。
 * 子功能：呈现名称并提供含方向和两端姓名的可读说明。不适用条件：不补充缺失证据。 */
function relationChip({ a, b, label, symmetric, id }) {
  /** 功能名：标明同名端点。适用条件：人物含本图计算的显示编号。子功能：有编号时附在姓名后。不适用条件：不用于定位账本。 */
  const who = (p) => (p.number ? `${p.name}（${p.number}）` : p.name);
  const title = `${who(a)} ${symmetric ? '与' : '指向'} ${who(b)}，${label}`;
  return `<button type="button" class="cm-label ${symmetric ? 'cm-symmetric' : ''}" data-contact-relation="${esc(id)}"
    aria-label="${esc(title)}" title="${esc(title)}">${esc(label)}</button>`;
}

/** 功能名：生成视图工具。适用条件：动作、提示和图标由页面定义。子功能：提供按钮和可读名称。不适用条件：不直接移动视图。 */
function tool(action, text, symbol) {
  return `<button type="button" data-cm-tool="${action}" aria-label="${text}" title="${text}">${icon(symbol, 18)}${action === 'fit' ? '全图' : ''}</button>`;
}

/** 功能名：挂载联系人画布。适用条件：提供本轮许可的人物、连线、尺寸容器与选择回调。
 * 子功能：过滤缺端关系，按编号绘制卡片并管理缩放、键盘、指针及尺寸变化。不适用条件：不读取其他人物或代替宿主复核。 */
export function mountContactMap(
  host,
  { nodes, edges, start, target = null, selected = null, onSelect, onFocus, codes = personCodes(nodes) },
) {
  const people = nodes.map(({ id, name, caption, depth }, index) => ({
    id,
    name,
    caption,
    depth,
    index,
    x: 0,
    y: 0,
    number: codes.get(id) || '',
    role: id === start ? '中心人物' : id === target ? '终点' : '',
    roleClass: id === start ? 'cm-root' : id === target ? 'cm-target' : '',
    kind: 'person',
  }));
  const byId = new Map(people.map((p) => [p.id, p]));
  const origin = byId.get(start) || people[0];
  const links = edges
    .filter((e) => e.left !== e.right && byId.has(e.left) && byId.has(e.right))
    .map(({ id, left, right, label, symmetric }) => ({
      id,
      label,
      symmetric,
      a: byId.get(left),
      b: byId.get(right),
      kind: 'relation',
    }));
  const path = Boolean(
    target && people.at(-1)?.id === target && links.length === people.length - 1,
  );
  const all = [...people, ...links];
  host.innerHTML = `<div class="cm-map ${people.length > 5 ? 'cm-many' : ''}">
    <div class="cm-pane" tabindex="0" role="region" aria-label="联系人关系图。方向键平移，加减键缩放，数字 0 显示全图。按回车键查看，按 Shift 加回车键切换中心。">
      ${all.length > 24 ? '<button type="button" class="cm-skip">跳到缩放工具</button>' : ''}
      <div class="cm-world"><svg class="cm-wires" aria-hidden="true"></svg>
      ${people.map(personCard).join('')}${links.map(relationChip).join('')}</div>
      ${origin ? '' : '<p class="cm-empty">暂无可显示的联系人</p>'}
    </div>
    <div class="cm-footer">
      <div class="cm-legend">
        <span><svg aria-hidden="true" viewBox="0 0 32 12"><path d="M3 6H28" stroke="currentColor" stroke-width="2"/><circle cx="3" cy="6" r="3"/><path d="M32 6 21 1 23 6 21 11Z"/></svg>单向</span>
        <span class="cm-symmetric"><svg aria-hidden="true" viewBox="0 0 32 12"><path d="M3 6H29" stroke="currentColor" stroke-width="2"/><circle cx="3" cy="6" r="3"/><circle cx="29" cy="6" r="3"/></svg>对称</span>
      </div>
      <div class="cm-tools">
        ${tool('out', '缩小关系图', 'minus')}<output aria-label="关系图缩放比例">100%</output>${tool('in', '放大关系图', 'plus')}
        ${tool('fit', '显示关系全图', 'fit')}${tool('reset', '回到中心人物', 'target')}
      </div>
    </div>
    <p class="cm-hint">拖动画布平移，滚轮或双指缩放。点选查看详情，双击人物切换中心。</p>
  </div>`;
  const map = host.firstElementChild;
  const pane = map.querySelector('.cm-pane'),
    world = map.querySelector('.cm-world');
  const svg = map.querySelector('.cm-wires'),
    level = map.querySelector('output');
  const buttons = world.querySelectorAll('button');
  all.forEach((p, index) => {
    p.el = buttons[index];
  });
  let width = 0,
    height = 0,
    scale = 1,
    x = 0,
    y = 0;
  let whole = 1,
    midX = 0,
    midY = 0,
    spanX = 0,
    spanY = 0,
    current;

  /** 功能名：应用视口变换。适用条件：平移量和比例已计算。子功能：更新图层、越界提示和缩放读数。不适用条件：不重排节点。 */
  function paint() {
    world.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
    const outside =
      Math.abs(x + scale * midX - width / 2) + scale * spanX > width / 2 ||
      Math.abs(y + scale * midY - height / 2) + scale * spanY > height / 2;
    map.classList.toggle('cm-over', outside);
    const value = Math.round(scale * 100) + '%';
    if (level.textContent !== value) level.textContent = value;
  }
  /** 功能名：居中显示某点。适用条件：已有目标或中心人物。子功能：按给定比例移动视口。不适用条件：无目标时不操作。 */
  function center(point = origin, size = 1) {
    if (!point) return;
    scale = size;
    x = width / 2 - point.x * scale;
    y = height / 2 - point.y * scale;
    paint();
  }
  /** 功能名：查看整图。适用条件：已取得布局边界。子功能：按全景比例将图心移至窗口中央。不适用条件：不改变当前选择。 */
  function fit() {
    center({ x: midX, y: midY }, whole);
  }
  /** 功能名：锚定缩放。适用条件：已知当前比例和锚点。子功能：限制新比例并补偿平移，让锚点保持原位。不适用条件：不修改人物坐标。 */
  function zoom(factor, px = width / 2, py = height / 2) {
    const size = Math.min(2.8, Math.max(Math.min(whole, 0.35), factor * scale));
    x = px - ((px - x) * size) / scale;
    y = py - ((py - y) * size) / scale;
    scale = size;
    paint();
  }
  /** 功能名：显露已选对象。适用条件：视口和对象尺寸均已知。子功能：比例过小或靠近边界时重新居中。不适用条件：可完整查看时不移动视口。 */
  function reveal(p) {
    if (!width || !height) return;
    const cx = x + scale * p.x,
      cy = y + scale * p.y;
    if (
      scale < 0.7 ||
      Math.min(cx, width - cx) < p.w * scale + 6 ||
      Math.min(cy, height - cy) < p.h * scale + 6
    ) {
      center(p, Math.min(Math.max(1, scale), (width - 16) / (2 * p.w)));
    }
  }

  /** 功能名：标注选中对象及直接关联。适用条件：已生成卡片、标签和连线。
   * 子功能：按类型和编号定位，更新端点、连线与按下状态，必要时移入视野。不适用条件：不把邻接当作已知事实。 */
  function select(value) {
    const point = all.find((p) => p.kind === value?.kind && p.id === value.id);
    if (point && point === current) return reveal(point);
    current = point;
    map.classList.toggle('cm-chosen', Boolean(point && point !== origin));
    const related = new Set();
    for (const link of links) {
      const active = link === current || link.a === current || link.b === current;
      if (active) {
        related.add(link.a);
        related.add(link.b);
      }
      link.wire?.classList.toggle('cm-active', active);
      link.el.classList.toggle('cm-active', active);
    }
    for (const p of people) p.el.classList.toggle('cm-near', related.has(p));
    for (const p of all) p.el.setAttribute('aria-pressed', String(p === current));
    if (point) reveal(point);
  }

  /** 功能名：响应画布尺寸变化。适用条件：容器可见且有中心人物。
   * 子功能：测量半尺寸，调用布局，绘制连线并按外框决定全景或局部居中。不适用条件：过小或尺寸未变时不重复排布。 */
  function layout() {
    const w = pane.clientWidth;
    map.classList.toggle('cm-compact', w < COMPACT);
    const h = pane.clientHeight;
    if (!origin || w < 40 || h < 40 || (w === width && h === height)) return;
    width = w;
    height = h;
    for (const p of all) {
      p.w = p.el.offsetWidth / 2;
      p.h = p.el.offsetHeight / 2;
    }
    positionContacts(people, links, origin, path, width);
    for (const p of all) {
      p.el.style.left = p.x - p.w + 'px';
      p.el.style.top = p.y - p.h + 'px';
    }
    svg.innerHTML = links.map(wire).join('');
    links.forEach((link, index) => {
      link.wire = svg.children[index];
      link.wire.classList.toggle('cm-active', link.el.classList.contains('cm-active'));
      link.wire.onclick = () => link.el.click();
    });
    const bounds = svg.getBBox();
    const left = Math.min(bounds.x, ...all.map((p) => p.x - p.w)),
      right = Math.max(bounds.x + bounds.width, ...all.map((p) => p.x + p.w));
    const top = Math.min(bounds.y, ...all.map((p) => p.y - p.h)),
      bottom = Math.max(bounds.y + bounds.height, ...all.map((p) => p.y + p.h));
    midX = (left + right) / 2;
    midY = (top + bottom) / 2;
    spanX = (right - left) / 2;
    spanY = (bottom - top) / 2;
    const inset = width < COMPACT ? 20 : 40;
    whole = Math.min(1.16, (width - inset) / (right - left), (height - inset) / (bottom - top));
    if (whole >= (width < COMPACT ? 0.7 : 0.76)) fit();
    else center(current || origin, 0.92);
  }

  const tools = { out: () => zoom(0.8), in: () => zoom(1.25), fit, reset: () => center() };
  for (const b of map.querySelectorAll('[data-cm-tool]')) b.onclick = tools[b.dataset.cmTool];
  const skip = pane.querySelector('.cm-skip');
  if (skip) skip.onclick = () => map.querySelector('[data-cm-tool]').focus();
  for (const p of all) {
    p.el.onclick = () => {
      const value = { kind: p.kind, id: p.id };
      select(value);
      onSelect?.(value);
    };
    p.el.onfocus = () => {
      if (p.el.matches(':focus-visible')) reveal(p);
    };
    if (p.kind === 'person') {
      p.el.ondblclick = () => onFocus?.(p.id);
      p.el.onkeydown = (e) => {
        if (e.key === 'Enter' && e.shiftKey) {
          e.preventDefault();
          onFocus?.(p.id);
        }
      };
    } else {
      p.el.onpointerenter = () => p.wire.classList.add('cm-hover');
      p.el.onpointerleave = () => p.wire.classList.remove('cm-hover');
    }
  }

  pane.onkeydown = (e) => {
    if (e.ctrlKey || e.altKey || e.metaKey) return;
    const offsets = {
      ArrowUp: [0, 48],
      ArrowDown: [0, -48],
      ArrowLeft: [48, 0],
      ArrowRight: [-48, 0],
    };
    if (Object.hasOwn(offsets, e.key)) {
      const [dx, dy] = offsets[e.key];
      x += dx;
      y += dy;
      paint();
    } else if (e.key === '+' || e.key === '=') tools.in();
    else if (e.key === '-') tools.out();
    else if (e.key === '0') fit();
    else if (e.key === 'Home') center();
    else return;
    e.preventDefault();
  };
  pane.onwheel = (e) => {
    e.preventDefault();
    const rect = pane.getBoundingClientRect();
    zoom(Math.exp(-0.0018 * e.deltaY), e.clientX - rect.x, e.clientY - rect.y);
  };

  // Capture on the original element so taps, double clicks and keyboard
  // activation remain native. A drag or pinch must never choose a person.
  const pointers = new Map();
  let moved = false;
  pane.onpointerdown = (e) => {
    if (e.button || pointers.size >= 2) return;
    moved = pointers.size !== 0;
    pointers.set(e.pointerId, e);
    e.target.setPointerCapture(e.pointerId);
  };
  pane.onpointermove = (e) => {
    const last = pointers.get(e.pointerId);
    if (!last) return;
    const dx = e.clientX - last.clientX,
      dy = e.clientY - last.clientY;
    if (!moved && Math.hypot(dx, dy) < 5) return;
    moved = true;
    pane.classList.add('cm-drag');
    if (pointers.size === 2) {
      const other = [...pointers.values()].find((p) => p.pointerId !== e.pointerId);
      /** 功能名：计算两指间距。适用条件：已有另一指的当前位置。子功能：比较当前指针与另一指的距离。不适用条件：不代表画布上的实际长度。 */
      const length = (p) => Math.hypot(p.clientX - other.clientX, p.clientY - other.clientY);
      const r = pane.getBoundingClientRect();
      x += dx / 2;
      y += dy / 2;
      if (length(last) && length(e))
        zoom(
          length(e) / length(last),
          (e.clientX + other.clientX) / 2 - r.x,
          (e.clientY + other.clientY) / 2 - r.y,
        );
    } else {
      x += dx;
      y += dy;
      paint();
    }
    pointers.set(e.pointerId, e);
  };
  pane.onlostpointercapture =
    pane.onpointercancel =
    pane.onpointerup =
      (e) => {
        pointers.delete(e.pointerId);
        if (!pointers.size) pane.classList.remove('cm-drag');
      };
  /** 功能名：抑制拖动后的误选。适用条件：移动结束后收到有点击次数的事件。
   * 子功能：阻止这次点击被当作人物选择。不适用条件：不拦截键盘激活。 */
  function suppressAfterDrag(e) {
    if (moved && e.detail) {
      e.preventDefault();
      e.stopPropagation();
    }
  }
  pane.addEventListener('click', suppressAfterDrag, true);
  pane.addEventListener('dblclick', suppressAfterDrag, true);
  layout();
  select(selected);
  const observer = new ResizeObserver(layout);
  observer.observe(pane);
  return {
    select,
    fit,
    /** 功能名：释放画布。适用条件：调用方切换图形或退出。子功能：断开尺寸观察并清空指针和节点。不适用条件：不修改账本。 */
    destroy() {
      observer.disconnect();
      pointers.clear();
      map.remove();
    },
  };
}
