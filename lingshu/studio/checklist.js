import { esc as h, icon as i } from './icons.js';

const guidance = {
  found: ['已取原件', ''],
  missing_fact: ['缺事实', '补录同一事项下的事实，或检查完整题名。'],
  missing_rule: ['缺规则', '请持有人明确约定，不能靠经验填空。'],
  confirm_rule: ['待核准', '请查看当前原话。新规则在确认前不会交给 Codex。'],
  needs_rule_source: ['缺明确陈述', '观察、转述和推断不能代替持有人的约定。'],
  disputed: ['有争议', '先核对反证和处理记录。'],
  ambiguous: ['范围不明', '请检查同名原件和适用对象。'],
  needs_evidence: ['缺依据', '先补齐这条记录依赖的材料。'],
  budget: ['未装入', '提高预览上限或减少条件，不能据此判定缺失。'],
};
const warnings = {
  checklist_name: '该事项下已有同名核对单，请改名或选择已有单。',
  checklist_fields: '请检查名称和条件，每项要填写完整题名。',
  checklist_duplicate: '条件不能重复。大小写、全半角和连续空白会合并比较。',
  checklist_pin: '规则已变化或失去依据。请重新核对或解除旧确认。',
  checklist_unavailable: '此单已停用或范围有变，请重新打开事项。',
};

// 功能名：列出完整名称供持有人选择。
// 适用条件：仅传入本机当前可见的事项或题名。
// 子功能：按首次出现顺序去重并转义选项。
// 不适用条件：列表里的候选不代表已核准。
function options(values) {
  return [...new Set(values)].map(x => `<option value="${h(x)}"></option>`).join('');
}

// 功能名：用可编辑行区分事实和需要确认的规则。
// 适用条件：每张单一至六项，声明只包含题名、种类和可选的确认编号。
// 子功能：标明序号，允许去掉指定版本，保留读屏标签。
// 不适用条件：不把输入框内容当作已存在的材料。
function requirement(item, index, rows) {
  const n = index + 1;
  return `<div class="ck-need" data-index="${index}">
    <span class="ck-no">${n}</span>
    <select aria-label="条件 ${n} 类型" data-field="kind">
      <option value="fact">事实</option><option value="rule" ${item.kind === 'rule' ? 'selected' : ''}>规则</option>
    </select>
    <input aria-label="条件 ${n} 题名" data-field="title" required maxlength="96" list="ck-titles"
      value="${h(item.title)}" placeholder="原件的完整题名">
    <button class="ib" type="button" aria-label="移除条件 ${n}" data-remove="${index}" ${rows.length === 1 ? 'disabled' : ''}>${i('close', 16)}</button>
    ${item.pin ? `<button class="ck-unpin" type="button" data-unpin="${index}">${i('pin', 13)}已指定版本 · 解除确认</button>` : ''}
  </div>`;
}

// 功能名：把每项结论连回同一回执内的依据。
// 适用条件：本机持有人预览当前草稿。
// 子功能：区分未装入、未核准和缺件，按位置展示规则原话入口。
// 不适用条件：不将本地候选计作提交给模型的来源。
function findings(preview) {
  const { packet, candidates, bytes } = preview;
  if (packet.status === 'budget')
    return '<p class="ck-alert">上限连条件清单都装不下，请提高预览上限后再试。</p>';
  const count = packet.results.filter(x => x.status === 'found').length;
  const ok = packet.status === 'complete';
  return `<div class="ck-summary ${ok ? 'is-ready' : ''}">
      <span class="ck-meter">${count}<small> / ${packet.results.length}</small></span>
      <div><h3>${ok ? '所列原件齐备' : '还有条件待核对'}</h3>
      <p>${packet.sources.length} 份原件 · 共 ${bytes} 字节</p></div>
    </div>
    <ol class="ck-path">${packet.results.map((row, index) => {
      const [label, tip] = guidance[row.status];
      const source = packet.sources.find(s => s.id === row.id);
      return `<li class="${source ? 'is-ready' : ''}">
        <span class="ck-point">${i(source ? 'check' : 'warn', 14)}</span>
        <div class="ck-row"><strong>${h(row.title)}</strong><span class="tag ${source ? 'good' : 'amber'}">${label}</span></div>
        ${source ? `<p class="ck-excerpt">${h(source.body)}</p>
          <div class="ck-source">${h(source.source)} · 第 ${h(source.revision)} 批
          <button type="button" class="jump" data-action="detail" data-id="${h(row.id)}"
            aria-label="打开原件：${h(row.title)}">${i('link', 13)}打开原件</button></div>` : `<p>${tip}</p>`}
        ${candidates[index] ? `<div class="ck-candidate"><button type="button" data-review="${index}" class="btn">${i('paper', 15)}查看本版原话</button></div>` : ''}
      </li>`;
    }).join('')}</ol>
    <details class="ck-pack"><summary>查看交付内容（含依赖原件）</summary>
    <p>星号代替等长单号。需绑定已保存的单号才能调阅。字节数按传递时的紧凑格式计算。</p>
    <pre>${h(JSON.stringify(packet, null, 2))}</pre></details>`;
}

