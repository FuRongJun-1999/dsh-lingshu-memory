// Only the notebook asks for personal comments. Search and evidence views never rank them.
import { esc as h, icon } from './icons.js';
import { ui } from './locale.js';
import { codeLabels } from './record-list.js';
import { button, categories, editor, option, upgrade } from './notebook-editor.js';

const t = ui.notebook;
const limit = 12;
/** 功能名：解释笔记状态。适用条件：已有复核结果或省略原因。
 * 子功能：先查笔记状态，再查通用名称，未知值提示复核。不适用条件：不据此授权导出。 */
const status = (s) =>
  ({
    current: '原文可查',
    retold: '转述待核',
    moved: '会话已变',
    disputed: '存在争议',
    archived: '已归档',
    budget: '超出预算',
    done: t.done,
    review: t.review,
  })[s] ||
  ui.statuses[s] ||
  t.review;
// The studio uses a fixed UTC+08:00 calendar, also for CLI-written records.
/** 功能名：标出笔记时间。适用条件：收到可解析的时间戳。子功能：按工作台东八区显示到分钟。不适用条件：不按浏览器时区推测日期。 */
const stamp = (value) =>
  new Date(Date.parse(value) + 8 * 3600000).toISOString().slice(0, 16).replace('T', ' ');
/** 功能名：标出原文行号。适用条件：已给定引文起止行。子功能：合并同一行或展示区间。不适用条件：不从引文反查位置。 */
const range = ([a, b]) => (a === b ? `第 ${a} 行` : `第 ${a}–${b} 行`);
/** 功能名：携带关联编号。适用条件：编号来自本次结果。子功能：转义后写入按钮属性。不适用条件：不是操作口令。 */
const attr = (id) => `data-ref="${h(id)}"`;
/** 功能名：整理会话选项。适用条件：会话有编号和名称。子功能：转为名称及原值。不适用条件：不截断编号。 */
const sid = (row) => ({ name: row.name, value: row.id });

/** 功能名：打开续接预览。适用条件：当前会话及本页或显式勾选的范围已确定。
 * 子功能：列出带入数量、字节上限、转述开关和手动导出入口。不适用条件：不自动发送给模型。 */
