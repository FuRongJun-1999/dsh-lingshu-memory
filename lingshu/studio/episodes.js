import { esc as h, icon as i } from './icons.js';

const groups = [
  ['登记的是谁', ['初测人是否为我', '复测人是否为我']],
  ['能否用我的口吻', ['可自述初测', '可自述复测']],
  ['结果与权限', ['两次都登记通过', '允许外部行动']],
];
const execution = { start: '已开始', finish: '已完成', abort: '已中断', unknown: '未登记' };
const roles = {
  paper: ['资料', '陈述或消息', 'library'],
  read: ['阅读', '查阅这份资料的观察记录', 'notebook'],
  plan: ['计划', '图书馆中的目标', 'target'],
  start: ['开始', '本次开始的观察记录', 'clock'],
  finish: ['完成', '同一次执行的结束记录', 'check'],
  abort: ['中断', '同一次执行的中断记录', 'warn'],
  result: ['初测', '带结果的试验原件', 'diary'],
  repeat: ['复测', '另一人、同条件的独立来源', 'episodes'],
};
const persons = { read: '阅读者', plan: '计划人', start: '执行人', repeat: '复测人' };
const claims = {
  read: '我读过这份资料',
  plan: '我提出过计划',
  start: '我开始执行了',
  finish: '我完成了这次操作',
  abort: '我在中途停止了',
  recorded_pass: '我的初测登记为通过',
  recorded_fail: '我的初测登记为未通过',
  repeat_pass: '我的复测登记为通过',
  repeat_fail: '我的复测登记为未通过',
};
const messages = {
  episode_fields: '请至少选择一份原件，按实际发生的阶段填写。',
  episode_source: '原件已变化或用途不符，请重新核对。',
  episode_sequence: '阅读须有资料，结束须有开始。中断和完成只能选一项，已开始的操作要完成后才能绑定结果。',
  episode_duplicate: '一份观察或试验只能使用一次。请核对是否已在另一份登记中使用。',
  episode_time: '记录先后不符。请核对资料与阅读、计划与开始、结束与测量的时间。',
  episode_person: '人物不可用，请核对联系人。',
  episode_repeat: '复测须有完整初测、两位不同的人和两份来源。方法、版本、分组和输入也要一致。',
  episode_version: '登记已改变，请重新载入。',
  episode_unavailable: '经历暂时不可用，请重新核对。',
};
const split = { learn: '学习', check: '验证', transfer: '迁移' };
const dateTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

// 功能名：区分可选人物。
// 适用条件：使用本次返回的稳定编号和联系人现名。
// 子功能：显示姓名、本人备注和编号尾段，区分同名者。
// 不适用条件：不按名字合并，不认证身份。
function personName(person) {
  return [person.name, person.caption, person.id.slice(-8)].filter(Boolean).join(' · ');
}

// 功能名：列出本机可用人物。
// 适用条件：确认记录角色或临时选择说话者。
// 子功能：允许保留未知，按精确编号回填。
// 不适用条件：不默认选择库主或上一位说话者。
function people(c, value, prompt) {
  return (
    `<option value="">${h(prompt)}</option>` +
    c.data.people
      .map(
        (p) => `<option value="${h(p.id)}" ${value === p.id ? 'selected' : ''}>${h(personName(p))}</option>`,
      )
      .join('')
  );
}

// 功能名：用文字与图形标注测量结果。
// 适用条件：有明确的真假标签，或结果仍然未知。
// 子功能：区分未登记、通过和未通过。
// 不适用条件：不把两个相反结果合并为平均值。
function outcome(passed) {
  if (passed == null) return '<span class="ep-quiet">未登记</span>';
  return `<span class="ep-tag ${passed ? 'ep-yes' : 'ep-no'}">${i(passed ? 'check' : 'warn', 14)}${passed ? '通过' : '未通过'}</span>`;
}

