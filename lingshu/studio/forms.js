import { esc as h, icon as i } from './icons.js';
import { locales } from './locale.js';
import { exceptionFields } from './recall.js';
import { mountFiling } from './filing.js';
import { upgradeNote } from './catalog.js';

/** 功能名：绘制一个可选项。适用条件：已有编号、可见名称与选中标记。
 * 子功能：转义名称和编号后按标记选中。不适用条件：不把显示名称当作提交值。 */
const option = (v, label, sel = false) =>
  `<option value="${h(v)}" ${sel ? 'selected' : ''}>${h(label)}</option>`;
/** 功能名：绘制下拉选择。适用条件：选项与初值由表单指定。子功能：按给定顺序取名称，缺名称时保留原值。不适用条件：不添加未列出的值。 */
const pick = (name, values, selected, labels) =>
  `<select name="${name}">${values.map((x) => option(x, labels[x] || x, x === selected)).join('')}</select>`;
/** 功能名：生成可省略的估计值输入。适用条件：预估成本或机会有非负上界。
 * 子功能：设定范围和任意小数步长，缺值留白。不适用条件：不把尚未估计填作零。 */
const num = (name, label, val = '', max = 10000000) =>
  `<label>${label}<input type="number" name="${name}" value="${val ?? ''}" min="0" max="${max}" step="any" placeholder="未估计"></label>`;

/** 功能名：核对即将生效的治理操作。适用条件：已取得当前卡片和动作。
 * 子功能：显示本次对象和影响，只接受明确肯定的返回值。不适用条件：不在确认框内写账本。 */
export function confirmAction(action, card, language) {
  const text = locales.select(language);
  const { questions, operations, buttons } = text;
  const dialog = document.querySelector('#confirm');
  dialog.lang = text.language;
  dialog.innerHTML = `<form method="dialog" class="panel-body"><h2 id="confirm-title">${h(questions[action])}</h2><b>${h(card.title)}</b><p>${h(operations[action])}</p>
 <div class="actions"><button class="btn" value="cancel" autofocus>${h(buttons.cancel)}</button><button class="btn ${action === 'withdraw' ? 'danger' : 'primary'}" value="yes">${h(buttons[action])}</button></div></form>`;
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) =>
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'yes'), { once: true }),
  );
}

