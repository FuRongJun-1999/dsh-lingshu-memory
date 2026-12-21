import { icon, esc as h } from './icons.js';
import { mountContactList } from './contact-list.js';
import { mountContactMap } from './contact-map.js';
import { personCodes } from './contact-view.js';
import { editor, groupName, peopleOptions, personLabel } from './network-editor.js';

/** 功能名：生成关系网操作按钮。适用条件：操作名与图标由页面给出。子功能：转义标签与目标编号，写入委派属性。不适用条件：不提交表单。 */
const button = (key, label, glyph = '', cls = '', id = '') =>
  `<button type="button" class="btn ${cls}" data-net="${key}" data-value="${h(id)}">${glyph ? icon(glyph, 16) : ''}${h(label)}</button>`;
/** 功能名：生成筛选项。适用条件：值和选中值类型一致。子功能：转义值与说明并标注选中项。不适用条件：不校验人物是否可用。 */
const option = (value, label, selected) =>
  `<option value="${h(value)}" ${selected === value ? 'selected' : ''}>${h(label)}</option>`;
/** 功能名：格式化关系时间。适用条件：收到带时区的有效时间。子功能：按上海时区显示到分，空值留空。不适用条件：不计算有效期。 */
const stamp = (v) =>
  v
    ? new Intl.DateTimeFormat('zh-CN', {
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        hour12: false,
        timeZone: 'Asia/Shanghai',
      }).format(new Date(v))
    : '';
const stateLabel = { known: '有记录', disputed: '有分歧', unknown: '暂无确证' };
const labels = { both: '不限方向', out: '沿箭头', in: '逆箭头' };

/** 功能名：挂载联系人关系网。适用条件：取得页面上下文和当前筛选状态。
 * 子功能：装入名录，按事项查询图与详情，退出时释放计时器、监听和画布。不适用条件：不自行推断人物关系。 */