// 功能名：编排同一事项下的经历清单。
// 适用条件：登记仍在当前版本，原件可能已经失效。
// 子功能：优先用试验和计划题名定位，另附版本尾段和登记时间。
// 不适用条件：失效登记只显示管理信息，不揭示旧题名。
function label(c, card) {
  if (!card.links) return '原件或人员待重查';
  for (const kind of ['result', 'plan', 'start', 'read', 'paper']) {
    const entry = c.sources.get(card.links[kind]?.id);
    if (entry) return entry.trial?.method || entry.title;
  }
  return '经历核对';
}

// 功能名：按当前用途显示一项登记的各阶段。
// 适用条件：本机持有人可以查看全部已绑定的当前原件。
// 子功能：按发生时点展示来源、人物和初复测记录，提供逐项回查。
// 不适用条件：同刻仅按阶段展示，没有证据的环节不补造。
function timeline(c, links) {
  const order = Object.keys(roles)
    .filter((k) => links[k])
    .sort(
      (a, b) => Date.parse(c.sources.get(links[a].id).when) - Date.parse(c.sources.get(links[b].id).when),
    );
  return `<ol class="ep-line">${order
    .map((k) => {
      const ref = links[k],
        item = c.sources.get(ref.id);
      const actor = ['finish', 'abort', 'result'].includes(k) ? links.start?.person : ref.person;
      const person = c.people.get(actor);
      const name = person ? personName(person) : k === 'paper' ? '陈述来源' : '人物未登记';
      return `<li class="ep-step ep-${k}">
      <span class="ep-mark">${i(roles[k][2], 16)}</span>
      <div class="ep-stage"><b>${roles[k][0]}</b><time>${h(dateTime.format(new Date(item.when)))}</time></div>
      <div class="ep-ref">${c.jump(ref.id)}<small>${h(name)}</small></div>
      ${item.trial ? outcome(item.trial.passed) : ''}
    </li>`;
    })
    .join('')}</ol>`;
}

// 功能名：展示当前登记核过的六个结论。
// 适用条件：本机在同一快照取得经历和六问。
// 子功能：分组显示人物归属、可用口吻和结果权限，用文字区分未知与否。
// 不适用条件：不从姓名、文字或其他预览重新推断答案。
function decisions(answers) {
  return `<div class="ep-questions" role="group" aria-label="经历六问" aria-live="polite">${groups
    .map(([title, fields]) =>
      `<div><strong>${title}</strong><dl>${fields.map((field) => {
        const value = answers[field];
        const [tone, word] = value === true ? ['true', '是'] : value === false ? ['false', '否'] : ['unknown', '未知'];
        return `<div><dt>${field}</dt><dd class="ep-answer-${tone}">${word}</dd></div>`;
      }).join('')}</dl></div>`,
    )
    .join('')}</div>`;
}

