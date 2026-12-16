import { esc as h, icon } from './icons.js';
import { peopleOptions, personLabel } from './network-editor.js';

const topicField = (topics, value = '') => `<label>经历类型
  <input name="topic" required maxlength="32" placeholder="如 研习、出行、协作" list="bio-kinds" value="${h(value)}"></label>
  <datalist id="bio-kinds">${[...new Set([...topics, '工作', '学习', '生活', '出行', '约定'])]
    .filter((t) => t !== '待核推断')
    .map((t) => `<option value="${h(t)}"></option>`)
    .join('')}</datalist>`;
const roleField = (role = '', key = 'role') =>
  `<label>当时的角色<input name="${key}" required maxlength="24" placeholder="如 记录者" value="${h(role)}"></label>`;

export function lifeEditor(ctx, { people, active, edit, save, state, reset, current }) {
  const { read, original, panel, notice } = ctx;
  const picked = () => people.find((p) => p.id === state.start);
  const topics = () => current()?.topics || [];
  const enabled = (el) => active() && panel.open && el.isConnected;
  const show = (title, html) => {
    ctx.showPanel(
      ctx.panelHead(title) + `<section class="panel-body net-dialog">${html}</section>`,
      true,
    );
    return panel.querySelector('.net-dialog');
  };
  const run = (el, task) => task().catch((err) => edit.editorFailure(el, err));
  const saved = (person, source) => {
    state.start = person;
    reset(source);
  };

  function showIdentity(select) {
    const person = people.find((p) => p.id === select.value);
    const extra = select.nextElementSibling;
    const words = [person?.name, person?.caption].filter(Boolean).join(' · ');
    extra.hidden = Array.from(words).length <= 8;
    extra.textContent = extra.hidden ? '' : words;
  }
  async function record() {
    const person = picked();
    const { now } = await ctx.clock();
    if (!active() || panel.open || picked() !== person) return;
    if (!now.startsWith(ctx.data.at)) return ctx.reload();
    const stamp = now.slice(0, 16);
    const form = edit.form(
      '记一段经历',
      `
      <label>标题<input name="title" maxlength="96" required placeholder="今天发生了什么？"></label>
      <div class="net-pair"><label>事项<input name="matter" maxlength="96" required value="${h(state.matter)}" placeholder="同一件事使用相同名称"></label>
        ${topicField(topics(), state.topic === '待核推断' ? '' : state.topic)}</div>
      <div class="net-pair"><label>发生时间 <span>北京时间</span><input type="datetime-local" name="occurred" min="1900-01-01T00:00" value="${stamp}" required></label>
        <label>原文来源<select name="origin" required><option value="">请选择</option><option value="observed">直接观察</option><option value="stated">陈述记录</option></select></label></div>
      <label>日记原文<textarea name="body" maxlength="16000" rows="4" required placeholder="写下具体经过。多人共用这一篇原文。"></textarea></label>
      <div class="bio-roster"></div>
      <div class="bio-add"><button class="btn" type="button" data-add-person>${icon('plus', 15)}再加一人</button>
      <small>最多 16 人。各自的标注可分别修改。</small></div>
      <p class="net-hint">共同记入一篇日记不会自动建立人物关系。</p>`,
      '保存日记与角色',
      (fields) => {
        const ids = fields.getAll('participant');
        if (new Set(ids).size !== ids.length) return notice('同一人物只需选一次。');
        const roles = fields.getAll('participantRole');
        return save(
          {
            action: 'record_experience',
            title: fields.get('title').trim(),
            body: fields.get('body'),
            matter: fields.get('matter').trim(),
            topic: fields.get('topic').trim(),
            occurred: fields.get('occurred') + ':00+08:00',
            origin: fields.get('origin'),
            participants: ids.map((id, j) => ({ person: id, role: roles[j].trim() })),
          },
          (r) => saved(ids[0], r.ids[0]),
        );
      },
    );
    const roster = form.querySelector('.bio-roster'),
      add = form.querySelector('[data-add-person]');
    function sync() {
      const ids = Array.from(roster.querySelectorAll('select'), (el) => el.value);
      for (const menu of roster.querySelectorAll('select')) {
        showIdentity(menu);
        for (const option of menu.options)
          option.disabled =
            !!option.value && option.value !== menu.value && ids.includes(option.value);
      }
      add.disabled = ids.length >= Math.min(16, people.length);
    }
    function insert(id = '') {
      const line = document.createElement('div');
      line.className = 'bio-participant';
      line.innerHTML = `<label>人物<select name="participant" required><option value="">选择人物</option>${peopleOptions(people, id, true)}</select><small class="bio-full" hidden></small></label>${roleField('', 'participantRole')}
        ${id ? '' : `<button type="button" class="ib" aria-label="移除这位参与者">${icon('minus')}</button>`}`;
      roster.append(line);
      if (!id) {
        line.querySelector('button').onclick = () => {
          line.remove();
          sync();
          add.focus();
        };
        line.querySelector('select').focus();
      }
      sync();
    }
    insert(person.id);
    roster.onchange = sync;
    add.onclick = () => insert();
  }

  // Always show the chosen edition before enabling a manual attribution.
  // A replacement is confined to the original person and matter.
  function attribute({ row = null, source = '', choosePerson = false, replace = false } = {}) {
    const prior = row?.edition;
    const who = picked();
    const locked = !!prior;
    const fixed = !!source && !replace;
    let chosen = '',
      version = 0;
    const form = edit.form(
      replace ? '重新选择原文' : locked ? '修改角色与类型' : '关联已有原文',
      `${
        locked
          ? `<p class="net-hint">${h(personLabel(who))} · ${h(row.matter)}</p>`
          : `<label>归入谁的经历<select name="owner" required><option value="">选择人物</option>${peopleOptions(people, choosePerson ? '' : who.id, true)}</select><small class="bio-full" hidden></small></label>`
      }
      ${
        fixed
          ? ''
          : `<label>查找原文<input name="search" type="search" maxlength="96" placeholder="搜索标题或事项"></label>
      <div class="bio-found" aria-live="polite"></div>
      <div class="bio-picker"></div><div class="bio-add"><button class="btn" type="button" data-more hidden>再看一页</button></div>`
      }
      <section class="bio-preview" tabindex="-1" aria-live="polite"></section>
      <div class="net-pair">${topicField(topics(), row?.topic || '')}${roleField(row?.role)}</div>
      <small>只记录此人的类型与角色。请按原文核对，同名人物用备注和短号区分。</small>`,
      replace ? '确认换绑' : locked ? '保存标注' : '关联到人物',
      (f) => {
        if (!chosen) return notice('请先选一篇原文。');
        const person = locked ? who.id : f.get('owner');
        return save(
          {
            action: 'save_experience',
            person,
            source: chosen,
            topic: f.get('topic').trim(),
            role: f.get('role').trim(),
            previous: prior || undefined,
          },
          () => saved(person, chosen),
        );
      },
    );
    const identity = form.elements.namedItem('owner');
    if (identity) {
      identity.onchange = () => showIdentity(identity);
      showIdentity(identity);
    }
    const preview = form.querySelector('.bio-preview'),
      submit = form.querySelector('[type=submit]');
    const list = form.querySelector('.bio-picker'),
      more = form.querySelector('[data-more]');
    const info = form.querySelector('.bio-found'),
      search = form.elements.namedItem('search');
    const clear = () => {
      chosen = '';
      submit.disabled = true;
      preview.replaceChildren();
    };
    clear();
    async function inspect(id, defaultTopic) {
      const serial = ++version;
      clear();
      preview.textContent = '正在核对原文…';
      const d = await original(id);
      if (!enabled(form) || serial !== version) return;
      if (
        d.card.state !== 'live' ||
        d.card.archived ||
        !d.card.readable ||
        !['observed', 'stated'].includes(d.card.origin)
      ) {
        preview.textContent = '原文已不适用，请重新核对。';
        return;
      }
      chosen = id;
      preview.innerHTML = `<b>${h(d.card.title)}</b><small>${h(d.card.event)} · ${h(d.card.time.slice(0, 10))} · 第 ${d.card.revision} 批</small><p>${h(d.body)}</p>`;
      submit.disabled = false;
      const field = form.elements.namedItem('topic');
      if (!field.value.trim() || (field.value === field.defaultValue && !locked))
        field.defaultValue = defaultTopic || '';
      for (const b of form.querySelectorAll('[data-bio-choice]'))
        b.setAttribute('aria-pressed', String(b.dataset.bioChoice === id));
      if (!fixed) preview.focus();
    }
    async function find(offset = 0) {
      const serial = ++version;
      clear();
      if (!offset) list.replaceChildren();
      for (const b of list.querySelectorAll('button')) b.setAttribute('aria-pressed', 'false');
      more.hidden = true;
      info.textContent = '正在查找…';
      const result = await read({
        action: 'life_sources',
        query: search.value.trim(),
        ...(replace ? { matter: row.matter } : {}),
        offset,
        limit: 12,
      });
      if (!enabled(form) || serial !== version) return;
      info.textContent = result.total
        ? `找到 ${result.total} 条可关联原文，请选择一条核对。`
        : '没有找到可关联的原文。';
      for (const r of result.rows) {
        const b = document.createElement('button');
        b.type = 'button';
        b.dataset.bioChoice = r.source;
        b.setAttribute('aria-pressed', 'false');
        b.innerHTML = `<b>${h(r.title)}</b><small>${r.day} ${r.time} · ${h(r.matter)} · ${h(r.topic)} · #${h(r.source)}</small>`;
        b.onclick = () => run(form, () => inspect(r.source, r.topic));
        list.append(b);
      }
      more.hidden = !result.more;
      more.onclick = () => run(form, () => find(offset + result.limit));
      if (offset) list.children[offset]?.focus();
    }
    if (fixed) run(form, () => inspect(source, row?.topic));
    else {
      search.oninput = () => run(form, () => find());
      search.onkeydown = (e) => {
        if (e.key === 'Enter') e.preventDefault();
      };
      run(form, () => find());
    }
  }

  function detach(row) {
    const person = picked();
    edit.form(
      '解除这条标注？',
      `<b>${h(personLabel(person))}</b><p>${h(row.title || row.matter)} · ${h(row.topic)} · ${h(row.role)}</p>
      <p class="net-hint">这条标注及其旧版会从回看中移除。原文、别人的标注和承诺都保留。若人物卡或关系还引用原文，经历仍会列出。</p>`,
      '确认解除标注',
      () =>
        save({ action: 'remove_contact', edition: row.edition }, () => saved(person.id, undefined)),
      true,
    );
  }
  function review() {
    const person = picked();
    const box = show(
      '待复核的经历标注',
      `<p class="net-hint">${h(personLabel(person))} · 原先的版本已变化或受到质疑。请核对后再选同一事项下的原文。</p>
    <div class="bio-reviews"></div><button class="btn" type="button" hidden>再看一页</button>`,
    );
    const list = box.querySelector('.bio-reviews'),
      more = box.lastElementChild;
    async function append(offset = 0) {
      more.hidden = true;
      const chunk = await read({ action: 'life_review', person: person.id, offset, limit: 20 });
      if (!enabled(box)) return;
      if (!chunk.total) list.textContent = '已没有待复核的标注。';
      for (const row of chunk.rows) {
        const item = document.createElement('div');
        item.innerHTML = `<b>${h(row.matter)} · ${h(row.topic)} · ${h(row.role)}</b>
          <small>${row.reason === 'disputed' ? '原文有反证' : '原版已变化或到期'} · 原版 #${h(row.source)}</small>
          <div class="bio-add">${ctx.jump(row.source)}
            ${ctx.past ? '' : '<button type="button" class="btn" data-replace>重选同事项原文</button><button type="button" class="btn subtle" data-detach>解除标注</button>'}</div>`;
        if (!ctx.past) {
          item.querySelector('[data-replace]').onclick = () => attribute({ row, replace: true });
          item.querySelector('[data-detach]').onclick = () => detach(row);
        }
        list.append(item);
      }
      more.hidden = !chunk.more;
      more.onclick = () => run(box, () => append(offset + chunk.limit));
    }
    run(box, () => append());
  }
  return { record, attribute, detach, review };
}