async function preview(c, session, selected, explicit) {
  const { showPanel, panelHead, panel, request, notice } = c;
  showPanel(
    panelHead('续接单预览') +
      `<div class="panel-body nb-preview">
    <h3>${h(session.name)}</h3><small>会话编号　${h(session.id)}</small>
    <p>${explicit ? '只核对勾选的 ' + selected.length + ' 条笔记。' : '只核对本页的 ' + selected.length + ' 条笔记，已处理的会跳过。'}
      原话和个人批注分开列出，不会自动发送。</p>
    <div class="nb-budget"><label class="check"><input type="checkbox" id="nb-retold">带上未核实的消息转述</label>
      <label>字节上限<select id="nb-limit">${[1024, 4096, 16384, 65536, 262144].map((n) => option(String(n), String(n), n === 16384)).join('')}</select></label></div>
    <div class="nb-report" role="status"></div>
    <textarea readonly id="nb-document" rows="11" spellcheck="false" aria-label="续接单正文"></textarea>
    <p class="tiny">复制给其他人或模型前请复核出处与隐私。带出的副本无法随原文一同撤回。</p>
    <div class="actions">${button('download', '下载 Markdown', 'paper') + button('copy', '复制续接单', 'link', 'primary')}</div>
  </div>`,
    true,
  );
  const box = panel.querySelector('.nb-preview');
  const report = box.querySelector('.nb-report');
  const area = box.querySelector('#nb-document');
  const buttons = box.querySelectorAll('[data-note]');
  let serial = 0;
  let last;
  /** 功能名：切换导出操作。适用条件：当前预览已挂载。子功能：同步复制和下载的禁用状态。不适用条件：不改变选择。 */
  const toggle = (v) => buttons.forEach((b) => (b.disabled = v));
  /** 功能名：重取续接内容。适用条件：预览条件更改或请求导出。
   * 子功能：按会话和字节上限重读，列出遗漏原因，只处理最后一次结果，导出时核对内容和入选编号。不适用条件：不把旧预览当作长期读取许可。 */
  async function refresh(exportAs) {
    const n = ++serial;
    const input = {
      action: 'resume_session',
      session: session.id,
      include_retold: box.querySelector('#nb-retold').checked,
      max_bytes: Number(box.querySelector('#nb-limit').value),
      limit: 50,
    };
    input.selected = selected;
    toggle(true);
    if (!exportAs) area.value = '';
    try {
      const r = await request(input);
      if (!box.isConnected || n !== serial) return;
      const same =
        last && last.markdown === r.markdown && last.included.join() === r.included.join();
      last = r;
      const reasons = Object.entries(r.omitted)
        .map(([k, v]) => status(k) + ' ' + v)
        .join('、');
      report.textContent =
        `带入 ${r.included.length} / ${r.total} 条 · ${r.bytes} 字节` +
        (reasons ? '　未带入　' + reasons : '');
      area.value = r.markdown;
      area.hidden = !r.markdown;
      if (!r.markdown) report.textContent += '。本次没有可以带出的笔记。';
      if (exportAs && !same) return notice('资料状态已变化，请重新核对预览。');
      if (!exportAs || !r.markdown) return;
      if (exportAs === 'download') {
        const link = document.createElement('a');
        link.href = URL.createObjectURL(
          new Blob([r.markdown], { type: 'text/markdown;charset=utf-8' }),
        );
        link.download = '灵枢会话续接单.md';
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 5000);
      } else {
        try {
          await navigator.clipboard.writeText(r.markdown);
          if (box.isConnected) notice('已复制，可粘贴到新会话');
        } catch {
          if (box.isConnected) {
            area.select();
            notice('已选中正文，请手动复制');
          }
        }
      }
    } catch (e) {
      if (!box.isConnected || n !== serial) return;
      area.value = '';
      report.textContent = '';
      last = null;
      c.fail(e);
    } finally {
      if (n === serial && box.isConnected) toggle(!last?.markdown);
    }
  }
  box.onchange = () => refresh();
  buttons.forEach((b) => (b.onclick = () => refresh(b.dataset.note)));
  await refresh();
}

/** 功能名：展示一则笔记。适用条件：已读取当前可见笔记及来源状态。
 * 子功能：分列原话、出处和批注，按状态开放勾选与改归属。不适用条件：不把个人批注列为原话。 */
function sheet(x, sessionTitle, selected, session, canBind) {
  const v = x.comment;
  const s = x.status;
  const ready = s === 'current';
  return `<article class="paper nb-sheet" data-entry="${h(x.id)}">
    <div class="spread"><div class="cluster">
      <span class="nb-category nb-${v.category}">${h(t[v.category])}</span>
      ${ready ? '' : `<span class="tag amber">${h(status(s))}</span>`}
      ${v.done ? `<span class="tag">${t.done}</span>` : ''}</div>
      ${
        session && !v.done && ['current', 'retold'].includes(s)
          ? `<label class="check"><input type="checkbox" name="nb-select" value="${h(x.id)}" ${selected.has(x.id) ? 'checked' : ''}>选入续接单</label>`
          : ''
      }
    </div>
    <button class="nb-title" data-note="read">${h(x.title)} ${icon('right', 15)}</button>
    <blockquote dir="auto">${h(x.quote)}</blockquote>
    <button class="nb-cite" data-note="read">${icon('link', 14)}${t.original} · 第 ${x.revision} 批 · ${range(x.lines)}</button>
    ${v.locator ? `<div class="nb-meta">自填出处　${h(v.locator)}</div>` : ''}
    ${v.remark ? `<p class="nb-remark"><b>${t.memo}</b>${h(v.remark)}</p>` : ''}
    ${v.follow ? `<p class="nb-remark nb-follow"><b>${t.next}</b>${h(v.follow)}</p>` : ''}
    ${s === 'moved' ? `<p class="caution">原文更换了会话归属。请核对后再将这条笔记归入当前会话。</p>` : ''}
    <div class="nb-bottom"><small>${h(stamp(x.updated))} · ${h(ui.origins[x.origin])} · ${h(x.source)}</small>
      ${sessionTitle && !session ? button('session', sessionTitle, 'message', 'link', attr(x.session)) : ''}
    </div>
    <div class="cluster nb-actions">
      ${button('edit', '编辑', 'edit', 'subtle')}
      ${!x.filed_session && s !== 'moved' && canBind ? button('assign', '归入会话', 'message', 'subtle') : ''}
      ${button('done', v.done ? '恢复跟进' : '标为已处理', v.done ? 'undo' : 'check', 'subtle')}
      ${s === 'moved' && canBind ? button('rebind', '确认新归属', 'link') : ''}
      ${button('forget', '移除', 'close', 'link')}
    </div></article>`;
}

