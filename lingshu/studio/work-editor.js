import { esc as h, icon as i } from './icons.js';
import { editPlan, assess, sample, errors as planErrors } from './plan-editor.js';

export const roles = { person: '协作者', program: '程序', agent: '子代理', workflow: '工作流' };
export const needs = { fact: '现场实录', rule: '方法原件', measure: '数量验收', sample: '样件验收', trial: '初测通过', repeat: '双人复测通过' };
export const errors = {
  ...planErrors,
  work_event: '请选择一件事项。',
  work_target: '任务原件已不可用，请重新选择。',
  work_job: '请检查分工是否仍待回报，并写明收回理由。',
  work_version: '工作位置或分工有变化，请重新核对。',
  work_brief: '请写明理由与下一步。等待条件可以留空。',
  work_candidate: '请填写不同的接手人和具体分工，每个任务最多八位。',
  work_need: '请重新选择必要材料。不能重复、跨事项或用同名材料代替。',
  work_cycle: '这些任务会互相等待，请检查前置验收。',
  work_unchanged: '说明和工作位置均未改变。',
  work_blocked: '请先补齐条件或解除等待。',
  work_return: '请核对回报来源、内容和分工单，每单只收一次回报。',
  work_late: '只能复核当前有效单上已交回的成果。',
  work_check: '请在派单前为任务设好验收。',
  work_sample: '请选择与本次交回一致的文件，不能替换样件。',
  work_unavailable: '工作位置或分工单已不可用。',
};

// 功能名：列出指定类型下可作为前提的原件。
// 适用条件：已选本事项和任务。
// 子功能：分开事实、方法、数量、样件与经历结果，重名时引用批次。
// 不适用条件：不自动认领同名新版本。
function options(c, role, id) {
  const episode = ['trial', 'repeat'].includes(role);
  const pool = episode ? c.data.episodes : ['fact', 'rule'].includes(role)
    ? c.data.sources.filter((n) => n.role === role)
    : c.data.items.filter(
        (n) =>
          n.kind === 'goal' &&
          n.id !== c.data.detail.task.id &&
          n.assessment !== 'unset' &&
          (role !== 'sample' || n.sample),
      );
  return (
    `<option value="">${pool.length ? '请选择原件' : '暂无符合条件的条目'}</option>` +
    pool
      .map(
        (n) => `<option value="${h(n.id)}" ${n.id === id ? 'selected' : ''}>${h(episode ? n.title + ' · ' + n.id.slice(-8) : c.caption(n.id))}</option>`,
      )
      .join('')
  );
}

// 功能名：添加一项可编辑条件或接手候选。
// 适用条件：当前任务说明表单仍在前台。
// 子功能：按角色筛选原件，候选分别指定类型、名字和可做的事，限制每组八条。
// 不适用条件：选中候选不会自动派单。
function addLine(c, form, group, item = {}) {
  const isNeed = group === 'need',
    box = form.querySelector(`[data-lines=${group}]`);
  if (box.children.length >= 8) return;
  const el = document.createElement('div');
  const add = form.querySelector(`[data-add=${group}]`);
  const kinds = isNeed ? needs : roles;
  const choice = isNeed ? item.role : item.kind;
  el.className = 'wm-line';
  el.innerHTML = `<div class="wm-pair">
    <select aria-label="${isNeed ? '前提类型' : '接手类型'}" name="kind">${Object.entries(kinds)
      .map(([k, v]) => `<option value="${k}" ${choice === k ? 'selected' : ''}>${v}</option>`)
      .join('')}</select>
    ${
      isNeed
        ? `<select aria-label="必要材料" required name="ref">${options(c, item.role || 'fact', item.id)}</select>`
        : `<input name="person" list="wm-owners" aria-label="候选名称" placeholder="姓名或程序名" maxlength="48" required value="${h(item.name)}">`
    }
    <button type="button" class="ib" aria-label="移除${isNeed ? '条件' : '候选'}">${i('close', 16)}</button>
    </div>${
      isNeed
        ? item.id === null
          ? '<p class="pl-warning">原件不可用，请重新选择或明确移除。</p>'
          : ''
        : `<input name="skill" aria-label="能做什么" required maxlength="96" value="${h(item.skill)}" placeholder="能做什么，例如复核文件摘要">`
    }`;
  if (isNeed)
    el.querySelector('[name=kind]').onchange = (e) => {
      el.querySelector('[name=ref]').innerHTML = options(c, e.target.value);
    };
  el.querySelector('button').onclick = () => {
    el.remove();
    add.disabled = false;
    add.focus();
  };
  box.append(el);
  add.disabled = box.children.length >= 8;
  if (!choice) el.querySelector('select').focus();
}

