import { esc as h, icon as i } from './icons.js';
import { skills, attention } from './practices.js';

const phases = [
  ['识别变化', 'edit', '新消息改变了哪一条记录？'],
  ['主动补证', 'search', '从缺口出发，沿条件和关联事项继续查找。'],
  ['分层调阅', 'paper', '按需读取地址、原文或完整依据。'],
  ['知识演化', 'library', '把原始材料整理成有出处、可更正的条目。'],
  ['技能资产', 'skills', '把通过复核的经验整理成可独立检验的清单。'],
  ['关注反馈', 'heart', '试算个人偏好与情绪对检索顺序的影响。'],
];
const terms = {
  correct: '纠正原记录',
  reschedule: '改期',
  challenge: '补充反证',
  withdraw: '撤回',
  close: '结束约定',
  cancel: '取消安排',
  update: '从此变更',
  opt_out: '原话中有不记录的要求。',
  unconfirmed: '原话里有待核实的说法或事后否定。',
  uncertain: '有疑问、否定或转述，暂不提出变更。',
  no_cue: '没有识别到明确的变更说法。',
  no_target: '当前范围没有可供修改的原记录。',
  mixed: '这句话包含多种变化，请拆开核对。',
  unavailable: '当前无法取用',
  superseded: '已有新版',
  expired: '已到期',
  challenged: '存在反证',
  closed: '已结案',
  unverified: '还需核实',
  no_route: '缺完整依据',
  clear: '可核对',
  incomplete: '缺材料',
  blocked: '当前没有可用依据',
  budget: '阅读预算不足',
  limit: '已到查找上限',
  grounded: '依据齐备',
  alternative: '另一套依据可用',
  review: '需要复核',
  ready: '已取到',
  partial: '已取到必需项',
  located: '已定位依据',
  gaps: '还有缺口',
  leads: '找到线索',
  original_required: '请只选当前事项中可核对的直接原文。',
  stale_target: '上一版已变化，请重新选择。',
  address: '地址',
  original: '原文',
  evidence: '完整依据',
};
const targetReasons = {
  title: '标题命中',
  time: '含时间安排',
  place: '含地点',
  person: '含人员信息',
  amount: '含金额',
  terms: '措辞相关',
  recent: '同一事项',
};
const label = (s) => terms[s] || '待核对';
const option = (v, name, picked = false) =>
  `<option value="${h(v)}" ${picked ? 'selected' : ''}>${h(name)}</option>`;
const submit = (name, icon = 'arrow', cls = 'primary') =>
  `<button type="submit" class="btn ${cls}">${i(icon, 16)}${h(name)}</button>`;
const action = (id, name, icon = 'right', cls = '') =>
  `<button type="button" class="btn ${cls}" data-go="${h(id)}">${i(icon, 16)}${h(name)}</button>`;
const title = (icon, name, extra = '') =>
  `<div class="ev-title"><h2>${i(icon, 19)}${h(name)}</h2>${extra}</div>`;
const tip = (text, warn = false) =>
  `<div class="ev-tip ${warn ? 'caution' : ''}">${i(warn ? 'warn' : 'lock', 16)}<span>${h(text)}</span></div>`;
const explain = (title, desc) => `<div class="ev-copy"><b>${h(title)}</b><p>${h(desc)}</p></div>`;
const lines = (text) =>
  text
    .split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
const token = () => crypto.randomUUID();
const values = (f) => Object.fromEntries(new FormData(f));
const stop = Symbol('unmounted');