// 功能名：比较这份经历允许说到哪一步。
// 适用条件：单项读取完整，姓名映射只保留在本机页面。
// 子功能：并列进度和初复测，按同一版六问展示说话者归属、可自述项目与权限。
// 不适用条件：不能把登记变成执行证明或自动授权。
function summary(c, packet) {
  const different = packet.comparison === 'disagree';
  const person = c.people.get(c.state.participant);
  const names = c.selected.links;
  const performer = c.people.get(names.start?.person);
  const reviewer = c.people.get(names.repeat?.person);
  const pieces = packet.self_claims.filter((k) => k !== 'start' || packet.execution === 'start');
  const words = pieces.map((k) => claims[k]).join('。');
  const contrast = [];
  if (different) {
    if (packet.actors.start !== 'same') contrast.push(packet.trial.passed ? '初测通过' : '初测未通过');
    if (packet.actors.repeat !== 'same') contrast.push(packet.repeat_passed ? '复测通过' : '复测未通过');
    contrast.push('两份记录有分歧');
  }
  const conflict = contrast.length ? contrast.join('，') + '。' : '';
  return `<div class="ep-metrics" aria-label="经历结果">
    <div><small>执行进度</small><strong>${execution[packet.execution]}</strong><small>${h(performer?.name || '人物未知')}</small></div>
    <div><small>初测记录</small>${outcome(packet.trial?.passed)}<small>${h(packet.trial ? performer?.name || '人物未知' : '无读数')}</small></div>
    <div><small>他人复测</small>${outcome(packet.repeat_passed)}<small>${h(reviewer?.name || '无读数')}</small></div>
  </div>
  ${different ? `<p class="ep-conflict">${i('warn', 17)}两次结果有分歧，暂缓引用为通过依据。</p>` : ''}
  <div class="ep-voice">
    <label for="ep-speaker">以谁的口吻复述</label>
    <select id="ep-speaker">${people(c, c.state.participant, '未指定 · 只看登记')}</select>
    <p aria-live="polite">${person ? h(words ? words + '。' : '这份登记没有可由此人自述的经历。') : '未指定人物，仅查看持有人登记。'}${person ? h(conflict) : ''}</p>
    ${decisions(packet.questions.answers)}
    <small>依据持有人登记。未知表示缺少人物或相应试验。切换口吻不会改变归属或授予行动权限。</small>
  </div>`;
}

// 功能名：在本机预览单一经历的外发范围。
// 适用条件：持有人主动展开，已选择是否包含输入字段。
// 子功能：分别展示阶段详情与六问，按所选包计量，六问不提供方法及输入。
// 不适用条件：不自动配置或调用外部模型，预览不包含原件正文。
function preview(c, packet) {
  const { questions, ...detail } = packet;
  const trial = detail.trial;
  const short = !!c.state.questions;
  const selected = short ? questions : detail;
  const bytes = new TextEncoder().encode(JSON.stringify(selected)).length;
  return `<details class="ep-preview" ${c.state.preview ? 'open' : ''}>
    <summary>Codex 可读内容 <small>${short ? '六问' : '阶段详情'} · ${bytes} 字节</small></summary>
    <label class="ep-choice" for="ep-range">预览范围
      <select id="ep-range">
        <option value="detail" ${short ? '' : 'selected'}>阶段详情</option>
        <option value="questions" ${short ? 'selected' : ''}>仅六问与两次结果</option>
      </select>
    </label>
    <p>${short ? '只提供当前登记的判断、结果和校对标识。用 --questions 绑定。' : '只读这一版。方法名和输入可能含敏感内容，请先核对。'} 切换预览不会更改已连接的工具。</p>
    ${
      !short && trial
        ? `<p>${h(trial.method)} · ${h(trial.version)} · ${split[trial.split]}</p>
      <label><input type="checkbox" id="ep-inputs" ${c.state.inputs ? 'checked' : ''}> 在预览里包含试验输入</label>`
        : ''
    }
    <pre tabindex="0">${h(JSON.stringify(selected, null, 2))}</pre>
    <p>登记编号 <code>${h(packet.episode)}</code></p>
    ${c.state.participant ? `<p>本机人物编号 <code>${h(c.state.participant)}</code></p>` : ''}
  </details>`;
}

// 功能名：展示一项登记及其核对结论。
// 适用条件：已经选择同一事项下的确切登记。
// 子功能：标出失效项、版本、来源、人物、结果和撤下入口。
// 不适用条件：原件失效时不显示旧判断，旧绑定不能自行恢复。
function detail(c, card, packet) {
  const ready = card.links && packet?.status === 'recorded';
  return `<section class="paper ep-detail" aria-label="经历明细">
    <div class="ep-row"><div><small>${h(c.data.event)} · ${h(card.id.slice(-8))}</small>
    <h2>${h(label(c, card))}</h2></div>
    <div class="ep-actions">
      <button class="btn" data-ep="edit">${i('edit', 15)}${ready ? '调整登记' : '重选原件'}</button>
      <button class="btn subtle" data-ep="retire">撤下</button>
    </div></div>
    ${
      ready
        ? summary(c, packet) +
          `<div class="ep-row ep-sub"><h3>发生过什么</h3><small>东八区 · ${packet.stages.length} 份原件</small></div>` +
          timeline(c, card.links) +
          preview(c, packet)
        : c.empty(
            '这份经历暂时不可用',
            '请检查原件是否换版、存在争议，或人物所在部件已停用。可重新选择全部材料。',
          )
    }
    </section>`;
}

