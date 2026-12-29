import { esc as h, icon as i } from './icons.js';

export const kinds = { goal: '任务', promise: '承诺', agreement: '约定', event: '事件' };
export const gaps = {
  clock: '须确认是否赶得上截止',
  order: '计划晚于截止',
  target: '原件待核',
  day: '缺计划日',
  owner: '缺负责人',
  parent: '上级待核',
  fact: '实录失效',
  rule: '规则失效',
  lineage: '来源重复',
  check: '验收类型不符',
};
export const outcomes = {
  unset: '未设验收',
  awaiting: '待实测',
  passed: '数量与样件相符',
  matched: '数量符合',
  content: '样件不符',
  mismatch: '数值不符',
  unit: '单位不符',
  blocked: '暂缓验收',
  dependent: '缺独立复核',
};
export const errors = {
  plan_fields: '请检查标题、事项、负责人和排期选项，名称须为单行。',
  plan_date: '请填写有效的日历日期。设置时刻前请先选择日期。',
  plan_due: '承诺需填写明确的未来期限，不能用计划日替代。',
  plan_parent: '上级必须是同一事项内可用的任务，请检查上级链。',
  plan_cycle: '这样会形成循环，请选择其他上级。',
  plan_check: '定量验收需要计划日、负责人、实录、规则、整数目标和单位。',
  plan_fact: '请选择同一事项内可用的现场实录。',
  plan_rule: '请选择同一事项内可用的方法原件。',
  plan_lineage: '实录、规则和目标须有不同的来源。',
  plan_version: '计划或复核记录已换版，请刷新后重新确认。',
  plan_target: '任务已经不可用，请刷新后重选。',
  plan_result: '请独立填写复核人、来源编号、整数实测值及单位。',
  plan_sample: '请按事先约定提供本次实测文件。',
  plan_independent: '复核人不能与负责人相同，实测请另用独立的来源编号。',
  plan_blocked: '条件已经变化，请重查原件和上级。',
  plan_unchanged: '没有改动，已保留当前版本。',
  historical: '请回到今天再安排。',
};

// 功能名：显示对应编号的选项。
// 适用条件：已筛选的本机表单数据。
// 子功能：转义名称与值，按精确值回填。
// 不适用条件：不按题名猜编号。
function option(value, name, selected) {
  return `<option value="${h(value)}" ${value === selected ? 'selected' : ''}>${h(name)}</option>`;
}

// 功能名：给目标或独立实测提供度量栏。
// 适用条件：后端已经列出允许的计量单位。
// 子功能：限定整数范围和单位，登记实测时留空两栏。
// 不适用条件：不从目标拷贝实测值，不换算单位。
function measures(data, spec, caption) {
  return `<div class="pl-fields"><label>${caption}<input type="number" required name="value" step="1" min="0" max="1000000000" value="${h(spec?.value)}"></label>
    <label>单位<select required name="unit"><option value="">请选择</option>${data.units.map((u) => option(u, u, spec?.unit)).join('')}</select></label></div>`;
}

// 功能名：为事先选定的样件或本次实测计算文件摘要。
// 适用条件：本人显式勾选比对并选择本地文件。
// 子功能：检查大小、按原始字节计算摘要，用当前选择隔离迟到的结果。
// 不适用条件：不传文件名、路径或内容，不执行文件，不证明上传者身份。
export function sample(c, form, original = '') {
  const file = form.querySelector('[data-sample]');
  if (!file) return;
  const output = form.querySelector('[data-digest]');
  const toggle = form.querySelector('[name=compare]');
  if (toggle)
    toggle.onchange = () => {
      file.closest('label').hidden = !toggle.checked;
      file.disabled = !toggle.checked;
      output.hidden = !toggle.checked;
    };
  file.dataset.fingerprint = original;
  file.onchange = async () => {
    const picked = file.files[0];
    file.dataset.fingerprint = '';
    output.textContent = picked ? '正在计算摘要…' : original || '尚未选择文件';
    file.setCustomValidity('');
    if (!picked) {
      file.dataset.fingerprint = original;
      return;
    }
    if (picked.size > 8 * 1024 * 1024) {
      output.textContent = '文件超过 8 MiB，请选择较小的样件。';
      file.setCustomValidity(output.textContent);
      return;
    }
    file.setCustomValidity('请等候摘要计算完成。');
    try {
      const buffer = await picked.arrayBuffer();
      const hash = await crypto.subtle.digest('SHA-256', buffer);
      if (!form.isConnected || !c.active() || picked !== file.files[0]) return;
      file.dataset.fingerprint = Array.from(new Uint8Array(hash), (n) =>
        n.toString(16).padStart(2, '0'),
      ).join('');
      output.textContent = file.dataset.fingerprint;
      file.setCustomValidity('');
    } catch {
      if (!form.isConnected || picked !== file.files[0]) return;
      output.textContent = '无法读取样件，请重新选择本机文件。';
      file.setCustomValidity(output.textContent);
    }
  };
}