// 功能名：提交一次本人确认的工作操作。
// 适用条件：表单通过浏览器基本校验，当前窗口仍属于原任务。
// 子功能：冻结重复操作，失败后保留输入并显示原因。
// 不适用条件：旧会话的失败不重放到新任务。
function send(c, form, input, message) {
  if (!form.isConnected || !c.active() || form.dataset.busy) return;
  form.dataset.busy = 'yes';
  const submit = form.querySelector('[type=submit]');
  submit.disabled = true;
  c.commit(input, message).catch((error) => {
    if (!form.isConnected || !c.active()) return;
    delete form.dataset.busy;
    submit.disabled = false;
    c.problem(error);
  });
}

// 功能名：编辑长期目的、下一步、等待条件和候选。
// 适用条件：左侧已选可见任务，浏览位置不一定是固定位置。
// 子功能：保留旧说明供核对，提示将会变化的判断单独绑定，保存时一并提交必要条件。
// 不适用条件：不从原件正文推断行动指令，不自动同意条件变更。
export function editBrief(c) {
  const w = c.data.detail,
    active = w.task.id === c.data.active;
  const example = c.demo && w.task.id === 'book-proof';
  const brief =
    w.brief ||
    (example
      ? {
          purpose: '避免把包装重量当成样书件数',
          next: '按独立包装复点，并交回清点单',
          needs: [
            { role: 'fact', id: 'book-count' },
            { role: 'rule', id: 'book-rule' },
          ],
          candidates: [
            { kind: 'person', name: '林青', skill: '到场清点' },
            { kind: 'agent', name: '核对助手', skill: '比对两张清单的差异' },
          ],
        }
      : {});
  const owners = [...new Set(c.data.items.map((item) => item.owner).filter(Boolean))];
  c.showPanel(
    c.panelHead(active ? '调整工作记忆' : '固定当前任务') +
      `
    <form class="panel-body pl-form wm-form" id="wm-brief">
    <div class="pl-summary"><small>${h(c.data.event)} · ${h(w.task.owner || '未定负责人')}</small>
    <h2>${h(c.caption(w.task.id))}</h2></div>
    ${w.gaps.includes('changed') ? '<p class="pl-warning">排期或上级条件已换版。核对当前分工后再保存。</p>' : ''}
    ${brief.why ? `<p class="pl-warning">旧说明仅供核对 · ${h(brief.why)}<br>请另写长期目的，把会变化的判断列入必要条件。</p>` : ''}
    <label>长期目的<input required name="why" maxlength="320" value="${h(brief.purpose)}" placeholder="即使当前判断改变，仍要达到什么目标"></label>
    <label>下一步<input required name="step" maxlength="240" value="${h(brief.next)}" placeholder="写一件下次打开就能确认的事"></label>
    <label>等什么再继续（可选）<input name="wait" maxlength="160" value="${h(brief.wait)}" placeholder="填写后暂停分工，确认条件已满足时再清空"></label>
    <section class="wm-box"><div><b>必要条件</b><button type="button" class="btn" data-add="need">${i('plus', 15)}加条件</button></div>
    <p class="tiny">把会变化的判断绑定到原件、经历核对或任务验收。缺一项就暂缓。</p><div data-lines="need"></div></section>
    <section class="wm-box"><div><b>可以找谁</b><button type="button" class="btn" data-add="who">${i('plus', 15)}加候选</button></div>
    <p class="tiny">可选同一事项的负责人，也可以写程序、子代理或工作流。</p>
    <datalist id="wm-owners">${owners.map((v) => `<option value="${h(v)}"></option>`).join('')}</datalist>
    <div data-lines="who"></div></section>
    <p class="tiny">${active ? '修改说明后，原分工单只能留作历史。' : '保存后，下次从此任务继续。其他任务的说明和分工仍保留。'}
    工作资料以明文保存在本机。首次使用前请备份，旧版无法打开修改后的资料库。</p>
    <div class="pl-actions"><button class="btn primary" type="submit">${i('pin', 16)}${active ? '保存工作记忆' : '保存并固定'}</button></div></form>`,
    true,
  );
  const form = c.panel.querySelector('#wm-brief');
  form.querySelectorAll('[data-add]').forEach((b) => (b.onclick = () => addLine(c, form, b.dataset.add)));
  brief.needs?.forEach((n) => addLine(c, form, 'need', n));
  brief.candidates?.forEach((v) => addLine(c, form, 'who', v));
  form.onsubmit = (e) => {
    e.preventDefault();
    const v = form.elements;
    const info = {
      purpose: v.why.value.trim(),
      next: v.step.value.trim(),
      wait: v.wait.value.trim() || null,
      needs: [...form.querySelectorAll('[data-lines=need] .wm-line')].map((el) => ({
        role: el.querySelector('[name=kind]').value,
        id: el.querySelector('[name=ref]').value,
      })),
      candidates: [...form.querySelectorAll('[data-lines=who] .wm-line')].map((el) => ({
        kind: el.querySelector('[name=kind]').value,
        name: el.querySelector('[name=person]').value.trim(),
        skill: el.querySelector('[name=skill]').value.trim(),
      })),
    };
    send(
      c,
      form,
      { action: 'pin_work', event: c.data.event, target: w.task.id, previous: c.data.pin, brief: info },
      '已固定，下次从这里继续',
    );
  };
}