// 功能名：限定各阶段能选择的原件和对应人物。
// 适用条件：编辑当前事项，原件清单已按用途筛选。
// 子功能：提供时间、题名、版本尾段与试验结果，同一原件被其他登记使用时禁选。
// 不适用条件：不能按首个匹配项自动填充人员，最终检查由持有人工作流执行。
function field(c, role, current, reserved) {
  const list = c.data.sources.filter((row) => row.roles.includes(role));
  const [name, hint] = roles[role];
  return `<div class="ep-field">
    <label>${name}<select name="${role}">
      <option value="">${list.length ? hint + '（可留空）' : '暂无' + hint}</option>
      ${list
        .map((item) => {
          const used = reserved.has(item.id);
          const trial = item.trial;
          const subtitle = trial
            ? ' · ' +
              trial.method +
              ' ' +
              trial.version +
              ' · ' +
              split[trial.split] +
              (trial.passed ? ' · 通过' : ' · 未通过')
            : '';
          return `<option value="${h(item.id)}" ${current?.id === item.id ? 'selected' : ''} ${used ? 'disabled' : ''}>${used ? '已使用 · ' : ''}${h(dateTime.format(new Date(item.when)) + ' · ' + item.title + subtitle + ' · ' + (item.id.length <= 16 ? item.id : item.id.slice(-8)))}</option>`;
        })
        .join('')}
    </select></label>
    ${
      persons[role]
        ? `<label>${persons[role]}<select name="${role}_person" ${current ? '' : 'disabled'}>
      ${people(c, current?.person, '人物未知')}</select></label>`
        : ''
    }
  </div>`;
}

// 功能名：保存一项确认过的修改。
// 适用条件：仍在原页面，持有人已选择保存或确认撤下。
// 子功能：绑定请求标记，防止连点，按新版本重置人物和预览，失败时保留可修改的草稿。
// 不适用条件：切换视图后不展示旧响应，不自动重发。
async function submit(c, form, input) {
  if (!c.active() || !form.isConnected) return;
  const button = form.querySelector('[type=submit]');
  if (button.disabled) return;
  button.disabled = true;
  try {
    const receipt = await c.request({ ...input, token: crypto.randomUUID() });
    if (!c.active()) return;
    Object.assign(c.state, { id: receipt.ids[0], participant: null, inputs: false, preview: false, questions: false });
    c.dismiss();
    await c.load();
    c.notice(input.action === 'retire_episode' ? '已撤下登记，原件保留' : '已保存经历登记');
  } catch (error) {
    button.disabled = false;
    if (!c.active() || !form.isConnected) return;
    if (messages[error.code]) c.notice(messages[error.code]);
    else c.fail(error);
  }
}

