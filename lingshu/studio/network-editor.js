import { whileSaving } from './panel-write.js';
import { esc as h } from './icons.js';

/** 功能名：生成人物选择项。适用条件：已有选项值和标签。子功能：转义后写入选中状态。不适用条件：不自行决定默认人物。 */
const option = (v, label, chosen) =>
  `<option value="${h(v)}" ${chosen === v ? 'selected' : ''}>${h(label)}</option>`;
/** 功能名：生成人物完整标签。适用条件：人物含姓名和名录短号。子功能：将可选备注与短号附在姓名后。不适用条件：不以显示名作为主键。 */
export const personLabel = (p) => [p.name, p.caption, '#' + p.code].filter(Boolean).join(' · ');
// In a narrow picker the unique code must survive even a very long shared prefix.
/** 功能名：生成人物选项列表。适用条件：已取得可见名录。子功能：按编号选择，窄栏优先显示短号。不适用条件：不把同名人物合并。 */
export const peopleOptions = (people, selected, compact = false) =>
  people
    .map((p) =>
      option(
        p.id,
        compact ? ['#' + p.code, p.name, p.caption].filter(Boolean).join(' · ') : personLabel(p),
        selected,
      ),
    )
    .join('');
export const groupName = {
  profile: '自述',
  interaction: '互动',
  promise: '承诺',
  inference: '推断',
};

/** 功能名：装配人物与关系编辑器。适用条件：已绑定当前会话、人物表与页面操作。
 * 子功能：提供名录、人物、标注、关系及移除入口，共用过期恢复与提交控制。不适用条件：不把未核对的来源写成确认关系。 */