// 功能名：在确认关键改动后提交一次写入。
// 适用条件：持有人仍在当前编辑窗口，已有原快照。
// 子功能：对解除排期和既有实测换版二次确认，阻止重复提交并反馈结果。
// 不适用条件：冲突不自动重试，也不能沿用失效版本。
function submit(c, form, input, message, ask = '') {
  if (!c.active() || !form.isConnected || form.dataset.busy) return;
  if (ask && form.dataset.confirm !== input.action) {
    form.dataset.confirm = input.action;
    const warning = form.querySelector('.pl-confirm');
    warning.hidden = false;
    warning.textContent = ask + ' 再按一次确认。';
    warning.scrollIntoView({ block: 'nearest' });
    return;
  }
  form.dataset.busy = 'yes';
  form.querySelectorAll('button').forEach((b) => {
    b.disabled = true;
  });
  c.commit(input, message).catch((error) => {
    if (!form.isConnected || !c.active()) return;
    delete form.dataset.busy;
    form.querySelectorAll('button').forEach((b) => {
      b.disabled = false;
    });
    c.problem(error);
  });
}

// 功能名：录入与某一版计划绑定的独立实测。
// 适用条件：量化目标已保存，所需条件仍可用。
// 子功能：列出两个原件、负责人和上次结果，提交独立读数并由后端裁定。
// 不适用条件：不认证填报人，不把本人进度当成实测。
export function assess(c, row) {
  if (!row.settings.check || row.gaps.length || !c.active()) return;
  const p = row.settings,
    spec = p.check;
  c.showPanel(
    c.panelHead('登记独立实测') +
      `<form class="panel-body pl-form" id="plan-result">
    <div class="pl-summary"><small>${h(row.event)} · 负责人 ${h(p.owner)}</small><h2>${h(row.title)}</h2>
    <p>目标 <b>${spec.value} ${h(spec.unit)}</b> · ${outcomes[row.assessment]}</p>
    <div class="pl-refs">${c.jump(spec.fact)}${c.jump(spec.rule)}</div>
    ${row.result ? `<small>上次由 ${h(row.result.reviewer)} 登记 ${row.result.value} ${h(row.result.unit)} · ${h(row.result.source)} · ${h(row.review_at.slice(0, 16).replace('T', ' '))}</small>` : ''}
    </div>
    <div class="pl-fields"><label>复核人<input name="reviewer" maxlength="48" required autocomplete="off" placeholder="与负责人分开"></label>
      <label>实测来源编号<input name="source" required maxlength="96" pattern="[A-Za-z0-9][A-Za-z0-9._\\x2d]{0,95}" placeholder="例如 scan-02"></label></div>
    ${measures(c.data, null, '实测值')}
    ${
      spec.sha256
        ? `<label>本次交付的实测文件<input type="file" data-sample required></label>
      <small class="pl-hash" data-digest>与原样件逐字节比对，只登记文件摘要，最多 8 MiB。</small>`
        : ''
    }
    <p class="tiny">来源用字母或数字开头，可含点、短横线和下划线。独立核对单位与数值，保留不符的结果。姓名和来源由持有人申报。</p>
    <p hidden class="pl-confirm"></p>
    <div class="pl-actions"><button type="button" class="btn" id="pl-edit-back">查看计划</button>
      <button type="submit" class="btn primary">保存实测</button></div></form>`,
    true,
  );
  const form = c.panel.querySelector('#plan-result');
  sample(c, form);
  form.querySelector('#pl-edit-back').onclick = () => editPlan(c, row);
  form.onsubmit = (e) => {
    e.preventDefault();
    const v = form.elements;
    submit(
      c,
      form,
      {
        action: 'assess_plan',
        target: row.id,
        version: row.version,
        previous: row.review_id,
        result: {
          reviewer: v.reviewer.value.trim(),
          source: v.source.value.trim(),
          unit: v.unit.value,
          value: Number(v.value.value),
          ...(spec.sha256 ? { sha256: form.querySelector('[data-sample]').dataset.fingerprint } : {}),
        },
      },
      '实测已保存',
    );
  };
}