// 功能名：按阶段编辑经历关系。
// 适用条件：新建、替换或修复当前登记。
// 子功能：只提交已选原件，切换来源时清除旧人物，区分全过程和仅有试验结果。
// 不适用条件：不能在这里修改原文、确认身份或直接写入新测量。
function edit(c, card, draft = null) {
  const links = draft || card?.links || {};
  const reserved = new Set();
  for (const row of c.data.cards) {
    if (row.id === card?.id || !row.links) continue;
    for (const [k, ref] of Object.entries(row.links))
      if (!['paper', 'plan'].includes(k)) reserved.add(ref.id);
  }
  // 功能名：按登记用途整理一组字段。
  // 适用条件：字段来自内置阶段表。
  // 子功能：按顺序显示同类角色和可选原件。
  // 不适用条件：不自动分配角色。
  const group = (title, fields) => `<fieldset><legend>${title}</legend>
    ${fields.map((k) => field(c, k, links[k], reserved)).join('')}</fieldset>`;
  c.showPanel(
    c.panelHead(card ? '调整经历登记' : '登记经历') +
      `<form id="ep-form" class="panel-body pl-form ep-form">
      <div class="pl-summary"><small>同一事项 · 只绑定现有原件</small><h2>${h(c.data.event)}</h2></div>
      <p>只填有记录的阶段。只有试验结果时可以单独登记初测，执行人将保留为未知。</p>
      ${card && !card.links ? '<p class="pl-warning">旧登记已不可用，请重新选择全部材料。</p>' : ''}
      ${group('资料和计划', ['paper', 'read', 'plan'])}
      ${group('同一次执行', ['start', 'finish', 'abort'])}
      <p class="tiny">完成和中断择一。登记结果时，执行人来自这次开始记录。</p>
      ${group('核对结果', ['result', 'repeat'])}
      <p class="tiny">复测要有另一位执行人和另一份来源。两份试验的方法、版本、分组与输入须一致。</p>
      <p class="tiny">请确认以上归属。保存后依赖旧版的任务需重选条件。资料为本机明文，请先备份，旧版无法读取新库。</p>
      <div class="pl-actions"><button type="submit" class="btn primary">${i('check', 16)}保存登记</button></div>
    </form>`,
    true,
  );
  const form = c.panel.querySelector('#ep-form');
  for (const role of Object.keys(persons)) {
    const source = form.elements.namedItem(role);
    const person = form.elements.namedItem(role + '_person');
    source.onchange = () => {
      person.disabled = !source.value;
      person.value = '';
    };
  }
  form.onsubmit = (e) => {
    e.preventDefault();
    const chosen = {};
    for (const role of Object.keys(roles)) {
      const id = form.elements.namedItem(role).value;
      const person = form.elements.namedItem(role + '_person')?.value;
      if (id) chosen[role] = person ? { id, person } : { id };
    }
    return submit(c, form, {
      action: 'save_episode',
      event: c.data.event,
      previous: card?.id || null,
      links: chosen,
    });
  };
}

// 功能名：确认撤下一份登记。
// 适用条件：已选当前登记且持有人明确点击撤下。
// 子功能：提示依赖任务将失去前提，确认后仅提交管理编号。
// 不适用条件：不删除原件、联系人或其他经历。
function retire(c, card) {
  c.showPanel(
    c.panelHead('撤下这份经历登记') +
      `<form id="ep-retire" class="panel-body pl-form">
      <p>撤下“${h(label(c, card))}”后，引用这版经历的工作会暂停。原件与人物仍在。</p>
      <button class="btn primary" type="submit">确认撤下</button></form>`,
  );
  const form = c.panel.querySelector('#ep-retire');
  form.onsubmit = (e) => {
    e.preventDefault();
    return submit(c, form, { action: 'retire_episode', event: c.data.event, id: card.id });
  };
}

// 功能名：按事项和确切登记选择要核对的经历。
// 适用条件：持有人选中另一事项、另一张登记或本次说话者。
// 子功能：更换登记时清除说话者、预览范围和试验输入，重新核对版本。
// 不适用条件：不把上次选择沿用到另一个人或事项。
function select(c, event, id) {
  Object.assign(c.state, { event, id, participant: null, inputs: false, preview: false, questions: false });
  c.redraw();
}

