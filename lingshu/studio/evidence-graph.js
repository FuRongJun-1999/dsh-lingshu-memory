// 只排列工作台已经投影的关系。每组条件共用一个判断框，两套替代依据各用各的框。
const LIMIT = 180,
  gap = 108;

// 功能名：把已授权的记忆和共同依据排成关系画布。
// 适用条件：工作台已经给出可见记录和当前聚焦项。
// 子功能：分列放置原件与判断框，保留列宽，跨列线需要绕行时在上下留出通道。
// 不适用条件：不计算授权或证据效力，不把集合外的原件补进图里。
export function graph(records, rows, focus, whole, selected) {
  const near = new Map(records.map((r) => [r.id, new Set()]));
  const root = rows.get(focus);
  /** 功能名：给依据组编号。适用条件：已取得条目的各组条件。子功能：保留组内资料并记下原顺序。不适用条件：筛选时不重排编号。 */
  const numbered = (r) => r.paths.map((path, k) => ({ ...path, k }));
  const paths = numbered(root).filter((p) => selected === -1 || p.k === selected);
  /** 功能名：登记相邻条目。适用条件：两端都在候选表内。子功能：互相记入集合并去重。不适用条件：不据此判定依赖方向。 */
  function connect(id, dep) {
    if (!near.has(dep)) return;
    near.get(dep).add(id);
    near.get(id).add(dep);
  }
  for (const r of records) {
    for (const path of r.id === focus ? paths : r.paths) {
      for (const dep of path.refs) connect(r.id, dep);
    }
    for (const dep of r.objections) connect(r.id, dep);
  }
  const ids = new Set([focus]);
  for (const id of ids) for (const other of near.get(id)) ids.add(other);
  if (whole) for (const r of records) ids.add(r.id);
  const shown = new Set(Array.from(ids).slice(0, LIMIT)),
    points = new Map(),
    edges = [];
  let historyCount = 0;
  /** 功能名：初始化图上节点。适用条件：编号和节点类别已确定。
   * 子功能：设定尺寸、出入边及层次，附上节点资料。不适用条件：不自动连接其他节点。 */
  function add(id, kind, row, extra = {}) {
    const gate = kind === 'gate';
    points.set(id, {
      id,
      kind,
      row,
      w: gate ? 132 : 212,
      h: gate ? 68 : 94,
      from: [],
      to: [],
      rank: 0,
      ...extra,
    });
  }
  for (const id of shown) add(id, 'note', rows.get(id));
  /** 功能名：连接来源和目标。适用条件：目标节点已建立。
   * 子功能：按容量加入可回查的历史节点，合并同类缺口并记录有向边。不适用条件：不把缺失来源补作证据。 */
  function link(src, dst, type) {
    if (!points.has(src)) {
      const ref = rows.get(src);
      if (ref && ref.state !== 'live' && shown.size + historyCount < LIMIT) {
        // 获准回查的旧版只作终点，不展开旧依据，也不自动换成新版。
        add(src, 'history', ref);
        historyCount++;
      } else {
        const why = ref ? '超出显示上限' : type === 'against' ? '反证不可见' : '依据不可见';
        src = '?' + dst + '|' + why;
        if (points.has(src)) {
          points.get(src).count++;
          return;
        }
        add(src, 'gap', null, { why, count: 1 });
      }
    }
    const a = points.get(src),
      b = points.get(dst);
    a.to.push(b);
    b.from.push(a);
    edges.push({ a, b, type });
  }
  for (const id of shown) {
    const row = rows.get(id);
    for (const p of id === focus ? paths : numbered(row)) {
      const key = '@' + id + '|' + p.k;
      // 归档可以保留支持关系，同时限制自动调阅。
      const restricted = p.state === 'clear' && !p.readable;
      const type = restricted ? 'restricted' : p.state;
      add(key, 'gate', row, { path: p, restricted });
      for (const ref of p.refs) link(ref, key, type);
      link(key, id, type);
    }
    for (const objection of row.objections) link(objection, id, 'against');
  }
  // 按可见依据的最长路径分层，遇到环保留回边。
  const queue = [];
  for (const p of points.values()) {
    p.left = p.from.length;
    if (!p.left) queue.push(p);
  }
  for (const a of queue) {
    for (const b of a.to) {
      b.rank = Math.max(b.rank, a.rank + 1);
      if (!--b.left) queue.push(b);
    }
  }
  for (const p of points.values()) if (p.left && p.kind === 'gate') p.rank = Math.max(1, p.rank);
  const cols = new Map(),
    isolated = [];
  for (const p of points.values()) {
    if (!p.from.length && !p.to.length && p.id !== focus) {
      isolated.push(p);
      continue;
    }
    if (!cols.has(p.rank)) cols.set(p.rank, []);
    cols.get(p.rank).push(p);
  }
  const columns = [];
  const inset = edges.some(({ a, b }) => b.rank > a.rank + 1) ? 20 : 0;
  let w = 0,
    height = 0;
  for (const col of cols.values()) height = Math.max(height, col.length * 132 - 38);
  for (const [, col] of [...cols].sort(([a], [b]) => a - b)) {
    const width = Math.max(...col.map((p) => p.w));
    /** 功能名：估计同列先后。适用条件：节点已连到后继。子功能：按后继依据组序号求均值，无后继取零。不适用条件：不衡量材料权重。 */
    const mean = (p) => (p.to.length ? p.to.reduce((s, e) => s + (e.path?.k ?? 0), 0) / p.to.length : 0);
    col.sort((a, b) => mean(a) - mean(b));
    col.forEach((p, n) => {
      p.column = columns.length;
      p.x = w + (width - p.w) / 2;
      p.y = inset + height / 2 + ((n + 0.5) / col.length - 0.5) * (height + 38) - p.h / 2;
    });
    columns.push({ left: w, right: w + width, cards: col });
    w += width + gap;
  }
  height += inset * 2;
  w -= gap;
  if (isolated.length) {
    const perLine = Math.max(3, Math.round((w + 32) / 244));
    const off = height + 80;
    isolated.forEach((p, k) => {
      p.x = (k % perLine) * 244;
      p.y = off + Math.floor(k / perLine) * 122;
    });
    w = Math.max(w, Math.min(perLine, isolated.length) * 244 - 32);
    height = isolated.at(-1).y + 94;
  }
  // 即使多个目标共用一份依据，也只保留一个焦点和一条当前选中的路线。
  return { root, paths, shown, points, edges, columns, w, height, historyCount, omitted: ids.size - shown.size };
}