// 功能名：登记交付或受阻。
// 适用条件：有一张尚未回报的确切分工单。
// 子功能：显示单号和接手人，收取来源与摘要，必要时从文件取得样件指纹。
// 不适用条件：不在这里确认验收，也不上传文件字节。
export function collect(c, job) {
  c.showPanel(
    c.panelHead('登记回报') +
      `<form class="panel-body pl-form wm-form" id="wm-return">
    <div class="pl-summary"><small>第 ${job.number} 单 · ${h(job.person)}</small><h2>${h(c.data.detail.task.title)}</h2></div>
    ${['cancelled', 'replaced'].includes(job.status) ? '<p class="pl-warning">这张单已失效，迟报只作留档。</p>' : ''}
    <label>结果<select name="state"><option value="submitted">交回成果</option><option value="blocked">遇到阻碍</option></select></label>
    <label>回报摘要<input name="summary" maxlength="320" required></label>
    <label>来源编号<input name="source" required pattern="[a-zA-Z0-9][a-zA-Z0-9._\\-]{0,95}" maxlength="96" placeholder="如 receipt-23"></label>
    ${job.sample ? '<div data-sample-box><label>本次交付文件（最多 8 MiB）<input type="file" required data-sample></label><small data-digest></small></div>' : ''}
    <p class="tiny">每单只收一次回报，保存后由另一来源复核。需要重新交付时请另开分工单。</p>
    <div class="pl-actions"><button class="btn primary" type="submit">保存回报</button></div></form>`,
  );
  const form = c.panel.querySelector('#wm-return'),
    v = form.elements;
  sample(c, form);
  if (job.sample)
    v.state.onchange = () => {
      form.querySelector('[data-sample-box]').hidden = v.state.value === 'blocked';
      form.querySelector('[data-sample]').disabled = v.state.value === 'blocked';
    };
  form.onsubmit = (e) => {
    e.preventDefault();
    const report = { state: v.state.value, summary: v.summary.value.trim(), source: v.source.value.trim() };
    if (job.sample && report.state === 'submitted')
      report.sha256 = form.querySelector('[data-sample]').dataset.fingerprint;
    send(
      c,
      form,
      { action: 'return_work', event: c.data.event, job: job.id, person: job.person, report },
      '已登记回报，进度和验收保持独立',
    );
  };
}

