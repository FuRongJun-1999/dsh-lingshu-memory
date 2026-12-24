import { esc as h } from './icons.js';
import { ui } from './locale.js';

export const names = {
  ready: '可核对使用',
  superseded: '已有新版',
  recheck: '需重新复核',
  archived: '已归档',
  covered: '通过',
  candidate: '有本地候选',
  counterexample: '存在反例',
  need_cases: '缺边界用例',
  unknown: '条件未知',
  missing: '缺少条件',
  conditions_met: '所列条件已满足',
  unverified: '还需核对',
  review: '可以人工确认',
  unavailable: '需启用图书馆',
  need_examples: '需要本地样本',
  need_check: '缺独立复核',
  need_transfer: '迁移依据不足',
  rule_changed: '本地条件与技能包不一致',
  invalid: '格式不可用',
  disputed: '依据待复核',
  failed_check: '独立复核未通过',
  ambiguous: '还不能区分几种条件',
  schema: '条件栏不一致',
  same_source: '来源重复',
};
/** 功能名：解释技能状态。适用条件：拿到服务返回的状态码。子功能：查找显示名称，陌生状态提示待核对。不适用条件：不计算是否通过。 */
const word = (s) => names[s] || '待核对';

/** 功能名：打开技能工作区。适用条件：当前事项已加载候选做法。
 * 子功能：取出已保存的技能并定位指定版本，安排编辑区和目录。不适用条件：不会因打开页面直接保存或运行步骤。 */
