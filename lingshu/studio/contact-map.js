import { icon, esc } from './icons.js';

const COMPACT = 540;
const FIRST_RING = 8;

function narrowRows(count, width) {
  const side = Math.max(80, Math.min(106, (width - 160) / 2));
  const pair = (x, y) => [
    [x, y],
    [-x, y],
  ];
  if (count <= 2)
    return [
      [0, -155],
      [0, 155],
    ];
  if (count === 3) return [[0, -138], ...pair(side, 138)];
  if (count === 4) return [[side, -138], ...pair(side, 138), [-side, -138]];
  // A central lane keeps the outer rows reachable past the inner cards.
  const top = count > 6 ? pair(-64, -254) : [[0, -254]];
  const bottom = count === 8 ? pair(64, 254) : count > 5 ? [[0, 254]] : [];
  return [...top, [106, -127], [106, 127], ...bottom, [-106, 127], [-106, -127]];
}

// The server has already projected the visible graph. Layout never adds a
// relationship, reverses a directed edge or turns a chain into a direct link.
function arrange(people, links, start, path, width) {
  const compact = width < COMPACT;
  const others = people.filter((p) => p !== start);
  if (path || others.length === 1) {
    // Fold long paths in reading order. At a fold only one edge changes rows.
    const cols = compact ? 1 : Math.max(2, Math.floor((width + 115) / 230));
    const across = Math.ceil(people.length / Math.ceil(people.length / cols));
    people.forEach((p, index) => {
      const row = Math.floor(index / across),
        col = index % across;
      p.x = (row % 2 ? across - 1 - col : col) * (across === 2 ? 298 : 254);
      p.y = row * 164;
    });
    return;
  }

  // Keep siblings near their parent. Beyond one ring, reserve the nearest
  // positions for people connected directly to the center.
  const ordered = [];
  const direct = others.filter((p) => p.depth === 1);
  if (direct.length < FIRST_RING) {
    const remaining = new Set(others),
      overflow = [];
    let spare = FIRST_RING - direct.length;
    for (const parent of direct) {
      remaining.delete(parent);
      const group = [];
      for (const { a, b } of links) {
        const next = a === parent ? b : b === parent ? a : null;
        if (next && next.depth > 1 && remaining.delete(next)) group.push(next);
      }
      overflow.push(...group.splice(spare));
      spare -= group.length;
      group.splice(
        ordered.length ? Math.ceil(group.length / 2) : Math.floor(group.length / 2),
        0,
        parent,
      );
      ordered.push(...group);
    }
    ordered.push(...overflow, ...remaining);
  } else ordered.push(...direct, ...others.filter((p) => p.depth !== 1));
  if (compact && ordered.length <= FIRST_RING) {
    const rows = narrowRows(ordered.length, width);
    ordered.forEach((p, i) => {
      [p.x, p.y] = rows[i];
    });
    return;
  }
  // For a second ring of at most eight cards, put the outer spokes
  // between the inner cards and leave extra space for the inner labels.
  const stagger = ordered.length > FIRST_RING && ordered.length <= 2 * FIRST_RING;
  for (let ring = 1, pos = 0; pos < ordered.length; ring++) {
    const count = Math.min(ordered.length - pos, FIRST_RING * ring);
    const offset = stagger && ring === 2 ? Math.PI / FIRST_RING : 0;
    const phase = count === 2 ? 0 : count === 4 ? -Math.PI / 4 : -Math.PI / 2;
    const radiusY = stagger && ring === 1 ? 194 : count === 4 ? 206 : 176;
    for (let i = 0; i < count; i++) {
      const p = ordered[pos++];
      const angle = phase + offset + (2 * Math.PI * i) / count;
      p.x = Math.round(Math.cos(angle) * ring * (count === 4 ? 308 : 262));
      p.y = Math.round(Math.sin(angle) * ring * radiusY);
    }
  }
}

// Reserve room for each label. Reciprocal arrows and parallel relationships
// share an unordered pair for placement only; each retains its own direction.
function labels(people, links) {
  const pairs = new Map();
  for (const link of links) {
    const { a, b } = link;
    const key = Math.min(a.index, b.index) + '/' + Math.max(a.index, b.index);
    if (!pairs.has(key)) pairs.set(key, []);
    pairs.get(key).push(link);
  }
  // Center links come first. On small views with an obstruction, try the
  // longest links first instead and retain the layout with fewer conflicts.
  // Only small graphs use the more expensive curve checks.
  const check = people.length <= 12 && links.length <= 24;
  const distance = ([{ a, b }]) => Math.hypot(a.x - b.x, a.y - b.y);
  const hub = ([{ a, b }]) => Number(a.depth === 0 || b.depth === 0);
  const byLength = (p, q) => distance(q) - distance(p);
  const groups = [...pairs.values()].sort(
    (p, q) => hub(q) - hub(p) || q.length - p.length || byLength(p, q),
  );
  const score = placeLabels(people, groups, check);
  if (check && score >= 4) {
    const backup = links.map(({ x, y }) => ({ x, y }));
    if (placeLabels(people, groups.sort(byLength), true) >= score) {
      links.forEach((link, i) => Object.assign(link, backup[i]));
    }
  }
}