export function editor(ctx, { people, state, focus, save, active }) {
  const {
    panel,
    panelHead,
    showPanel,
    dismiss,
    fail,
    notice,
    data,
    read,
    caption,
    byId,
    kindLabel,
    original,
  } = ctx;
  const diary = data.plugins.some(
    (p) => p.id === 'diary' && p.enabled && p.kinds.includes('event'),
  );
  /** 功能名：定位名录人物。适用条件：给出当前人物编号。子功能：按编号精确查找。不适用条件：不按别名代选。 */
  const as = (id) => people.find((p) => p.id === id);
  /** 功能名：打开联系人弹窗。适用条件：内容已由编辑器准备。子功能：组装标题和正文并返回操作区。不适用条件：不负责保存。 */
  const show = (title, content) => {
    showPanel(panelHead(title) + content, true);
    return panel.querySelector('.net-dialog');
  };
  // Keep only changed free text. A stale preview, source selection or person
  // ID must not turn into a rebased write. Closing discards the temporary text.
  /** 功能名：处理编辑失败。适用条件：原编辑器仍连接到打开的弹窗。子功能：尝试保留过期草稿，其他错误交给页面。不适用条件：不改动新窗口。 */
  function editorFailure(el, err) {
    if (!active() || !el.isConnected || !panel.open) return;
    if (!keepDraft(err.code)) fail(err);
  }
  /** 功能名：暂留过期编辑文字。适用条件：换日或快照变化且表单有新文字。
   * 子功能：收集可复制字段，提示重新核对，关闭后清空并刷新。不适用条件：不自动重放原选择或写入账本。 */
  function keepDraft(code) {
    if (!panel.open || !['stale_snapshot', 'historical'].includes(code)) return false;
    if (panel.querySelector('#net-draft')) return true;
    const el = panel.querySelector('form.net-dialog');
    if (!el) return false;
    const lines = [];
    const fields = {
      name: '姓名',
      caption: '辨认备注',
      aliases: '别名',
      label: '关系名称',
      matter: '事项',
      observation: '亲历原文',
      title: '标题',
      body: '日记',
      topic: '类型',
      role: '角色',
      occurred: '发生时间',
      until: '失效时刻',
    };
    for (const [key, label] of Object.entries(fields)) {
      const field = el.elements.namedItem(key);
      if (field && !field.readOnly && field.value && field.value !== field.defaultValue)
        lines.push(label + '　' + field.value);
    }
    for (const field of el.querySelectorAll('[name=participantRole]')) {
      if (field.value && field.value !== field.defaultValue) lines.push('角色　' + field.value);
    }
    if (!lines.length) return false;
    const midnight = code === 'historical';
    const box = show(
      midnight ? '日期已变化，草稿未保存' : '资料已变化，草稿未保存',
      `<section class="panel-body net-dialog">
      <p class="net-hint net-caution">${midnight ? '现在已是新的一天。' : '另一处改动了资料。'}请先复制需要保留的文字，关闭后会清空。刷新后请重新核对人物与原文。</p>
      <label>刚才修改的文字<textarea id="net-draft" rows="9" readonly></textarea></label>
      <div class="actions">${ctx.btn('dismiss', '已复制，刷新资料', 'refresh', 'primary')}</div></section>`,
    );
    const copy = box.querySelector('#net-draft');
    copy.value = lines.join('\n');
    copy.focus();
    copy.select();
    panel.addEventListener(
      'close',
      () => {
        copy.value = '';
        if (box.isConnected && !panel.open) dismiss();
        if (active()) ctx.reload();
      },
      { once: true },
    );
    return true;
  }

  /** 功能名：组织一次关系编辑。适用条件：已备好字段和本次提交函数。
   * 子功能：先收集表单，再等候回执，失败时按错误类别处理草稿。不适用条件：不在页面失效或重复点击时再发一份提交。 */
  function form(title, body, submit, handler, danger = false) {
    const el = show(
      title,
      `<form class="panel-body net-dialog">${body}
       <div class="actions"><button type="button" class="btn" data-action="dismiss">取消</button>
       <button class="btn ${danger ? 'danger' : 'primary'}" type="submit">${submit}</button></div></form>`,
    );
    const token = crypto.randomUUID();
    /** 功能名：绑定一次联系人或经历编辑。适用条件：仍在同一张表单中。
     * 子功能：让重复确认携带原操作编号，由账本核对内容。不适用条件：新表单不继承此编号，不自动重试。 */
    const commit = (input, after) => save({ ...input, token }, after);
    el.onsubmit = async (ev) => {
      ev.preventDefault();
      const button = el.querySelector('[type=submit]');
      if (button.disabled || !active()) return;
      const values = new FormData(el);
      button.disabled = true;
      try {
        await whileSaving(panel, el, () => handler(values, commit));
      } catch (err) {
        editorFailure(el, err);
      } finally {
        button.disabled = false;
      }
    };
    el.querySelector(danger ? '[data-action=dismiss]' : 'input:not([type=hidden]),select')?.focus();
    return el;
  }
  /** 功能名：打开人物名录。适用条件：已有本轮人物列表。
   * 子功能：分批展示，搜索时只接收最近一轮结果并支持选人。不适用条件：不依赖输入文本确定身份。 */
  function directory(onePerson = false) {
    const box = show(
      '人物名录',
      `<div class="panel-body net-dialog">
    <label>查找人物<input type="search" placeholder="姓名、别名、备注或短号" maxlength="96"></label>
    <small role="status"></small><div class="net-people"></div>
    <button class="btn" type="button" hidden>再看 40 人</button></div>`,
    );
    const search = box.querySelector('input'),
      list = box.querySelector('.net-people'),
      more = box.lastElementChild;
    let matches = people,
      serial = 0,
      offset = 0;
    /** 功能名：追加一批人物。适用条件：当前匹配列表和偏移确定。子功能：显示至多四十人，更新计数及继续按钮。不适用条件：不发起新搜索。 */
    const append = () => {
      for (const p of matches.slice(offset, offset + 40)) {
        const item = document.createElement('div');
        item.className = 'net-person-row';
        item.innerHTML = `<div class="grow"><b>${h(p.name)} ${p.caption ? ' · ' + h(p.caption) : ''}</b>
        <small>#${h(p.code)} ${h(p.aliases.join('、'))}</small></div>
        <button class="btn" type="button">${onePerson ? '查看经历' : '设为中心'}</button>
        <button class="btn" type="button" ${onePerson ? 'hidden' : ''} ${p.id === state.start ? 'disabled' : ''}>查到此人</button>`;
        item.querySelector('button').onclick = () => {
          dismiss();
          focus(p.id);
        };
        item.lastElementChild.onclick = () => {
          dismiss();
          focus(state.start, p.id);
        };
        list.append(item);
      }
      offset += 40;
      more.hidden = offset >= matches.length;
      box.querySelector('small').textContent =
        `共 ${matches.length} 人。同名时请按备注与短号选择。`;
    };
    more.onclick = append;
    search.oninput = async () => {
      const current = ++serial;
      list.replaceChildren();
      more.hidden = true;
      try {
        const result = await read({ action: 'contact_directory', query: search.value.trim() });
        if (!active() || current !== serial || !box.isConnected) return;
        matches = result.people;
        offset = 0;
        append();
      } catch (err) {
        if (active() && current === serial) fail(err);
      }
    };
    append();
    search.focus();
  }
  /** 功能名：编辑人物资料。适用条件：新建人物或传入旧卡版本。
   * 子功能：采集姓名、备注和逐行别名，保存后以该人物为中心。不适用条件：不按重名覆盖旧卡。 */
  function person(old = null) {
    form(
      old ? '编辑人物' : '新建人物',
      `<label>姓名或代称<input name="name" required maxlength="48" value="${h(old?.name)}" placeholder="例如 林舟"></label>
      <label>辨认备注 <span>选填</span><input name="caption" maxlength="64" value="${h(old?.caption)}" placeholder="例如 策展人"></label>
      <label>别名 <span>每行一个，最多 12 个</span><textarea name="aliases" rows="3" maxlength="640">${h(old?.aliases.join('\n'))}</textarea></label>
      <p class="net-hint">${old ? `正在修改 #${h(old.code)}，已有关系会保留。如果是另一个人，请新建人物。` : '同名也会建立独立的人物卡。别名仅用于查找，不能确认身份。'}</p>`,
      old ? '保存修改' : '建立人物卡',
      (f, commit) =>
        commit(
          {
            action: 'save_person',
            name: f.get('name').trim(),
            caption: f.get('caption').trim(),
            aliases: f
              .get('aliases')
              .split(/\r?\n/)
              .map((x) => x.trim())
              .filter(Boolean),
            previous: old?.edition,
          },
          (r) => {
            state.start = old?.id || r.ids[0];
            state.target = null;
            state.selected = null;
          },
        ),
    );
  }

  // Show the exact source before the owner confirms a binding. No text copied
  // into the control. The host rechecks eligibility and the head on submission.
  /** 功能名：核对共同依据。适用条件：弹窗有预览区与提交按钮。
   * 子功能：并行读回所选原文，只显示最近的选择，读齐后开放提交。不适用条件：不凭标题或超过八条的选择放行。 */
  function preview(el) {
    const details = el.querySelector('.net-preview');
    let serial = 0;
    const send = el.querySelector('[type=submit]');
    return async (selection, inline = false) => {
      const ids = Array.isArray(selection) ? selection : selection ? [selection] : [];
      const turn = ++serial;
      details.replaceChildren();
      send.disabled = !inline;
      if (!ids.length) return;
      if (ids.length > 8) {
        details.textContent = '共同依据最多 8 条。';
        return;
      }
      details.textContent = '正在读回原文…';
      try {
        const rows = await Promise.all(ids.map((id) => original(id)));
        if (!active() || turn !== serial || !details.isConnected) return;
        if (rows.length === 1) details.textContent = rows[0].body;
        else
          details.innerHTML = rows
            .map((r) => `<div><b>${h(caption(r.card.id))}</b>${h(r.body)}</div>`)
            .join('');
        send.disabled = false;
      } catch (e) {
        if (active() && turn === serial) {
          details.textContent = '原文暂不可用，请更换选择。';
          editorFailure(el, e);
        }
      }
    };
  }
  /** 功能名：标示待选原文。适用条件：已取得当前原文索引。子功能：组合类型和标题，找不到时提示不可用。不适用条件：不代替全文。 */
  const sourceLabel = (id) => {
    const r = byId.get(id);
    return r ? `${kindLabel(r.part, r.kind)} · ${caption(id)}` : '原文不可用';
  };
  /** 功能名：取得可用于标注的原文。适用条件：已指定可选人物范围与绘制回调。
   * 子功能：请求来源，用当前索引过滤后交给仍打开的窗口。不适用条件：不向已关闭的编辑器送达。 */
  async function sources(person, draw) {
    const wait = show(
      '选择原文',
      '<div class="panel-body net-dialog" role="status">正在核对可用的原文…</div>',
    );
    try {
      const result = await read({ action: 'contact_sources', person });
      if (active() && wait.isConnected && panel.open)
        draw(result.sources.filter((s) => byId.has(s.id)));
    } catch (err) {
      if (active() && wait.isConnected) {
        dismiss();
        fail(err);
      }
    }
  }
  /** 功能名：关联人物资料。适用条件：已选人物和可用原文。
   * 子功能：优先当前事项，选类别与依据后提交，重选限制在原事项内。不适用条件：没有原文时不建立关联。 */
  function pin(p, old = null) {
    return sources(p.id, (rows) => {
      if (old) rows = rows.filter((r) => r.matter === old.matter);
      if (!rows.length) {
        show(
          '关联资料',
          `<div class="panel-body net-dialog"><p>暂无可关联的资料。先用“记一笔”记录自述、互动或承诺，再回来关联。</p>
        <div class="actions">${ctx.btn('dismiss', '知道了')}</div></div>`,
        );
        return;
      }
      const ordered = [
        ...rows.filter((x) => x.matter === state.matter),
        ...rows.filter((x) => x.matter !== state.matter),
      ];
      const el = form(
        '关联资料',
        `<p>为 <bdi>${h(personLabel(p))}</bdi> 选择一份资料。</p>
        <label>事项与原文<select name="source" required><option value="">请选择原文</option>${ordered.map((s) => option(s.id, s.matter + ' · ' + groupName[s.category] + ' · ' + sourceLabel(s.id))).join('')}</select></label>
        <div class="net-preview"></div><p class="net-hint">请先确认原文确实涉及此人。推断单独展示，不能用来连线。关联承诺不会改变责任人。</p>`,
        '确认关联',
        (f, commit) =>
          commit(
            {
              action: 'pin_contact',
              person: p.id,
              source: f.get('source'),
              previous: old?.edition,
            },
            () => {
              state.start = p.id;
              state.target = null;
              state.selected = null;
              state.matter = byId.get(f.get('source')).event;
            },
          ),
      );
      const peek = preview(el);
      peek([]);
      el.elements.source.onchange = (e) => peek(e.target.value);
    });
  }

  /** 功能名：编辑两人关系。适用条件：建立新关系或核对旧版本。
   * 子功能：选择不同端点、方向、时限和同事项依据，日记可用时支持补记亲历。不适用条件：不自动沿用待复核的旧依据。 */
  function relation(old = null) {
    return sources(undefined, (rows) => {
      if (old) rows = rows.filter((r) => r.matter === old.matter);
      // A failed joint premise must not silently become a weaker one.
      const reselect =
        old?.kind === 'relation' || old?.evidence.some((k) => !rows.some((r) => r.id === k));
      const matters = [...new Set(rows.map((r) => r.matter))];
      const subject = old?.matter || (matters.includes(state.matter) ? state.matter : matters[0]);
      const inline = diary && (!rows.length || (state.matter && !matters.includes(state.matter)));
      if (!diary && !rows.length) {
        dismiss();
        notice('请先记下此事项的原文，或启用日记来记录亲历。');
        return;
      }
      const until = old?.until
        ? new Date(Date.parse(old.until) + 8 * 3600000).toISOString().slice(0, 16)
        : '';
      const el = form(
        old ? '编辑关系' : '建立关系',
        `
      ${reselect ? '<p class="net-hint net-caution">旧依据有变。请重新选择全部共同依据，逐条核对后再保存。</p>' : ''}
      <div class="net-pair">
      <label>发起人<select name="left" required ${old ? 'disabled' : ''}>${peopleOptions(people, old?.left || state.start)}</select></label>
      <label>另一人<select name="right" required ${old ? 'disabled' : ''}><option value="">请选择另一人</option>${peopleOptions(people, old?.right || state.target)}</select></label>
      <label>关系名称<input name="label" maxlength="32" required placeholder="如 邀请、合作" value="${h(old?.label)}"></label>
      <label>方向<select name="direction">${option('one', '单向 · 从发起人指向另一人', old?.symmetric ? '' : 'one')}${option('both', '对称 · 双方相同', old?.symmetric ? 'both' : '')}</select></label>
      </div>
      <label>依据来源<select name="mode">
       ${rows.length ? option('existing', '选择已有原文', !inline ? 'existing' : '') : ''}
       ${diary ? option('inline', '同时记录一条亲历到日记', inline ? 'inline' : '') : ''}
      </select></label>
      <div data-recorded>
       <label>原文所属事项<select name="event" ${old ? 'disabled' : ''}>${matters.map((m) => option(m, m, subject)).join('')}</select></label>
       <fieldset class="net-checks"><legend>共同依据 · 选 1 至 8 条</legend><div></div></fieldset>
       <div class="net-preview"></div>
      </div>
      <div data-inline><label>事项<input name="matter" maxlength="96" value="${h(old?.matter || state.matter)}" ${old ? 'readonly' : ''} placeholder="例如 星河展览"></label>
       <label>亲历原文<textarea name="observation" rows="3" maxlength="4000" placeholder="我看到或听到了什么"></textarea></label>
      </div>
      <label>失效时刻 <span>选填，按北京时间</span><input name="until" type="datetime-local" value="${h(until)}"></label>
      <p class="net-hint">${old ? '更新从现在生效，历史版本保留。' : ''}请核实原文能支持你填写的关系。任一依据不可用，连线就会暂停。</p>`,
        old ? '保存新版本' : '确认建立',
        (f, commit) => {
          const newEntry = f.get('mode') === 'inline';
          const evidence = newEntry ? [] : f.getAll('evidence');
          if (!newEntry && (!evidence.length || evidence.length > 8))
            return notice('请选择 1 至 8 条共同依据。');
          const left = old?.left || f.get('left'),
            right = old?.right || f.get('right');
          const matter = old?.matter || (newEntry ? f.get('matter').trim() : f.get('event'));
          const deadline = f.get('until');
          return commit(
            {
              action: 'save_relation',
              left,
              right,
              label: f.get('label').trim(),
              symmetric: f.get('direction') === 'both',
              evidence,
              matter,
              previous: old?.edition,
              observation: newEntry ? f.get('observation').trim() : undefined,
              until:
                deadline && deadline === until
                  ? old.until
                  : deadline
                    ? deadline + ':00+08:00'
                    : null,
            },
            (r) => {
              state.start = left;
              state.matter = matter;
              state.target = null;
              state.direction = 'both';
              state.selected = { kind: 'relation', id: old?.id || r.ids[0] };
            },
          );
        },
      );
      const { left, right, mode, event, matter, observation } = el.elements,
        peek = preview(el);
      /** 功能名：排除重复端点。适用条件：左端人物已选择。子功能：在右端禁选同一编号并清除重复选项。不适用条件：不限制同名异人。 */
      function other() {
        for (const opt of right.options) opt.disabled = opt.value === left.value;
        if (right.value === left.value) right.value = '';
      }
      /** 功能名：按事项列出依据。适用条件：使用已有原文。子功能：更新勾选列表并预览当前选择。不适用条件：需要重选时不预勾旧证据。 */
      function choices() {
        const matches = rows.filter((x) => x.matter === event.value);
        const list = el.querySelector('.net-checks div');
        list.innerHTML = matches
          .map(
            (s) =>
              `<label><input type="checkbox" name="evidence" value="${h(s.id)}" ${!reselect && old?.evidence.includes(s.id) ? 'checked' : ''}><span>${h(sourceLabel(s.id))}</span></label>`,
          )
          .join('');
        /** 功能名：预览已勾选依据。适用条件：来源列表已绘制。子功能：收集勾选编号并交给原文预览。不适用条件：不选入其他事项。 */
        const inspect = () => peek([...list.querySelectorAll('input:checked')].map((x) => x.value));
        list.onchange = inspect;
        inspect();
      }
      /** 功能名：切换依据来源。适用条件：可在已有原文与亲历记录间选择。子功能：同步可见区、必填项和预览状态。不适用条件：不自动提交亲历。 */
      function toggle() {
        const writing = mode.value === 'inline';
        el.querySelector('[data-inline]').hidden = !writing;
        el.querySelector('[data-recorded]').hidden = writing;
        matter.required = observation.required = writing;
        if (!writing) choices();
        else peek([], true);
      }
      left.onchange = other;
      mode.onchange = toggle;
      event.onchange = choices;
      other();
      toggle();
    });
  }
  /** 功能名：确认结束或撤回。适用条件：已取得目标版本和操作类型。
   * 子功能：提示影响范围，经确认后提交指定版本并清除不再适用的选择。不适用条件：不删除原始资料或磁盘历史。 */
  function remove(value, kind, ending = false) {
    const word = ending
      ? '结束关系'
      : { person: '撤回人物卡', relation: '撤回关系', contact_item: '解除关联' }[kind];
    const name =
      kind === 'person'
        ? personLabel(value)
        : kind === 'relation' && value.left
          ? `${personLabel(as(value.left))} ${value.label} ${personLabel(as(value.right))}`
          : value.source
            ? caption(value.source)
            : '待复核关联 #' + value.edition.slice(-6);
    form(
      word,
      `<b>${h(name)}</b><p>${
        ending
          ? '从现在起停止使用这条关系。回看结束之前的日期，仍可看到当时的关系。'
          : (kind === 'person' ? '与此人相关的连线将从所有日期的画布消失。' : '') +
            '该标注的所有版本都将从工作台撤回。原始资料、承诺和磁盘历史保留。'
      }</p>`,
      '确认' + word,
      (_, commit) =>
        commit({ action: ending ? 'end_relation' : 'remove_contact', edition: value.edition }, () => {
          if (kind === 'person' && state.start === value.id) state.start = null;
          state.selected = null;
        }),
      true,
    );
  }
  return { directory, person, pin, relation, remove, keepDraft, form, editorFailure };
}