export function mountEvolution(ui) {
  const { main, selection: s, data, byId, heading, empty, btn, isPast, on } = ui;
  const live = ui.records.filter((r) => r.state === 'live' && !r.archived);
  const events = [...new Set(live.map((r) => r.event))];
  if (!events.length && data.followups.skills.length) s.tab = 4;
  if (isPast() || (!events.length && s.tab !== 4)) {
    main.innerHTML =
      heading('记忆演化', '在当前资料上核对和修订。') +
      (isPast()
        ? empty('正在回看过去', '请先切回今天，再核对当前版本。', btn('today', '回到今天', 'undo'))
        : empty(
            '还没有可用的事项',
            '先记下一个有明确主题的事件或启用部件。',
            data.plugins.some((p) => p.enabled)
              ? btn('new', '记一笔', 'plus', 'primary')
              : btn('view', '管理插件', 'plugin', '', 'plugin'),
          ));
    return () => {};
  }
  const tab = s.tab ?? 0;
  const fallback = data.demo && tab === 0 ? '读书会' : '周报交接';
  if (!events.includes(s.event)) s.event = events.includes(fallback) ? fallback : events[0];
  const event = s.event || '';
  const rows = live.filter((r) => r.event === event);
  if (!rows.some((r) => r.id === s.id)) s.id = '';
  let attached = true,
    serial = 0,
    saving = false;
  const $ = (selector) => main.querySelector(selector);
  const choice =
    tab === 4
      ? ''
      : `<label class="ev-event">当前事项<select id="evo-event">${events.map((e) => option(e, e, e === event)).join('')}</select></label>`;
  const nav = phases
    .map(
      ([name, icon], index) =>
        `<button type="button" data-evo-tab="${index}" aria-pressed="${index === tab}"><span>${i(icon, 17)}</span>${name}</button>`,
    )
    .join('');
  main.innerHTML =
    heading('记忆演化', phases[tab][2], choice) +
    `<div class="ev"><nav class="ev-nav" aria-label="演化步骤">${nav}</nav><div class="ev-layout">
    <section id="ev-input" class="paper"></section>
    <section id="ev-output" class="paper" aria-label="复核结果" aria-live="polite"></section>
  </div><div class="ev-error" role="alert" hidden></div></div>`;
  const left = $('#ev-input'),
    right = $('#ev-output');
  const error = $('.ev-error');
  function move(tabNext, id = '', eventNext = event) {
    if (!attached || saving) return;
    if (eventNext !== event) delete s.query;
    if (tabNext !== 4) delete s.asset;
    Object.assign(s, { tab: tabNext, id, event: eventNext });
    delete s.prefill;
    ui.navigate('evolution');
  }
  function problem(err) {
    if (!attached || err === stop) return;
    const stale = ['stale_snapshot', 'stale_settings', 'paused'].includes(err.code);
    error.innerHTML =
      h(err.message || '未能连接工作台，请重新核对当前资料。') +
      (stale ? btn('reload', '刷新核对', 'refresh') : '');
    error.hidden = false;
    error.scrollIntoView({ block: 'nearest' });
  }
  const perform = (fn) => async (e) => {
    e?.preventDefault();
    if (saving || !attached) return;
    error.hidden = true;
    try {
      await fn(e);
    } catch (err) {
      problem(err);
    }
  };
  const form = (q, fn) => {
    const f = $(q);
    f.onsubmit = perform(() => fn(values(f), f));
  };
  const tap = (id, fn) => {
    const button = $(`[data-go="${id}"]`);
    if (button) button.onclick = perform(fn);
  };
  // A completed read may refer to another draft, another target, or a tab
  // that was just closed. Ignore late errors as well as late successes.
  const invalidate = () => {
    serial++;
    error.hidden = true;
  };
  const latest = async (pending) => {
    const n = ++serial;
    let result;
    try {
      result = await pending;
    } catch (err) {
      if (n !== serial || !attached) throw stop;
      throw err;
    }
    if (n !== serial || !attached) throw stop;
    return result;
  };
  const ask = (input) => latest(ui.request(input));
  const detail = (id) => latest(ui.detail(id));
  function dirty(f, fn) {
    f.addEventListener('input', () => {
      invalidate();
      fn();
    });
  }
  const save = async (input, notice, after = () => {}) => {
    if (saving || !attached) return;
    saving = true;
    main.querySelector('.ev').setAttribute('inert', '');
    try {
      const result = await ui.request({ ...input, token: token() });
      if (attached) after(result);
      await ui.reload();
      ui.notice(notice + (data.demo ? ' · 仅此示例' : ''));
    } finally {
      saving = false;
      if (attached) main.querySelector('.ev')?.removeAttribute('inert');
    }
  };
  const select = (list, chosen, blank = '') =>
    (blank ? option('', blank, !chosen) : '') +
    list.map((r) => option(r.id, `${r.title} · ${ui.batchLabel(r)}`, chosen === r.id)).join('');
  const refs = (ids) => `<div class="cluster ev-refs">${ids.map(ui.jump).join('')}</div>`;
  const show = () => {
    if (matchMedia('(max-width: 760px)').matches) right.scrollIntoView({ block: 'start' });
  };
  main.querySelectorAll('[data-evo-tab]').forEach((b) => {
    b.disabled = !events.length && +b.dataset.evoTab !== 4;
    b.onclick = () => move(+b.dataset.evoTab, s.id);
  });
  if ($('#evo-event')) $('#evo-event').onchange = (e) => move(tab, '', e.target.value);
  const ctx = {
    ...ui,
    $,
    event,
    s,
    rows,
    events,
    live,
    left,
    right,
    ask,
    detail,
    dirty,
    invalidate,
    latest,
    tap,
    form,
    perform,
    save,
    show,
    move,
    select,
    refs,
    option,
    action,
    submit,
    title,
    tip,
    explain,
    lines,
  };
  if (((tab === 3 || tab === 4) && !on('library')) || (tab === 5 && !on('contacts'))) {
    $('.ev-layout').innerHTML = empty(
      '对应的记忆部件未启用',
      tab === 5 ? '关注设置保存在联系人中。' : '知识与技能保存在图书馆中。',
      btn('view', '管理插件', 'plugin', '', 'plugin'),
    );
  } else {
    perform(() => [changes, inquiry, read, knowledge, skills, attention][tab](ctx))();
  }
  return () => {
    attached = false;
    serial++;
  };
}