function placeLabels(people, groups, check) {
  // On large graphs, try the wider end of a spoke before its crowded middle.
  const dense = people.length > 12;
  // A link spanning two rings may be much longer. Check it more closely.
  const multiple = people.length > FIRST_RING + 1;
  const segments = multiple ? 96 : 32;
  const fractions = dense
    ? [0.75, 0.62, 0.85, 0.5, 0.38, 0.25]
    : [0.5, 0.38, 0.62, 0.25, 0.75, 0.15, 0.85, 0.45, 0.55, 0.31, 0.69];
  const taken = [...people],
    curves = [];
  let score = 0;
  for (const group of groups) {
    const { a, b } = group[0],
      dx = b.x - a.x,
      dy = b.y - a.y;
    const length = Math.hypot(dx, dy);
    const normalX = length ? -dy / length : 1,
      normalY = length ? dx / length : 0;
    const gap = Math.abs(dy) > 1.5 * Math.abs(dx) ? 68 : 44;
    group.forEach((link, i) => {
      const mid = i - (group.length - 1) / 2;
      let best,
        penalty = Infinity;
      // Move outwards until an empty slot is found. Only spend extra
      // attempts moving the curve if it would obscure another label.
      for (let step = 0; !best || (penalty && step <= (penalty > 1 ? 24 : 5)); step++) {
        // Spend the last few probes farther out, without adding more probes.
        const k = Math.ceil(step / 2);
        const shift = check && multiple && k > 6 ? k + (k - 6) ** 2 / 6 : k;
        const side = mid + ((step % 2 ? 1 : -1) * shift) / 3;
        for (const fraction of fractions) {
          const t = dense && a.depth > b.depth ? 1 - fraction : fraction;
          const x = Math.round(a.x + t * dx + side * gap * normalX);
          const y = Math.round(a.y + t * dy + side * gap * normalY);
          if (
            taken.some(
              (p) => Math.abs(p.x - x) < p.w + link.w + 9 && Math.abs(p.y - y) < p.h + link.h + 8,
            )
          )
            continue;
          const points = check ? sample(curve({ a, b, x, y }), segments) : [];
          const cost = check
            ? crossingCost(points, { x, y, w: link.w, h: link.h }, taken, curves, penalty)
            : 0;
          if (cost < penalty) {
            best = { x, y, points };
            penalty = cost;
          }
          if (!cost) break;
        }
      }
      score += penalty;
      link.x = best.x;
      link.y = best.y;
      curves.push(best.points);
      taken.push(link);
    });
  }
  return score;
}

// Crossing a card can suggest an unrelated person belongs to the path.
// Avoid that before optimizing label clearance and port separation.
function crossingCost(points, box, taken, curves, best) {
  let score = 0;
  for (const p of taken) {
    if (crosses(points, p)) score += p.kind === 'person' ? 30 : 4;
    if (score >= best) return score;
  }
  for (const line of curves) {
    if (crosses(line, box)) score += 4;
    else if (closePorts(points, line)) score++;
    if (score >= best) return score;
  }
  return score;
}

function crosses(line, card) {
  const dx = card.w + 2,
    dy = card.h + 2;
  for (let i = 0; i < line.length; i++) {
    if (Math.abs(line[i][0] - card.x) < dx && Math.abs(line[i][1] - card.y) < dy) return true;
  }
  return false;
}
function closePorts(left, right) {
  return [left[0], left.at(-1)].some(([x, y]) =>
    [right[0], right.at(-1)].some(([u, v]) => Math.hypot(x - u, y - v) < 9),
  );
}
function sample({ first, last, cx, cy }, segments) {
  return Array.from({ length: segments + 1 }, (_, i) => {
    const t = i / segments,
      u = 1 - t;
    return [
      u * u * first.x + 2 * u * t * cx + t * t * last.x,
      u * u * first.y + 2 * u * t * cy + t * t * last.y,
    ];
  });
}