// 功能名：编排本机经历核对页。
// 适用条件：持有人已选择当前有效事项，或尚未选择。
// 子功能：引导登记、切换说话者与预览范围，换人时重置试验输入，按需回到工作记忆。
// 不适用条件：示例不会导入正式库，不自动委托模型。
function draw(c, card, packet) {
  const s = c.state,
    data = c.data;
  const example = c.example
    ? `<button class="btn" data-ep="example">${i('spark', 16)}试用雨量杯示例</button>`
    : '';
  const trial = `<button class="btn ${data.events.length ? '' : 'primary'}" data-action="trial">${i('plus', 16)}登记试验</button>`;
  const create = data.sources?.length
    ? `<button class="btn primary" data-ep="new">${i('plus', 16)}登记经历</button>`
    : '';
  const back =
    c.work && data.event
      ? `<button class="btn subtle" data-ep="work">${i('working', 16)}${s.fromWork ? '返回工作记忆' : '工作记忆'}</button>`
      : '';
  const heading = c.heading(
    '经历核对',
    '从原件核对谁做过、做到了哪一步，以及两次结果是否一致。',
    `<div class="ep-actions">${example}${trial}${card || s.id ? create : ''}</div>`,
  );
  const saved = new Set(data.saved_events);
  const list = data.cards
    ?.map(
      (
        row,
      ) => `<button class="ep-card" data-key="${h(row.id)}" ${row.id === card?.id ? 'aria-current="true"' : ''}>
    <span>${i(row.links ? 'episodes' : 'warn', 17)}${h(label(c, row))}</span>
    <small>${h(dateTime.format(new Date(row.known)))} · ${h(row.id.slice(-8))}</small>
  </button>`,
    )
    .join('');
  const empty =
    s.id && !card
      ? c.empty('指定的登记已不可用', '这份登记可能已撤下或换版。请从登记簿明确选择可用的一版。')
      : data.event
        ? c.empty('这件事还没有可展示的登记', '先选已有原件。只有试验结果时，只登记初测即可。', create)
        : data.events.length
          ? c.empty('先选一件事', '从日记的现场观察和试验、图书馆的目标与陈述中选择。人物可以暂时留空。')
          : c.empty(
              '从第一份原件开始',
              '点上方“登记试验”保存一次结果。也可以用“记一笔”写下现场观察或目标。有了原件，再确认经历归属。',
            );
  c.main.innerHTML =
    heading +
    `<div class="ep-page">
    <div class="ep-toolbar">
      <label>事项<select id="ep-event"><option value="">选择事项</option>${data.events
        .map(
          (e) =>
            `<option value="${h(e)}" ${e === data.event ? 'selected' : ''}>${h(e)}${saved.has(e) ? ' · 已登记' : ''}</option>`,
        )
        .join('')}</select></label>
      ${back}
    </div>
    <div class="ep-grid">
      <section class="paper ep-group"><div class="ep-row"><h3>登记簿</h3><small>${data.cards?.length || 0} 份</small></div>
        ${list || '<p>选定事项后，把同一次经历的原件连在一起。</p>'}
        <div class="ep-guide"><b>怎样核对</b>
          <p>读过资料、打算做和亲手执行，分别登记。</p>
          <p>结果单列。完成一次操作，仍可能没达到目标。</p>
          <p>复测换人，保留分歧。登记来自持有人，不能认证身份。</p>
        </div>
      </section>
      ${card ? detail(c, card, packet) : `<section class="paper ep-detail">${empty}</section>`}
    </div></div>`;
  const host = c.main.querySelector('.ep-page');
  host.querySelector('#ep-event').onchange = (e) => select(c, e.target.value || undefined, null);
  const box = host.querySelector('.ep-preview');
  const voice = host.querySelector('#ep-speaker');
  if (voice)
    voice.onchange = (e) => {
      s.participant = e.target.value || null;
      // toggle 事件在下一轮送达，切换人物前直接读本次展开状态。
      s.preview = !!box?.open;
      s.inputs = false;
      s.focus = '#ep-speaker';
      c.redraw();
    };
  if (box)
    box.ontoggle = () => {
      if (c.active()) s.preview = box.open;
    };
  const range = host.querySelector('#ep-range');
  if (range)
    range.onchange = (e) => {
      s.questions = e.target.value === 'questions';
      s.inputs = false;
      s.preview = true;
      s.focus = '#ep-range';
      c.redraw();
    };
  const inputs = host.querySelector('#ep-inputs');
  if (inputs)
    inputs.onchange = (e) => {
      s.inputs = e.target.checked;
      s.preview = true;
      s.focus = '#ep-inputs';
      c.redraw();
    };
  if (s.focus) {
    host.querySelector(s.focus)?.focus({ preventScroll: true });
    delete s.focus;
  }
  c.main.querySelectorAll('[data-key]').forEach((button) => {
    button.onclick = () => select(c, data.event, button.dataset.key);
  });
  c.main.querySelectorAll('[data-ep]').forEach((button) => {
    button.onclick = async () => {
      if (!c.active()) return;
      switch (button.dataset.ep) {
        case 'work':
          return c.work(data.event);
        case 'edit':
          return edit(c, card);
        case 'new':
          return edit(c, null);
        case 'retire':
          return retire(c, card);
        case 'example':
          button.disabled = true;
          try {
            const receipt = await c.practice(crypto.randomUUID());
            if (!c.active()) return;
            Object.assign(s, {
              event: receipt.event,
              id: null,
              draft: receipt.links,
              participant: null,
              inputs: false,
              preview: false,
              questions: false,
            });
            await c.load();
          } catch (error) {
            if (c.active()) c.fail(error);
            button.disabled = false;
          }
      }
    };
  });
}