// 功能名：让负责人确认一张有限预算的分工单。
// 适用条件：固定位置仍有效，候选人已手工指定。
// 子功能：展示计划、前一单、工作内容，保存明确的接手人和分钟上限。
// 不适用条件：不向候选人发信，不启动程序或外部代理。
export function dispatch(c, index) {
  const w = c.data.detail,
    who = w.brief.candidates[index],
    last = w.jobs[0];
  c.showPanel(
    c.panelHead(last ? '重新分工' : '登记分工') +
      `<form class="panel-body pl-form wm-form" id="wm-send">
    <div class="pl-summary"><small>${roles[who.kind]} · ${h(who.name)}</small><h2>${h(w.task.title)}</h2>
    <p>${h(w.brief.next)}</p></div>
    <label>预算（分钟）<input type="number" name="minutes" min="1" max="1440" step="1" required></label>
    ${last ? `<p class="pl-warning">将接替第 ${last.number} 单。原单迟交只能留档，外部正在做的事情请另行协调。</p>` : ''}
    <p class="tiny">${w.task.assessment === 'unset' ? '尚未设置定量验收，若需独立验收请先调整计划。' : ''}
    只在本机登记。确认后可查看交给执行方的任务单，实际派发和计时由外部工作流负责。</p>
    <div class="pl-actions"><button type="submit" class="btn primary">确认登记第 ${(last?.number || 0) + 1} 单</button></div></form>`,
  );
  const form = c.panel.querySelector('#wm-send');
  form.onsubmit = (e) => {
    e.preventDefault();
    send(
      c,
      form,
      {
        action: 'dispatch_work',
        event: c.data.event,
        pin: c.data.pin,
        previous: last?.id || null,
        person: who.name,
        minutes: Number(form.elements.minutes.value),
      },
      '分工单已登记，尚未向外发送',
    );
  };
}

// 功能名：从当前任务打开共用的计划或独立实测表。
// 适用条件：工作记忆与日历仍在同一账本快照。
// 子功能：建立子任务时预选父项，复核交付时另附派单和回报编号，复用原日历读数输入。
// 不适用条件：只登记日历实测不能为分工单背书。
export async function planning(c, { target, parent, review } = {}) {
  const data = await c.request({ action: 'planner' });
  if (!c.active()) return;
  const row = target ? data.items.find((item) => item.id === target) : null;
  if (target && !row) return c.notice('计划已变化，请重新核对');
  const calendar = {
    ...c,
    data,
    state: { day: data.today, event: c.data.event || '' },
    commit: (input, message) => {
      if (review && input.action === 'assess_plan' && input.target === target)
        return c.commit(
          {
            action: 'review_work',
            event: c.data.event,
            job: review.id,
            reply: review.reply,
            previous: input.previous,
            result: input.result,
          },
          '已登记本单的独立实测',
        );
      return c.commit(input, message);
    },
  };
  if (review) {
    assess(calendar, row);
    const summary = c.panel.querySelector('#plan-result .pl-summary');
    summary?.insertAdjacentHTML(
      'beforeend',
      `<p>本次只复核第 ${review.number} 单 · ${h(review.person)}。请使用独立读数与新来源。</p>`,
    );
    return;
  }
  editPlan(calendar, row);
  if (parent) c.panel.querySelector('#plan-editor [name=parent]').value = parent;
}

// 功能名：明确收回尚未交回的分工。
// 适用条件：主持人选定待回报的单子并说明理由。
// 子功能：展示单号、人员和外部操作边界，确认后撤销此单的只读交付。
// 不适用条件：无法收回已发出的资料或强行停止外部进程。
export function cancelJob(c, job) {
  c.showPanel(
    c.panelHead('收回分工') +
      `<form class="panel-body pl-form" id="wm-cancel">
    <h3>第 ${job.number} 单 · ${h(job.person)}</h3>
    <p>确认后，这张单不能再读出任务，迟报只能留档。外部已运行的程序或代理，请在原工作流中另行停止。</p>
    <label>收回理由<input name="reason" required maxlength="160" autocomplete="off"></label>
    <div class="pl-actions"><button class="btn primary" type="submit">确认收回</button></div></form>`,
  );
  const form = c.panel.querySelector('#wm-cancel');
  form.onsubmit = (e) => {
    e.preventDefault();
    send(
      c,
      form,
      { action: 'cancel_work', event: c.data.event, job: job.id, reason: form.elements.reason.value.trim() },
      '已停止交付本单资料',
    );
  };
}