async function changes(c) {
  const {
    left,
    right,
    rows,
    s,
    event,
    data,
    $,
    ask,
    detail,
    form,
    tap,
    refs,
    select,
    tag,
    save,
    show,
    dirty,
    move,
    perform,
  } = c;
  const example = data.demo && event === '读书会' && rows.some((r) => r.id === 'club');
  const seed = s.prefill ?? (example ? '读书会改到周六下午五点，地点还在老书店。' : '');
  delete s.prefill;
  left.innerHTML =
    title('edit', '新消息', tag('只读分析', 'good')) +
    `<form id="ev-change" class="ev-stack">
    <label>对照哪条记录<select name="focus">${select(rows, s.id, '在当前事项里查找')}</select></label>
    <label>收到的原话<textarea name="message" rows="4" required maxlength="4000" placeholder="例如，刚才时间写错了，应该是下午五点。">${h(seed)}</textarea></label>
    ${example ? `<div class="ev-chips"><small>试一试</small>${['改期', '纠错', '撤回', '反证', '疑问'].map((x, n) => `<button type="button" data-sample="${n}">${x}</button>`).join('')}</div>` : ''}
    ${submit('识别变化', 'search')}</form>
    ${tip('识别只提出候选。确认后会把原话和整理过的正文分开保存。')}`;
  const f = $('#ev-change');
  const standby = () => {
    right.innerHTML =
      title('clock', '当前记录', tag(`${rows.length} 条`)) +
      refs(rows.slice(0, 8).map((r) => r.id)) +
      explain('哪些结论会受影响？', '输入消息后，这里会显示变更类型和可能失去依据的条目。');
  };
  standby();
  async function review(v, scroll = false) {
    const args = { event, message: v.message, ...(v.focus ? { focus: v.focus } : {}) };
    const result = await ask({ action: 'suggest', ...args });
    if (!result.candidates.length) {
      const skip = result.status === 'opt_out';
      const help = skip
        ? '本次不提出变更，也不会撤回已经保存的记录。'
        : result.status === 'unconfirmed'
          ? '请先核实来源和适用范围，再决定是否采纳。'
          : '请核对原话和事项，或换一种更明确的说法。';
      right.innerHTML =
        title('search', '暂不修改', tag('没有写入')) +
        explain(label(result.status), help) +
        (skip
          ? action('discard', '清空这次输入', 'undo')
          : refs(rows.slice(0, 5).map((r) => r.id)));
      if (skip)
        tap('discard', () => {
          const message = f.elements.message;
          message.value = '';
          message.dispatchEvent(new Event('input', { bubbles: true }));
          message.focus();
        });
    } else {
      const choose = result.status === 'choose';
      right.innerHTML =
        title('target', '变更候选', tag(choose ? '请选择对象' : '等待确认', 'amber')) +
        `<div class="ev-picks">${result.candidates.map((p, n) => `<button type="button" data-pick="${n}" aria-pressed="false"><span class="grow"><b>${h(c.caption(p.target))}</b><small>${h(label(p.relation))} · 线索“${h(p.cue)}” · ${targetReasons[p.reason]}</small></span>${i('right', 16)}</button>`).join('')}</div>${result.omitted ? `<p>还有 ${result.omitted} 条候选，请缩小对照范围。</p>` : ''}<div id="ev-decision"></div>`;
      const cards = [...right.querySelectorAll('[data-pick]')];
      async function open(index) {
        cards.forEach((b, j) => b.setAttribute('aria-pressed', String(j === index)));
        $('#ev-decision').replaceChildren();
        const choice = result.candidates[index],
          old = await detail(choice.target);
        const close = choice.relation === 'close',
          drop = choice.relation === 'withdraw' || close,
          counter = choice.relation === 'challenge',
          promise = old.card.kind === 'promise' && !counter;
        const note = {
          correct: '更正会回到原记录的生效时间。',
          reschedule: '原安排保留在过去，从现在起采用新安排。',
          update: '从现在开始生效，过去的版本可以回看。',
          close: '从现在起结束承诺，包括预先设置的后续版本。以往的记录仍可回看。',
          cancel: '保留过去的有效安排。请确认取消后当前应显示的完整状态。',
          withdraw: '撤回后，往回查看也无法再取用该版本。账本仍保留记录。',
          challenge: '另存一条反证，原话和原论证继续保留，冲突需要复核。',
        }[choice.relation];
        const preset =
          example &&
          choice.target === 'club' &&
          v.message === seed &&
          seed.startsWith('读书会改到周六下午五点') &&
          !counter;
        $('#ev-decision').innerHTML = `<div class="ev-chain">
          <section><small>原记录 · 第 ${old.card.revision} 批</small><p class="raw-message">${h(old.body)}</p></section>
          <section><small>${h(label(choice.relation))}</small><p>${h(note)}</p>${choice.excerpt !== v.message ? `<p>相关原话 · ${h(choice.excerpt)}</p>` : ''}</section>
          <section><small>可能失去依据 · ${choice.affected.length} 条</small>${choice.affected.length ? refs(choice.affected) : '<p>当前没有其他结论只依赖这份材料。</p>'}</section>
          ${choice.unreadable.length ? '<section><small>备用原件已归档 · ' + choice.unreadable.length + ' 条</small><p>结论仍有支持，但本次变更后将无法调齐可读原件。</p>' + refs(choice.unreadable) + '</section>' : ''}
        </div>
        <form class="ev-stack" id="ev-confirm">${
          drop
            ? `<label class="check"><input type="checkbox" required>我已核对${close ? '结案' : '撤回'}范围</label>`
            : `<label>${counter ? '反证标题' : '新标题'}<input name="title" required maxlength="96" value="${h(preset ? '读书会改到五点' : counter ? '' : event + ' · 新记录')}"></label>
          <label>${counter ? '核实过的反证原文' : '确认后的完整正文'}<textarea name="body" rows="3" required maxlength="16000" placeholder="请补全仍适用的时间、地点和条件">${h(preset ? '周六读书会下午五点开始，地点还在老书店。' : '')}</textarea></label>
          ${promise ? `<label>新的期限<input type="datetime-local" name="due" ${old.card.due ? 'required' : ''} value="${h(old.card.due?.slice(0, 16) || '')}"></label>` : ''}`
        }
          ${submit(close ? '确认结束约定' : drop ? '确认撤回' : counter ? '确认添加反证' : '确认保存新版', 'check', drop ? 'danger' : 'primary')}</form>`;
        form('#ev-confirm', async (fields) => {
          const edit = drop
            ? {}
            : {
                title: fields.title,
                body: fields.body,
                ...(fields.due ? { due: fields.due + ':00' + data.now.slice(-6) } : {}),
              };
          await save(
            {
              action: 'confirm_change',
              event,
              message: v.message,
              target: choice.target,
              fingerprint: choice.fingerprint,
              ...edit,
            },
            '已记录变化',
            (result) => {
              s.tab = 1;
              s.id = choice.affected[0] || choice.unreadable[0] || result.ids[0] || '';
            },
          );
        });
      }
      cards.forEach((b, j) => (b.onclick = perform(() => open(j))));
      if (!choose) await open(0);
    }
    if (scroll) show();
  }
  let timeout;
  form('#ev-change', (v) => {
    clearTimeout(timeout);
    return review(v, true);
  });
  dirty(f, () => {
    standby();
    clearTimeout(timeout);
    timeout = setTimeout(() => {
      if (f.isConnected && f.elements.message.value.trim()) perform(() => review(values(f)))();
    }, 450);
  });
  left.querySelectorAll('[data-sample]').forEach(
    (b) =>
      (b.onclick = perform(() => {
        clearTimeout(timeout);
        f.elements.message.value = [
          '读书会改到周六下午五点，地点还在老书店。',
          '更正，之前写错了，本来就定在五点。',
          '我撤回上一条读书会通知。',
          '书店回电与原通知不符，周六闭店。',
          '要不要把读书会改到五点？',
        ][+b.dataset.sample];
        return review(values(f), true);
      })),
  );
  if (seed) await review(values(f));
}