// 功能名：在当前快照挂接经历核对。
// 适用条件：日记部件启用，使用今天的可见材料。
// 子功能：初次定位唯一已存事项，首份试验只开草稿，同次取得阶段和六问，拦截迟到响应。
// 不适用条件：失效的指定版本不能自动切换到另一份同名登记。
export async function mountEpisodes(c) {
  const s = c.state;
  c.main.innerHTML = '<p class="muted">正在核对当前经历…</p>';
  c.data = await c.request({ action: 'episodes', ...(s.event ? { event: s.event } : {}) });
  if (!c.active()) return;
  const choices = c.data.saved_events.length ? c.data.saved_events : c.data.events;
  if (!Object.hasOwn(s, 'event') && !s.id && choices.length === 1) {
    s.event = choices[0];
    c.data = await c.request({ action: 'episodes', event: s.event });
    if (!c.active()) return;
  }
  c.sources = new Map(c.data.sources?.map((item) => [item.id, item]));
  c.people = new Map(c.data.people?.map((item) => [item.id, item]));
  if (s.created) {
    const source = c.sources.get(s.created);
    delete s.created;
    if (!source?.trial) c.notice('试验已保存，当前不能用于经历。请核对原件。');
    else if (c.data.cards.length) c.notice('试验已保存。请调整已有登记或另建一份经历。');
    else s.draft = { result: { id: source.id } };
  }
  if (s.source) {
    const match = c.data.cards?.find((row) =>
      [row.links?.result?.id, row.links?.repeat?.id].includes(s.source),
    );
    if (match) s.id = match.id;
    else if (c.sources.get(s.source)?.trial) s.draft = { result: { id: s.source } };
    delete s.source;
  }
  if (s.participant && !c.people.has(s.participant)) Object.assign(s, { participant: null, inputs: false, preview: false });
  const card = s.id ? c.data.cards?.find((row) => row.id === s.id) : c.data.cards?.[0];
  let packet;
  c.selected = card;
  if (card) s.id = card.id;
  if (card?.links) {
    packet = await c.request({
      action: 'read_episode',
      mode: 'review',
      max_bytes: 65536,
      event: s.event,
      id: card.id,
      ...(s.participant ? { participant: s.participant } : {}),
      include_inputs: !!s.inputs,
    });
    if (!c.active()) return;
  }
  draw(c, card, packet);
  if (s.draft) {
    const draft = s.draft;
    delete s.draft;
    edit(c, null, draft);
  }
  c.watch();
}

export { groups, execution, roles, persons, claims, messages, split };
