// 只处理本次显示的人物和连线。尺寸由界面提供，布局不读取账本、页面或其他人物。
/** 功能名：标出同名人物。适用条件：只传入本次参与显示的人物卡，每人一张。
 * 子功能：统计规范化姓名，重名者沿用服务端编号，没有短号时展示完整编号。不适用条件：不改写原名，不以重名合并身份。 */
export function personCodes(people) {
  const counts = new Map();
  /** 功能名：比较界面上的姓名。适用条件：姓名为文本。子功能：统一宽窄与大小写，合并连续空白。不适用条件：不处理谐音与别名。 */
  const folded = (name) => name.normalize('NFKC').toLowerCase().trim().replace(/\s+/g, ' ');
  for (const p of people) {
    const key = folded(p.name);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const codes = new Map();
  for (const p of people) {
    if (counts.get(folded(p.name)) > 1) codes.set(p.id, p.code || p.id);
  }
  return codes;
}

export const COMPACT = 540;
const FIRST_RING = 8;

/** 功能名：选择窄屏首圈位置。适用条件：中心之外至多八张人物卡。子功能：按可用宽度和数量从上下两侧排列。不适用条件：不计算多圈坐标。 */
function narrowRows(count, width) {
  const side = Math.max(80, Math.min(106, (width - 160) / 2));
  /** 功能名：生成镜像位置。适用条件：给定横纵偏移。子功能：保留高度并反转横向。不适用条件：不调整其他卡片。 */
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
/** 功能名：安排人物位置。适用条件：已选定中心，关系引用当前人物对象。
 * 子功能：路径按行折返，其他情况按直连与相邻关系安排首圈，再向外扩展，写回坐标。不适用条件：位置不代表亲疏或可信度。 */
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
/** 功能名：放置关系名称。适用条件：人物已经定位，两端引用来自同一组。
 * 子功能：按无向端点对分组，小图在冲突较多时试第二种顺序，保留代价较低的结果。不适用条件：分组不改变关系方向。 */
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
  /** 功能名：计算一组关系两端间距。适用条件：组内两端相同。子功能：取首条关系的直线距离。不适用条件：不测路径长度。 */
  const distance = ([{ a, b }]) => Math.hypot(a.x - b.x, a.y - b.y);
  /** 功能名：判断是否直连中心。适用条件：已有端点深度。子功能：任一端深度为零时优先。不适用条件：不判断关系重要度。 */
  const hub = ([{ a, b }]) => Number(a.depth === 0 || b.depth === 0);
  /** 功能名：按跨度排序。适用条件：比较两组关系。子功能：跨度长的先摆放。不适用条件：不改变原件顺序。 */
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

/** 功能名：逐项安排关系标签。适用条件：已给出分组顺序和卡片半宽半高。
 * 子功能：沿端点连线分段试位，避开已放对象，按需采样曲线并计分。不适用条件：密集图只检查标签位置，不保证线条没有交叉。 */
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
/** 功能名：比较候选曲线的遮挡。适用条件：已有采样点、标签框、已用位置和当前最低代价。
 * 子功能：分别累计穿过人物、穿过标签及端口过近的代价，到达上限就停止。不适用条件：提前停止的结果不是完整计数。 */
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

/** 功能名：检查采样点落框。适用条件：提供采样点及卡片半尺寸。
 * 子功能：逐点比较带余量的矩形范围。不适用条件：不保证捕捉采样点之间的交叉。 */
function crosses(line, card) {
  const dx = card.w + 2,
    dy = card.h + 2;
  for (let i = 0; i < line.length; i++) {
    if (Math.abs(line[i][0] - card.x) < dx && Math.abs(line[i][1] - card.y) < dy) return true;
  }
  return false;
}
/** 功能名：检查两线端点间距。适用条件：两条线都有首尾点。子功能：任意两端相距小于九个布局单位就记为接近。不适用条件：不比较中段。 */
function closePorts(left, right) {
  return [left[0], left.at(-1)].some(([x, y]) =>
    [right[0], right.at(-1)].some(([u, v]) => Math.hypot(x - u, y - v) < 9),
  );
}
/** 功能名：沿二次曲线取点。适用条件：端点、控制点和正分段数已给定。子功能：等分参数并保留首尾。不适用条件：不保证等弧长。 */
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
/** 功能名：计算经过标签的连线。适用条件：两个不同人物和关系标签已定位。
 * 子功能：先估算曲线方向，再从卡片边缘出发重新求控制点。不适用条件：不负责绘制箭头。 */
export function curve({ a, b, x, y }) {
  /** 功能名：反求控制点。适用条件：标签与两端保持间距。子功能：用距离比分配曲线参数，使曲线经过标签中心。不适用条件：不处理端点重合。 */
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
  /** 功能名：选择连线端口。适用条件：已知卡片尺寸和控制点。子功能：沿主要方向放在边框外，避开角部。不适用条件：不移动人物卡。 */
  function port(p) {
    const inside = Math.abs(cx - p.x) <= p.w && Math.abs(cy - p.y) <= p.h;
    const dx = (inside ? x : cx) - p.x,
      dy = (inside ? y : cy) - p.y;
    const horizontal = Math.abs(dx) / (p.w + 5) > (1.6 * Math.abs(dy)) / (p.h + 5);
    const divisor = horizontal ? Math.abs(dx) / (p.w + 5) : Math.abs(dy) / (p.h + 5);
    /** 功能名：限制偏移。适用条件：给定非负半径。子功能：在对称区间内取值。不适用条件：不处理视口缩放。 */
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

/** 功能名：计算本轮布局。适用条件：传入图形副本、已量取的尺寸和中心对象。
 * 子功能：清除旧位置，依次写入人物与标签坐标。不适用条件：不访问页面和账本，不应传入需保持不变的原始对象。 */
export function positionContacts(people, links, origin, path, width) {
  for (const item of [...people, ...links]) item.x = item.y = 0;
  arrange(people, links, origin, path, width);
  labels(people, links);
}