export function mountNetwork(ctx) {
  const {
    main,
    data,
    past,
    selection: state,
    read,
    ask,
    heading,
    jump,
    tag,
    notice,
    fail,
    example,
    reload,
    dismiss,
    dates,
    timeChoice,
  } = ctx;
  /** 功能名：查找关系网元素。适用条件：已挂载主区域。子功能：在主区域内取第一个匹配节点。不适用条件：不查弹窗。 */
  const q = (s) => main.querySelector(s);
  const canLoad = data.demo && !past && data.examples.includes('contact_example');
  const controller = new AbortController();
  /** 功能名：核对页面是否仍挂载。适用条件：处理本页异步结果。子功能：读取取消标记。不适用条件：不判定快照是否过期。 */
  const active = () => !controller.signal.aborted;
  let deferred = null,
    people = [],
    matters = [],
    cards,
    directoryCodes,
    graphCodes,
    map = null,
    graph = null,
    edit,
    serial = 0,
    saving = false;
  Object.assign(state, {
    direction: state.direction || 'both',
    max_depth: state.max_depth ?? 2,
    max_steps: state.max_steps ?? 256,
    max_nodes: state.max_nodes ?? 32,
    max_edges: state.max_edges ?? 64,
  });
  /** 功能名：筛选编辑入口。适用条件：已确定当前或回看模式。子功能：回看时省去写入控件。不适用条件：不承担服务端授权。 */
  const writable = (html) => (past ? '' : html);
  /** 功能名：更换中心人物。适用条件：用户已选择起点和可选终点。
   * 子功能：清空待定位的连线与选择，更新控件并重新查询。不适用条件：不沿用旧路径。 */
  function focus(id, target = null) {
    deferred = null;
    state.start = id;
    state.target = target;
    state.selected = null;
    updateControls();
    refresh();
  }
  /** 功能名：提交联系人变动。适用条件：当前页可用且没有保存进行中。
   * 子功能：发送带操作编号的请求或载入示例，成功后更新选择并刷新。不适用条件：回看时不写入。 */
  async function save(input, after = () => {}) {
    if (!active() || saving || past) return;
    saving = true;
    try {
      const result = input ? await ask({ ...input, token: crypto.randomUUID() }) : await example();
      if (!active()) return;
      after(result);
      dismiss();
      await reload();
      if (input) notice(data.demo ? '示例已更新 · 仅本次运行保留' : '已保存到本地资料库');
    } finally {
      saving = false;
    }
  }
  /** 功能名：显示时间筛选。适用条件：页面已提供时间控件。子功能：组合查看日期和材料范围。不适用条件：不计算查询时点。 */
  const dateTools = () => `<div class="net-time">${dates()}${timeChoice()}</div>`;
  /** 功能名：生成名录操作区。适用条件：名录和示例资格已确定。
   * 子功能：按人数开放人物和关系入口，回看时隐藏写入操作。不适用条件：示例不可用时不提供载入按钮。 */
  const actionBar = () => `<div class="net-actions">
    ${canLoad ? button('example', '载入虚构示例', 'spark') : ''}
    ${people.length ? button('directory', '人物名录 · ' + people.length, 'contacts') : ''}
    ${writable(button('add', '新建人物', 'plus', people.length < 2 ? 'primary' : ''))}
    ${people.length >= 2 ? writable(button('link', '建立关系', 'link', 'primary')) : ''}</div>`;
  /** 功能名：展示无可见人物时的引导。适用条件：当前名录为空。子功能：区分回看与新建，按资格展示示例。不适用条件：不自动写入示例。 */
  function welcome() {
    main.innerHTML =
      heading('联系人关系网', '从一件事出发，查看谁与谁有联系，沿线找回原文。', dateTools()) +
      `<section class="paper net-welcome">
     <div><span class="net-mark">${icon('network', 30)}</span>
     <h2>${past ? '这一天没有可见人物' : '从第一张人物卡开始'}</h2>
     <p>${past ? '调整查看日期或已知材料范围。' : '先建立两张人物卡，再选择同一事项下的原文，把两人连起来。姓名相同也能分别记录。'}</p>
     <div class="net-actions">${writable(button('add', '新建人物', 'plus', canLoad ? '' : 'primary'))}
     ${canLoad ? button('example', '载入虚构示例', 'spark', 'primary') : ''}</div>
     ${canLoad ? '<small>6 位人物 · 2 个事项 · 仅保留到示例服务关闭</small>' : ''}</div>
     <ol class="net-steps"><li>${icon('contacts')}<div><b>辨认人物</b><small>用备注与短号分辨同名者</small></div></li>
     <li>${icon('link')}<div><b>标出关系</b><small>注明事项、方向与原文</small></div></li>
     <li>${icon('target')}<div><b>找出路径</b><small>检查每一步，分清直接与间接联系</small></div></li></ol></section>`;
  }

  /** 功能名：同步起点和终点。适用条件：筛选表单已绘制。子功能：选定状态中的端点，禁选与起点重复的终点。不适用条件：不触发请求。 */
  function updateControls() {
    const f = q('#net-controls');
    if (!f) return;
    f.elements.start.value = state.start;
    f.elements.target.value = state.target || '';
    for (const opt of f.elements.target.options) opt.disabled = opt.value === state.start;
  }
  /** 功能名：搭建关系查询页。适用条件：已有可用人物和初始条件。
   * 子功能：生成筛选、限额、图形及详情容器，监听合法条件变化。不适用条件：不负责计算最短路径。 */
  function layout() {
    const subject = matters
      .map((m, j) => option(String(j), m, state.matter === m ? String(j) : ''))
      .join('');
    const depth = Array.from({ length: 7 }, (_, k) =>
      option(k, k ? k + ' 层' : '仅中心人物', state.max_depth),
    ).join('');
    main.innerHTML =
      heading(
        '联系人关系网',
        '每条连线都有原文。间接联系仅用于查找，不能确认身份或授予权限。',
        actionBar(),
      ) +
      `
    <form id="net-controls" class="paper" aria-label="关系网查找范围">
      <label>事项<select name="matter" ${matters.length ? '' : 'disabled'}>${subject || '<option>尚未关联事项</option>'}</select></label>
      <label>中心人物<select name="start">${peopleOptions(people, state.start)}</select></label>
      <label>查到谁<select name="target"><option value="">查看周围的人</option>${peopleOptions(people, state.target)}</select></label>
      <label>向外查几层<select name="max_depth">${depth}</select></label>
      <button type="button" class="btn" data-net="settings" aria-expanded="false" aria-controls="net-settings">${icon('filter', 16)}更多条件</button>
      <div id="net-settings" hidden>
        <label>查找方向<select name="direction">${Object.entries(labels)
          .map(([k, v]) => option(k, v, state.direction))
          .join('')}</select></label>
        ${[
          ['max_steps', '最多检查关系', 8192, 0],
          ['max_nodes', '最多发现人物', 128, 1],
          ['max_edges', '最多显示连线', 256, 0],
        ]
          .map(
            ([n, l, m, a]) =>
              `<label>${l}<input name="${n}" type="number" min="${a}" max="${m}" required value="${state[n]}"></label>`,
          )
          .join('')}
        ${button('reset', '恢复默认', 'undo', 'subtle')}
      </div>
    </form>
    <div class="net-status"><div id="net-summary" role="status"></div>
      <div class="toggle" id="net-mode" hidden>
        <button type="button" data-net="diagram" aria-pressed="true">关系图</button>
        <button type="button" data-net="rows" aria-pressed="false">分行核对</button>
      </div>${dateTools()}</div>
    <div class="net-grid">
      <section class="net-stack" aria-label="关系图与路径"><div id="net-map"></div>
        <div id="net-results"></div>
      </section>
      <aside class="paper net-side" aria-label="当前选择" id="net-inspector" tabindex="-1"></aside>
    </div>`;
    const f = q('#net-controls');
    updateControls();
    f.onsubmit = (e) => {
      e.preventDefault();
      f.reportValidity();
    };
    f.onchange = (e) => {
      if (!f.reportValidity()) return;
      const fields = f.elements;
      const sameNeighborhood =
        !state.target &&
        !fields.target.value &&
        state.start === fields.start.value &&
        state.matter === matters[Number(fields.matter.value)];
      if (!sameNeighborhood) deferred = null;
      state.matter = matters[Number(fields.matter.value)] ?? null;
      state.start = fields.start.value;
      state.target =
        fields.target.value && fields.target.value !== state.start ? fields.target.value : null;
      state.direction = fields.direction.value;
      for (const k of ['max_depth', 'max_steps', 'max_nodes', 'max_edges'])
        state[k] = Number(fields[k].value);
      if (!sameNeighborhood) state.selected = null;
      updateControls();
      refresh();
    };
  }

  /** 功能名：解释关系查询结果。适用条件：收到服务端状态与截断标志。
   * 子功能：分别描述达到上限、未连通、已找到和缺少连线。不适用条件：不把搜索耗尽当成不连通。 */
  function reason(result) {
    if (result.status === 'limit') return '已到查找上限，仍不能判断是否连通。';
    if (result.status === 'disconnected') return '当前事项和方向下，未找到有据可查的路径。';
    if (result.status === 'found') return `找到一条最短路径 · ${result.edges.length} 步`;
    if (result.truncated) return '仅展示范围内的部分关系。';
    if (!result.edges.length)
      return people.length === 1
        ? '再建一张人物卡，就能记录两个人的关系。'
        : '这位人物在当前范围内没有可用连线。';
    return '';
  }
  // Only add the stable discriminator to ambiguous names in this diagram.
  /** 功能名：生成紧凑人物名。适用条件：当前范围已有重名编号表。子功能：为表中人物附短号。不适用条件：不以此为身份凭证。 */
  const shortName = (p, codes = graphCodes) =>
    codes.has(p.id) ? p.name + ' #' + codes.get(p.id) : p.name;
  /** 功能名：描述关系端点。适用条件：两端都能在名录定位。子功能：使用同一份编号表和原始方向连接姓名。不适用条件：不按查询方向翻转事实。 */
  const endNames = (edge, codes = graphCodes) =>
    `${shortName(cards.get(edge.left), codes)} ${edge.symmetric ? '↔' : '→'} ${shortName(cards.get(edge.right), codes)}`;
  /** 功能名：生成可选择的关系列。适用条件：已有关系及可选步号。子功能：显示端点、方向与标签并携带关系编号。不适用条件：不展开共同依据。 */
  const line = (
    edge,
    position = '',
  ) => `<button type="button" data-net="edge" data-value="${h(edge.id)}" class="net-line">
      ${position ? `<span class="net-step">${position}</span>` : ''}<span class="grow">${h(endNames(edge))}</span>
      ${tag(edge.label, edge.symmetric ? '' : 'good')}${icon('right', 14)}</button>`;

  /** 功能名：选择分行显示。适用条件：已知节点和连线数。子功能：至少两条关系时按用户选择或图规模判定。不适用条件：单条关系不切换。 */
  function useRows(result) {
    return (
      result.edges.length >= 2 &&
      (state.rows ?? (result.nodes.length > 12 || result.edges.length > 16))
    );
  }
  /** 功能名：呈现关系查询摘要。适用条件：取得本轮关系图。
   * 子功能：更新模式、检查量、路径和范围提示，图形模式附文字核对。不适用条件：不补写未返回的路径。 */
  function results(result) {
    const found = result.status === 'found';
    const mode = q('#net-mode');
    mode.hidden = result.edges.length < 2;
    const list = useRows(result);
    mode.querySelector('[data-net=rows]').setAttribute('aria-pressed', String(list));
    mode.querySelector('[data-net=diagram]').setAttribute('aria-pressed', String(!list));
    const summary = q('#net-summary');
    summary.innerHTML = `<strong>${result.nodes.length} 人 · ${result.edges.length} 条关系</strong>
       <small>${labels[state.direction]} · 已检查 ${result.steps} 条</small>${result.truncated ? tag('范围受限', 'amber') : ''}`;
    const why = reason(result);
    q('#net-results').innerHTML = `${
      why
        ? `<div class="net-hint ${result.truncated ? 'net-caution' : ''}">
      ${icon(result.truncated ? 'warn' : found ? 'check' : 'target', 17)}<div>${h(why)}
      ${found ? `<small>${result.nodes.map((p) => h(shortName(p))).join(' › ')}。下方箭头保留原始关系的方向。</small>` : ''}
      ${result.truncated ? '<small>可调整层数或更多条件后重查。</small>' : ''}</div></div>`
        : ''
    }
      ${
        result.edges.length && !list
          ? `<details class="net-text paper" ${found ? 'open' : ''}>
      <summary>${found ? '逐步核对关系' : '按列表查看关系'} · ${result.edges.length}</summary>
      ${result.edges.map((e, i) => line(e, i + 1)).join('')}</details>`
          : ''
      }`;
  }
  /** 功能名：展示关系详情。适用条件：当前关系及两端均可见。子功能：呈现方向、双时间、共同依据和可用操作。不适用条件：回看时不提供编辑。 */
  function edgeInfo(e) {
    const left = cards.get(e.left),
      right = cards.get(e.right);
    q('#net-inspector').innerHTML = `<section class="net-card">
      <div class="net-row"><h2>${icon('link')}${h(e.label)}</h2>${tag(e.symmetric ? '对称' : '单向', 'good')}</div>
      <div class="net-ends">${button('person', personLabel(left), 'contacts', 'subtle', e.left)}
      <small>${e.symmetric ? '互为' : '指向'}</small>${button('person', personLabel(right), 'contacts', 'subtle', e.right)}</div>
      <dl class="net-dates"><dt>事项</dt><dd>${h(e.matter)}</dd>
      <dt>生效</dt><dd>${stamp(e.since)}</dd><dt>记入</dt><dd>${stamp(e.known)}</dd>
      <dt>失效</dt><dd>${e.until ? stamp(e.until) : '未设截止时间'}</dd></dl>
      <h3>共同依据 · ${e.evidence.length}</h3>
      <div class="net-originals">${e.evidence.map(jump).join('')}</div>
      <small>任一原文发生变化，都会重新核对这条关系。</small>
      ${writable(`<div class="net-actions">${button('edit-link', '编辑关系', 'edit')}${button('end', '结束关系', 'clock')}</div>
      ${button('remove-link', '撤回关系', '', 'subtle net-red')}`)}
      </section>`;
  }
  /** 功能名：展示人物详情。适用条件：已取得选中人物及当前图。
   * 子功能：分组列出关联、待复核和已结束项，展开时再取旧标注。不适用条件：不把待复核项并入当前关系。 */
  function cardInfo(result) {
    const p = result.person;
    const rows = graph.edges.filter((e) => e.left === p.id || e.right === p.id);
    const kinds = Object.entries(groupName)
      .map(([k, label]) => {
        const matches = result.items.filter((i) => i.category === k);
        return matches.length
          ? `<div class="net-item-group"><b>${label}</b>
      <div>${matches
        .map(
          (item) => `<div class="net-item">${jump(item.source)}
      ${writable(`<button type="button" class="ib" data-net="unpin" data-value="${h(item.edition)}" aria-label="解除关联 ${h(ctx.caption(item.source))}">${icon('minus', 15)}</button>`)}</div>`,
        )
        .join('')}</div></div>`
          : '';
      })
      .join('');
    const suspended = result.review
      .map(
        (r) =>
          `<details data-net-review="${h(r.edition)}"><summary>${r.kind === 'relation' ? '关系' : '资料'} · ${r.reason === 'disputed' ? '有反证' : '依据有变'} #${h(r.edition.slice(-6))}</summary><div></div></details>`,
      )
      .join('');
    const ended = result.ended
      .map(
        (e) => `<div class="net-history"><b>${h(endNames(e, directoryCodes))} · ${h(e.label)}</b>
      <div class="net-row"><small>截至 ${stamp(e.until)}${e.evidence_status === 'changed' ? ' · 依据有变' : ''}</small>${writable(button('remove-ended', '撤回历史', '', 'subtle net-red', e.edition))}</div></div>`,
      )
      .join('');
    const inspector = q('#net-inspector');
    inspector.innerHTML = `<section class="net-card">
      <div class="net-id"><span class="net-avatar">${h(Array.from(p.name)[0])}</span>
       <div class="grow"><h2>${h(p.name)}</h2><small>${p.caption ? h(p.caption) + ' · ' : ''}#${h(p.code)}</small></div>
       ${writable(button('edit', '编辑', 'edit', 'subtle'))}</div>
      ${data.life ? button('life', '查看人物经历树', 'life', 'subtle') : ''}
      ${p.aliases.length ? `<small>别名　${h(p.aliases.join('、'))}</small>` : ''}
      <div class="net-row net-context">${tag(p.id === state.start ? '中心人物' : '已选择', 'good')}
      ${p.id === state.start ? tag(stateLabel[result.status], result.status === 'disputed' ? 'amber' : '') : button('focus', '设为中心', 'target', 'subtle', p.id)}</div>
      <div class="net-row"><h3>本事项资料</h3>${writable(button('pin', '关联资料', 'pin', 'subtle'))}</div>
      ${kinds || '<small>暂未关联此事项的资料。</small>'}
      ${suspended ? `<div class="net-review"><h3>暂停使用</h3>${suspended}</div>` : ''}
      <h3>图中直接关系 · ${rows.length}</h3>${rows.map((e) => line(e)).join('') || '<small>当前图中没有直接关系。</small>'}
      ${ended ? `<details><summary>已结束 · ${result.ended.length}</summary>${ended}</details>` : ''}
      <details><summary>人物卡信息</summary><small>固定编号　${h(p.id)}</small><small>本版记入　${stamp(p.known)}</small>
      ${writable(button('remove', '撤回人物卡', '', 'subtle net-red'))}</details>
    </section>`;
    inspector.querySelectorAll('[data-net-review]').forEach((box) => {
      const content = box.querySelector('div');
      box.ontoggle = async () => {
        if (!box.open || !active()) return;
        content.textContent = '正在复核原标注…';
        try {
          const old = await read({
            action: 'contact_review',
            person: p.id,
            matter: result.matter,
            edition: box.dataset.netReview,
          });
          if (!active() || !box.isConnected || !box.open) return;
          const isEdge = old.kind === 'relation';
          const ids = isEdge ? old.evidence : [old.source];
          const label = isEdge ? endNames(old, directoryCodes) + ' · ' + old.label : '人物资料';
          content.innerHTML = `<p>${h(label)}</p><small>旧标注仅供复核。重新选定依据后才能使用。</small>
             <div class="net-originals">${ids.map(jump).join('')}</div>
             ${writable(button('replace', '重新选原文', 'edit', 'subtle') + button('detach', '撤回', '', 'subtle net-red'))}`;
          if (!past) {
            content.querySelector('[data-net=replace]').onclick = () =>
              isEdge ? edit.relation(old) : edit.pin(p, old);
            content.querySelector('[data-net=detach]').onclick = () => edit.remove(old, old.kind);
          }
        } catch (err) {
          if (active() && box.isConnected) {
            content.textContent = '该标注已变化，请重新核对。';
            fail(err);
          }
        }
      };
    });
    inspector.querySelectorAll('[data-net=unpin],[data-net=remove-ended]').forEach((el) => {
      el.onclick = () => {
        const k = el.dataset.value;
        const v = [...result.items, ...result.review, ...result.ended].find((a) => a.edition === k);
        edit.remove(v, v.kind || (v.source ? 'contact_item' : 'relation'));
      };
    });
  }
  let expiryTimer, revealTimer;
  /** 功能名：预约关系过期复查。适用条件：当前日期下收到有效时间。
   * 子功能：在下一个截止时刻或换日时重查，换日时为草稿留出处理机会。不适用条件：固定历史视图不设定时器。 */
  function schedule(scene, started) {
    if (past) return;
    const now = Date.parse(scene.as_of);
    const dayEnd = Date.parse(scene.as_of.slice(0, 10) + 'T00:00:00+08:00') + 86400000;
    const times = [scene.next_expiry, ...scene.graph.edges.map((e) => e.until)]
      .filter(Boolean)
      .map(Date.parse);
    const next = Math.min(dayEnd, ...times);
    if (!Number.isFinite(next)) return;
    const delay = next - now - (performance.now() - started);
    // Recheck the host clock on selection too. Wall time can advance while
    // a device sleeps and no revision needs to change at an expiry.
    expiryTimer = setTimeout(
      () => {
        if (!active()) return;
        if (next === dayEnd) {
          if (edit.keepDraft('historical')) return;
          if (ctx.panel.open && ctx.panel.querySelector('#write')) {
            ctx.panel.addEventListener(
              'close',
              () => {
                if (active()) reload();
              },
              { once: true, signal: controller.signal },
            );
            return;
          }
          dismiss();
          reload();
        } else refresh(undefined, false, true);
      },
      Math.max(20, delay + 5),
    );
  }
  /** 功能名：选择人物或关系。适用条件：目标带有类型和编号。子功能：保留当前画布并请求复核详情。不适用条件：不使用旧详情直接替换。 */
  function select(value, reveal = false) {
    return refresh(value, reveal, true);
  }
  /** 功能名：重读关系图和当前选择。适用条件：有完整的筛选状态与查询限额。
   * 子功能：只接受最近一轮结果，复用同图或重绘，同步详情与过期复查，失败时清除旧图。不适用条件：不交付已离开页面的结果。 */
  async function refresh(chosen = deferred ?? state.selected, reveal = false, keep = false) {
    const n = ++serial;
    clearTimeout(expiryTimer);
    clearTimeout(revealTimer);
    if (!keep) {
      map?.destroy();
      map = null;
      graph = null;
      q('#net-results').replaceChildren();
      q('#net-summary').textContent = '正在核对关系…';
    }
    const inspector = q('#net-inspector');
    inspector.setAttribute('aria-busy', 'true');
    inspector.inert = true;
    const { matter, start, target, direction, max_depth, max_nodes, max_edges, max_steps } = state;
    const tick = performance.now();
    try {
      const scene = await read({
        action: 'contact_scene',
        matter,
        start,
        target,
        direction,
        max_depth,
        max_nodes,
        max_edges,
        max_steps,
        selected: chosen,
      });
      if (!active() || n !== serial) return;
      const { graph: result, selected: value, detail } = scene;
      // Respect bounded reads, while allowing a backlink to be located after
      // the owner expands the same neighborhood. Never render an unchecked ID.
      deferred =
        !target && chosen?.kind === 'relation' && chosen.id !== value.id && result.truncated
          ? chosen
          : null;
      state.selected = value;
      if (map && JSON.stringify(graph) === JSON.stringify(result)) {
        map.select(value);
      } else {
        map?.destroy();
        graph = result;
        graphCodes = personCodes(result.nodes);
        const host = q('#net-map');
        host.classList.toggle(
          'net-compact',
          result.nodes.length <= 2 || (result.status === 'found' && result.nodes.length <= 3),
        );
        const mount = useRows(result) ? mountContactList : mountContactMap;
        map = mount(host, {
          nodes: result.nodes,
          codes: graphCodes,
          edges: result.edges,
          start,
          target: result.status === 'found' ? target : null,
          selected: value,
          onSelect: (v) => select(v, 'map'),
          onFocus: (id) => focus(id),
        });
        results(result);
      }
      q('#net-pending')?.remove();
      if (deferred) {
        const hint = document.createElement('small');
        hint.id = 'net-pending';
        hint.textContent = '未能定位选中的关系，扩大范围后再试。';
        q('#net-summary').append(hint);
      }
      if (detail) cardInfo(detail);
      else edgeInfo(graph.edges.find((e) => e.id === value.id));
      if (chosen && chosen.id !== value.id && reveal)
        notice('所选连线或人物已不在当前图中，已重新核对。');
      if (reveal && window.matchMedia('(max-width: 840px)').matches) {
        // Don't move the button out from under a second tap.
        /** 功能名：显露详情面板。适用条件：窄屏下发生显式选择。子功能：核对页面和轮次后滚到面板附近。不适用条件：过期选择不抢焦点。 */
        const scroll = () => {
          if (active() && n === serial) inspector.scrollIntoView({ block: 'nearest' });
        };
        if (reveal === 'map' && value.kind === 'person') revealTimer = setTimeout(scroll, 400);
        else scroll();
      }
      schedule(scene, tick);
    } catch (e) {
      if (active() && n === serial) {
        map?.destroy();
        map = null;
        graph = null;
        q('#net-results').replaceChildren();
        inspector.replaceChildren();
        q('#net-summary').textContent = '未能核对当前结果，请刷新资料。';
        if (!edit.keepDraft(e.code)) fail(e);
      }
    } finally {
      if (active() && n === serial) {
        inspector.inert = false;
        inspector.removeAttribute('aria-busy');
      }
    }
  }

  /** 功能名：分派关系网操作。适用条件：点击了启用的按钮。
   * 子功能：按操作切换视图、选择端点、跳转经历或打开编辑器。不适用条件：回看时不进入写入分支。 */
  async function handle(el) {
    const key = el.dataset.net,
      id = el.dataset.value;
    const picked = state.selected;
    const person = cards.get(picked?.id);
    const edge = graph?.edges.find((e) => e.id === picked?.id);
    if (key === 'rows' || key === 'diagram') {
      state.rows = key === 'rows';
      return refresh();
    }
    if (key === 'settings') {
      const group = q('#net-settings');
      group.hidden = !group.hidden;
      el.setAttribute('aria-expanded', String(!group.hidden));
    }
    if (key === 'reset') {
      const f = q('#net-controls');
      for (const [k, v] of Object.entries({
        direction: 'both',
        max_depth: 2,
        max_steps: 256,
        max_nodes: 32,
        max_edges: 64,
      }))
        f.elements[k].value = v;
      f.onchange();
    }
    if (key === 'life' && data.life && person) return ctx.openLife(person.id);
    if (key === 'directory') edit.directory();
    if (key === 'person' || key === 'edge')
      return select({ kind: key === 'edge' ? 'relation' : 'person', id }, true);
    if (key === 'focus') return focus(id);
    if (past) return;
    if (key === 'example' && canLoad)
      return save(null, (r) => {
        state.start = r.ids[0];
        state.target = null;
        state.selected = null;
        state.matter = '星河展览';
      });
    if (key === 'add') edit.person();
    if (key === 'edit') edit.person(person);
    if (key === 'pin') return edit.pin(person);
    if (key === 'link') return edit.relation();
    if (key === 'edit-link') return edit.relation(edge);
    if (key === 'remove') edit.remove(person, 'person');
    if (key === 'remove-link' || key === 'end') edit.remove(edge, 'relation', key === 'end');
  }

  /** 功能名：初始化可见名录。适用条件：进入关系网页面。
   * 子功能：读取人物和事项，建立索引与监听，换日后对失效选择要求重选。不适用条件：没有可见人物时不查询关系图。 */
  async function begin() {
    main.innerHTML = '<p class="muted">正在读取人物名录…</p>';
    const directory = await read({ action: 'contact_directory' });
    if (!active()) return;
    people = directory.people;
    directoryCodes = personCodes(people);
    cards = new Map(people.map((p) => [p.id, p]));
    matters = [...directory.matters, ...directory.review_matters];
    edit = editor(ctx, { people, state, focus, save, active });
    main.addEventListener(
      'click',
      (e) => {
        const el = e.target.closest('[data-net]');
        if (el && !el.disabled)
          handle(el).catch((err) => {
            if (active()) fail(err);
          });
      },
      { signal: controller.signal },
    );
    document.addEventListener(
      'visibilitychange',
      () => {
        if (!document.hidden && graph && !ctx.panel.open) refresh(undefined, false, true);
      },
      { signal: controller.signal },
    );
    if (!people.length) {
      welcome();
      return;
    }
    if (
      state.changedDay &&
      ((state.start && !cards.has(state.start)) ||
        (state.target && !cards.has(state.target)) ||
        (state.matter && !matters.includes(state.matter)))
    ) {
      // Do not silently substitute a different person or matter on a date change.
      const current = matters.indexOf(state.matter);
      const choices = matters.map((m, j) => option(j, m, current)).join('');
      main.innerHTML =
        heading('联系人关系网', '请核对查看日期与人物。', dateTools()) +
        `<section class="paper net-welcome net-choose"><h2>原选的人物或事项在此时不可用</h2>
        <p>可以切回原日期，也可以重新选定范围，查看中心人物周围的关系。</p>
        <form><label>中心人物<select name="choose" required><option value="">请选择人物</option>${peopleOptions(people, state.start)}</select></label>
        <label>事项<select name="subject" ${matters.length ? 'required' : 'disabled'}>
        <option value="">${matters.length ? '请选择事项' : '此时尚未关联事项'}</option>${choices}</select></label>
        <button class="btn primary" type="submit">查看所选范围</button></form></section>`;
      q('.net-choose form').onsubmit = (e) => {
        e.preventDefault();
        const fields = e.currentTarget.elements;
        state.start = fields.choose.value;
        state.matter = matters[Number(fields.subject.value)] ?? null;
        state.changedDay = false;
        state.target = state.selected = null;
        layout();
        q('#net-controls [name=start]').focus();
        refresh();
      };
      return;
    }
    state.changedDay = false;
    if (!cards.has(state.start)) state.start = people[0].id;
    if (state.start === state.target || !cards.has(state.target)) state.target = null;
    if (!matters.includes(state.matter)) state.matter = matters[0] ?? null;
    layout();
    await refresh();
  }
  begin().catch((e) => {
    if (!active()) return;
    main.innerHTML = '<p class="muted">未能读取联系人，请重新核对资料。</p>';
    fail(e);
  });
  return () => {
    clearTimeout(expiryTimer);
    clearTimeout(revealTimer);
    controller.abort();
    map?.destroy();
  };
}