// 功能名：按事项和角色更新候选原件及上级。
// 适用条件：已知当前事项名与任务类型，持有人打开或修改表单。
// 子功能：只给同事项的可用记录，保留可见的精确版本，停用无关栏位。
// 不适用条件：没有可用候选时不猜测一个同名来源。
function choices(c, form, row, first) {
  const v = form.elements,
    kind = row?.kind || v.kind.value;
  const event = row?.event || v.event.value.trim(),
    spec = row?.settings.check;
  const promise = !row && kind === 'promise';
  form.querySelector('#pl-due').hidden = !promise;
  v.due.required = promise;
  const parents = c.data.items.filter(
    (r) =>
      r.kind === 'goal' &&
      r.id !== row?.id &&
      r.event === event &&
      !r.gaps.includes('target') &&
      !r.gaps.includes('parent'),
  );
  v.parent.innerHTML =
    option('', '独立事项', '') +
    parents
      .map((r) =>
        option(r.id, r.title + ' · ' + r.id.slice(-6), first ? row?.settings.parent : v.parent.value),
      )
      .join('');
  const goal = kind === 'goal';
  form.querySelector('#pl-criterion').hidden = !goal;
  const on = goal && v.verify.checked;
  form.querySelector('#pl-requirements').hidden = !on;
  form.querySelector('#pl-requirements').disabled = !on;
  v.day.required = on || !!v.time.value;
  v.owner.required = on;
  for (const name of ['fact', 'rule']) {
    const choices = c.data.sources.filter((s) => s.event === event && s.role === name);
    v[name].innerHTML =
      option('', choices.length ? '选择原件' : '暂无同事项原件', '') +
      choices
        .map((n) => option(n.id, n.title + ' · ' + n.id.slice(-6), first ? spec?.[name] : v[name].value))
        .join('');
  }
}