/** 功能名：展示会话记录与停留位置。适用条件：已取得一个会话的当前版本分页。
 * 子功能：按入库顺序标序号、阅读位置与后续条数。不适用条件：阅读位置不表示已完成。 */
function timeline(tl, data) {
  const { start, total, index, newer, position, rows } = tl;
  return `<section class="nb-log paper">
    <div class="nb-log-head"><h2>${t.records}</h2><small>按原文入库顺序排列 · 只列当前版本</small></div>
    ${upgrade(data)}
    ${start ? button('earlier', '前面的记录', 'left', 'link') : ''}
    <ol start="${start + 1}">${rows
      .map(
        (r, i) =>
          `<li class="${r.target === position ? 'nb-at' : ''}">
       <span class="nb-num">${start + i + 1}</span>
       <button data-note="detail" ${attr(r.target)}><b>${h(r.title)}</b>
       <small>${h(stamp(r.time))} · 第 ${r.revision} 批</small></button>
       ${
         start + i === index
           ? button('unmark', '清除停留位置', 'undo', 'link')
           : button('mark', t.mark, 'pin', 'link', attr(r.target))
       }
      </li>`,
      )
      .join('')}</ol>
    ${start + rows.length < total ? button('later', '后面的记录', 'right', 'link') : ''}
    ${position ? `<p class="tiny">阅读位置只为下次定位，后续有 ${newer} 条当前记录。</p>` : ''}
  </section>`;
}

/** 功能名：装配笔记与会话页。适用条件：宿主传入当前快照、筛选条件与操作接口。
 * 子功能：分页列出笔记和原件，绑定勾选、编辑、阅读及续接操作，丢弃过时响应。不适用条件：回看时或会话不可见时不改查其他会话。 */