function starting(c) {
  return c.s.id || c.rows.find((r) => r.paths.length)?.id || c.rows[0]?.id;
}
async function inquiry(c) {
  const {
    left,
    right,
    event,
    rows,
    events,
    ask,
    refs,
    move,
    byId,
    select,
    form,
    tap,
    tag,
    show,
    dirty,
    $,
  } = c;
  const start = starting(c);
  const related = events.filter((x) => x !== event);
  left.innerHTML =
    title('target', '要核实的事') +
    `<form id="ev-trace" class="ev-stack">
    <label>从哪条记录出发<select name="target">${select(rows, start, '只按条件查找')}</select></label>
    <label>还缺什么条件<textarea name="terms" rows="3" maxlength="1552" placeholder="每行一个词组，最多 16 个。可留空，自动沿已登记依据查找。"></textarea></label>
    <div class="ev-pair"><label>线索来自<select name="origin"><option value="">记录或观察</option><option value="observed">仅直接观察</option><option value="stated">仅本人陈述</option></select></label>
      <label>最多查找几步<input type="number" name="steps" min="0" max="512" value="32" required></label></div>
    ${
      related.length
        ? `<details class="ev-fold"><summary>允许查找的关联事项</summary><p>只有标签或已登记的依据能连到所选事项，才会继续查找。最多两跳。</p>
     <div class="ev-checks">${related.map((x, j) => `<label><input type="checkbox" name="related" value="${j}">${h(x)}</label>`).join('')}</div></details>`
        : ''
    }
    ${c.data.demo && event === '周报交接' && related.includes('文件交付') ? action('bridge', '试查关联的交付试验', 'link', 'link') : ''}
    ${submit('查找依据', 'search')}</form>${tip('一步查一条引用，或在一个事项内查一个条件。线索只供复核，不会自动写进结论。')}`;
  const f = $('#ev-trace');
  const report = async (v, scroll) => {
    const targets = v.target ? [v.target] : [];
    const conditions = [...new Set(lines(v.terms))].map((term) => ({
      term,
      ...(v.origin ? { origin: v.origin } : {}),
    }));
    if (!targets.length && !conditions.length)
      throw new Error('请选一条记录，或填入至少一个需要查找的条件。');
    const may = new FormData(f).getAll('related').map((n) => related[+n]);
    if (may.length > 16) throw new Error('一次最多允许查找 16 个关联事项。');
    const t = await ask({
      action: 'trace',
      event,
      targets,
      conditions,
      related: may,
      max_steps: +v.steps,
    });
    const all = [
      ...new Set([...t.gaps.flatMap((g) => g.leads), ...t.searches.flatMap((r) => r.leads)]),
    ];
    const sections = t.gaps
      .map(
        (g) => `<div class="ev-item">
       <small>${g.route ? '第 ' + g.route + ' 套依据' : '核对结果'} · ${label(g.reason)}</small>
       ${g.reference ? refs([g.reference]) : '<p>这份材料当前不可取用。</p>'}
       ${g.leads.length ? `<p>${g.reason === 'challenged' ? '请复核反证' : '找到后续版本，请核实能否接替原依据'}</p>${refs(g.leads)}` : ''}</div>`,
      )
      .join('');
    const addresses = t.addresses
      .map(
        (r) => `<div class="ev-item">${c.jump(r.id)}
       ${r.via.length ? `<p>需同时核对以下 ${r.via.length} 条</p>${refs(r.via)}` : '<small>已定位直接原文</small>'}</div>`,
      )
      .join('');
    const searches = t.searches
      .map(
        (q) => `<div class="ev-item">
      <small>${h(q.event)} · 查找“${h(q.condition.term)}”</small>
      ${q.via.length ? `<p>沿关联记录进入</p>${refs(q.via)}` : ''}
      ${q.leads.length ? refs(q.leads) : '<p>未获得符合条件的线索。</p>'}
      ${q.omitted ? `<small>还有 ${q.omitted} 条超出上限</small>` : ''}</div>`,
      )
      .join('');
    right.innerHTML =
      title(
        'search',
        label(t.status),
        tag(`用去 ${t.steps} 步`, t.gaps.length || t.truncated ? 'amber' : 'good'),
      ) +
      (t.truncated ? tip('达到步数、深度或线索上限，尚未查完。', true) : '') +
      (sections ? `<h3>需要复核</h3>${sections}` : '') +
      (addresses ? `<h3>已找到地址 · ${t.addresses.length} 条</h3>${addresses}` : '') +
      (searches ? `<h3>查找经过</h3>${searches}` : '') +
      `<div class="ev-stack ev-next">${t.addresses.some((p) => p.id === v.target) ? action('to-read', '调阅这条结论', 'paper', 'primary') : ''}
      ${all.map((id, j) => action('read-' + j, '调阅 · ' + byId.get(id)?.title, 'paper')).join('')}
      ${c.on('library') ? action('to-page', '核对知识条目', 'library') : ''}</div>`;
    tap('to-read', () => move(2, v.target));
    tap('to-page', () => move(3, v.target));
    all.forEach((id, j) => tap('read-' + j, () => move(2, id, byId.get(id)?.event)));
    if (scroll) c.show();
  };
  dirty(f, () => {
    right.innerHTML = explain('待查找', '条件已变化，请按新范围查找。');
  });
  tap('bridge', () => {
    f.elements.terms.value = '收到入队通知';
    f.elements.origin.value = 'observed';
    f.querySelector(`[name=related][value="${related.indexOf('文件交付')}"]`).checked = true;
    f.querySelector('details').open = true;
    return report(values(f), true);
  });
  form('#ev-trace', (v) => report(v, true));
  await report(values(f), false);
}

