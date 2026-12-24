import { icon as i, esc as h } from './icons.js';
import { ui } from './locale.js';

const outcomes = {
  miss: '没有命中',
  review: '需要核对',
  limited: '检索受限',
  ambiguous: '需要消歧',
  found: '找到原件',
  solved: '已用上',
  unsolved: '没解决',
};
const signals = {
  exact: '题名命中',
  open: '打开原件',
  mention: '主动提及',
  associate: '产生联想',
  used: '这次用上了',
  wrong: '关联不对',
};
const modes = { exact: '精确', related: '关联', broad: '放宽' };
const sorts = { all: '全部可见', verified: '只看可用', attention: '按关注排序' };
const layers = { hot: '热', warm: '温', cool: '冷' };
const warnings = {
  heat_changed: '使用记录已变化，请刷新后再操作。',
  heat_data: '使用记录无法核对，已停用热度排序。基础搜索仍可使用。',
  heat_off: '记录已暂停，刷新后可查看当前状态。',
  heat_ticket: '这次搜索的反馈已过期，请重新搜索。',
  heat_limit: '已达到记录上限，请重新搜索或清理历史。',
  heat_target: '该原件不在本次可反馈的结果中。',
  heat_query: '此查询无法保存，请缩短查询词或精简筛选。',
};
/** 功能名：显示使用时间。适用条件：时间已按页面时区格式化。子功能：取出月日和时分。不适用条件：不推断年份或跨日间隔。 */
const stamp = (at) => at.slice(5, 10).replace('-', '.') + ' ' + at.slice(11, 16);
/** 功能名：计算显示百分数。适用条件：已知比例。子功能：换算为百分数并取整。不适用条件：不作为实际排序分。 */
const percent = (x) => Math.round(100 * x);
/** 功能名：说明使用记录不可用的原因。适用条件：收到请求错误。
 * 子功能：依次选取已知说明、错误提示或通用提示。不适用条件：不把错误记成搜索失败。 */
const warn = (err) => warnings[err.code] || err.message || '使用记录暂不可用。';

// 功能名：展示一次使用对当前原始顺序的影响。
// 适用条件：原件位于已授权结果中并实际参与调序。
// 子功能：标明调整前后的名次、加权方向和解释。
// 不适用条件：不把使用频率说成可信度。
export function rankTag(info) {
  if (!info) return '';
  const up = info.factor >= 1;
  const hint = `${up ? '使用热度' : '同条件错配反馈'} · 排序权重 ×${info.factor.toFixed(3)}，事实依据不变`;
  const label =
    info.before === info.after
      ? up
        ? '有使用记录'
        : '同条件降权'
      : `${info.before} → ${info.after} 位`;
  return `<span class="usage-place ${up ? '' : 'down'}" title="${hint}">${i('heat', 14)}${label}</span>`;
}

// 功能名：把主动提交与重绘分开。
// 适用条件：工作台已启用记录并搜索当前时点的非空词语。
// 子功能：保持筛选与预算，记录端口不可用时退回同条件基础搜索。
// 不适用条件：不在版本失效或授权变化时沿用旧结果。
export async function findWithHeat(request, plain, query, token, warm) {
  try {
    return await request({ action: 'search', query, token, warm });
  } catch (error) {
    if (['paused', 'stale_settings', 'stale_snapshot'].includes(error.code)) throw error;
    const result = await plain();
    return { ...result, heatError: warn(error) };
  }
}