// 功能名：在本机登记原件、试验或更正。
// 适用条件：使用者选择已启用的部件，正在填写一份材料。
// 子功能：区分已有原件、会话续接与经历页的事项建议，按来源填写条件，确认后提交。
// 不适用条件：不推断执行人或试验结果，不自动把新试验绑定到任何经历。
export function mountForm({
  panel,
  showPanel,
  panelHead,
  data,
  prior,
  op,
  initialEvent,
  selectedMethod,
  probe,
  application,
  records,
  kindLabel,
  origins,
  marks,
  api,
  save,
  fail,
  notice,
  defaultPart,
  continuation,
  propose,
  helpLanguage,
}) {
  const help = locales.select(helpLanguage);
  const old = prior?.card,
    challenge = op === 'challenge',
    exception = op === 'override',
    editing = exception || op === 'change' || op === 'correct',
    trial = op === 'trial';
  const choices = data.plugins.filter((p) => p.enabled);
  const first = editing ? old.part : trial || challenge ? 'diary' : defaultPart;
  const part = choices.find((p) => p.id === first) || choices[0];
  if (!part) {
    notice('请先启用一个部件');
    return;
  }
  if (challenge && part.id !== 'diary' && part.id !== 'library') {
    notice('补充反证需要先启用日记或图书馆');
    return;
  }
  /** 功能名：列出普通登记类别。适用条件：已有本次启用的部件。
   * 子功能：从登记类别排除专用的试验入口。不适用条件：不改变部件允许的底层类型。 */
  const kinds = (p) => p.kinds.filter((k) => k !== 'trial');
  const initialKind = editing
    ? old.kind
    : challenge && part.id === 'diary'
      ? 'event'
      : trial
        ? 'trial'
        : kinds(part)[0];
  const header = {
    new: '记一笔',
    correct: '更正原记录',
    change: '从现在开始改变',
    override: help.recall.action,
    trial: '登记一次试验',
    challenge: '补充反证',
  }[op];
  const now = data.now,
    zone = now.slice(-6);
  const fixed = editing || trial || challenge;
  const source = editing && !exception ? old.source : '';
  const previous = editing && !exception ? prior : null;
  const linkedPaths = previous ? old.paths.map((p) => p.refs) : [];
  if (linkedPaths.flat().some((x) => !x)) {
    notice('已有依据不可用，请另记新条目并复核来源。');
    return;
  }
  const pool = records.filter((r) => r.state === 'live' && (!editing || r.id !== old.id));
  const parts = choices.map((p) => option(p.id, p.label, p.id === part.id)).join('');
  const oldTrial =
    selectedMethod &&
    records.find(
      (r) =>
        r.id ===
        (selectedMethod.training[0] || selectedMethod.held[0] || selectedMethod.transfer[0]),
    );
  const ids = linkedPaths.map((p) => new Set(p));
  const identifier = crypto.randomUUID();
  const costs = previous?.cost || {};
  const sampleTitle = exception ? help.recall.label + ' · ' + old.title : challenge ? '复核「' + old.title + '」' : editing ? old.title : '';
  showPanel(
    panelHead(header) +
      `<form id="write" class="panel-body"><div class="inputs-scroll">
  <p class="muted" lang="${h(help.language)}">${h(help.operations[op])}</p>
  ${exception ? `<p class="callout">${h(help.recall.base)} · ${h(old.title)}<br>${h(help.recall.original)}　${h(prior.body)}</p>${exceptionFields(help, old)}` : ''}
  ${continuation ? `<p class="callout">续接会话　${h(continuation.name)} · #${h(continuation.id)}<br>已在「整理分类」中预选这场会话，可自行更改。</p>` : ''}
  ${challenge ? `<p class="callout">针对　${h(old.title)}</p>` : ''}
  <div class="fields pair" ${trial ? 'hidden' : ''}><label>部件<select name="part" ${fixed ? 'disabled' : ''}>${parts}</select></label>
    <label>类别<select name="kind" ${fixed ? 'disabled' : ''}>${(trial ? ['trial'] : kinds(part)).map((k) => option(k, kindLabel(part.id, k), initialKind === k)).join('')}</select></label>
  </div>
  <label>标题<input name="title" maxlength="96" value="${h(sampleTitle.slice(0, 96))}" placeholder="${trial ? '例如，第 1 次交付测试' : '一句话概括这件事'}" required autofocus></label>
  <label>${trial ? '本次观察和实际结果' : '原话或观察'}<textarea name="body" maxlength="16000" rows="4" required placeholder="保留可回查的原文">${h(previous?.body)}</textarea></label>
  <div class="fields pair"><label>所属事项<input name="event" maxlength="96" list="events" value="${h(old?.event || continuation?.name || initialEvent || '')}" required placeholder="例如，周报交接" ${editing ? 'readonly' : ''}></label>
  <datalist id="events">${[...new Set(records.map((r) => r.event))].map((x) => option(x, x)).join('')}</datalist>
  <label>发生时间（东八区）<input type="datetime-local" name="time" max="${now.slice(0, 16)}" value="${op === 'correct' ? old.time.slice(0, 16) : now.slice(0, 16)}" required ${op === 'correct' ? 'readonly' : ''}></label></div>
  <div class="fields pair"><label>来源编号<input name="source" pattern="[a-zA-Z0-9][a-zA-Z0-9_.\\-]{0,95}" maxlength="96" value="${h(source)}" placeholder="${trial ? '填写独立试验编号' : '不填则使用本人的来源标记'}" ${trial ? 'required' : ''}></label>
   <label>材料来自${pick('origin', trial ? ['observed'] : editing ? ['stated', 'observed'] : Object.keys(origins), previous?.card.origin || (trial ? 'observed' : 'stated'), origins)}</label></div>
  ${
    trial
      ? `<section class="block">
    <div class="fields pair"><label>方法名称<input name="method" required maxlength="80" value="${h(selectedMethod?.name || '')}" placeholder="例如，文件交付核验"></label>
    <label>版本<input name="version" value="${h(selectedMethod?.version || 'v1')}" pattern="[A-Za-z0-9][A-Za-z0-9_.\\-]{0,95}" required></label></div>
    ${application ? '<p class="callout">带入了刚才核对的条件。请核实本次实际输入，另填实际结果。仅限事先另留的核验样本或换任务记录。</p>' : ''}
    <div class="fields pair"><label>事先分组${application ? '<select name="split" required><option value="">请选择事先确定的用途</option><option value="check">独立复核</option><option value="transfer">换任务</option></select>' : pick('split', ['learn', 'check', 'transfer'], 'learn', { learn: '学习', check: '独立复核', transfer: '换任务' })}</label>
    <label>实际结果<select name="passed" required><option value="">请选择实际结果</option><option value="yes">通过</option><option value="no">未通过</option></select></label></div>
    <h3>事前能看到的条件</h3>${probe ? '<p class="tiny">已按待验证的情形预填，请按实际情况逐项更正。</p>' : ''}<div id="conditions"></div><button type="button" id="append-condition" class="btn">增加一个条件</button>
   </section>`
      : ''
  }
  <div class="fields pair"><label>留存意愿${pick('role', ['normal', ...Object.keys(marks)], previous?.card.role || 'normal', { normal: '普通', ...marks })}</label>
    <label>标签<input name="tags" value="${h(previous?.card.tags.join('，'))}" placeholder="多个标签用逗号分开"></label></div>
  <div id="feeling" hidden class="fields pair">${num('emotion', '本人情绪偏差（0 到 1）', previous?.feeling.deviation, 1)}
    ${num('expression', '对外表达（可不填）', previous?.feeling.expression, 1)}</div>
  <div id="promise" hidden class="block"><label>约定期限（东八区）<input type="datetime-local" name="due" value="${h(previous?.card.due?.slice(0, 16))}"></label>
   <label>也可以试算相对日期<div class="inline"><input name="phrase" maxlength="64" placeholder="例如，明天"><button id="calc-day" type="button" class="btn">查日期</button></div></label><p class="tiny" id="hint"></p></div>
  ${
    trial || exception
      ? ''
      : `<details class="block" id="evidence"><summary>成立条件与原始依据</summary>
   <p class="tiny" lang="${h(help.language)}">${h(help.parameters.paths)}</p>
   <div id="paths"></div><button type="button" class="btn" id="append-path">${i('plus', 15)}增加一组依据</button>
   <label class="check"><input type="checkbox" name="unclear" ${previous?.card.complete === false ? 'checked' : ''}>还有依赖没有查清</label></details>`
  }
  <details id="write-filing" class="block" ${part.filing ? '' : 'hidden'}>
    <summary>${h(help.catalog.edit)} · ${h(help.catalog.moreInfo)}</summary>
    ${upgradeNote(data, help.catalog)}
    <label class="check"><input type="checkbox" name="auto_file">${h(help.catalog.autoFile)}</label>
    <small>${h(help.catalog.autoFileHint)}</small>
    <div class="file-inputs"></div>
  </details>
  <details class="block"><summary>有效时限与成本估计</summary>
   ${exception ? '' : `<label id="until-label">有效到此刻之前<input type="datetime-local" name="until" value="${h(previous?.card.until?.slice(0, 16))}"></label>`}
   <p class="tiny" lang="${h(help.language)}">${h(help.parameters.costs)}</p>
   <div class="fields pair">${num('acquisition', '首次取得', costs.acquisition)}${num('maintenance', '额外维护', costs.maintenance ?? 0)}</div>
   <div id="goal-costs" hidden><p class="tiny" lang="${h(help.language)}">${h(help.parameters.uses)}</p><div class="fields pair">${num('rebuild', '忘记后重建', costs.rebuild)}${num('verify', '持有时复核', costs.verify)}</div>${num('chance', '使用机会（0 到 1）', costs.chance, 1)}</div>
  </details>
  </div><div class="save-bar">
  <section class="callout" id="ev-suggestion" role="status" hidden></section>
  <p class="tiny" id="hint-edit" role="alert"></p>
  <div class="actions"><button type="button" class="btn" data-action="dismiss">取消</button>
    <button id="save" class="btn primary" type="submit">${exception ? h(help.recall.save) : editing ? '保存新版本' : data.demo ? '保存到示例' : '保存记忆'}</button></div></div>
  </form>`,
    true,
  );
  const form = panel.querySelector('#write'),
    f = form.elements;
  /** 功能名：查找登记控件。适用条件：当前表单已挂载。子功能：只搜索本表单内首个匹配元素。不适用条件：不触及其他编辑器。 */
  const $ = (s) => form.querySelector(s);
  const readFiling = mountFiling($('#write-filing'), () => api('catalog', { head:data.head }),
    continuation ? {session:continuation, objects:[], collections:[], purposes:[], tags:[]} : undefined);
  /** 功能名：读取可选估计。适用条件：字段允许空值。子功能：空值返回未估，零保留为零。不适用条件：不验证成本口径。 */
  const optional = (x) => (f[x]?.value ? Number(f[x].value) : null);
  /** 功能名：展示表单问题。适用条件：输入需纠正或写入需重核。子功能：以纯文本提示并标记警示样式。不适用条件：不自动重试提交。 */
  const show = (s) => {
    $('#hint-edit').textContent = s;
    $('#hint-edit').className = 'danger-text';
  };
  if (op === 'new') {
    const box = $('#ev-suggestion');
    let seq = 0,
      pending;
    form.addEventListener('input', () => {
      const current = ++seq;
      clearTimeout(pending);
      box.hidden = true;
      box.replaceChildren();
      const event = f.event.value.trim(),
        message = f.body.value;
      if (
        f.part.value !== 'diary' ||
        f.kind.value !== 'message' ||
        f.origin.value !== 'stated' ||
        !message.trim() ||
        message.length > 4000 ||
        !event ||
        event.length > 96
      )
        return;
      pending = setTimeout(async () => {
        if (!form.isConnected) return;
        try {
          const r = await api('work', {
            head: data.head,
            input: { action: 'suggest', event, message },
          });
          if (!form.isConnected || seq !== current) return;
          if (r.status === 'opt_out') {
            box.textContent = '原话中有不记录的要求。这里仍是草稿，手动保存会保留这条消息。';
            box.hidden = false;
            return;
          }
          if (!r.candidates.length) return;
          const names = {
            correct: '纠错',
            reschedule: '改期',
            withdraw: '撤回',
            close: '结束约定',
            cancel: '取消安排',
            challenge: '反证',
            update: '变更',
          };
          box.innerHTML = `<p>可能是${names[r.candidates[0].relation]}。直接保存会新增消息，原记录保持不变。</p><button type="button" class="btn link">只带原话和事项去核对 ${i('right', 16)}</button>`;
          box.hidden = false;
          box.querySelector('button').onclick = () => propose(event, message);
        } catch {
          // Suggestions never write or replace the user's unsaved draft.
          if (form.isConnected && seq === current) {
            box.textContent = '暂时无法核对变更，请保留原话并检查资料版本。';
            box.hidden = false;
          }
        }
      }, 320);
    });
  }
  const hint = $('#hint');
  let hintVersion = 0;
  let forced = false;
  let original = { role: f.role.value, origin: f.origin.value };
  /** 功能名：联动类别与可填字段。适用条件：用户已选定记录类别。
   * 子功能：撤销旧日期建议，切换期限、情绪、成本输入，出入约定模式时保存或还原角色与来源。不适用条件：不替用户决定约定日期。 */
  function typeChange() {
    resetHints();
    const k = f.kind.value;
    $('#promise').hidden = k !== 'promise';
    $('#feeling').hidden = k !== 'message';
    $('#goal-costs').hidden = k !== 'goal';
    if (k === 'promise' && !forced) {
      original = { role: f.role.value, origin: f.origin.value };
      f.role.value = 'duty';
      f.origin.value = 'stated';
    } else if (k !== 'promise' && forced) {
      f.role.value = original.role;
      f.origin.value = original.origin;
    }
    forced = k === 'promise';
    f.role.disabled = forced;
    f.origin.disabled = forced || trial || exception;
    if (!exception) $('#until-label').hidden = forced;
    f.until.disabled = forced;
    for (const group of [$('#goal-costs'), $('#feeling'), $('#promise')]) {
      group.querySelectorAll('input').forEach((x) => (x.disabled = group.hidden));
    }
  }
  typeChange();
  f.part.onchange = () => {
    $('#write-filing').hidden = !choices.find(p => p.id === f.part.value)?.filing;
    f.kind.innerHTML = kinds(choices.find((p) => p.id === f.part.value))
      .map((k) => option(k, kindLabel(f.part.value, k)))
      .join('');
    typeChange();
  };
  f.kind.onchange = typeChange;
  // 功能名：撤下旧的日期备选。
  // 适用条件：用户修改期限说法、切换记录类别或重新查询。
  // 子功能：推进请求序号，清空候选按钮和说明。
  // 不适用条件：不改动已选定的期限。
  function resetHints() {
    hintVersion++;
    hint.replaceChildren();
  }
  f.phrase.oninput = resetHints;
  $('#calc-day').onclick = async () => {
    resetHints();
    const version = hintVersion;
    const phrase = f.phrase.value.trim();
    /** 功能名：验收日期建议。适用条件：查询已有结果。子功能：比对表单、类别、序号和说法。不适用条件：不确认期限。 */
    const active = () => form.isConnected && version === hintVersion &&
      f.kind.value === 'promise' && f.phrase.value.trim() === phrase;
    try {
      const r = await api('hint', { phrase });
      if (!active()) return;
      hint.textContent = r.options.length
        ? '候选日期，选择后仍需确认期限。'
        : '日期不明确，请直接填写。';
      for (const val of r.options) {
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn';
        b.textContent = val;
        b.onclick = () => {
          if (active()) f.due.value = val + 'T' + (f.due.value.slice(11, 16) || '09:00');
        };
        hint.append(b);
      }
    } catch (e) {
      if (active()) fail(e);
    }
  };
  /** 功能名：编辑多组依据。适用条件：表单中已备有可选卡片和各组编号。
   * 子功能：同组内去重并支持增减原件或整组。不适用条件：不判定该组已满足读取条件。 */
  function drawPaths() {
    $('#paths').innerHTML = ids
      .map(
        (path, index) => `<fieldset><legend>第 ${index + 1} 组 · 同时具备</legend>
    <div class="cluster">${[...path].map((k) => `<button type="button" class="btn" data-unlink="${index}" data-key="${k}">${h(records.find((x) => x.id === k)?.title || '依据不可用')} ${i('close', 13)}</button>`).join('')}</div>
    <div class="inline"><select data-attach="${index}" aria-label="添加依据"><option value="">选择一条依据…</option>${pool
      .filter((p) => !path.has(p.id))
      .map((r) => option(r.id, r.title))
      .join('')}</select>
    <button type="button" class="btn" data-drop="${index}">移除本组</button></div></fieldset>`,
      )
      .join('');
    form.querySelectorAll('[data-attach]').forEach(
      (el) =>
        (el.onchange = () => {
          if (el.value) {
            ids[el.dataset.attach].add(el.value);
            drawPaths();
          }
        }),
    );
    form.querySelectorAll('[data-drop]').forEach(
      (el) =>
        (el.onclick = () => {
          ids.splice(Number(el.dataset.drop), 1);
          drawPaths();
        }),
    );
    form.querySelectorAll('[data-unlink]').forEach(
      (el) =>
        (el.onclick = () => {
          ids[el.dataset.unlink].delete(el.dataset.key);
          drawPaths();
        }),
    );
  }
  if (exception) {
    const subject = f.subject;
    f.range.onchange = () => {
      const named = f.range.value === 'one';
      $('#exception-name').hidden = !named;
      subject.disabled = !named;
      subject.required = named;
    };
  } else if (!trial) {
    drawPaths();
    $('#append-path').onclick = () => {
      if (ids.length < 16) {
        ids.push(new Set());
        drawPaths();
      }
    };
  } else {
    /** 功能名：添加一条试验条件。适用条件：当前正在登记试验。
     * 子功能：最多八行，允许填写名称、观察值并单独移除。不适用条件：不代选未知条件。 */
    function addField(key = '', initial = '') {
      const root = $('#conditions');
      if (root.children.length >= 8) return;
      const el = document.createElement('div');
      el.className = 'inline trial-field';
      el.innerHTML = `<input required aria-label="条件名" maxlength="48" placeholder="条件名称" value="${h(key)}"><select aria-label="条件具备" required><option value="">请选择</option><option value="yes">具备</option><option value="no">缺少</option></select><button class="ib" type="button" aria-label="移除条件">${i('close', 16)}</button>`;
      el.querySelector('select').value = initial;
      el.querySelector('button').onclick = () => el.remove();
      root.append(el);
    }
    $('#append-condition').onclick = () => addField();
    if (probe) {
      selectedMethod.probe.conditions.forEach(([name, yes]) => addField(name, yes ? 'yes' : 'no'));
      f.event.value = oldTrial?.event || '';
    } else addField();
    if (application) {
      f.method.readOnly = true;
      f.version.readOnly = true;
      f.event.value = oldTrial?.event || '';
      $('#append-condition').disabled = true;
      $('#save').disabled = true;
      $('#conditions input').disabled = true;
    }
    if (oldTrial && !probe) {
      api('detail', { head: data.head, at: data.at, known: data.known, id: oldTrial.id })
        .then((info) => {
          if (
            !form.isConnected ||
            $('#conditions input')?.value !== '' ||
            $('#conditions').children.length !== 1 ||
            info.trial?.method !== f.method.value
          )
            return;
          $('#conditions').replaceChildren();
          info.trial.inputs.forEach(([name]) => {
            const value =
              application && Object.hasOwn(application, name) ? application[name] : null;
            addField(name, value === null ? '' : value ? 'yes' : 'no');
          });
          if (application) {
            $('#conditions')
              .querySelectorAll('button')
              .forEach((el) => (el.hidden = true));
            $('#conditions')
              .querySelectorAll('input')
              .forEach((el) => (el.readOnly = true));
            $('#save').disabled = false;
          }
        })
        .catch(fail);
    }
  }
  form.onsubmit = async (event) => {
    event.preventDefault();
    if (!form.isConnected || form.inert || $('#save').disabled) return;
    if (ids.some((p) => !p.size)) {
      show('每组至少选一条依据，或移除空组。');
      return;
    }
    const at =
      op === 'correct'
        ? old.time
        : f.time.value === now.slice(0, 16)
          ? now
          : f.time.value + ':00' + zone;
    /** 功能名：读取单个文本控件。适用条件：表单已通过浏览器约束。
     * 子功能：按字段名取值并去掉两端空白。不适用条件：不用于需要保留空白的原文。 */
    const value = (x) => f[x].value.trim();
    const k = f.kind.value;
    const n = {
      id: identifier,
      part: f.part.value,
      kind: k,
      title: value('title'),
      body: f.body.value,
      event: value('event'),
      occurred: at,
      source: value('source') || 'owner',
      origin: f.origin.value,
      role: f.role.value,
      tags: [
        ...new Set(
          f.tags.value
            .split(/[,，]/)
            .map((s) => s.trim())
            .filter(Boolean),
        ),
      ],
      paths: ids.map((s) => [...s]),
      against: challenge ? [old.id] : previous ? old.against : [],
      complete: !f.unclear?.checked,
      until: k !== 'promise' && f.until.value ? f.until.value + ':00' + zone : null,
      due: k === 'promise' && f.due.value ? f.due.value + ':00' + zone : null,
      feeling: {
        deviation: k === 'message' ? optional('emotion') : null,
        expression: k === 'message' ? optional('expression') : null,
      },
      cost: {
        acquisition: optional('acquisition'),
        maintenance: optional('maintenance') ?? 0,
        chance: k === 'goal' ? optional('chance') : null,
        rebuild: k === 'goal' ? optional('rebuild') : null,
        verify: k === 'goal' ? optional('verify') : null,
      },
    };
    if (k === 'feeling' && !n.until) {
      const end = new Date(at.slice(0, 10) + 'T00:00:00Z');
      end.setUTCDate(end.getUTCDate() + 1);
      n.until = end.toISOString().slice(0, 10) + 'T00:00:00' + zone;
    }
    if (trial) {
      const inputs = [...form.querySelectorAll('.trial-field')].map((el) => [
        el.querySelector('input').value.trim(),
        el.querySelector('select').value === 'yes',
      ]);
      if (!inputs.length || new Set(inputs.map((x) => x[0])).size !== inputs.length) {
        show('请填写 1 到 8 个不重复的条件。');
        return;
      }
      n.trial = {
        method: value('method'),
        version: value('version'),
        split: f.split.value,
        passed: f.passed.value === 'yes',
        inputs,
      };
    }
    if (exception && (!n.until || Date.parse(n.until) <= Date.parse(at))) {
      show(help.errors.override);
      return;
    }
    $('#save').disabled = true;
    try {
      await save(
        {
          op: editing ? op : 'add',
          target: editing ? old.id : null,
          note: n,
          ...(exception && f.range.value === 'one' ? { subject: value('subject') } : {}),
        },
        identifier,
        $('#write-filing').hidden ? undefined : readFiling(),
        !$('#write-filing').hidden && f.auto_file.checked,
      );
    } catch (e) {
      if (!form.isConnected) return;
      if (e.code === 'stale_snapshot' || e.code === 'stale_settings') {
        show(
          '另一处已修改资料或插件设置。原话暂留在这个窗口，请先复制需要保留的内容，刷新后核对最新记录再填写。',
        );
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'btn';
        b.dataset.action = 'reload';
        b.textContent = '已复制，刷新资料';
        $('#hint-edit').after(b);
        return;
      }
      $('#save').disabled = false;
      show(e.message);
      fail(e);
    }
  };
}