// 功能名：新建、改期或解除一条安排。
// 适用条件：本机当前快照，新建时按选中日期起草，修改时按原版本回填。
// 子功能：分别登记承诺期限、计划日、优先级、责任和验收条件，解释计划与内容核对的区别，提供原件、工作位置与复核入口。
// 不适用条件：不改变原记录的发生时间，不把未来预告当成在办任务。
export function editPlan(c, row = null) {
  if (row?.status === 'upcoming' || !c.active()) return;
  const p = row?.settings || {},
    spec = p.check;
  const events = [...new Set([...c.data.items, ...c.data.sources].map((r) => r.event))].sort();
  const selected = row ? p.day : c.state.day;
  const due = row?.slots.find((s) => s.kind === 'due');
  const type = p.important == null ? 'auto' : p.important ? 'important' : 'normal';
  const title = row ? '编辑安排' : '新建安排';
  c.showPanel(
    c.panelHead(title) +
      `<form class="panel-body pl-form" id="plan-editor">
    ${
      row
        ? `<div class="pl-summary"><small>${h(row.event)} · ${kinds[row.kind]}</small><h2>${h(row.title)}</h2>
      <div class="pl-refs"><button type="button" data-action="detail" data-id="${h(row.id)}">${i('link', 14)} 查看原件</button>
      ${c.working && row.kind === 'goal' && !row.gaps.includes('target') ? `<button type="button" data-action="work-item" data-id="${h(row.id)}">${i('working', 14)} 工作记忆</button>` : ''}
      <button type="button" id="pl-package">${i('handover', 14)} 交接复核</button></div>
      ${due ? `<p>承诺截止 ${due.day} ${due.time} · 调整计划不改变期限</p>` : ''}
      ${row.gaps.length ? `<small class="pl-warning">${row.gaps.map((k) => gaps[k]).join(' · ')}</small>` : ''}
      ${row.kind === 'goal' && row.gaps.includes('day') ?
        '<p class="tiny">任务已保存，可以安排日期。还没定日期可以直接关闭，之后在「待排日期」找回。</p>' : ''}
      ${row.kind === 'goal' && row.gaps.includes('target') ?
        '<p class="tiny">「原件待核」表示内容仍需核实，点「查看原件」即可检查。</p>' : ''}
      </div>`
        : `<label>标题<input name="title" required maxlength="96" placeholder="这次要完成什么" autocomplete="off"></label>
    <div class="pl-fields"><label>类型<select name="kind">${c.data.create.map((k) => option(k, kinds[k], false)).join('')}</select></label>
      <label>事项<input name="event" list="pl-events" required maxlength="96" value="${h(c.state.event)}" placeholder="例如 山海书展">
      <datalist id="pl-events">${events.map((e) => option(e, e, false)).join('')}</datalist></label></div>
      <label>补充说明（可选）<input name="body" maxlength="1000" placeholder="原话、需求或需要交付的内容"></label>`
    }
    <label id="pl-due" hidden>承诺截止 · 东八区<input type="datetime-local" name="due" min="${c.data.today}T00:00" max="2199-12-31T23:59"></label>
    <div class="pl-fields"><label>计划日<input type="date" name="day" min="1900-01-01" max="2199-12-31" value="${h(selected)}"></label>
      <label>处理时刻 · 留空为全天<input type="time" name="time" value="${h(p.time)}"></label></div>
    <div class="pl-fields"><label>负责人<input name="owner" value="${h(p.owner)}" placeholder="还没定可留空" maxlength="48"></label>
      <label>上级任务<select name="parent"></select></label></div>
    <div class="pl-fields"><label>重要性<select name="important">${option('auto', '按记录类型判断', type)}${option('important', '重要', type)}${option('normal', '不重要', type)}</select></label>
      <div class="pl-ticks"><label><input name="urgent" type="checkbox" ${p.urgent ? 'checked' : ''}>立即加急</label>
      <label><input name="handled" type="checkbox" ${p.handled ? 'checked' : ''}>已处理</label></div></div>
    <p class="tiny">${row?.near.length ? '当前紧急依据为' + row.near.map((k) => ({ plan: '计划时间', due: '承诺期限', starts: '生效时间' })[k]).join('和') + '。' : ''}计划或期限进入 24 小时内会自动提级。已处理仅记本人进度，承诺仍须在原件结案。</p>
    <p class="pl-warning" id="pl-order" hidden></p>
    <section id="pl-criterion"><label class="pl-switch"><input type="checkbox" name="verify" ${spec ? 'checked' : ''}>为任务设置定量验收</label>
      <fieldset id="pl-requirements">
        <p class="tiny">先用“记一笔”登记同一事项的现场实录与方法原件，两者来源应当不同。</p>
        <div class="pl-fields"><label>现场实录 · 日记事件<select required name="fact"></select></label>
          <label>执行规则 · 图书馆方法<select required name="rule"></select></label></div>
        ${measures(c.data, spec, '目标值')}
        <label class="pl-switch"><input type="checkbox" name="compare" ${spec?.sha256 ? 'checked' : ''}>另与标准样件逐字节比对</label>
        <label ${spec?.sha256 ? '' : 'hidden'}>标准样件 · 只登记摘要，最多 8 MiB<input type="file" data-sample ${spec?.sha256 ? '' : 'required disabled'}></label>
        <small class="pl-hash" data-digest ${spec?.sha256 ? '' : 'hidden'}>${spec?.sha256 || '尚未选择文件'}</small>
        ${
          spec
            ? `<div class="pl-assessment"><b>${outcomes[row.assessment]}</b> ${row.result ? `${row.result.value} ${h(row.result.unit)} · ${h(row.result.reviewer)} · ${h(row.result.source)}` : ''}
          <button class="btn" id="pl-assess" type="button" ${row.gaps.length ? 'disabled' : ''}>登记实测</button></div>`
            : ''
        }
      </fieldset></section>
    <p class="tiny">日程保存在本机，工作记忆续接资料会包含相关安排。首次保存前请备份，早期版本无法读取新记录。</p>
    <p hidden class="pl-confirm"></p>
    <div class="pl-actions">${row?.version ? '<button type="button" class="btn" id="pl-clear">解除安排</button>' : ''}
      <button type="submit" class="btn primary">${row ? '保存安排' : '创建安排'}</button></div>
    </form>`,
    true,
  );
  const form = c.panel.querySelector('#plan-editor'),
    v = form.elements;
  sample(c, form, spec?.sha256);
  choices(c, form, row, true);
  form.oninput = (e) => {
    const order = form.querySelector('#pl-order');
    const limit = due ? due.day + 'T' + due.time : v.kind?.value === 'promise' ? v.due.value : '';
    const late =
      limit &&
      v.day.value &&
      (v.day.value > limit.slice(0, 10) ||
        (v.day.value === limit.slice(0, 10) && v.time.value && v.time.value > limit.slice(11)));
    order.hidden = !late && !(limit && v.day.value === limit.slice(0, 10) && !v.time.value);
    order.textContent = late
      ? '这项计划晚于承诺截止时间，仍可保存，交接表会显示风险。'
      : '计划与截止在同一天，填写处理时刻可核对先后顺序。';
    delete form.dataset.confirm;
    form.querySelector('.pl-confirm').hidden = true;
    if (['kind', 'event', 'verify', 'time'].includes(e.target.name)) choices(c, form, row, false);
    const review = form.querySelector('#pl-assess');
    if (review) {
      review.disabled = true;
      review.textContent = '请先保存新版本';
    }
  };
  if (row) form.querySelector('#pl-package').onclick = () => c.handoff(row.event);
  if (spec) form.querySelector('#pl-assess').onclick = () => assess(c, row);
  if (row?.version)
    form.querySelector('#pl-clear').onclick = () =>
      submit(
        c,
        form,
        { action: 'clear_plan', target: row.id, previous: row.version },
        '已解除安排，原件仍在',
        '将解除日期、分工和本版验收，保留原件与承诺期限。',
      );
  form.onsubmit = (e) => {
    e.preventDefault();
    const settings = {
      day: v.day.value || null,
      time: v.time.value || null,
      owner: v.owner.value.trim() || null,
      important: v.important.value === 'auto' ? null : v.important.value === 'important',
      urgent: v.urgent.checked,
      handled: v.handled.checked,
      parent: v.parent.value || null,
      check: !form.querySelector('#pl-requirements').disabled
        ? {
            fact: v.fact.value,
            rule: v.rule.value,
            unit: v.unit.value,
            value: Number(v.value.value),
            ...(v.compare.checked
              ? { sha256: form.querySelector('[data-sample]').dataset.fingerprint }
              : {}),
          }
        : null,
    };
    const request = row
      ? { action: 'save_plan', target: row.id, previous: row.version, settings }
      : {
          action: 'new_plan',
          title: v.title.value.trim(),
          event: v.event.value.trim(),
          kind: v.kind.value,
          settings,
          ...(v.body.value.trim() ? { body: v.body.value.trim() } : {}),
          ...(v.kind.value === 'promise' ? { due: v.due.value } : {}),
        };
    const changed =
      row?.result &&
      (['day', 'time', 'parent', 'owner'].some((k) => settings[k] !== p[k]) ||
        ['unit', 'value', 'fact', 'rule', 'sha256'].some((k) => settings.check?.[k] !== spec?.[k]));
    const warning = changed
      ? '任务条件变化后须重新实测，原版结果只作历史记录。'
      : spec && !settings.check
        ? '将移除定量验收条件。'
        : row?.gaps.includes('parent') && !settings.parent
          ? '将解除原来的上级关系。'
          : '';
    submit(c, form, request, '已保存安排', warning);
  };
}