// 功能名：在搜索页显示记录状态和对照开关。
// 适用条件：使用今天的资料且没有开启历史检索。
// 子功能：区分记录、调序与人工反馈，提供不叠加热度的对照。
// 不适用条件：不接管人工关注排序。
export function searchTools(status, result, warm, order, phrase) {
  const link = `<button class="jump" data-action="view" data-id="heat">${i('heat', 16)}常用与最近</button>`;
  if (result.heatError)
    return `<div class="usage-controls" role="status">${link}<span>${h(result.heatError)} 本次按原顺序显示。</span></div>`;
  if (!status?.enabled || !phrase)
    return `<div class="usage-controls">${link}<span>${status?.enabled ? '提交搜索后记入历史' : '使用记录未开启'}</span></div>`;
  const badge = result.ticket ? '已记入最近搜索' : '仅重查，未新增历史';
  const canMark = result.ticket && !['limited', 'ambiguous', 'miss'].includes(result.outcome);
  return `<div class="usage-controls">${link}<span>${badge}</span>
    ${
      order === 'attention'
        ? '<span>保留关注顺序</span>'
        : `<div class="toggle" id="usage-sort">
      <button aria-pressed="${warm}" data-warm="true">结合热度</button>
      <button aria-pressed="${!warm}" data-warm="false">原始顺序</button></div>`
    }
    ${!result.ticket ? '<button class="btn" id="usage-log">记下这次搜索</button>' : ''}
    ${canMark ? '<button class="btn" id="usage-missing">这次没解决</button>' : ''}
    <span role="status" id="usage-response"></span></div>`;
}

// 功能名：绑定搜索的对照和未解决反馈。
// 适用条件：搜索页已经完成一次实际检索。
// 子功能：手动切换排序、将未解决标到本次搜索，保存失败可重试。
// 不适用条件：没有有效回执时不接受反馈。
export function bindSearch(main, result, request, toggle) {
  const compare = main.querySelector('#usage-sort');
  if (compare)
    compare.onclick = (ev) => {
      const button = ev.target.closest('button[data-warm]');
      if (button && button.getAttribute('aria-pressed') === 'false')
        toggle(button.dataset.warm === 'true');
    };
  const record = main.querySelector('#usage-log');
  if (record) record.onclick = () => toggle(undefined, true);
  const miss = main.querySelector('#usage-missing');
  const msg = main.querySelector('#usage-response');
  if (miss)
    miss.onclick = async () => {
      miss.disabled = true;
      try {
        await request({ action: 'unresolved', ticket: result.ticket });
        msg.textContent = '已记下，重复未解决时列入缺口。';
      } catch (error) {
        miss.disabled = false;
        msg.textContent = warn(error);
      }
    };
}

// 功能名：在已经读到的原件旁登记使用。
// 适用条件：当前原件可读，持有人已同意记录。
// 子功能：从结果首次打开计一次，明确用上或错配可以覆盖，其他入口只记主动提及和联想。
// 不适用条件：不因浏览列表、返回上一条或查看历史自动升温。
export function mountSignals(host, request, id, ticket, opened, refresh) {
  const kinds = ticket ? ['used', 'wrong', 'mention', 'associate'] : ['mention', 'associate'];
  host.innerHTML = `<div class="usage-feedback">${kinds.map((k) => `<button class="btn" data-usage="${k}">${k === 'mention' ? '提到这条' : k === 'associate' ? '由此联想' : signals[k]}</button>`).join('')}</div>
     <small role="status">只调整使用热度，证据和重要度保持原样。</small>`;
  const msg = host.querySelector('small');
  const controls = Array.from(host.querySelectorAll('[data-usage]'));
  let busy = false;
  /** 功能名：记录本次使用反馈。适用条件：有原件编号并可选择搜索回执。
   * 子功能：有回执时关联该次检索，否则登记独立触达，等待时禁用按钮并呈现实际保留的信号。不适用条件：不修改原文和重要度。 */
  const send = async (kind) => {
    if (busy) return;
    busy = true;
    controls.forEach((el) => (el.disabled = true));
    try {
      const result = await request(
        ticket
          ? { action: 'feedback', target: id, ticket, kind }
          : { action: 'touch', target: id, token: crypto.randomUUID(), kind },
      );
      refresh();
      const kept = result.kept || kind;
      msg.textContent =
        kept === 'wrong'
          ? '已记下错配，仅对相同查询条件降权。'
          : kept === 'open'
            ? '已记下打开原件。可标明是否真的用上。'
            : `已记下「${signals[kept]}」，原件内容未变。`;
      controls.forEach((el) => el.setAttribute('aria-pressed', String(el.dataset.usage === kept)));
    } catch (error) {
      msg.textContent = warn(error);
    } finally {
      busy = false;
      controls.forEach((el) => (el.disabled = false));
    }
  };
  controls.forEach((el) => (el.onclick = () => send(el.dataset.usage)));
  if (ticket && opened) send('open');
}

