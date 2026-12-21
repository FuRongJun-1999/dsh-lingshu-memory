import { personLabel } from './person-labels.js';
import { esc as h, icon } from './icons.js';
import { editor, peopleOptions } from './network-editor.js';
import { mountLifeTree } from './life-tree.js';
import { lifeEditor } from './life-editor.js';

/** 功能名：生成经历操作按钮。适用条件：动作名和图标由页面定义。子功能：转义标签与参数并设置委派动作。不适用条件：不提交表单。 */
const button = (action, text, glyph = '', cls = '', value = '') =>
  `<button type="button" class="btn ${cls}" data-bio="${action}" data-value="${h(value)}">${glyph ? icon(glyph, 16) : ''}${h(text)}</button>`;
/** 功能名：生成筛选列表。适用条件：有一组可见选项和原选择。
 * 子功能：以位置作值，按文字还原选择并提供空项。不适用条件：位置不用于跨次查询标识人物。 */
const options = (values, empty, value) =>
  `<option value="">${empty}</option>` +
  values
    .map((v, k) => `<option value="${k}" ${v === value ? 'selected' : ''}>${h(v)}</option>`)
    .join('');
/** 功能名：格式化日期。适用条件：传入按年、月、日排列的日期。子功能：将短横线换成点号。不适用条件：不转换时区。 */
const dateLabel = (day) => day.replaceAll('-', '.');
const labels = { stated: '陈述记录', observed: '直接观察', inferred: '待核推断' };
const zone = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hourCycle: 'h23',
});

// A detail panel can be open on any shelf. Only fetch the reverse index on demand.
/** 功能名：从原文查找人物。适用条件：原文详情提供读取和跳转回调。
 * 子功能：展示关联人物，在允许时提供新标注入口。不适用条件：不从姓名猜测归属。 */
export async function backlinks(host, { read, source, openLife, writable, fail, active }) {
  const box = host.querySelector('div');
  const content = document.createElement('div');
  content.className = 'bio-back';
  box.replaceChildren(content);
  /** 功能名：判断反查区域仍可用。适用条件：等待原文对应的人物列表。子功能：核对外层页面和区域节点。不适用条件：不确认账本未改变。 */
  const live = () => active() && content.isConnected;
  /** 功能名：读取关联人物一页。适用条件：原件仍在当前范围。
   * 子功能：查询十六人以内，人数改变时重回首页，按资格展示标注入口。不适用条件：不可关联的原文不进入编辑。 */
  async function next(offset = 0, previous = null, changed = false) {
    try {
      const result = await read({ action: 'life_people', source, offset, limit: 16 });
      if (!live()) return;
      if (offset && result.total !== previous) return next(0, null, true);
      content.replaceChildren();
      if (changed) content.textContent = '关联已变化，已回到第一页。';
      if (!offset) {
        if (!result.total) content.textContent = '还没有人物关联这条记录。';
        if (writable && result.assignable) {
          const add = document.createElement('button');
          add.type = 'button';
          add.className = 'btn';
          add.textContent = '为这篇原文标注人物';
          add.onclick = () => openLife(undefined, source, false, true);
          content.append(add);
        }
      }
      for (const item of result.people) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'bio-switch';
        b.innerHTML = `${icon('life', 16)}<span><bdi>${h(personLabel(item.person))}</bdi><small>${h(item.topic)} · ${h(item.roles.slice(0, 3).join('、'))}${item.role_count > 3 ? ' 等 ' + item.role_count + ' 种' : ''}</small></span>${icon('right', 15)}`;
        b.onclick = () => openLife(item.person.id, source, !result.assignable);
        content.append(b);
      }
      /** 功能名：添加翻页操作。适用条件：还有相邻的人物页。子功能：点击后显示等待状态并带上原总数重查。不适用条件：不缓存其他页的内容。 */
      const turn = (label, step) => {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn subtle';
        b.textContent = label;
        b.onclick = () => {
          content.textContent = '正在核对人物…';
          next(offset + step, result.total);
        };
        content.append(b);
      };
      if (offset) turn('上一页人物', -result.limit);
      if (result.more) turn('下一页人物', result.limit);
    } catch (e) {
      if (!live()) return;
      if (e.code === 'missing_reference') content.textContent = '这条记录目前不能归入人物经历。';
      else fail(e);
    }
  }
  await next();
}