/** 功能名：判断试算是否打断一组依据。适用条件：节点代表原先畅通的条件组。
 * 子功能：检查其中是否有来源在试算中失据。不适用条件：不裁定其他替代组。 */
export function disrupted(p, lost) {
  return p.kind === 'gate' && p.path.state === 'clear' && p.path.refs.some((k) => lost.has(k));
}

// 功能名：让跨列的正向连线避开沿途的卡片。
// 适用条件：连线从左向右，至少跨过一个中间列，上下各有 20 像素空白。
// 子功能：合并中间卡片占用的高度，在最近的空隙直行，最多在首尾各转一次弯。
// 不适用条件：不改动节点位置和端点，不解决回边或不同连线之间的交叉。
export function acrossColumns(columns, a, b) {
  const startY = a.y + a.h / 2;
  const endY = b.y + b.h / 2;
  const obstacles = columns
    .slice(a.column + 1, b.column)
    .flatMap((col) => col.cards)
    .sort((p, q) => p.y - q.y);
  // 合并各列卡片占用的高度区间，只需要找到包含起点高度的那一段。
  let top = -Infinity,
    bottom = -Infinity;
  for (const card of obstacles) {
    const entry = card.y - 14;
    if (entry >= bottom) {
      if (entry >= startY) break;
      top = entry;
    }
    bottom = Math.max(bottom, card.y + card.h + 14);
  }
  const lane = bottom <= startY ? startY : startY - top < bottom - startY ? top : bottom;
  let path = `M${a.x + a.w} ${startY}`;
  if (lane !== startY) {
    const x = columns[a.column].right;
    const next = columns[a.column + 1].left;
    const mid = (x + next) / 2;
    path += ` H${x} C${mid} ${startY} ${mid} ${lane} ${next} ${lane}`;
  }
  const x = columns[b.column - 1].right;
  const left = columns[b.column].left;
  const mid = (x + left) / 2;
  return path + ` H${x} C${mid} ${lane} ${mid} ${endY} ${left - 8} ${endY} H${b.x - 4}`;
}