function unpack(p) {
  if (!p.payload) return [];
  if (p.encoding === 'columns') {
    const { common, columns, rows, same_as } = JSON.parse(p.payload);
    return rows.map((values) => {
      const row = { ...common, ...Object.fromEntries(columns.map((key, j) => [key, values[j]])) };
      if (same_as?.learned === 'occurred') row.learned = row.occurred;
      return row;
    });
  }
  if (p.encoding === 'shared') {
    const { common, rows } = JSON.parse(p.payload);
    return rows.map((row) => ({ ...common, ...row }));
  }
  return p.payload
    .trimEnd()
    .split('\n')
    .map((x) => JSON.parse(x));
}
function originals(c, p) {
  return unpack(p)
    .map(
      (item) => `<article class="ev-item">
    <small>${h(item.event)} · 第 ${item.revision} 批</small>
    ${c.jump(item.id)}
    ${
      item.body !== undefined
        ? `<p class="raw-message">${h(item.body)}</p>
      <small>${h(c.origins[item.origin] || '来源待核对')} · 来源 ${h(item.source)}</small>
      ${item.occurred !== item.learned ? `<small class="ev-clocks">发生于 ${h(item.occurred.replace('T', ' '))}<br>得知于 ${h(item.learned.replace('T', ' '))}</small>` : ''}
      ${item.basis.length ? `<p>引用的依据</p>${c.refs(item.basis)}` : ''}`
        : `<p>编号 ${h(item.id)}</p>`
    }</article>`,
    )
    .join('');
}

