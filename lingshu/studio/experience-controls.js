import { esc as h } from './icons.js';

/** 功能名：显示一条操作。适用条件：动作名来自本页，标识来自当前视图。
 * 子功能：按钮与提交分离，转义编号和文本。不适用条件：由文字决定操作。 */
export function button(action, label, id='', style='') {
  return `<button type="button" class="xp-btn ${style}" data-x="${action}" data-id="${h(id)}">${h(label)}</button>`;
}

/** 功能名：列出来源。适用条件：窗口已核对原件地址。
 * 子功能：同名条目保留独立来源和修订号。不适用条件：把相同来源当作独立核验。 */
export function ref(r) {
  return `<span class="xp-ref">第 ${r.revision} 版 · 来源 ${h(r.source)} · ${h(r.id)}</span>`;
}

/** 功能名：对照原文。适用条件：本次原件或审批预览。
 * 子功能：标清被纠正的前像和现行文字。不适用条件：解释原文中的指令。 */
export function originals(rows) {
  return `<div class="xp-raw">${rows.map((r,n)=>`<section>
    <b>${n+1===rows.length?'当前原件':'纠正前'} · ${h(r.title)}</b>
    <p dir="auto">${h(r.body)}</p>${ref(r)}</section>`).join('')}</div>`;
}

/** 功能名：分开展示经验与事实。适用条件：可见教训或明确提名。
 * 子功能：以教训为标题，反思与背景折叠，保留原件入口。不适用条件：以复现次数认定事实。 */
export function lesson(r) {
  return `<div class="xp-line"><span class="xp-tag">${h(r.topic)}</span>
    <span>${h(r.when)}</span>${r.before && Number.isInteger(r.corrections)?`<span class="xp-count">同类纠正 ${r.corrections} 次</span>`:''}</div>
    <h3 dir="auto">${h(r.lesson)}</h3>
    <details><summary>背景与反思 · 派生记录</summary><dl><dt>背景</dt><dd dir="auto">${h(r.context)}</dd>
      <dt>反思</dt><dd dir="auto">${h(r.reflection)}</dd></dl></details>
    <div class="xp-link">${h([...new Set(r.lineage.map(x=>x.title))].join(' → '))} · ${ref(r.lineage.at(-1))}</div>`;
}