export async function mountNotebook(c) {
  const { main, heading, data, state, request, notice, openBook, active, byId } = c;
  if (c.past) {
    main.innerHTML = heading(
      ui.views.notebook,
      '请回到今天，再核对当前会话和可用原文。',
      c.btn('today', '回到今天', 'undo'),
    );
    return;
  }
  const { session, target, phrase, category, filter, offset = 0, start } = state;
  let out;
  try {
    out = await request({
      action: 'notebook',
      session,
      target,
      phrase,
      category,
      state: filter,
      offset,
      start,
      limit,
    });
  } catch (e) {
    if (!active()) return;
    if (e.code !== 'session_missing') throw e;
    main.innerHTML = heading(
      '该会话当前不可见',
      '没有切换到其他会话。请核对原文版本和启用的部件。',
      c.btn('view', t.all, 'notebook', '', 'notebook'),
    );
    return;
  }
  if (!active()) return;
  const sessions = out.sessions;
  const labels = codeLabels(sessions.map(sid));
  const names = new Map(sessions.map((r) => [r.id, labels(sid(r))]));
  const group = sessions.find((g) => g.id === session);
  const tl = out.timeline;
  // Stay with the reader when the first clip makes the notes tab nonempty.
  if (group) state.tab ??= group.notes ? 'clips' : 'log';
  const log = session && state.tab === 'log';
  const selected = (state.selected ||= new Set());
  const choices = { all: '全部状态', open: '跟进中', done: t.done, review: t.review };
  const markers = [
    { title: t.all, count: out.count },
    ...sessions.map((r) => ({
      title: r.name,
      count: r.notes,
      id: r.id,
      rows: r.count,
      at: r.position,
    })),
  ];
  const scoped = !!(phrase || category || filter || target);
  const canPaste = data.plugins.some(
    (p) => p.enabled && p.id === 'diary' && p.filing && p.kinds.includes('message'),
  );
  const paste = canPaste ? button('paste', session ? t.append : t.paste, 'addnote', 'primary') : '';
  const native = canPaste && session ? button('native', '在本会话记一笔', 'plus') : '';
  const toolbar = `<div class="cluster">${session && !log && (out.entries.length || selected.size) ? button('preview', t.make, 'paper') : ''}${paste}</div>`;
  const top = group
    ? `<header class="nb-session paper">
    <div><p class="nb-kicker">当前会话 · ${group.count} 条原文</p><div class="spread"><h2>${h(names.get(session))}</h2>${native}</div></div>
    ${
      tl.position
        ? `<div class="nb-position">${icon('pin', 17)}<div><small>上次停在第 ${tl.index + 1} 条 · 后面还有 ${tl.newer} 条</small>
       <button data-note="detail" ${attr(tl.position)}>${h(byId.get(tl.position)?.title || t.original)}</button></div>
       ${button('continue', '接着读', 'arrow', 'subtle')}</div>`
        : '<small>在会话记录中标记“读到这里”，下次就能从原处继续。</small>'
    }
    <div class="nb-tabs"><button data-note="clips" aria-pressed="${!log}">${icon('notebook', 16)} 重点笔记 · ${group.notes}</button>
      <button data-note="log" aria-pressed="${!!log}">${icon('message', 16)} ${t.records} · ${group.count}</button></div>
    </header>`
    : '';
  const source = target
    ? `<div class="spread paper nb-source"><b>来自　${h(byId.get(target)?.title || '原文已不可见')}</b>${button('all', t.all, 'left', 'link')}</div>`
    : '';
  const search = `<form id="note-find" role="search">
    <label>${icon('search', 16)}<input name="phrase" aria-label="搜索笔记" placeholder="搜引文、出处或批注" value="${h(phrase || '')}" maxlength="256"></label>
    <select aria-label="笔记类型" name="category">${option('', '全部类型') + categories.map((k) => option(k, t[k], k === category)).join('')}</select>
    <select aria-label="笔记状态" name="state">${Object.entries(choices)
      .map(([v, k]) => option(v, k, filter === v))
      .join('')}</select>
    <button class="btn" type="submit">查找</button>
    </form>
    <div class="nb-results"><span>共 ${out.total} 条笔记${selected.size ? ' · 已选 ' + selected.size + ' 条' : ''}</span>
    ${scoped ? button('clear', '清空筛选', 'undo', 'link') : ''}${button('reset', '取消勾选', 'close', 'link', selected.size ? '' : 'hidden')}</div>`;
  const blank = `<div class="nb-empty paper"><div>${icon('notebook', 32)}</div>
    <h2>${scoped ? '没有符合条件的笔记' : '读到重要的地方，留下一句原话'}</h2>
    <p>${scoped ? '可以减少筛选条件，或重新查看可见原文。' : '打开原文，划选一段，点「加入笔记」。下次能跳回原处，继续当时的问题。'}</p>
    <div class="cluster">${
      scoped
        ? button('clear', '清空筛选', 'undo')
        : session
          ? button('log', '查看会话记录', 'message')
          : c.btn('view', '去分类目录', 'folder', '', 'search')
    }
    </div></div>`;
  const cards = out.entries
    .map((x) =>
      sheet(
        x,
        names.get(x.session),
        selected,
        session,
        byId.get(x.target)?.state === 'live' && !byId.get(x.target)?.archived,
      ),
    )
    .join('');
  const pager = `<div class="spread">${offset ? button('prev', '上一页', 'left') : '<span></span>'}
      ${offset + limit < out.total ? button('next', '下一页', 'right') : ''}</div>`;
  main.innerHTML =
    heading(
      ui.views.notebook,
      '留住原话和自己的判断。选择一场会话，查看进度或整理续接单。',
      toolbar,
    ) +
    `<div class="nb-layout">
      <nav class="paper nb-sidebar" aria-label="按会话查看">
        <p class="nb-kicker">会话 · ${sessions.length}</p>
        ${sessions.length > 6 ? '<input type="search" aria-label="查找会话" placeholder="会话名或编号">' : ''}
        <div class="nb-groups">${markers
          .map(
            ({ title, id, count, rows, at }) =>
              `<button data-note="${id ? 'session' : 'all'}" ${id ? attr(id) : ''} aria-pressed="${!target && session === id}">
            ${icon(id ? (at ? 'pin' : 'message') : 'notebook', 17)}<span><b>${h(title)}</b>
            ${id ? `<small>${h(names.get(id).slice(title.length + 3))} · ${rows} 条原文</small>` : ''}</span>
            <em>${count}</em></button>`,
          )
          .join('')}</div>
        ${sessions.length ? '' : '<p class="tiny">摘录时可以新建会话，也可以在原文的「整理分类」中指定会话。</p>'}
      </nav>
      <div class="nb-work">${source}${top}
      ${log ? timeline(tl, data) : search + (cards || blank) + pager}</div>
    </div>`;
  const board = main.querySelector('.nb-layout');
  // All listeners are bound to this render and discarded on any context change.
  const find = board.querySelector('#note-find');
  if (find) {
    find.onchange = (e) => {
      if (e.target.tagName === 'SELECT') find.requestSubmit();
    };
    find.onsubmit = (e) => {
      e.preventDefault();
      const q = new FormData(find);
      openBook({
        session,
        target,
        phrase: q.get('phrase').trim(),
        category: q.get('category') || undefined,
        filter: q.get('state') === 'all' ? undefined : q.get('state'),
        tab: 'clips',
      });
    };
  }
  const searchGroup = board.querySelector('.nb-sidebar input');
  if (searchGroup)
    searchGroup.oninput = () => {
      const q = searchGroup.value.trim().toLowerCase();
      board.querySelectorAll('.nb-groups [data-ref]').forEach((b) => {
        b.hidden = !(b.textContent + b.dataset.ref).toLowerCase().includes(q);
      });
    };
  const groupList = board.querySelector('.nb-groups');
  const current = groupList.querySelector('[aria-pressed=true]');
  if (current) {
    const r = current.getBoundingClientRect(),
      box = groupList.getBoundingClientRect();
    if (r.left < box.left || r.right > box.right) groupList.scrollLeft += r.left - box.left;
    if (r.top < box.top || r.bottom > box.bottom) groupList.scrollTop += r.top - box.top;
  }
  /** 功能名：带条件重绘笔记页。适用条件：当前筛选仍适用。子功能：合并本次变化并重新请求。不适用条件：不写账本。 */
  const redraw = (params) => openBook({ ...state, ...params });
  const selectedBar = board.querySelector('.nb-results span');
  board.querySelectorAll('input[name=nb-select]').forEach((b) => {
    b.onchange = () => {
      if (b.checked && selected.size >= 50) {
        b.checked = false;
        return notice('一次最多勾选 50 条');
      }
      if (b.checked) selected.add(b.value);
      else selected.delete(b.value);
      board.querySelector('[data-note=reset]').hidden = !selected.size;
      selectedBar.textContent =
        '共 ' + out.total + ' 条笔记' + (selected.size ? ' · 已选 ' + selected.size + ' 条' : '');
    };
  });
  /** 功能名：处理笔记操作的回执。适用条件：动作已选定，确认框操作还须指明原面板。
   * 子功能：提交后核对归属，重置选择并更新列表，列表回执遇到新草稿则等它关闭。不适用条件：不代替新草稿提交或取消。 */
  async function apply(input, msg, owner, token = crypto.randomUUID()) {
    let saved;
    try {
      saved = await c.write(input, token, owner);
    } finally {
      // 列表回执可能迟于新草稿。等草稿自行关闭后再刷新，错误提示也留给原页面。
      while (!owner && active() && c.panel.open) {
        await new Promise(resolve => c.panel.addEventListener('close', resolve, { once: true }));
      }
    }
    if (!saved || !active() || (owner && (!c.panel.open || !c.panel.contains(owner)))) return;
    state.selected = new Set();
    if (['mark', 'unmark'].includes(input.action)) state.start = undefined;
    if (out.entries.length === 1 && offset) state.offset = offset - limit;
    if (owner) c.dismiss();
    await c.load();
    if (!c.panel.open) notice(msg);
  }
  /** 功能名：执行笔记页选定操作。适用条件：已取得页面按钮和本轮记录。
   * 子功能：按操作切换会话、翻页、编辑、查看原件或确认变更。不适用条件：移除和改归属须再次确认，笔记处理状态不代表原事项结案。 */
  async function act(b) {
    const { note: k, ref } = b.dataset;
    const id = b.closest('[data-entry]')?.dataset.entry;
    const x = out.entries.find((r) => r.id === id);
    if (k === 'all') return openBook({});
    if (k === 'session') return openBook({ session: ref });
    if (k === 'clear') return openBook({ session, tab: 'clips' });
    if (k === 'reset') return redraw({ selected: new Set() });
    if (k === 'paste') return editor(c, { session });
    if (k === 'native') return c.record({ id: group.id, name: group.name });
    if (k === 'preview')
      return preview(
        c,
        group,
        selected.size ? [...selected] : out.entries.map((x) => x.id),
        selected.size > 0,
      );
    if (k === 'clips' || k === 'log') return redraw({ tab: k });
    if (k === 'continue') return redraw({ tab: 'log', start: undefined });
    if (k === 'prev' || k === 'next')
      return redraw({ offset: offset + (k === 'prev' ? -limit : limit) });
    if (k === 'earlier' || k === 'later')
      return redraw({ start: Math.max(0, tl.start + (k === 'earlier' ? -limit : limit)) });
    if (k === 'read') return c.detail(x.target, x);
    if (k === 'detail') return c.detail(ref);
    if (k === 'edit' || k === 'assign') return editor(c, { item: x });
    if (k === 'done')
      return apply(
        { action: 'edit', id, comment: { ...x.comment, done: !x.comment.done } },
        x.comment.done ? '已恢复跟进' : '只标记了笔记，原事项保持不变',
      );
    if (k === 'mark') return apply({ action: k, session, target: ref }, '阅读位置已保存');
    if (k === 'unmark') return apply({ action: k, session }, '已清除阅读位置');
    if (k === 'forget' || k === 'rebind') {
      const remove = k === 'forget';
      const title = remove ? '移除这条笔记？' : '将批注带到当前会话？';
      const msg = remove
        ? '原文和会话分类会保留。旧批注仍在本机账本中。'
        : '原文当前归属为「' +
          (names.get(x.filed_session) || t.loose) +
          '」。确认后，批注也会归入此处。';
      c.showPanel(
        c.panelHead(title) +
          `<div class="panel-body"><h3>${h(x.title)}</h3>
        <p>${h(msg)}</p><div class="actions">${
          c.btn('dismiss', '取消') +
          button('confirm', remove ? '确认移除' : '确认新归属', '', remove ? 'danger' : 'primary')
        }</div></div>`,
      );
      const owner = c.panel.querySelector('.panel-body');
      const confirm = owner.querySelector('[data-note=confirm]');
      const token = crypto.randomUUID();
      confirm.onclick = async () => {
        if (confirm.disabled || !active()) return;
        confirm.disabled = true;
        try {
          await apply({ action: k, id }, remove ? '笔记已移除，原文仍在' : '已更新归属', owner, token);
        } catch (err) {
          if (!c.panel.open || !c.panel.contains(owner)) return;
          confirm.disabled = false;
          c.fail(err);
        }
      };
    }
  }
  main.querySelectorAll('[data-note]').forEach((b) => {
    b.onclick = async () => {
      if (b.disabled || !active()) return;
      b.disabled = true;
      try {
        await act(b);
      } catch (e) {
        if (active()) c.fail(e);
      } finally {
        if (b.isConnected) b.disabled = false;
      }
    };
  });
}