// Extra originals always stay inside the same event. A different target or
// depth clears the selection; editing the budget alone preserves it.
function additionalOriginals(c, f) {
  const box = c.$('#ev-extra'),
    list = c.$('#ev-choices'),
    toggle = c.$('#ev-batch');
  let previous = '';
  function update() {
    const inputs = [...list.querySelectorAll('input')];
    const count = inputs.filter((box) => box.checked).length;
    c.$('#ev-count').textContent = count ? `已选 ${count} 条` : '可选';
    toggle.textContent = count ? '取消全部' : inputs.length > 32 ? '选前 32 条' : '全选';
    for (const cb of inputs) cb.disabled = !cb.checked && count >= 32;
  }
  toggle.onclick = () => {
    const inputs = [...list.querySelectorAll('input')];
    const clear = inputs.some((cb) => cb.checked);
    inputs.forEach((cb, index) => {
      cb.checked = !clear && index < 32;
    });
    list.dispatchEvent(new Event('input', { bubbles: true }));
  };
  return () => {
    const target = f.elements.level.value === 'original' ? f.elements.target.value : '';
    if (target !== previous) {
      previous = target;
      const extras = target ? c.rows.filter((r) => r.id !== target && r.readable) : [];
      box.open = false;
      box.hidden = !extras.length;
      list.innerHTML = extras
        .map(
          (r) =>
            `<label><input name="optional" type="checkbox" value="${h(r.id)}"><span>${h(c.caption(r.id))}</span></label>`,
        )
        .join('');
    }
    if (!box.hidden) update();
  };
}
function deliveryNote(c, p, limit) {
  const base = p.baseline;
  const compare =
    base && (p.ids.length > 1 || p.status === 'partial')
      ? `<div class="ev-usage"><div>逐条交付可装<b>${base.items} 条 · ${base.bytes_used} 字节</b></div>
  <div>本次实际装入<b>${p.ids.length} 条 · ${p.bytes_used} 字节</b></div></div>`
      : '';
  const skipped = p.oversized.length
    ? `<details class="ev-fold ev-skipped"><summary>查看未装入的 ${p.oversized.length} 条</summary><ul>${p.oversized.map((k) => `<li>${h(c.caption(k))}</li>`).join('')}</ul></details>`
    : '';
  const encoding = { lines: '', shared: '已合并相同字段', columns: '已按列合并字段' }[p.encoding];
  const summary = [
    limit ? `本次按逐条用量限制在 ${limit} 字节内` : '',
    encoding,
    encoding ? `逐条展开后 ${p.plain_bytes} 字节` : '',
  ]
    .filter(Boolean)
    .join(' · ');
  const missing = [
    p.oversized.length ? `${p.oversized.length} 条超出内容或条数上限` : '',
    p.excluded.length ? `${p.excluded.length} 条当前不可读` : '',
  ].filter(Boolean);
  return (
    compare +
    (summary ? `<small>${summary}</small>` : '') +
    (missing.length ? tip(`主条目已送达。附加原文中有 ${missing.join('，')}。`, true) : '') +
    skipped
  );
}