/** 功能名：挂载人物经历树。适用条件：取得工作台上下文及人物选择。
 * 子功能：协调名录、时间、分组、详情和编辑，退出时清理计时和监听。不适用条件：不从共同经历推导社交关系。 */
export function mountLife(ctx) {
  const {
    main,
    data,
    selection: state,
    heading,
    read,
    panel,
    past,
    reload,
    fail,
    notice,
    dismiss,
  } = ctx;
  /** 功能名：查找经历页元素。适用条件：已提供主容器。子功能：在主容器中定位首个匹配节点。不适用条件：不查询外层窗口。 */
  const q = (s) => main.querySelector(s);
  const controller = new AbortController(),
    { signal } = controller;
  /** 功能名：检查经历页是否退出。适用条件：异步查询返回。子功能：核对取消信号。不适用条件：不复核原件状态。 */
  const active = () => !signal.aborted;
  /** 功能名：核对部件能力。适用条件：已知部件名称和可选类型。
   * 子功能：检查当前配置中部件是否启用并提供指定类型。不适用条件：不决定单条记录是否可读。 */
  const enabled = (id, kind) =>
    data.plugins.some((p) => p.id === id && p.enabled && (!kind || p.kinds.includes(kind)));
  const diary = enabled('diary', 'event');
  const canLoad =
    data.demo &&
    !past &&
    diary &&
    enabled('library', 'hypothesis') &&
    enabled('contacts', 'promise') &&
    data.examples.includes('life_example');
  /** 功能名：筛选编辑按钮。适用条件：当前或回看模式已知。子功能：回看时隐藏写入操作。不适用条件：不代替服务端拒绝。 */
  const write = (html) => (past ? '' : html);
  /** 功能名：生成书坊示例入口。适用条件：已核对示例空间和所需部件。子功能：符合条件时返回载入按钮。不适用条件：不自动写入。 */
  const example = () => (canLoad ? button('example', '载入书坊示例', 'spark') : '');
  let people = [],
    cards,
    matters = [],
    edit,
    forms,
    result,
    tree,
    timer,
    draft,
    selectionTicket = 0,
    serial = 0,
    saving = false;
  /** 功能名：读取页面中的经历结果。适用条件：编辑器需要当前类型等资料。子功能：返回最近一次完成的查询结果。不适用条件：不保证已有结果。 */
  const current = () => result;
  /** 功能名：定位所选经历。适用条件：已指定原文编号。子功能：在本页查找对应行。不适用条件：不从同名标题补选。 */
  const selected = () => result?.rows.find((r) => r.source === state.source);
  state.group ||= 'day';
  state.order ||= 'desc';
  state.offset ??= 0;
  /** 功能名：重设经历筛选。适用条件：切换人物或接到保存回执。
   * 子功能：清空筛选草稿和日期范围，重置页码及定位来源。不适用条件：不清空资料。 */
  const reset = (source, inference = false) => {
    draft = undefined;
    Object.assign(state, {
      since: '',
      through: '',
      topic: '',
      matter: '',
      offset: 0,
      source,
      inference,
    });
  };
  /** 功能名：保存经历或载入示例。适用条件：当前页可用且没有提交进行中。
   * 子功能：转交原表单已编号的请求或载入示例，按回执定位人物并刷新。不适用条件：回看和重复点击不另行写入。 */
  async function save(input, after = () => {}) {
    if (!active() || past || saving) return;
    saving = true;
    try {
      const receipt = input
        ? await ctx.ask(input)
        : await ctx.example();
      if (!active()) return;
      if (!input || (input.action === 'save_person' && !input.previous)) {
        const target = state.annotate ? state.source : undefined;
        reset(target);
        state.start = receipt.ids[0];
      }
      after(receipt);
      dismiss();
      await reload();
      notice(data.demo ? '示例已更新 · 仅本次运行保留' : '已保存到本地资料库');
    } finally {
      saving = false;
    }
  }
  /** 功能名：切换经历人物。适用条件：选定新人物和可选原件。
   * 子功能：销毁旧树，重设筛选与定位，重读并恢复焦点。不适用条件：不沿用旧人的经历。 */
  function focus(person, source, inferred = false) {
    const switcher = document.activeElement === q('#bio-person');
    state.start = person;
    result = null;
    tree?.destroy();
    reset(source, inferred);
    layout();
    refresh(!!source);
    (switcher ? q('#bio-person') : main).focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
  /** 功能名：组装经历页标题。适用条件：已有可选操作区。子功能：说明分组方式和原文共用关系。不适用条件：不推断人物经历。 */
  const title = (tools = '') =>
    heading(
      '人物经历树',
      '按发生日或经历类型整理，同一篇原文可从不同人物进入。',
      `<div class="bio-actions">${tools}</div>`,
    );
  /** 功能名：构建经历页面。适用条件：名录已就绪。
   * 子功能：设置人物选择、筛选和操作区，缺少当前人物时引导重选。不适用条件：不自动选另一个同名人。 */
  function layout() {
    const p = cards.get(state.start);
    const actions = write(
      button('add', '新建人物', 'plus') +
        (p ? button('attach', '关联已有原文', 'link') : '') +
        (p && diary ? button('record', '记一段经历', 'addnote', 'primary') : ''),
    );
    if (!p) {
      main.innerHTML =
        title(actions) +
        `<section class="paper bio-empty">
      ${icon('life', 38)}<h2>${people.length ? '请重新选择人物' : past ? '这个时点没有可见人物' : '先建立一张人物卡'}</h2>
      <p>${people.length ? '原先的人物在当前范围不可用，同名人物需要重新辨认。' : past ? '回到今天后，可以按发生日期筛选早年的记录。' : '也可以用“我”记录自己的经历。填写辨认备注后，同名人物仍可分开整理。'}</p>
      <div class="bio-actions">${people.length ? button('directory', '打开人物名录', 'contacts') : ''}${example()}</div></section>`;
      return;
    }
    main.innerHTML =
      title(actions) +
      `<div class="bio-wrap">
    <section class="paper bio-scope" aria-label="人物与范围">
      <div class="bio-id">
        <span class="bio-seal" aria-hidden="true">${h(Array.from(p.name)[0])}</span>
        <div class="bio-who">
          <div><select id="bio-person" aria-label="选择人物" title="${h(personLabel(p))}">${peopleOptions(people, p.id)}</select>
          ${button('directory', '查找人物', 'search', 'subtle')}</div>
          ${p.name.length + p.caption.length > 13 ? `<small class="bio-full">${h([p.name, p.caption].filter(Boolean).join(' · '))}</small>` : ''}
          <div id="bio-summary" role="status">正在核对原文…</div>
        </div>
        <div class="bio-tools">
          <div class="toggle" aria-label="经历分组" role="group">
            <button type="button" data-bio="day" aria-pressed="${state.group === 'day'}">日期优先</button>
            <button type="button" data-bio="topic" aria-pressed="${state.group === 'topic'}">类型优先</button>
          </div>
          <button type="button" data-bio="order" class="btn subtle">${icon('clock', 15)}<span></span></button>
        </div>
      </div>
      ${diary ? '' : '<p class="bio-warning">日记插件已停用。仅列出其他已启用部件中的可见资料。</p>'}
      <button id="bio-narrow" type="button" class="btn subtle" data-bio="filters" aria-controls="bio-filter" aria-expanded="false">${icon('filter', 16)}<span>筛选日期、类型和事项</span>${icon('down', 14)}</button>
      <form id="bio-filter">
        <label>起始日<input name="since" type="date" value="${h(state.since)}" aria-label="起始日期"></label>
        <label>截止日<input name="through" type="date" value="${h(state.through)}" aria-label="截止日期"></label>
        <label>经历类型<select name="topic"></select></label>
        <label>所属事项<select name="matter"></select></label>
        <div><button class="btn" type="submit">${icon('filter', 15)}筛选</button>${button('clear', '清空', 'undo', 'subtle')}</div>
      </form>
      <div id="bio-extra"></div>
    </section>
    <div id="bio-anchor" role="status"></div>
    <div class="bio-layout">
      <section class="paper bio-stream" aria-label="本页经历"><div id="bio-tree"></div><div id="bio-pages"></div></section>
      <aside class="paper bio-notes" id="bio-notes" aria-label="选中经历详情" tabindex="-1"></aside>
    </div>
    <div class="bio-foot">${icon('clock', 15)}<span>按北京时间归日。只列当前可见的原文及显式关联，姓名相同也不会自动归入。</span>${example()}</div>
    </div>`;
    q('#bio-person').onchange = (e) => focus(e.target.value);
    q('#bio-filter').oninput = (e) => {
      if (!result) return;
      const f = new FormData(e.currentTarget);
      draft = {
        since: f.get('since'),
        through: f.get('through'),
        topic: result.topics[f.get('topic')] || '',
        matter: result.matters[f.get('matter')] || '',
      };
    };
    q('#bio-filter').onsubmit = (e) => {
      e.preventDefault();
      if (!result) return;
      const fields = new FormData(e.target);
      const since = fields.get('since'),
        through = fields.get('through');
      if (since && through && since > through) return notice('起始日不能晚于截止日。');
      draft = undefined;
      Object.assign(state, {
        since,
        through,
        topic: result.topics[fields.get('topic')] || '',
        matter: result.matters[fields.get('matter')] || '',
        offset: 0,
        source: undefined,
      });
      refresh();
    };
    for (const el of q('#bio-filter').querySelectorAll('input[type=date]')) {
      el.max = data.at;
      el.min = '1900-01-01';
    }
  }

  /** 功能名：同步筛选与摘要。适用条件：获得本轮经历统计。
   * 子功能：区分已用筛选和未提交输入，显示过期选项、待核数量及推断开关。不适用条件：不因选项消失而悄悄改选。 */
  function filters() {
    const {
      total,
      days,
      available,
      topic_counts: counts,
      inferences,
      pending,
      first,
      last,
    } = result;
    const summary = q('#bio-summary');
    summary.innerHTML = `<b>${total} 条</b> · ${days} 天 · ${Object.keys(counts).length} 类${available !== total ? ' · 筛选前 ' + available + ' 条' : ''}
      ${first ? `<span>${dateLabel(first)}${first !== last ? ' — ' + dateLabel(last) : ''}</span>` : ''}`;
    q('[data-bio=order] span').textContent = state.order === 'desc' ? '从近到远' : '从远到近';
    for (const group of ['day', 'topic'])
      q('[data-bio=' + group + ']').setAttribute('aria-pressed', String(state.group === group));
    const fields = q('#bio-filter').elements;
    const pendingFields = draft || state;
    for (const k of ['since', 'through']) fields[k].value = pendingFields[k] || '';
    for (const key of ['topic', 'matter']) {
      const values = result[key + 's'];
      const picked = pendingFields[key];
      // Never print the old filter label if its source is no longer visible.
      fields[key].innerHTML = options(values, key === 'topic' ? '全部类型' : '全部事项', picked);
      if (picked && !values.includes(picked))
        fields[key].insertAdjacentHTML(
          'beforeend',
          '<option value="" selected>原筛选项已不可用</option>',
        );
    }
    const restoreToggle = document.activeElement?.id === 'bio-inference';
    const narrowed = [state.since, state.through, state.matter, state.topic].filter(Boolean).length;
    q('#bio-narrow span').textContent = narrowed
      ? '已应用 ' + narrowed + ' 项筛选'
      : '筛选日期、类型和事项';
    q('#bio-extra').innerHTML = `
    ${pending ? button('review', '待复核标注 ' + pending, 'warn', 'bio-pending') : ''}
    ${inferences || state.inference ? `<label class="check"><input id="bio-inference" type="checkbox" ${state.inference ? 'checked' : ''}>显示待核推断（${inferences}）</label>` : ''}`;
    const toggle = q('#bio-inference');
    if (restoreToggle) toggle?.focus({ preventScroll: true });
    if (toggle)
      toggle.onchange = () => {
        state.inference = toggle.checked;
        if (!state.inference && state.topic === '待核推断') state.topic = '';
        state.offset = 0;
        state.source = undefined;
        refresh();
      };
  }

  /** 功能名：显示所选经历。适用条件：结果中有选择或需要引导选择。
   * 子功能：列出来源、角色、关联途径与同篇人物，标明推断。不适用条件：不将同篇人物视作彼此相识。 */
  function inspector() {
    const box = q('#bio-notes'),
      row = selected();
    box.scrollTop = 0;
    if (!row) {
      box.innerHTML = `<div class="bio-prompt">${icon('life', 25)}<h2>${result.total ? '选择一条经历' : '当前范围没有经历'}</h2>
      <p>${result.total ? '选中条目后，在这里查看角色、出处与同篇人物。' : '可以清空筛选，或为人物关联可见原文。'}</p></div>`;
      return;
    }
    const inferred = row.category === 'inference';
    const reasons = [
      row.edition ? '手工标注' : '',
      row.pinned ? '人物卡资料' : '',
      row.link_count ? '关系依据 × ' + row.link_count : '',
    ].filter(Boolean);
    const network = matters.includes(row.matter) && (row.pinned || row.link_count);
    box.innerHTML = `
      <div class="bio-note-top"><span>${icon(inferred ? 'spark' : 'paper', 16)}${h(labels[row.origin])}</span>
        <button type="button" data-bio="back" class="bio-return">回到树中</button>
      </div>
      <h2>${h(ctx.caption(row.source))}</h2>
      <p class="bio-date">${dateLabel(row.day)}　${row.time} · ${h(row.topic)}</p>
      ${inferred ? '<p class="bio-warning">仅供复核。推断不能证明当时的经历。</p>' : ''}
      <dl class="bio-meta">
        <dt>事项</dt><dd>${h(row.matter)}</dd>
        <dt>角色</dt><dd>${h(row.roles.join('、'))}${row.role_count > row.roles.length ? ' 等 ' + row.role_count + ' 种' : ''}</dd>
        <dt>收录依据</dt><dd>${h(reasons.join('、'))}</dd>
        <dt>原文获知</dt><dd>${h(zone.format(new Date(row.known)))}</dd>
      </dl>
      ${row.link_count > row.links.length || row.role_count > row.roles.length ? '<p class="bio-explain">这里只列出部分角色。打开原文，展开「此条关联的人物与关系」可逐页核对关系。</p>' : ''}
      <div class="bio-add">${button('open', '打开原文', 'paper', 'primary')}${network ? button('network', '看关系网', 'network') : ''}</div>
      ${
        row.peer_count
          ? `<div class="bio-peers">
        <h3>同篇人物 · ${row.peer_count}</h3><small>切换人物后，仍定位这篇原文。</small>
        ${row.peers.map((p) => `<button type="button" data-bio="peer" data-value="${h(p.id)}" class="bio-switch">${icon('contacts', 16)}<bdi>${h(personLabel(p))}</bdi>${icon('right', 15)}</button>`).join('')}
        ${row.peer_count > row.peers.length ? button('open', '去原文查看全部人物', 'right', 'subtle') : ''}
        </div>`
          : ''
      }
      ${inferred ? '' : write(`<div class="bio-add bio-edit">${button('edit', row.edition ? '修改标注' : '补充角色和类型', 'edit', 'subtle')}${row.edition ? button('detach', '解除标注', '', 'subtle') : ''}</div>`)}
      <p class="bio-explain">同篇仅表示资料有关联，不能据此认定两个人相识。</p>`;
  }
  /** 功能名：选中并显露一条经历。适用条件：原文编号已核对。子功能：同步树和详情，必要时移入视口。不适用条件：固定侧栏时不移动阅读位置。 */
  function reveal(id, scroll = true) {
    state.source = id;
    tree?.select(id);
    inspector();
    if (!scroll) return;
    const notes = q('#bio-notes');
    if (getComputedStyle(notes).position === 'sticky') return;
    notes.focus({ preventScroll: true });
    notes.scrollIntoView({ block: 'nearest' });
  }
  /** 功能名：在树中定位当前原件。适用条件：已渲染本页。子功能：可展开路径并恢复焦点，滚动到选中项。不适用条件：本页无选项时不移动。 */
  function findSource(move = false) {
    if (move) tree?.select(state.source);
    const target = q('[data-life-source][aria-pressed=true]');
    if (!target) return;
    if (move) target.focus({ preventScroll: true });
    target.scrollIntoView({ block: 'nearest' });
  }
  /** 功能名：绘制当前经历页。适用条件：已收到分组结果。
   * 子功能：同步筛选和来源，重建树、分页与说明，标明跨页分组。不适用条件：不重新请求正文。 */
  function draw(jump) {
    filters();
    const {
      rows,
      total,
      more,
      offset,
      limit,
      partial_start: first,
      partial_end: last,
      located,
    } = result;
    state.offset = offset;
    if (!selected()) state.source = located === false ? undefined : rows[0]?.source;
    tree?.destroy();
    tree = mountLifeTree(q('#bio-tree'), {
      rows: rows.map((r) => ({ ...r, title: ctx.caption(r.source) })),
      group: state.group,
      person: result.person,
      selected: state.source,
      onSelect: (id) => select(id).catch(onError),
      onOpen: (id) => open(id).catch(onError),
    });
    q('#bio-anchor').textContent =
      located === false ? '原先选中的经历在当前范围不可见。请选择其他条目，或重设筛选。' : '';
    q('#bio-pages').innerHTML =
      total > limit || offset
        ? `<div class="bio-pages">
      ${offset ? button('prev', '上一页', 'left') : ''}
      <span>${first ? '承上页 · ' : ''}${offset + 1}–${offset + rows.length} / ${total}${last ? ' · 同组待续' : ''}</span>
      ${more ? button('next', '下一页', 'right') : ''}</div>`
        : '';
    inspector();
    if (jump && located) findSource();
  }

  /** 功能名：安排换日和过期复核。适用条件：按当前日期浏览。
   * 子功能：扣除读取耗时，按较早时刻刷新，换日时处理草稿或等窗口关闭。不适用条件：固定历史日期不设定时器。 */
  function schedule(started) {
    clearTimeout(timer);
    if (past) return;
    const dayEnd = Date.parse(data.at + 'T00:00:00+08:00') + 86400000;
    const next = Math.min(dayEnd, result.next_expiry ? Date.parse(result.next_expiry) : Infinity);
    const delay = next - Date.parse(result.as_of) - (performance.now() - started);
    timer = setTimeout(
      () => {
        if (!active()) return;
        if (panel.open) {
          if (next === dayEnd && edit.keepDraft('historical')) return;
          panel.addEventListener(
            'close',
            () => {
              if (active()) reload();
            },
            { once: true, signal },
          );
          if (next !== dayEnd) refresh();
        } else if (next === dayEnd) reload();
        else refresh();
      },
      Math.max(25, delay + 10),
    );
  }
  /** 功能名：处理经历页失败。适用条件：页面仍可用。
   * 子功能：优先保留因版本或日期变化受影响的文字，再交给页面提示。不适用条件：不覆盖其他页面。 */
  function onError(e) {
    if (!active()) return;
    if (edit?.keepDraft(e.code)) return;
    fail(e);
  }
  /** 功能名：重查经历页。适用条件：人物和筛选条件已知。
   * 子功能：读取本页至多二十四条，过期响应丢弃，末页消失回首页，失败时移除旧树。不适用条件：不展示失败前的残留结果。 */
  async function refresh(jump = false) {
    const ticket = ++serial,
      started = performance.now();
    clearTimeout(timer);
    const { start: person, offset, source, group, order, since, through, topic, matter } = state;
    const input = {
      action: 'person_life',
      person,
      group,
      order,
      offset,
      limit: 24,
      since: since || undefined,
      through: through || undefined,
      topic: topic || undefined,
      matter: matter || undefined,
      locate: source || undefined,
      include_inferences: !!state.inference,
    };
    /** 功能名：比较经历查询轮次。适用条件：本轮请求有独立编号。子功能：核对页面和最近请求。不适用条件：不判断下一次到期。 */
    const valid = () => active() && serial === ticket;
    try {
      const view = await read(input);
      if (!valid()) return;
      if (!view.rows.length && offset > 0) {
        state.offset = 0;
        return refresh();
      }
      result = view;
      draw(jump);
      schedule(started);
    } catch (e) {
      if (!valid()) return;
      result = null;
      tree?.destroy();
      main.innerHTML =
        title() +
        `<div class="paper bio-empty">${ctx.btn('reload', '重新核对资料', 'refresh')}</div>`;
      onError(e);
    }
  }
  /** 功能名：选中经历并核对时效。适用条件：当前树仍可用。
   * 子功能：有截止时间时核对时钟，必要时重查原件并忽略迟到的选择。不适用条件：不打开已不在结果中的详情。 */
  async function select(id) {
    if (!result?.next_expiry) {
      selectionTicket++;
      reveal(id);
      return;
    }
    const ticket = serial,
      choice = ++selectionTicket;
    const { now } = await ctx.clock();
    if (!active() || ticket !== serial || choice !== selectionTicket) return;
    if (!past && !now.startsWith(data.at)) return reload();
    if (!past && Date.parse(now) >= Date.parse(result.next_expiry)) {
      state.source = id;
      await refresh();
      if (!active() || choice !== selectionTicket || selected()?.source !== id) return;
    }
    reveal(id);
  }
  /** 功能名：打开经历原文。适用条件：用户明确点选某一来源。
   * 子功能：先按人物重新定位，到期时刷新，再检查页面和选择后打开。不适用条件：不覆盖新弹窗。 */
  async function open(id) {
    const ticket = serial,
      choice = ++selectionTicket;
    // An expiry need not move the journal head. Recheck the person
    // before opening a source from a previously rendered page.
    const link = await read({
      action: 'person_life',
      person: state.start,
      locate: id,
      limit: 1,
      include_inferences: !!state.inference,
    });
    if (!active() || ticket !== serial || choice !== selectionTicket || panel.open) return;
    if (
      !link.located ||
      (result.next_expiry && Date.parse(link.as_of) >= Date.parse(result.next_expiry))
    ) {
      state.source = id;
      await refresh();
      if (!active() || choice !== selectionTicket || selected()?.source !== id || panel.open)
        return;
    }
    reveal(id, false);
    const detailTicket = serial;
    await ctx.detail(
      id,
      () => active() && detailTicket === serial && choice === selectionTicket && !panel.open,
    );
  }

  /** 功能名：分派经历页操作。适用条件：用户点击已开放的控件。
   * 子功能：按动作切换分组、页面、人物、原文或进入编辑。不适用条件：提交期间不分派新动作。 */
  async function handle(el) {
    if (saving) return;
    const { bio: key, value } = el.dataset;
    if (key === 'filters') {
      const next = el.getAttribute('aria-expanded') !== 'true';
      el.setAttribute('aria-expanded', String(next));
      return;
    }
    if (key === 'directory') return edit.directory(true);
    if (!past) {
      if (key === 'example' && canLoad) return save();
      if (key === 'add') return edit.person();
      if (key === 'record' && diary) return forms.record();
      if (key === 'attach') return forms.attribute();
    }
    if (!result) return;
    const row = selected();
    if (key === 'review') return forms.review();
    if (key === 'clear') {
      reset();
      return refresh();
    }
    if (key === 'day' || key === 'topic') {
      state.group = key;
      return refresh();
    }
    if (key === 'order') {
      state.order = state.order === 'desc' ? 'asc' : 'desc';
      state.source = undefined;
      state.offset = 0;
      return refresh();
    }
    if (key === 'prev' || key === 'next') {
      state.offset = Math.max(0, result.offset + (key === 'prev' ? -1 : 1) * result.limit);
      state.source = undefined;
      await refresh();
      if (active()) q('#bio-tree')?.scrollIntoView({ block: 'start' });
      return;
    }
    if (!row) return;
    if (key === 'peer') return focus(value, row.source, row.category === 'inference');
    if (key === 'open') return open(row.source);
    if (key === 'back') return findSource(true);
    if (key === 'network') return ctx.openNetwork(state.start, row.matter);
    if (past || row.category === 'inference') return;
    if (key === 'edit') return forms.attribute({ row, source: row.source });
    if (key === 'detach' && row.edition) return forms.detach(row);
  }

  /** 功能名：初始化经历工作区。适用条件：进入人物经历页。
   * 子功能：载入名录、编辑器和查询监听，按需定位原文或请求选人。不适用条件：失效人物不代换为同名人。 */
  async function begin() {
    const directory = await read({ action: 'contact_directory' });
    if (!active()) return;
    people = directory.people;
    cards = new Map(people.map((p) => [p.id, p]));
    matters = directory.matters;
    edit = editor(ctx, { people, state, focus, save, active });
    forms = lifeEditor(ctx, { people, active, edit, state, reset, current });
    if (!state.start) state.start = people[0]?.id;
    main.addEventListener(
      'click',
      (e) => {
        const el = e.target.closest('[data-bio]');
        if (el && !el.disabled) handle(el).catch(onError);
      },
      { signal },
    );
    document.addEventListener(
      'visibilitychange',
      () => {
        if (!document.hidden && !panel.open && cards.has(state.start)) refresh();
      },
      { signal },
    );
    layout();
    if (!cards.has(state.start)) return;
    if (state.annotate && !past) {
      const source = state.source;
      state.annotate = false;
      state.source = undefined;
      forms.attribute({ source, choosePerson: true });
    }
    await refresh(!!state.source);
  }
  begin().catch((e) => {
    if (!active()) return;
    main.innerHTML = title() + '<p>无法读取人物，请重新核对资料。</p>';
    onError(e);
  });
  return () => {
    controller.abort();
    clearTimeout(timer);
    tree?.destroy();
  };
}