export async function skills(c) {
  const {
    left,
    right,
    data,
    s,
    form,
    tap,
    tag,
    dirty,
    perform,
    explain,
    option,
    submit,
    action,
    ask,
    save,
    title,
    tip,
    lines,
    $,
    show,
    btn,
  } = c;
  const { assets } = await ask({ action: 'catalog' });
  if (s.asset) assets.sort((a, b) => Number(b.id === s.asset) - Number(a.id === s.asset));
  const candidates = data.skills.filter((x) => x.status === 'candidate');
  const current = assets.find((a) => ['ready', 'recheck'].includes(a.status));
  const selectedName = s.method ?? current?.name;
  const selectedVersion = s.version ?? current?.version;
  let idx = Math.max(
    0,
    candidates.findIndex((x) => x.name === selectedName && x.version === selectedVersion),
  );
  /** 功能名：展示一组复核结果。适用条件：已有本地或迁移试验读数。
   * 子功能：列出通过次数、反例数与缺少的条件。不适用条件：没有试验结果时不输出通过标记。 */
  function score(key, r) {
    return r
      ? `<div class="ev-route"><div class="spread"><b>${key}</b>${tag(word(r.status), r.status === 'covered' ? 'good' : 'amber')}</div>
    <p>与观察一致 ${r.passed} 次 · 反例 ${r.failures.length} 次</p>
    ${r.missing.length ? `<small>待补齐 · ${h(r.missing.join('、'))}</small>` : ''}</div>`
      : '';
  }
  /** 功能名：展示技能清单。适用条件：已有一版技能配方。子功能：按版本列出适用边界、前提和有序步骤。不适用条件：不能证明这些条件已满足。 */
  function description(r) {
    return `<div class="ev-copy"><b>${h(r.name)} · ${h(r.version)}</b><p>${h(r.boundary)}</p>
    <div class="cluster">${r.required.map((k) => tag(k, 'good')).join('')}</div></div>
    <ol class="ev-steps">${r.steps.map((line) => `<li>${h(line)}</li>`).join('')}</ol>`;
  }
  /** 功能名：绘制技能目录。适用条件：本次目录读取已完成。
   * 子功能：使旧请求失效，列出复核情况并按状态绑定试用、导出和复查入口。不适用条件：不为待复查版本提供试用按钮。 */
  function catalog() {
    c.invalidate();
    right.innerHTML =
      title(
        'library',
        '已保存的技能',
        tag(`${assets.filter((x) => x.status === 'ready').length} 项可用`),
      ) +
      (assets.length
        ? assets
            .map(
              (a, n) => `<article class="ev-item">
        <div class="spread"><b>${h(a.name)} · ${h(a.version)}</b>${tag(word(a.status), a.status === 'ready' ? 'good' : 'amber')}</div>
        <small>${a.mode === 'transfer' ? '已核对迁移' : '限本地条件'}${a.previous ? ' · 已换版' : ''}</small>
        ${a.recipe ? `<p>${h(a.recipe.boundary)}</p><div class="cluster">${a.recipe.required.map((k) => tag(k)).join('')}</div>` : ''}
        ${a.audit ? score('独立复核', a.audit.local) + score('换任务复核', a.audit.transfer) : ''}
        ${a.status === 'recheck' ? tip(a.audit?.status === 'review' ? '依据已有变化，请重新核对后再使用。' : word(a.audit?.status) + '。请先查看方法与试验。', true) : ''}
        ${a.status === 'ready' ? `<div class="cluster">${action('test-' + n, '试用清单', 'check', 'primary')}${action('export-' + n, '导出技能包', 'paper')}</div>` : ''}
        ${a.status === 'recheck' && a.audit?.status === 'review' ? action('renew-' + n, '重新核对这套依据', 'refresh') : ''}
        ${a.recipe ? `<details class="ev-fold"><summary>查看版本内容</summary>${description(a.recipe)}</details>` : ''}
      </article>`,
            )
            .join('')
        : explain(
            '还没有保存技能',
            '从左侧候选开始。检查条件、步骤和适用边界，独立复核通过后再保存。',
          )) +
      tip('技能包只保存检查步骤和边界。接收者需要用自己的试验核对。');
    assets.forEach((asset, j) => {
      tap('test-' + j, () => trial(asset));
      tap('export-' + j, () => exported(asset));
      tap('renew-' + j, () => renew(asset));
    });
  }
  /** 功能名：绑定返回入口。适用条件：详情面板已有返回按钮。子功能：点击时重绘本次目录。不适用条件：不重新取回远端目录。 */
  function back() {
    tap('back', catalog);
  }
  /** 功能名：预览导出内容。适用条件：用户选择了可导出版本。
   * 子功能：取得技能包，提示核对隐私并提供选中和本机下载。不适用条件：不代用户分享文件。 */
  async function exported(a) {
    const result = await ask({ action: 'export_skill', id: a.id });
    right.innerHTML =
      title('paper', '导出技能包', action('back', '返回', 'left', 'link')) +
      tip('不含日志、样本或通过凭据。步骤和名称由本人填写，分享前请检查是否含有私密内容。', true) +
      `<label>技能包内容<textarea id="ev-package" readonly rows="8">${h(result.package)}</textarea></label>
       <div class="cluster">${action('download', '下载到本机', 'down', 'primary')}${action('select', '选中全文', 'paper')}</div>`;
    back();
    tap('download', () => {
      const link = document.createElement('a');
      link.href = URL.createObjectURL(new Blob([result.package], { type: 'application/json' }));
      link.download = 'lingshu-skill-' + a.version + '.json';
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    });
    tap('select', () => $('#ev-package').select());
  }
  /** 功能名：试用一个技能版本。适用条件：所选技能有可读配方。
   * 子功能：按前提分别收集满足、未满足或未知并展示服务返回的步骤或缺口。不适用条件：不自动执行步骤。 */
  function trial(a) {
    right.innerHTML =
      title('check', '试用技能清单', action('back', '返回', 'left', 'link')) +
      explain(a.name + ' · ' + a.version, a.recipe.boundary) +
      `<form id="ev-test" class="ev-stack">${a.recipe.required.map((key, j) => `<label>${h(key)}<select name="item${j}"><option value="">尚不清楚</option><option value="yes">已满足</option><option value="no">未满足</option></select></label>`).join('')}
      ${submit('核对条件', 'check')}</form><div id="ev-test-out"></div>`;
    back();
    dirty($('#ev-test'), () => $('#ev-test-out').replaceChildren());
    form('#ev-test', async (v) => {
      const values = Object.fromEntries(
        a.recipe.required.map((k, j) => [k, v['item' + j] ? v['item' + j] === 'yes' : null]),
      );
      const r = await ask({ action: 'use_skill', id: a.id, version: a.version, values });
      $('#ev-test-out').innerHTML =
        explain(
          word(r.status),
          r.steps.length
            ? '以下步骤供核对，未自动执行。'
            : '请先核实 · ' + [...r.missing, ...r.unknown].join('、'),
        ) + `<ol class="ev-steps">${r.steps.map((x) => `<li>${h(x)}</li>`).join('')}</ol>`;
    });
  }
  /** 功能名：构建版本确认表单。适用条件：复核完成且已有归档建议。
   * 子功能：按新增、替换、更新依据分别提示，解释旧版或重复版本的限制。不适用条件：未知动作不提供确认入口。 */
  function confirmVersion(plan, mode) {
    const block = {
      past_version: '这是已经换下的旧版，只能回看。需要重用这份做法时，请另设版本并重新验收。',
      already_saved: '本版已经保存。若修改步骤或适用边界，请为新版本另做试验。',
      new_version_required:
        '本版已保存其他清单或用途。更改条件、步骤、边界或用途时，请另设版本并补齐试验。',
    };
    const labels = { create: '确认保存技能', replace: '确认保存新版本', renew: '确认更新复核依据' };
    if (!plan || !Object.hasOwn(labels, plan.action)) {
      return tip(block[plan?.action] || '暂时不能保存。请先核对当前技能版本与归档状态。', true);
    }
    return `<form id="ev-pin" class="ev-stack">
      ${mode === 'local' ? tip('仅在原范围复用。换任务的反例仍需保留。') : ''}
      ${plan.action === 'replace' ? tip('确认后将替换当前的 ' + plan.current_version + '，旧版可回看。', true) : ''}
      ${plan.action === 'renew' ? tip('保留当前的 ' + plan.current_version + '，仅更新本次复核依据。', true) : ''}
      <label class="check"><input type="checkbox" required>已核对条件、反例和步骤</label>
      ${submit(labels[plan.action], 'skills')}</form>`;
  }
  /** 功能名：预览技能及其归档计划。适用条件：本地提取或迁移复核已返回技能包。
   * 子功能：展示边界与两组复核结果，确认时随包提交前版和指纹。不适用条件：缺少可确认计划时不能保存。 */
  function preview({ package: blob, mode, audit: r, placement }) {
    const recipe = JSON.parse(blob).recipe;
    right.innerHTML =
      title(
        'check',
        mode === 'local' ? '本地技能复核' : '在本地验证迁移',
        action('back', '返回', 'left', 'link'),
      ) +
      description(recipe) +
      score('独立复核', r.local) +
      score('换任务复核', r.transfer) +
      (r.status !== 'review'
        ? tip(word(r.status) + '。需为这一版另行登记学习、独立复核与换任务用例。', true)
        : confirmVersion(placement, mode));
    back();
    if ($('#ev-pin'))
      form('#ev-pin', () =>
        save(
          {
            action: 'pin_skill',
            mode,
            package: blob,
            previous: placement.previous,
            fingerprint: r.fingerprint,
          },
          placement.action === 'renew' ? '已更新复核依据' : '技能版本已保存',
          (r) =>
            Object.assign(s, { asset: r.ids[0], method: recipe.name, version: recipe.version }),
        ),
      );
    show();
  }
  /** 功能名：发起原版复核。适用条件：目录中选定了待核对的技能。子功能：按原编号重新评估并打开预览。不适用条件：不在本地修改技能内容。 */
  async function renew(a) {
    preview(await ask({ action: 'reevaluate_skill', id: a.id }));
  }
  /** 功能名：切换技能来源。适用条件：用户选择本地提取或导入。
   * 子功能：本地收集候选、边界和步骤，导入时读取限长内容，分别发起复核。不适用条件：不沿用技能包提供者的验收资格。 */
  function editor(importing) {
    const selected = candidates[idx];
    const example = data.demo && selected?.name === '文件交付核验' && selected?.version === 'v1';
    left.innerHTML =
      title('skills', '技能资产') +
      `<div class="toggle ev-toggle"><button type="button" data-go="extract" aria-pressed="${!importing}">从试验提取</button><button type="button" data-go="import" aria-pressed="${importing}">验证外来技能</button></div>` +
      (importing
        ? `<form id="ev-import" class="ev-stack"><label>从本机选择技能包<input type="file" accept=".json,application/json" id="ev-file"></label>
         <label>或粘贴技能包<textarea name="package" required maxlength="16000" rows="6" placeholder="请粘贴完整的技能包内容"></textarea></label>
         ${submit('用本地试验独立核对', 'check')}</form>`
        : !selected
          ? explain(
              '还没有通过独立复核的方法',
              '先登记有实际结果的试验，再以独立用例逐项复核条件。',
            )
          : `<form id="ev-extract" class="ev-stack"><label>本地候选<select name="method">${candidates.map((k, j) => option(j, k.name + ' · ' + k.version, j === idx)).join('')}</select></label>
        <div class="ev-copy"><b>需要同时具备</b><div class="cluster">${selected.conditions.map((k) => tag(k, 'good')).join('')}</div>
        <small>学习 ${selected.training.length} 条 · 独立复核 ${selected.held.length} 条</small></div>
        <label>操作步骤 · 每行一步<textarea name="steps" rows="4" required maxlength="2892" placeholder="请写明怎样检查每一项条件">${example ? '从接收方读回本次交付的版本。\n逐字核对原件与读回内容。\n保留读回记录和核对结果。' : ''}</textarea></label>
        <label>适用边界<textarea name="boundary" rows="2" maxlength="480" required placeholder="说明适用范围和何时停下来复核">${example ? '只用于当前文件交付检查。换任务后应重新核验，不承诺掉电安全。' : ''}</textarea></label>
        ${submit('复核技能版本', 'check')}</form>`) +
      `<div class="ev-next">${btn('view', '查看方法与试验', 'skills', 'link', 'skills')}</div>`;
    tap('extract', () => {
      editor(false);
      catalog();
    });
    tap('import', () => {
      editor(true);
      catalog();
    });
    const f = left.querySelector('form');
    if (!f) return;
    dirty(f, () => {
      if ($('#ev-pin, #ev-package, #ev-test, [data-go="back"]')) catalog();
    });
    if (importing) {
      $('#ev-file').onchange = perform(async (e) => {
        const selected = e.target.files[0];
        if (!selected) return;
        if (selected.size > 65536) throw new Error('技能包文件过大。');
        f.elements.package.value = await c.latest(selected.text());
      });
      form('#ev-import', async (v) =>
        preview(await ask({ action: 'review_transfer', package: v.package })),
      );
    } else {
      f.elements.method.onchange = () => {
        idx = +f.elements.method.value;
        editor(false);
      };
      form('#ev-extract', async (v) =>
        preview(
          await ask({
            action: 'extract_skill',
            name: selected.name,
            version: selected.version,
            steps: lines(v.steps),
            boundary: v.boundary,
          }),
        ),
      );
    }
  }
  editor(false);
  catalog();
}