// 功能名：在交接页复核并维护一份本机核对单。
// 适用条件：当前日期、当前配置、图书馆启用，持有人操作本机工作台。
// 子功能：按事项开单，分开预览、确认原件、保存换版和停用，拒绝迟到的界面响应。
// 不适用条件：页面不调用模型，不写宿主配置，不核验未声明的条件。
export function mountChecklist({main, heading, records, state, demo, request, original, back, notice, fail, load}) {
  main.innerHTML = heading('交接核对单', '事实跟随当前原件。规则换版后，须重新查看并确认。',
    `<button class="btn" id="ck-back">${i('left', 16)}返回交接复核</button>`) +
    `<div class="ck" id="checklist">
      <div class="paper ck-toolbar">
        <form id="ck-event"><label>事项<input required maxlength="96" name="topic" list="ck-events"
            value="${h(state.event)}" placeholder="输入完整事项名"></label>
          <datalist id="ck-events">${options(records.map(x => x.event))}</datalist>
          <button class="btn" type="submit">打开事项</button>
        </form>
        <label>核对单<select id="ck-select" disabled><option>请先打开事项</option></select></label>
      </div>
      <div id="ck-work"></div>
    </div>`;
  const root = main.querySelector('#checklist');
  // 功能名：定位本次挂载的编辑控件。
  // 适用条件：核对单根节点已建立。
  // 子功能：限制查询范围，避免误用重载后的同名节点。
  // 不适用条件：不查其他页面或对话框。
  const q = s => root.querySelector(s);
  const picker = q('#ck-select');
  const scope = q('#ck-event');
  let seq = 0, sheets = [], writing = false;
  // 功能名：识别仍在前台的请求。
  // 适用条件：异步操作持有提交前的请求序号。
  // 子功能：同时检查节点是否在场和当前序号。
  // 不适用条件：不代替后端的版本核对。
  const current = token => root.isConnected && seq === token;
  // 功能名：向当前页面解释请求失败的原因。
  // 适用条件：请求出现业务拒绝或连接异常。
  // 子功能：过期响应不提示，已知问题给本页说明，其余交由工作台处理。
  // 不适用条件：不向读者输出原始异常正文。
  const report = (error, token) => {
    if (!current(token)) return;
    if (warnings[error.code]) notice(warnings[error.code]);
    else fail(error);
  };
  // 功能名：确认丢弃未保存的修改。
  // 适用条件：用户即将返回、另选一单或改开别的事项。
  // 子功能：仅在草稿有改动时提示，取消后继续编辑。
  // 不适用条件：不将草稿写到浏览器存储。
  const discard = () => !state.dirty || window.confirm('未保存的核对单改动会丢失，继续吗？');
  main.querySelector('#ck-back').onclick = () => { if (!writing && discard()) back(); };

  // 功能名：撤销上一次预览的界面操作资格。
  // 适用条件：编辑题名、规则、预算或选择后。
  // 子功能：升级请求编号，隐藏旧回执与保存按钮，保留草稿本身。
  // 不适用条件：不修改账本或正在运行的外部连接。
  function invalidate(dirty = true) {
    seq++;
    if (dirty) state.dirty = true;
    q('#ck-output').innerHTML = '<p class="ck-tip">条件已调整，请重新核对。</p>';
    q('#ck-confirm').replaceChildren();
    q('#ck-save').disabled = true;
    for (const b of root.querySelectorAll('.ck-unpin.obsolete')) {
      b.classList.remove('obsolete');
      b.innerHTML = `${i('pin', 13)}已指定版本 · 解除确认`;
    }
    if (state.dirty) q('#ck-binding')?.remove();
  }

  // 功能名：同步当前要求和原件编号。
  // 适用条件：在草稿内增加、删除、改名或解除确认。
  // 子功能：限制项数，修改标题或类型时立即丢弃旧确认。
  // 不适用条件：下拉选中规则不表示确认内容。
  function rows() {
    const list = q('#ck-needs');
    list.innerHTML = state.needs.map(requirement).join('');
    q('#ck-add').disabled = state.needs.length >= 6;
    list.oninput = ev => {
      const el = ev.target, row = el.closest('.ck-need');
      if (!row || !el.dataset.field) return;
      const item = state.needs[Number(row.dataset.index)];
      item[el.dataset.field] = el.value;
      delete item.pin;
      row.querySelector('.ck-unpin')?.remove();
      invalidate();
    };
    list.onclick = ev => {
      const b = ev.target.closest('button');
      if (!b) return;
      if (b.hasAttribute('data-unpin')) delete state.needs[Number(b.dataset.unpin)].pin;
      else if (b.hasAttribute('data-remove') && state.needs.length > 1)
        state.needs.splice(Number(b.dataset.remove), 1);
      else return;
      invalidate();
      rows();
    };
  }

  // 功能名：按当前预览展示待核准的原话。
  // 适用条件：持有人点击某一版规则的原话按钮。
  // 子功能：校验响应归属，以纯文本展示出处和全文，明确确认后仅锁定草稿编号。
  // 不适用条件：过时的候选不能用于替换当前规则。
  async function inspect(button, index, id, token) {
    button.disabled = true;
    try {
      const { card, body } = await original(id);
      if (!current(token) || !button.isConnected || card.id !== id) return;
      const box = button.parentElement;
      box.innerHTML = `<div class="ck-quote"><strong>${h(card.title)} · 第 ${h(card.revision)} 批</strong>
        <p>${h(card.source)}</p><blockquote>${h(body)}</blockquote>
        <button type="button" class="btn" data-accept="${index}">${i('check', 15)}确认这个版本</button>
        <p>只更新草稿，保存后生效。</p></div>`;
      box.querySelector('button').onclick = () => {
        if (!current(token)) return;
        state.needs[index].pin = id;
        invalidate();
        rows();
        preview();
      };
    } catch (error) {
      button.disabled = false;
      report(error, token);
    }
  }

  // 功能名：按当前编辑内容获取计费预览。
  // 适用条件：事项已打开、声明完整、预览上限为有效整数。
  // 子功能：只显示最后一次仍在场的响应，标认旧确认，原件失效时阻止保存。
  // 不适用条件：不完整的清单可以保留待办，但不会变成齐备回执。
  async function preview() {
    if (writing || !q('#ck-editor').reportValidity()) return;
    invalidate(false);
    const token = seq;
    q('#ck-output').textContent = '正在核对当前版本…';
    try {
      const result = await request({ action: 'preview_checklist', event: state.event,
        needs: state.needs, max_bytes: Number(state.limit) });
      if (!current(token)) return;
      q('#ck-output').innerHTML = findings(result);
      let obsolete = false;
      for (const [index, row] of (result.packet.results || []).entries()) {
        if (!state.needs[index].pin || ['found', 'budget'].includes(row.status)) continue;
        const b = q(`[data-unpin="${index}"]`);
        b.classList.add('obsolete');
        b.innerHTML = `${i('warn', 13)}原确认已失效 · 解除确认`;
        obsolete = true;
      }
      q('#ck-save').disabled = !state.dirty || obsolete || result.packet.status === 'budget';
      for (const button of root.querySelectorAll('[data-review]')) {
        const index = Number(button.dataset.review);
        button.onclick = () => inspect(button, index, result.candidates[index], token);
      }
    } catch (error) {
      if (current(token)) q('#ck-output').textContent = warnings[error.code] || '核对未完成，请检查当前版本。';
      report(error, token);
    }
  }

  // 功能名：明确提交当前草稿或停用已选版本。
  // 适用条件：用户已在提示区选择确认，后端仍会检查原快照。
  // 子功能：禁用重复提交，携带唯一操作标记，成功后只选择新回执所指版本。
  // 不适用条件：不切换既有的 Codex 连接，不重试结果未知的写入。
  async function submit(retire) {
    if (writing) return;
    writing = true;
    const token = ++seq;
    root.inert = true;
    try {
      const receipt = await request({ event: state.event, token: crypto.randomUUID(),
        ...(retire ? { action: 'retire_checklist', id: state.id }
          : { action: 'save_checklist', name: state.name.trim(), previous: state.id || null,
              needs: state.needs }) });
      state.id = retire ? '' : receipt.ids[0];
      state.dirty = false;
      if (!current(token)) return;
      await load();
      notice(retire ? '已停用，旧单号不再提供材料' : '已保存，请按新单号绑定');
    } catch (error) {
      if (current(token)) {
        invalidate(false);
        q('#ck-output').textContent = warnings[error.code] || '请重新打开事项，确认本次是否已保存。';
        report(error, seq);
      }
    } finally {
      writing = false;
      root.inert = false;
    }
  }

  // 功能名：在提交前说明换版、退役及账本兼容影响。
  // 适用条件：持有人要求保存或停用。
  // 子功能：区分练习与本机库，给出明确的确认和取消按钮。
  // 不适用条件：只读预览不会触发写入。
  function confirmEdit(retire) {
    const zone = q('#ck-confirm');
    const message = retire ? '旧单号将立即停止供稿。原件和历史仍保留，未保存的修改将丢弃。'
      : (state.id ? '换版后旧单号失效，需重新绑定 Codex。' : '保存后将获得固定单号。');
    zone.innerHTML = `<div class="ck-alert"><strong>${retire ? '停用当前核对单？' : h(state.name.trim())}</strong>
      <p>${message}</p>
      <p>${demo ? '当前是练习库，退出服务后不会保留。' : '请先备份。写入核对单后，dev5 及更早版本无法打开此库，停用也不会恢复兼容。'}</p>
      <div class="ck-row"><button class="btn" id="ck-cancel">取消</button>
      <button id="ck-commit" class="btn ${retire ? 'danger' : 'primary'}">${retire ? '确认停用' : '确认保存'}</button></div></div>`;
    q('#ck-cancel').onclick = () => zone.replaceChildren();
    q('#ck-commit').onclick = () => submit(retire);
    q('#ck-cancel').focus();
  }

  // 功能名：绘制选定单和本次预览参数。
  // 适用条件：持有人已打开事项、选择已有单或开始新单。
  // 子功能：从当前记录初始化可编辑副本，恢复未提交的同范围草稿，保存与预览分开。
  // 不适用条件：预览字节上限不会修改宿主参数。
  function edit(id, restore = false) {
    const selected = sheets.find(s => s.id === id);
    picker.value = selected?.id || '';
    if (id && !selected) {
      state.id = '';
      state.dirty = false;
      seq++;
      q('#ck-work').innerHTML = '<p class="ck-alert">这版已不可用，请在上方选择现用核对单，或重开事项后新建。</p>';
      return;
    }
    if (!restore || !state.dirty) {
      state.id = picker.value;
      state.name = selected?.name || '';
      state.needs = selected ? selected.needs.map(x => ({...x})) : [{ kind: 'fact', title: '' }];
      state.dirty = false;
    }
    state.limit ??= 8192;
    seq++;
    q('#ck-work').innerHTML = `<section class="paper ck-editor">
      <h2>必查条件</h2><p>写下需要的题名。可先列出缺少的材料，最多六项。</p>
      <form id="ck-editor">
        <label>单名<input id="ck-name" placeholder="例如：周报交接" maxlength="48" value="${h(state.name)}"></label>
        <datalist id="ck-titles">${options(records.filter(x => x.event === state.event).map(x => x.title))}</datalist>
        <div id="ck-needs"></div>
        <button class="ck-add" type="button" id="ck-add">${i('plus', 16)}添加条件</button>
        <div class="ck-row ck-limit"><label>预览上限（字节）<input type="number" min="256" max="65536" required value="${h(state.limit)}" id="ck-bytes"></label>
          <button type="submit" class="btn primary">${i('refresh', 15)}核对材料</button>
        </div>
      </form>
      <p>上限只用于这次预览，Codex 端由启动参数决定。</p>
      ${state.id ? `<div id="ck-binding"><label>${demo ? '练习单号 · 仅限本次演示' : '当前单号 · 供 --checklist 使用'}
        <input readonly value="${h(state.id)}" id="ck-id"></label></div>` : ''}
      </section>
      <section class="paper ck-review">
        <h2>交接预览</h2><p>按原件逐项核对。齐备只覆盖列出的条件。</p>
        <div id="ck-output" aria-live="polite"><div class="ck-empty">${i('handover', 32)}
        <h3>等待核对</h3><p>列出事实和规则，核对后可查看原件和缺口。</p></div></div>
        <div class="ck-row ck-controls">
          ${state.id ? '<button class="btn danger" id="ck-retire">停用此单</button>' : ''}
          <button class="btn primary" id="ck-save" disabled>${state.id ? '保存新版本' : '保存核对单'}</button>
        </div><div id="ck-confirm"></div>
      </section>`;
    if (!state.dirty && state.id) q('#ck-id').onclick = ev => ev.target.select();
    else q('#ck-binding')?.remove();
    rows();
    q('#ck-name').oninput = ev => { state.name = ev.target.value; invalidate(); };
    q('#ck-add').onclick = () => {
      if (state.needs.length >= 6) return;
      state.needs.push({ kind: 'fact', title: '' });
      invalidate();
      rows();
      q('.ck-need:last-child input').focus();
    };
    q('#ck-bytes').oninput = ev => { state.limit = ev.target.value; invalidate(false); };
    q('#ck-editor').onsubmit = ev => { ev.preventDefault(); preview(); };
    q('#ck-save').onclick = () => {
      if (!state.name.trim()) {
        notice('保存前请填写单名');
        q('#ck-name').focus();
      } else confirmEdit(false);
    };
    if (state.id) q('#ck-retire').onclick = () => confirmEdit(true);
    if (state.id && !state.dirty) preview();
  }

  // 功能名：按事项名称加载当前可用核对单。
  // 适用条件：用户打开事项或同配置页面重载。
  // 子功能：锁定事项与版本，切换前确认草稿，防止迟到的旧响应遮盖当前选择。
  // 不适用条件：不把同名单、旧版本或别的事项自动当成当前单。
  async function openEvent(event, restore) {
    const token = ++seq;
    picker.disabled = true;
    picker.innerHTML = '<option>正在读取…</option>';
    q('#ck-work').replaceChildren();
    try {
      const response = await request({ action: 'checklists', event });
      if (!current(token)) return;
      state.event = event;
      scope.elements.topic.value = event;
      sheets = response.sheets;
      picker.innerHTML = '<option value="">＋ 新建核对单</option>' +
        sheets.map(s => `<option value="${h(s.id)}">${h(s.name)}</option>`).join('');
      picker.disabled = false;
      edit(restore ? state.id ?? sheets[0]?.id : sheets[0]?.id, restore);
    } catch (error) {
      if (current(token)) picker.innerHTML = '<option>请重新打开事项</option>';
      report(error, token);
    }
  }

  picker.onchange = () => {
    if (discard()) edit(picker.value);
    else picker.value = state.id || '';
  };
  scope.elements.topic.oninput = () => {
    seq++;
    picker.disabled = true;
    q('#ck-work').replaceChildren();
  };
  scope.onsubmit = ev => {
    ev.preventDefault();
    const event = scope.elements.topic.value.trim();
    if (!event) return notice('请输入完整事项名');
    if (event !== state.event && !discard()) {
      scope.elements.topic.value = state.event;
      openEvent(state.event, true);
    } else openEvent(event, event === state.event);
  };
  if (state.event) openEvent(state.event, true);
}

export { guidance, warnings };