// 功能名：并列显示已发生的使用和不再使用的预估。
// 适用条件：当前原件至少有一次正向使用。
// 子功能：左图是七天实际次数，右图用同一组取样日绘出热度衰减，并给出文本读数。
// 不适用条件：不把预测画成已经发生的事实，不推断未来会被谁查询。
function charts(r, days) {
  const max = Math.max(...r.counts, 1);
  const counts = r.counts.join('、');
  const future = days
    .map((d, j) => `${d ? '第' + d + '天' : '现在'} ${percent(r.forecast[j])}%`)
    .join('，');
  const points = r.forecast.map((v, j) => [5 + (122 * days[j]) / 30, 37 - 34 * v]);
  return `<div class="usage-charts">
    <figure><figcaption>近七天 <b>${r.counts.reduce((a, b) => a + b, 0)} 次</b></figcaption>
      <svg viewBox="0 0 132 40" role="img" aria-label="六天前至今天，去重次数 ${counts}"><title>${counts}</title>
      ${r.counts
        .map(
          (v, j) => `<rect x="${4 + 18 * j}" width="12" y="3" height="34" rx="3" fill="#e8eee9"/>
        ${v ? `<rect x="${4 + 18 * j}" width="12" y="${37 - (34 * v) / max}" height="${(34 * v) / max}" rx="3" fill="#247862"><title>${j === 6 ? '今天' : 6 - j + ' 天前'} · ${v} 次</title></rect>` : ''}`,
        )
        .join('')}</svg>
      <small><span>六天前</span>今天</small></figure>
    <figure><figcaption>不再使用 <b>${percent(r.forecast.at(-1))}%</b></figcaption>
      <svg viewBox="0 0 132 40" role="img" aria-label="预估热度，${future}"><title>${future}</title>
      <path d="M5 37H127" stroke="#d7e1dd"/><polyline fill="none" stroke="#846128" stroke-width="1.8" stroke-dasharray="4 3" points="${points.map((p) => p.join(',')).join(' ')}"/>
      ${points.map(([x, y], j) => `<circle cx="${x}" cy="${y}" r="2.5" fill="#966a2c"><title>${days[j]} 天 · ${percent(r.forecast[j])}%</title></circle>`).join('')}</svg>
      <small><span>现在</span>30 天后</small></figure></div>`;
}

// 功能名：区分同词但条件不同的历史搜索。
// 适用条件：原始筛选已经按目录约定核对。
// 子功能：逐项显示包含、排除和联合条件，不额外读取原件。
// 不适用条件：没有当前名称解释的编号保留原值，不能据此推断目标仍然有效。
function describeFilters(filters) {
  const labels = {
    kind: ui.labels,
    part: { diary: '日记', library: '图书馆', contacts: '联系人' },
    role: ui.marks,
    status: ui.catalog,
    filed: ui.catalog,
    origin: ui.origins,
  };
  return ['include', 'exclude']
    .flatMap((side) =>
      Object.entries(filters[side]).map(([field, values]) => {
        const table = labels[field];
        const text = values.map((v) => (table && Object.hasOwn(table, v) ? table[v] : v));
        const join = side === 'include' && filters.all.includes(field) ? ' 且 ' : ' 或 ';
        return `${side === 'exclude' ? '排除' : ''}${ui.catalog[field] || field} ${text.join(join)}`;
      }),
    )
    .join(' · ');
}