async function read(c) {
  const { left, right, event, rows, ask, select, form, tag, show, dirty, $, move, tap } = c;
  const start = starting(c);
  left.innerHTML =
    title('paper', '选择调阅深度') +
    `<form id="ev-read" class="ev-stack">
    <label>要调阅的条目<select name="target">${select(rows, start)}</select></label>
    <fieldset class="ev-depth"><legend>送到本次上下文</legend>
    ${[
      ['address', '只看地址', '所在事项、编号和版本'],
      ['original', '读到原文', '这条记录的正文、来源和引用'],
      ['evidence', '交齐依据', '同一事项内一条成立路线的所有原件'],
    ]
      .map(
        ([key, name, desc], j) =>
          `<label><input type="radio" name="level" value="${key}" ${!j ? 'checked' : ''}><span><b>${name}</b><small>${desc}</small></span></label>`,
      )
      .join('')}</fieldset>
    <details id="ev-extra" class="ev-fold" hidden>
        <summary>同时带上其他原文 · <span id="ev-count">可选</span></summary>
        <p>先保留主条目，再按列表顺序尽量装入。最多选 32 条。切换主条目或深度会取消勾选。</p>
        <label class="check"><input type="checkbox" name="conserve">不超过逐条交付的实际用量</label>
        <button type="button" id="ev-batch" class="btn link">全选</button>
        <div class="ev-checks" id="ev-choices"></div>
    </details>
    <div class="ev-pair"><label>内容上限（字节）<input type="number" name="capacity" min="0" max="262144" value="8192" required></label>
      <label>条数上限<input type="number" name="items" min="0" max="64" value="16" required></label></div>
    ${submit('按预算调阅', 'paper')}</form>
    ${tip('按完整交付内容计费，含出处和版本。不会截断原文或自动降级。')}`;
  async function run(v, scroll) {
    const p = await ask({
      action: 'collect',
      event,
      targets: [v.target],
      level: v.level,
      ...(v.level === 'original'
        ? {
            optional: new FormData(f).getAll('optional'),
            packing: v.conserve ? 'conserve' : 'compact',
          }
        : {}),
      max_bytes: +v.capacity,
      max_items: +v.items,
    });
    const ok = p.status === 'ready',
      delivered = ok || p.status === 'partial';
    const limit =
      v.conserve && p.baseline && p.baseline.bytes_used < Number(v.capacity)
        ? p.baseline.bytes_used
        : 0;
    right.innerHTML =
      title(
        'paper',
        ok ? label(p.reached) + '已取得' : label(p.status),
        tag(`${p.ids.length} 条 · ${p.bytes_used} 字节`, ok ? 'good' : 'amber'),
      ) +
      (p.packages_checked
        ? '<small>已按完整内容核算 ' +
          p.packages_checked +
          ' 套依据 · 探查 ' +
          p.examined +
          ' 个组合</small>'
        : '') +
      (delivered
        ? `<div class="ev-meter"><span style="width:${Math.min(100, (100 * p.bytes_used) / (limit || Number(v.capacity)))}%"></span></div>
        <p>${{ address: '当前只定位了版本。点标题可单独检查详情。', original: '引用仅列编号，尚未核对整条依据。', evidence: '所选路线的前提都已在包内。仍需判断结论是否适合当前用途。' }[p.reached]}</p>
        ${deliveryNote(c, p, limit)}${originals(c, p)}<details class="ev-fold"><summary>查看实际交付内容</summary><pre>${h(p.payload)}</pre></details>`
        : tip(
            p.status === 'budget'
              ? '本次没有交付正文。可以提高预算或主动选择更浅的一层。'
              : p.status === 'limit'
                ? '搜索已到上限，仍可能有合适的路线。可以分开核对，或先减少候选范围。'
                : '未能组成完整的可读路线。请追查缺口，核对有效期与来源。',
            true,
          )) +
      `<div class="cluster ev-next">${action('trace', '追查依据', 'search')}${ok && p.reached === 'evidence' && c.on('library') ? action('page', '整理成知识', 'library', 'primary') : ''}</div>`;
    tap('trace', () => move(1, v.target));
    tap('page', () => move(3, v.target));
    if (scroll) show();
  }
  const f = $('#ev-read');
  const syncExtras = additionalOriginals(c, f);
  syncExtras();
  dirty(f, () => {
    syncExtras();
    right.innerHTML = explain('待调阅', '请选择深度与预算，然后按预算调阅。');
  });
  form('#ev-read', (v) => run(v, true));
  await run(values(f), false);
}

