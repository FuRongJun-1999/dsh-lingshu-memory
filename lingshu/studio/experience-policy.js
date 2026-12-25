import {esc as h} from './icons.js';
import {button, lesson, ref} from './experience-controls.js';

const levels={hot:'常用 · 可提示', warm:'降级 · 仅查阅', archived:'已归档 · 仅查阅'};
const reasons={
  specific:'该场合有更具体的偏好。',
  recency:'同一范围内，这条偏好生效较晚。',
  specific_recency:'先选具体场合，再看哪条生效较晚。',
  tie:'同一时刻有不同说法，无法建议。请逐条核对。',
  labels:'对象或场合标签缺值或不唯一，请先纠正原件。',
  limit:'同组超过 32 条，请先核对范围，暂不提供部分裁定。',
};

/** 功能名：标出参考规则的使用情况。适用条件：人工采纳后来源仍齐备。
 * 子功能：区分提示、降级和软归档。不适用条件：宣称记忆已被移除。 */
export function tier(r) {
  if (!r.usage) return '';
  const u=r.usage;
  return `<div class="xp-tier"><span class="xp-tag" data-level="${h(u.level)}">${levels[u.level]}</span>
    <span>${u.uses?'已登记 '+u.uses+' 次引用':'尚未引用'} · ${u.days} 天前${u.uses?'使用':'采纳'}</span></div>`;
}

/** 功能名：登记本次引用。适用条件：持有人明确选择一条规则。
 * 子功能：重申用途与回温结果，确认前不改变状态。不适用条件：把浏览当作引用。 */
export function useRule(r) {
  return `<article>${lesson(r.entries.find(x=>x.id===r.selection))}${tier(r)}</article>
    <form id="xp-use">
      <label>用在了哪里？<input name="basis" required maxlength="240"></label>
      <p>只登记实际使用的规则。确认后从现在起重新计算 30 天提示期，原件和权限不变。</p>
      <footer><button class="xp-btn xp-primary">确认已引用</button></footer>
    </form>`;
}

/** 功能名：显示与当前场合匹配的教训。适用条件：场合由持有人输入。
 * 子功能：只提示可回查的常用规则，不代填表单。不适用条件：执行文字中的动作。 */
export function hints(items) {
  if (!items.length) return '';
  return `<div class="xp-hints"><b>同一场合的参考规则</b>
    ${items.map(r=>`<p>${h(r.lesson)}<small>原件 ${h(r.target)}</small></p>`).join('')}</div>`;
}

/** 功能名：显示一条偏好差异。适用条件：同题名与适用对象。
 * 子功能：区分材料不足、人工待裁定和已经记录的选择。不适用条件：直接覆盖原件。 */
export function difference(r) {
  const hold=r.status==='incomplete';
  return `<article><div class="xp-line"><span class="xp-tag">${hold?'需核对':r.decision?'已有裁定':'待裁定'}</span>
    <span>${h(r.person??'对象待核')||'未标对象'} · ${h(r.when??'场合待核')||'通用'}</span></div>
    <h3>${h(r.title)}</h3><p>${r.count} 份原件 · ${reasons[r.reason]}</p>
    ${r.decision?`<p class="xp-meta">已选 ${h(r.decision.selection)} · ${h(r.decision.basis)}</p>`:''}
    <footer>${hold?(r.target?button('view','查看原件',r.target):''):button('preference','核对偏好',r.id,'xp-primary')}</footer></article>`;
}

/** 功能名：并列核对全部适用偏好。适用条件：已取得同一版本的完整清单。
 * 子功能：分别标记系统建议与已记录选择，新选择留空，人工明确确认后登记。
 * 不适用条件：自动勾选建议、覆盖联系人或跳过核验。 */
export function comparison(g, editable) {
  const last=g.decision;
  return `<h3>${h(g.title)}</h3>
    <p>${h(g.person)||'未标对象'} · ${h(g.when)||'通用'} · ${reasons[g.reason]}</p>
    ${last?`<p class="xp-note">上次裁定 · ${h(last.basis)}<small class="xp-ref">${h(last.id)} · 第 ${last.revision} 版</small></p>`:''}
    <form id="xp-prefer">
      ${g.entries.map(r=>`<article>
        <div class="xp-line"><span class="xp-tag">${h(r.when)||'通用'}</span>
        ${r.id===g.recommended?'<b>建议优先</b>':''}
        ${r.id===last?.selection?'<b>上次选定</b>':''}</div>
        <p class="xp-bodytext" dir="auto">${h(r.body)}</p>
        <small>生效于 ${h(r.occurred)}</small>${ref(r)}
        ${editable?`<label class="xp-radio"><input type="radio" name="selection" value="${h(r.id)}" required>本次选择这条</label>`:''}
      </article>`).join('')}
      ${editable?`<label>裁定理由<input required name="basis" maxlength="240"></label>
      <p>只登记这次选择，原偏好仍在。没有把握可返回，保留待裁定。</p>
      <footer><button class="xp-btn xp-primary">确认选择</button></footer>`:''}
    </form>`;
}