/** 功能名：打开关注设置。适用条件：当前事项记录已加载。
 * 子功能：取回反馈，选出可调整的记录并展示排序对照。不适用条件：待办责任和不可读记录不参与调权。 */
export async function attention(c) {
  const {
    left,
    right,
    event,
    rows,
    s,
    $,
    ask,
    tag,
    explain,
    tip,
    title,
    select,
    submit,
    option,
    action,
    form,
    tap,
    dirty,
    perform,
    save,
    show,
    jump,
  } = c;
  const result = await ask({ action: 'attention' });
  const options = rows.filter((r) => r.readable && r.role !== 'duty');
  const chosen =
    options.find((r) => r.id === s.id) ||
    options.find((r) => r.kind === 'message') ||
    options.at(-1);
  const signals = result.signals.filter((item) => options.find((r) => r.id === item.target));
  /** 功能名：绘制关注表单。适用条件：已选定记录或当前没有候选。
   * 子功能：回填本版反馈，提供调整、清除及带入本人偏差的入口。不适用条件：没有候选时不提交反馈。 */
  function draw(row) {
    const setting = signals.find((x) => x.target === row?.id);
    left.innerHTML =
      title('heart', '调整关注', tag('仅影响顺序', 'violet')) +
      (!row
        ? explain('没有可调整的记录', '请切换事项。待办责任和需要复核的条目不参与调权。')
        : `<form id="ev-feedback" class="ev-stack"><label>关注哪条记录<select name="target">${select(options, row.id)}</select></label>
      <label>偏好<select name="preference">${[
        [1, '多关注'],
        [0, '不偏向'],
        [-1, '少关注'],
      ]
        .map(([k, v]) => option(k, v, k === (setting?.preference ?? 1)))
        .join('')}</select></label>
      <div class="ev-pair"><label>本人情绪偏差<input type="number" min="0" max="1" step="any" name="deviation" placeholder="未知，0 到 1" value="${h(setting?.deviation ?? '')}"></label>
        <label>保留天数<input type="number" min="1" max="365" name="days" required value="14"></label></div>
      ${row.score?.deviation != null ? action('use-self', `带入记录的本人偏差 ${row.score.deviation}`, 'heart', 'link') : ''}
      <div class="ev-copy" id="ev-factor"></div>
      <div class="cluster">${submit(setting ? '更新关注' : '保存关注', 'check')}${setting ? action('clear', '取消关注设置', 'undo') : ''}</div></form>`) +
      tip('偏好和情绪的影响分别在 14 天和 1 天后减半。只绑定本版，不会影响事实、权限或待办责任。') +
      (signals.length
        ? `<details class="ev-fold"><summary>本事项已设关注 · ${signals.length} 条</summary>${signals.map((sig, j) => `<div class="ev-item">${jump(sig.target)}<small>当前 ×${sig.factor.toFixed(3)} · ${h(sig.expires.slice(0, 10))} 到期</small>${action('adjust-' + j, '调整', 'edit', 'link')}</div>`).join('')}</details>`
        : '');
    if (!row) return;
    signals.forEach((x, j) => tap('adjust-' + j, () => draw(c.byId.get(x.target))));
    const f = $('#ev-feedback');
    f.elements.target.onchange = () => draw(c.byId.get(f.elements.target.value));
    /** 功能名：预览初始权重。适用条件：当前关注表单可编辑。
     * 子功能：按偏好与限定范围的情绪偏差即时显示倍率。不适用条件：不计算时间衰减或实际名次。 */
    const update = () => {
      const mood = Number(f.elements.deviation.value);
      const factor =
        1 + 0.12 * Number(f.elements.preference.value) + 0.06 * Math.min(1, Math.max(0, mood));
      $('#ev-factor').innerHTML =
        `<small>保存后的初始检索权重</small><strong>×${factor.toFixed(3)}</strong><p>默认 ×1.000。同一次反馈只计一次。</p>`;
    };
    update();
    f.oninput = update;
    tap('use-self', () => {
      f.elements.deviation.value = row.score.deviation;
      update();
    });
    tap('clear', () => save({ action: 'clear_attention', id: setting.id }, '已取消关注设置'));
    form('#ev-feedback', (v) =>
      save(
        {
          action: 'set_attention',
          target: row.id,
          preference: +v.preference,
          days: +v.days,
          deviation: v.deviation === '' ? null : +v.deviation,
          previous: setting?.id ?? null,
        },
        '关注设置已保存',
        () => {
          s.id = row.id;
        },
      ),
    );
  }
  draw(chosen);
  right.innerHTML =
    title('search', '检索顺序对照') +
    `<form class="ev-inline" id="ev-order"><label>在已核验的材料中搜索<input required maxlength="256" name="phrase" value="${h(s.query || event)}"></label>${submit('对照', 'search')}</form>
    <div id="ev-order-list"></div>` +
    tip('只重新排列当前候选。精确标题和责任条目位置固定，排序分不代表事实可信度。');
  /** 功能名：对照调整前后的排序。适用条件：用户给出检索短语。
   * 子功能：显示本次候选的名次、倍率、固定项和必要的核对提示。不适用条件：不能据此判定原话为真。 */
  const rank = async (v) => {
    const r = await ask({ action: 'compare_attention', phrase: v.phrase });
    s.query = v.phrase;
    const list = $('#ev-order-list');
    const notes = [
      r.subject && `${ui.recall.confirm} · ${r.subject}`,
      r.ambiguous && ui.recall.ambiguity,
      r.disputed && ui.recall.dispute,
      r.weak && ui.recall.weak,
    ].filter(Boolean);
    const rows = r.ranking.length
      ? `<div class="ev-rankhead"><span title="调整前后的名次">前 → 后</span><span>已按关注调整</span><span>权重</span></div>${r.ranking
          .map(
            (p) => `<div class="ev-rank">
       <span class="ev-index ${p.after < p.before ? 'up' : p.after > p.before ? 'down' : ''}">${p.before} → ${p.after}</span>
       ${jump(p.id)}
       <span>${p.fixed ? '固定' : '×' + p.factor.toFixed(3)}</span></div>`,
          )
          .join('')}${r.omitted ? `<p>另有 ${r.omitted} 条未进入本次对照。</p>` : ''}`
      : notes.length ? '' : explain('没有符合条件的候选', '反馈不会把未命中的材料插入列表。');
    list.innerHTML = notes.map((note) => `<p class="caution">${h(note)}</p>`).join('') + rows;
  };
  dirty($('#ev-order'), () => $('#ev-order-list').replaceChildren());
  form('#ev-order', async (v) => {
    await rank(v);
    show();
  });
  await rank({ phrase: s.query || event });
}