// 功能名：列出条件一致的搜索和反馈。
// 适用条件：当前持有人已打开常用或最近搜索。
// 子功能：按模式、筛选、日期、条数和字节预算说明重查范围。
// 不适用条件：不从历史中取出旧答案或旧原文。
function entry(r, tab, enabled) {
  const q = r.query,
    f = q.filters;
  const conditions = describeFilters(f);
  const detail = [
    modes[q.mode],
    sorts[q.order],
    conditions,
    f.since || f.through ? `${f.since || '不限'} 至 ${f.through || '不限'}` : '',
  ]
    .filter(Boolean)
    .join(' · ');
  const status =
    tab === 'gaps' ? `${r.count} 次未解` : tab === 'frequent' ? `${r.count} 次` : outcomes[r.result];
  const title = `${detail}，每部件 ${q.limit} 条，${q.bytes} 字节。${enabled ? '重新查询并记一次搜索' : '暂停期间只重查'}`;
  return `<li class="usage-entry" data-row="${h(r.id)}">
    <button class="usage-run" data-replay="${h(r.id)}" title="${h(title)}" aria-label="重新搜索 ${h(q.phrase)}">
     ${i(tab === 'frequent' ? 'search' : tab === 'gaps' ? 'target' : 'clock', 18)}
     <span><strong>${h(q.phrase)}</strong><small>${h(stamp(r.at))} · ${h(detail)}</small></span>
     <b class="${tab === 'gaps' ? 'need' : ''}">${h(status)}</b>${i('arrow', 16)}</button>
    ${tab === 'recent' ? `<button class="usage-forget" data-drop="${h(r.id)}" title="移除本次搜索及其反馈" aria-label="移除本次搜索 ${h(q.phrase)}">${i('close', 15)}</button>` : ''}
    </li>`;
}

// 功能名：显示热层原件和调序原因。
// 适用条件：原件目前仍能在这个工作台读到。
// 子功能：给出独立等级、最近一次使用、去重次数、当前热度及不再使用时的变化。
// 不适用条件：不把热度当正确率或可信度。
function activeCard(r, c, days, expanded) {
  return `<li class="usage-memory" data-memory="${h(r.id)}">
    <div class="usage-memhead"><span class="usage-layer ${r.layer}">${layers[r.layer]}</span>
      <button class="usage-title" data-action="detail" data-id="${h(r.id)}">${h(c.caption(r.id))}</button>
      <b aria-label="热度 ${percent(r.level)}%">${percent(r.level)}%</b></div>
    <progress value="${r.level}" max="1" aria-label="当前热度"></progress>
    <small>${h(stamp(r.at))} · ${signals[r.kind]} · 共 ${r.uses} 次</small>
    <details ${expanded ? 'open' : ''}><summary>使用与冷却</summary>
      ${charts(r, days)}
      <p>事项内重要度 · ${({ critical: '关键', high: '高', useful: '值得复用', routine: '普通', unknown: '待估' })[r.grade] ?? '待估'}。冷却不会改变等级。</p>
      <button class="jump" data-impact="${h(r.id)}">试算遗忘影响</button>
      <div class="usage-impact" role="status"></div>
      <details class="usage-reset"><summary>重置这条热度</summary>
        <p>移除当前部件组合下这条原件可见的使用和错配反馈。搜索词、原件和其他记忆都保留。</p>
        <button class="btn" data-reset="${h(r.id)}">确认重置</button>
      </details>
    </details></li>`;
}