// The user explicitly opens this section on one original. Reading it cannot
// create a link, request material not already available, or change the graph.
/** 功能名：展开原文对应的人物关系。适用条件：原文详情提供分页读取与跳转回调。
 * 子功能：从第一页开始显示明确关联。不适用条件：不根据正文猜测人物。 */
export async function references(box, read, open, fail) {
  const host = box.querySelector('div');
  /** 功能名：读取一页明确关联。适用条件：折叠区仍在页面中并展开。
   * 子功能：按偏移生成跳转按钮和前后页，原页失效时回到首页。不适用条件：不向已关闭区域填入结果。 */
  const page = async (offset, changed = false) => {
    host.textContent = '正在查找明确关联…';
    const result = await read(offset);
    if (!box.isConnected || !box.open) return;
    // Valid links can expire between pages without a ledger write.
    if (offset > 0 && !result.links.length) return page(0, true);
    host.replaceChildren();
    if (changed) host.append('关联已变化，已返回第一页。');
    if (!result.links.length) host.append('这份原文还没有可用的人物关联。');
    for (const row of result.links) {
      const item = document.createElement('button');
      item.className = 'net-ref';
      item.type = 'button';
      const person = row.kind === 'person';
      item.innerHTML = person
        ? `${icon('contacts', 16)}${h(personLabel(row.person))}`
        : `${icon('link', 16)}<span>${h(personLabel(row.left))} ${row.symmetric ? '↔' : '→'} ${h(personLabel(row.right))} · ${h(row.label)}</span>`;
      item.onclick = () =>
        open({
          start: person ? row.person.id : row.left.id,
          matter: result.matter,
          selected: person ? null : { kind: 'relation', id: row.id },
        });
      host.append(item);
    }
    for (const [label, next] of [
      ['上一页', offset - 16],
      ['下一页', offset + 16],
    ]) {
      if (next < 0 || (next > offset && !result.more)) continue;
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'btn subtle';
      item.textContent = label;
      item.onclick = () => page(next).catch(fail);
      host.append(item);
    }
  };
  await page(0);
}