// Clip the curve at the cards, and place its arrow along the final tangent.
function curve({ a, b, x, y }) {
  function control(first, last) {
    const start = Math.hypot(first.x - x, first.y - y),
      end = Math.hypot(last.x - x, last.y - y);
    const t = start / (start + end),
      u = 1 - t;
    return {
      cx: (x - u * u * first.x - t * t * last.x) / (2 * u * t),
      cy: (y - u * u * first.y - t * t * last.y) / (2 * u * t),
    };
  }
  const { cx, cy } = control(a, b);
  function port(p) {
    const inside = Math.abs(cx - p.x) <= p.w && Math.abs(cy - p.y) <= p.h;
    const dx = (inside ? x : cx) - p.x,
      dy = (inside ? y : cy) - p.y;
    const horizontal = Math.abs(dx) / (p.w + 5) > (1.6 * Math.abs(dy)) / (p.h + 5);
    const divisor = horizontal ? Math.abs(dx) / (p.w + 5) : Math.abs(dy) / (p.h + 5);
    const clamp = (v, r) => Math.min(Math.max(v, -r), r);
    return {
      x: p.x + (horizontal ? dx / divisor : clamp(dx / divisor, p.w - 12)),
      y: p.y + (horizontal ? clamp(dy / divisor, p.h - 12) : dy / divisor),
    };
  }
  const first = port(a),
    last = port(b);
  return { first, last, ...control(first, last) };
}
function wire(link, index) {
  const { first, last, cx, cy } = curve(link);
  const { symmetric } = link;
  const angle = (Math.atan2(last.y - cy, last.x - cx) * 180) / Math.PI;
  const d = `M${first.x} ${first.y} Q${cx} ${cy} ${last.x} ${last.y}`;
  const dot = (p) => `<circle cx="${p.x}" cy="${p.y}" r="3.3"/>`;
  return `<g class="cm-wire ${symmetric ? 'cm-symmetric' : ''}" data-cm-wire="${index}">
    <path class="cm-hit" d="${d}"/><path class="cm-line" d="${d}"/>${dot(first)}
    ${symmetric ? dot(last) : `<path transform="translate(${last.x} ${last.y}) rotate(${angle})" d="M1 0 -11 -5 -9 0 -11 5Z"/>`}
  </g>`;
}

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

function relationChip({ a, b, label, symmetric, id }) {
  const who = (p) => (p.number ? `${p.name}（${p.number}）` : p.name);
  const title = `${who(a)} ${symmetric ? '与' : '指向'} ${who(b)}，${label}`;
  return `<button type="button" class="cm-label ${symmetric ? 'cm-symmetric' : ''}" data-contact-relation="${esc(id)}"
    aria-label="${esc(title)}" title="${esc(title)}">${esc(label)}</button>`;
}

function tool(action, text, symbol) {
  return `<button type="button" data-cm-tool="${action}" aria-label="${text}" title="${text}">${icon(symbol, 18)}${action === 'fit' ? '全图' : ''}</button>`;
}

export function mountContactMap(
  host,
  { nodes, edges, start, target = null, selected = null, onSelect, onFocus },
) {
  const names = new Map();
  const folded = (name) => name.normalize('NFKC').toLowerCase().trim().replace(/\s+/g, ' ');
  for (const p of nodes) names.set(folded(p.name), (names.get(folded(p.name)) ?? 0) + 1);

  const people = nodes.map(({ id, name, caption, depth, code }, index) => ({
    id,
    name,
    caption,
    depth,
    index,
    x: 0,
    y: 0,
    number: names.get(folded(name)) > 1 ? code || String(id).slice(-6) : '',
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

  function paint() {
    world.style.transform = `translate(${x}px,${y}px) scale(${scale})`;
    const outside =
      Math.abs(x + scale * midX - width / 2) + scale * spanX > width / 2 ||
      Math.abs(y + scale * midY - height / 2) + scale * spanY > height / 2;
    map.classList.toggle('cm-over', outside);
    const value = Math.round(scale * 100) + '%';
    if (level.textContent !== value) level.textContent = value;
  }
  function center(point = origin, size = 1) {
    if (!point) return;
    scale = size;
    x = width / 2 - point.x * scale;
    y = height / 2 - point.y * scale;
    paint();
  }
  function fit() {
    center({ x: midX, y: midY }, whole);
  }
  function zoom(factor, px = width / 2, py = height / 2) {
    const size = Math.min(2.8, Math.max(Math.min(whole, 0.35), factor * scale));
    x = px - ((px - x) * size) / scale;
    y = py - ((py - y) * size) / scale;
    scale = size;
    paint();
  }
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
      p.x = p.y = 0;
    }
    arrange(people, links, origin, path, width);
    labels(people, links);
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
    destroy() {
      observer.disconnect();
      pointers.clear();
      map.remove();
    },
  };
}