// 功能名：让持有人在本机管理常用搜索与活跃记忆。
// 适用条件：工作台当前视图，打开时重查范围，提交时核对开关版本。
// 子功能：按需开启、回放检索条件、检查反复未解的问题、暂停或清空。
// 不适用条件：不改写原件和手工保存的检索，不在离开页面后绘制旧结果。
export async function mountHeat(c) {
  const { main, heading, active, request, state } = c;
  main.innerHTML =
    '<section class="paper recall-review" role="status">正在核对可用的搜索记录…</section>';
  const info = await request({ action: 'inspect' });
  if (!active()) return;
  c.sync(info);
  const tabs = { recent: '最近', frequent: '常用', gaps: '缺口' };
  const empty = {
    recent: '还没有搜索记录。',
    frequent: '相同词和筛选查过两次后，就会出现在这里。',
    gaps: '当前没有反复未命中或标记为没解决的搜索。',
  };
  const tip = {
    recent: '选择搜索词，按原筛选和预算重查。只使用当前能读的原件。',
    frequent: '同词、同筛选累计至少两次。按次数显示前 12 项，用最近一次的条件重查。',
    gaps: '重复未命中或明确没解决，才列在这里，最多显示 24 项。标记“这次用上了”后重新计数。',
  };
  const enabled = info.enabled;
  const storage = info.persistent
    ? '本机明文保存搜索词、筛选条件和使用记录。'
    : '仅本次进程，关闭工作台服务后消失。';
  const label = enabled ? '记录中' : info.recent.length || info.active.length ? '已暂停' : '未开启';
  const toggle = enabled ? '暂停记录' : '开启记录';
  const intro = enabled
    ? '提交才记一次。只看列表不升温。'
    : '开启后可以重查常用问题，常用原件会在相近结果中靠前。';
  main.innerHTML =
    heading('常用与最近', '回到上次的问题，看看哪些记忆真正派上了用场。') +
    `<div class="usage-board">
      <section class="usage-console ${enabled ? 'on' : ''}">
        <div class="usage-summary"><span class="usage-emblem">${i('heat', 25)}</span>
         <div><h2>${label}</h2><p>${intro} ${storage}</p></div></div>
        <div class="usage-actions"><button class="btn primary" id="usage-toggle">${toggle}</button>
          <button class="btn" id="usage-clear">清空记录</button></div>
        <div class="usage-confirm" hidden><p>清空本库所有部件的搜索与使用记录，并关闭记录。原件、笔记和手工保存的检索都会保留。</p>
          <button class="btn" id="usage-cancel">取消</button><button class="btn" id="usage-confirm">确认清空</button></div>
        <div class="usage-message" role="status"></div></section>
      <div class="usage-grid">
        <section class="paper usage-history"><div class="usage-tabs"></div>
          <p class="usage-tip"></p><div class="usage-list"></div></section>
        <section class="paper usage-active"><h2>${i('heat', 19)} 活跃记忆</h2>
          <p class="usage-tip">${enabled ? '按热度显示前 60 条，点标题回到原件。' : '暂停时不调序，已有使用会自然冷却。'}</p>
          ${
            info.active.length
              ? `<ul>${info.active.map((r, j) => activeCard(r, c, info.days, j === 0)).join('')}</ul>`
              : `<div class="usage-blank">${i('heat', 32)}<b>还没有活跃的记忆</b>
              <p>打开搜索结果中的原件，标记“这次用上了”，这里会显示使用和冷却的变化。</p></div>`
          }</section>
      </div>
      <details class="usage-guide"><summary>怎么算热度，记录留多久？</summary>
        <p>搜索时保留原词与筛选，不保存搜索结果正文。最多保留 256 次搜索或直接标注。满 90 天退出显示和排序，下次写入清理。</p>
        <p>准确命中唯一题名只算微弱提及。打开、提及、用上的权重逐级增加。联想有上限，关联不对只影响同词同筛选。同一条在每个十分钟时段只计最强正向使用。</p>
        <p>热度按半小时、三天、三十天三种尺度衰减。重要度单独评估，不改变冷却速度。热度只调整相近候选顺序。没有明确标为错配的结果最多后退一位。热度不提高可信度，也不恢复已撤回版本。</p>
        <p>暂停后保留记录、停止新增和加权。切换部件后只看同一组合的历史。清空会移除所有组合的记录，不能擦除外部备份。</p>
      </details></div>`;
  /** 功能名：查找使用记录控件。适用条件：页面主体已建立。子功能：在当前区域匹配选择器。不适用条件：不查询其他页面。 */
  const q = (selector) => main.querySelector(selector);
  const prompt = q('.usage-confirm'),
    msg = q('.usage-message');
  /** 功能名：维护使用记录。适用条件：页面仍有效且没有在途维护操作。
   * 子功能：按本轮版本提交，成功后同步与重绘，清空时重置选项。不适用条件：不将迟到结果画在新页面。 */
  const update = async (action, extra = {}) => {
    if (!active() || state.busy) return;
    state.busy = true;
    try {
      const result = await request({ action, epoch: info.epoch, ...extra });
      if (!active()) return;
      c.sync(result);
      if (action === 'clear') {
        state.tab = 'recent';
        c.reset();
      }
      c.notice(
        {
          clear: '已清空并关闭记录',
          enable: '已开启使用记录',
          pause: '已暂停记录与调序',
          drop: '已移除本次搜索和反馈',
          reset: '已重置这条热度，搜索词和原件已保留',
        }[action],
      );
      c.redraw();
    } catch (error) {
      if (active()) msg.textContent = warn(error);
    } finally {
      state.busy = false;
    }
  };
  q('#usage-toggle').onclick = () => update(enabled ? 'pause' : 'enable');
  q('#usage-clear').onclick = () => {
    prompt.hidden = false;
    q('#usage-cancel').focus();
  };
  q('#usage-cancel').onclick = () => {
    prompt.hidden = true;
    q('#usage-clear').focus();
  };
  q('#usage-confirm').onclick = () => update('clear');
  q('.usage-active')
    .querySelectorAll('[data-reset]')
    .forEach((button) => {
      button.onclick = () => update('reset', { target: button.dataset.reset });
    });
  q('.usage-active')
    .querySelectorAll('[data-impact]')
    .forEach(
      (button) =>
        (button.onclick = async () => {
          const host = button.nextElementSibling;
          if (host.childElementCount) {
            host.hidden = !host.hidden;
            button.textContent = host.hidden ? '试算遗忘影响' : '收起试算';
            return;
          }
          button.disabled = true;
          try {
            const report = await c.omit(button.dataset.impact);
            if (!active()) return;
            host.innerHTML = `<p>假设拿掉这条记录，哪些结论会失去依据？仅作试算，原件不变。</p>${c.impacts({ ...report.impact, lost: report.impact.lost.filter((id) => id !== button.dataset.impact) })}`;
            button.textContent = '收起试算';
          } catch (error) {
            host.textContent = warn(error);
          } finally {
            button.disabled = false;
          }
        }),
    );
  /** 功能名：绘制使用记录分栏。适用条件：取得各栏可见条目。
   * 子功能：展示当前栏和数量，提供切换、移除与重搜入口。不适用条件：不因浏览记录自动重搜。 */
  const draw = () => {
    const tab = state.tab || 'recent',
      rows = info[tab];
    q('.usage-tabs').innerHTML = Object.entries(tabs)
      .map(
        ([k, name]) =>
          `<button data-usage-tab="${k}" aria-pressed="${k === tab}">${name}<span>${info[k].length}</span></button>`,
      )
      .join('');
    q('.usage-tip').textContent = tip[tab];
    const trial = c.demo && enabled && tab === 'recent' && !rows.length;
    q('.usage-list').innerHTML = rows.length
      ? `<ul>${rows.map((r) => entry(r, tab, enabled)).join('')}</ul>`
      : `<div class="usage-blank">${i('search', 32)}<b>${empty[tab]}</b>
        ${
          trial
            ? `<p>试着搜“资料”，打开第二条并标为用上，再看它的名次。</p><button class="btn" id="usage-trial">试搜“资料”</button>`
            : `<p>${enabled ? '可以在顶部输入搜索词。' : '开启后，从顶部提交一次搜索。'}</p>`
        }</div>`;
    q('.usage-tabs')
      .querySelectorAll('button')
      .forEach(
        (el) =>
          (el.onclick = () => {
            state.tab = el.dataset.usageTab;
            draw();
            q('.usage-tabs [aria-pressed="true"]').focus({ preventScroll: true });
          }),
      );
    q('.usage-list').onclick = (ev) => {
      const button = ev.target.closest('button');
      if (!button || !active() || state.busy) return;
      if (button.id === 'usage-trial')
        return c.replay({
          phrase: '资料',
          filters: {},
          mode: 'related',
          order: 'all',
          limit: 50,
          bytes: 262144,
        });
      if (button.dataset.drop) return update('drop', { id: button.dataset.drop });
      const row = rows.find((r) => r.id === button.dataset.replay);
      if (row) c.replay(row.query);
    };
  };
  draw();
}