async function knowledge(c) {
  const {
    left,
    right,
    event,
    rows,
    ask,
    byId,
    detail,
    refs,
    form,
    save,
    tag,
    show,
    dirty,
    $,
    s,
    tap,
    perform,
  } = c;
  const { entries } = await ask({ action: 'page', event });
  const sources = rows.filter((r) => r.use === 'ready' && !r.paths.length);
  const ids = new Set(sources.map((r) => r.id));
  function list() {
    right.innerHTML =
      title(
        'library',
        '这件事的知识',
        tag(
          `${entries.filter((e) => e.category === 'entry' && e.status !== 'superseded').length} 条已整理`,
        ),
      ) +
      (entries.length
        ? entries
            .map((entry, j) => {
              const active = byId.get(entry.id)?.state === 'live';
              const status = entry.status;
              const approved = entry.category === 'entry';
              return `<article class="ev-item">
          <div class="spread"><small>${approved ? '知识条目' : '待整理材料'} · 第 ${entry.revision} 批</small>${tag(label(status), status === 'grounded' ? 'good' : status === 'superseded' ? '' : 'amber')}</div>
          ${c.jump(entry.id)}
          ${entry.routes
            .map(
              (
                route,
                n,
              ) => `<div class="ev-route"><b>${n === 0 ? '依据一' : '或者 · 依据 ' + (n + 1)}</b>
            <small>${label(route.state)}${route.roots.length ? ` · ${route.roots.length} 份原件 / ${route.distinct_sources} 个来源标识` : ''}</small>
            ${refs(route.refs)}</div>`,
            )
            .join('')}
          ${
            entry.previous
              ? `<div class="ev-route"><small>上一版</small>${refs([entry.previous])}
            ${entry.added.length ? '<small>本版增加</small>' + refs(entry.added) : ''}
            ${entry.removed.length ? '<small>本版移出</small>' + refs(entry.removed) : ''}</div>`
              : ''
          }
          ${active ? `<div class="cluster">${action('revise-' + j, approved ? '修订条目' : '用它起草', 'edit')}${action('trace-' + j, '追查依据', 'search', 'link')}</div>` : ''}
          </article>`;
            })
            .join('')
        : explain('这个事项还没有知识条目', '选择能支持结论的直接原文。先核对，再存入图书馆。')) +
      tip('同一套依据中的材料要同时成立。不同套可以互相替代。来源标识只用于归并，不能证明独立性。');
    entries.forEach((e, j) => {
      tap('revise-' + j, () => edit(e));
      tap('trace-' + j, () => c.move(1, e.id));
    });
  }
  async function edit(entry) {
    if (!sources.length) {
      left.innerHTML =
        title('library', '需要直接原文') +
        explain('还缺可以引用的材料', '请先在当前事项登记原文或复核冲突。') +
        c.btn('new', '记一笔', 'plus', 'primary');
      return;
    }
    const current = entry ? await detail(entry.id) : null;
    const previous = entry?.category === 'entry' ? entry.id : null;
    let groups = entry
      ? entry.routes.map((r) => [...r.refs])
      : [s.id && ids.has(s.id) ? [s.id] : []];
    if (!groups.length) groups = [[]];
    left.innerHTML =
      title(
        'edit',
        previous ? '修订知识条目' : '整理一条知识',
        entry ? action('fresh', '重新起草', 'plus', 'link') : '',
      ) +
      `<form id="ev-entry" class="ev-stack">
        <label>条目标题<input required maxlength="96" name="title" placeholder="例如，交接前怎样核对" value="${h(current?.card.title || '')}"></label>
        <label>结论和适用条件<textarea name="body" required maxlength="16000" rows="3" placeholder="说清在什么条件下，原文支持什么结论">${h(current?.body || '')}</textarea></label>
        <div id="ev-groups"></div>
        <div class="cluster">${action('alternative', '增加另一套依据', 'plus', 'link')}</div>
        <label>核对预算（字节）<input type="number" min="1" max="262144" name="capacity" value="32768" required></label>
        ${submit('核对全部原文', 'paper')}</form>`;
    const f = $('#ev-entry');
    const cancel = () => {
      c.invalidate();
      if ($('#ev-publish')) list();
    };
    function draw() {
      $('#ev-groups').innerHTML = groups
        .map((group, j) => {
          const missing = group.filter((k) => !ids.has(k)).length;
          return `<fieldset><legend>${j ? '或 · ' : ''}第 ${j + 1} 套依据</legend>
          <div class="ev-checks">${sources.map((r) => `<label><input type="checkbox" name="g${j}" value="${h(r.id)}" ${group.includes(r.id) ? 'checked' : ''}>${h(r.title)}<small>${h(c.batchLabel(r))}</small></label>`).join('')}</div>
          ${missing ? `<label class="check"><input type="checkbox" required>本套有 ${missing} 项已失效或需追到原件，我已重新核对。</label>` : ''}
          ${groups.length > 1 ? action('remove-' + j, '移除这套依据', 'minus', 'link') : ''}</fieldset>`;
        })
        .join('');
      groups.forEach((g, j) =>
        tap('remove-' + j, () => {
          sync();
          groups.splice(j, 1);
          cancel();
          draw();
        }),
      );
    }
    function sync() {
      const form = new FormData(f);
      groups = groups.map((group, j) => [
        ...group.filter((k) => !ids.has(k)),
        ...form.getAll('g' + j),
      ]);
    }
    draw();
    tap('alternative', () => {
      if (groups.length >= 16) throw new Error('最多 16 套依据。');
      sync();
      groups.push([]);
      cancel();
      draw();
    });
    tap('fresh', () => {
      c.invalidate();
      list();
      return edit(null);
    });
    dirty(f, () => {
      if ($('#ev-publish')) list();
    });
    form('#ev-entry', async (v) => {
      const data = new FormData(f);
      const paths = groups.map((g, j) => data.getAll('g' + j));
      if (paths.some((p) => !p.length)) throw new Error('每一套都要选原文，不需要的整套可以移除。');
      if (new Set(paths.flat()).size > 16) throw new Error('最多同时复核 16 条不同的直接原文。');
      const args = { event, paths, previous, title: v.title, body: v.body, max_bytes: +v.capacity };
      const result = await ask({ action: 'preview_entry', ...args });
      if (result.status !== 'review') throw new Error(label(result.status));
      right.innerHTML =
        title('check', '逐条对照原文', tag(`${result.packet.bytes_used} 字节`, 'good')) +
        explain(v.title, v.body) +
        originals(c, result.packet) +
        `<form class="ev-stack ev-next" id="ev-publish"><label class="check"><input type="checkbox" required>已核对结论、适用条件和每套原文</label>
        ${submit(previous ? '保存新版' : '存入图书馆', 'library')}${action('back', '返回知识列表', 'left', 'link')}</form>`;
      form('#ev-publish', () =>
        save(
          { action: 'publish_entry', ...args, fingerprint: result.fingerprint },
          '知识条目已保存',
          (res) => (s.id = res.ids[0]),
        ),
      );
      tap('back', list);
      show();
    });
    left.scrollIntoView({ block: 'nearest' });
  }
  list();
  const selected = entries.find((e) => e.id === s.id && byId.get(e.id)?.state === 'live');
  await edit(selected);
}
