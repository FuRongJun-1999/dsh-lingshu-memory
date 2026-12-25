import { esc as h } from './icons.js';
import { button, originals, ref } from './experience-controls.js';

const messages = {
  review:'学习与独立复核均通过。请对照原件，确认步骤和适用限制。',
  existing:'图书馆已有同名技能或旧版记录。这里不能替换、续签或改写。',
  need_examples:'学习组需要成功和失败两种结果。请到「方法与技能」补充独立试验。',
  need_check:'还需要独立复核。请补充全部条件具备的成功例和逐项缺少必要条件的失败例。',
  failed_check:'独立复核发现反例。请先查清差异。',
  recheck:'部分试验在当前事项不可用。暂缓整组核对。',
  same_source:'试验来源重复或依赖其他结论，请核对独立来源。',
  schema:'同一版本的条件名不一致，请核对试验。',
  ambiguous:'还有多种解释，请补充能区分它们的试验。',
  counterexample:'学习组有反例，请核对条件和结果。',
  disputed:'试验存在争议，暂缓批准。',
  limit:'完整材料超过 32 条或 128 KiB，不能选择部分依据批准。',
};

/** 功能名：列出可提名试验及已登记的技能草稿。适用条件：当前事项的单页结果。
 * 子功能：区分提名、实际批准、已失效与驳回，保留依据。不适用条件：打开即可激活技能。 */
export function skillCard(row, isTrial, editable) {
  const title=`<h3>${h(row.name)} · ${h(row.version)}</h3>`;
  if (isTrial) return `<article><span class="xp-tag">学习组 · 成功</span>${title}
    <p>${h(row.title)}</p>${ref(row)}<footer>${button('view','回查原件',row.id)}
    ${!row.available ? '<small>该版本已提名</small>' : editable ? button('extract','摘录步骤',row.id,'xp-primary') : ''}</footer></article>`;
  const state=row.state==='pending'?'待核对':row.state==='rejected'?'已驳回':row.active?'已批准 · 本机可用':'曾批准 · 现在不可用';
  return `<article><span class="xp-tag">${state}</span>${title}
    ${outline(row)}${ref(row.source)}
    ${row.decision ? `<p class="xp-meta">裁定依据　${h(row.decision.basis)}</p>
      ${row.decision.asset?`<span class="xp-ref">图书馆技能 · ${h(row.decision.asset)}</span>`:''}`:''}
    <footer>${button('view','回查原件',row.source.id)}
      ${row.state==='pending'?button('check-skill','核对试验',row.id,'xp-primary'):''}</footer></article>`;
}

/** 功能名：呈现步骤与限制。适用条件：使用草稿原文。
 * 子功能：保留每步次序并转义文本。不适用条件：将文本当作指令。 */
function outline(r) {
  return `<ol class="xp-steps">${r.steps.map(x=>`<li>${h(x)}</li>`).join('')}</ol>
    <p class="xp-bodytext">适用限制　${h(r.boundary)}</p>`;
}

/** 功能名：显示一次事前观察与实际结果。适用条件：试验和草稿属于同一事项。
 * 子功能：区分学习和独立复核，附带原文及其来源。不适用条件：推断失败根因。 */
function trial(row) {
  const t=row.trial;
  return `<div class="xp-line"><span class="xp-tag">${t.split==='learn'?'学习':'独立复核'}</span>
    <b>${t.passed?'通过':'未通过'}</b>
    ${t.inputs.map(([k,v])=>`<span>${h(k)} · ${v?'具备':'缺少'}</span>`).join('')}</div>
    ${originals([row])}`;
}

/** 功能名：让持有人从成功试验摘录步骤。适用条件：成功学习记录仍可用。
 * 子功能：提供可修改的原文列表，使用边界留给持有人。不适用条件：自动保存或授予权限。 */
export function skillForm(row) {
  return `<form id="xp-skill"><h3>${h(row.trial.method)} · ${h(row.trial.version)}</h3>${trial(row)}
    <label>操作步骤<textarea name="steps" rows="4" required maxlength="2891" placeholder="每行一步，最多 12 步">${h(row.steps.join('\n'))}</textarea></label>
    <label>适用限制<textarea name="boundary" rows="2" required maxlength="480" placeholder="什么情况下才可以用？哪些情况需要停下来？"></textarea></label>
    <footer><small>仅提名一次。草稿不会执行、改变权限或替换现有技能。</small>
    <button class="xp-btn xp-primary">仅保存草稿</button></footer></form>`;
}

/** 功能名：按整组材料呈现是否可以首次登记。适用条件：持有人已打开当前草稿的清单。
 * 子功能：区分观察与操作描述，显示真实的独立复核结果，显式勾选确认和理由缺一不可。
 * 不适用条件：以单次成功批准或将工作台资产安装成宿主命令。 */
export function skillReview(p,editable) {
  const r=p.draft, ok=p.status==='review';
  return `<h3>${h(r.name)} · ${h(r.version)}</h3>${outline(r)}
    <div class="xp-hints">${messages[p.status]||'尚不能批准，请核对原件。'}
      ${p.required.length?`<p>必要条件　${p.required.map(h).join('、')}</p>`:''}
      ${p.gaps.length?`<p>缺少复核　${p.gaps.map(h).join('、')}</p>`:''}</div>
    ${p.observations.map(trial).join('')}
    ${editable?`<form id="xp-skill-decision">
      <label>裁定依据<input required name="basis" maxlength="240" placeholder="为什么批准或驳回？"></label>
      <label class="xp-radio"><input type="checkbox" required name="reviewed">已核对本次材料与适用限制</label>
      <footer><button class="xp-btn" value="rejected">驳回草稿</button>
      ${ok?'<button class="xp-btn xp-primary" value="approved">批准为本机技能</button>':''}</footer>
    </form>`:''}`;
}
