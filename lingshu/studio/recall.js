import { esc as h } from './icons.js';
import { ui } from './locale.js';

const t = ui.recall;

/** 功能名：生成偏好例外条件。适用条件：正在为原有偏好登记适用范围。
 * 子功能：提供通用或指定对象的选择，设置必填截止时间与原期限上限。不适用条件：不自动填写对象或批准例外。 */
export function exceptionFields(help, old) {
  const l = help.recall;
  return `<fieldset class="recall-window"><legend>${h(l.applies)}</legend>
    <div class="fields pair">
      <label>${h(l.applies)}<select name="range">
        <option value="all">${h(l.general)}</option>
        <option value="one">${h(l.item)}</option>
      </select></label>
      <label>${h(l.until)}<input type="datetime-local" name="until" required
        ${old.until ? 'max="' + h(old.until.slice(0, 16)) + '"' : ''}></label>
    </div>
    <label hidden id="exception-name">${h(l.name)}
      <input name="subject" disabled maxlength="48" placeholder="${h(l.example)}">
      <small>${h(help.parameters.subject)}</small>
    </label>
  </fieldset>`;
}

/** 功能名：显示偏好和例外之间的链接。适用条件：当前项是例外或原偏好。
 * 子功能：例外指回原偏好，原偏好列出当前或有条件生效且未归档的例外。不适用条件：普通记录不展示例外轨迹。 */
export function exceptionLabel(r, jump, records) {
  /** 功能名：标示例外时刻。适用条件：收到已格式化的本地时间。子功能：取到分钟，转义后显示。不适用条件：不做时区换算。 */
  const stamp = (s) => h(s.slice(0, 16).replace('T', ' '));
  if (r.override_of) {
    return `<section class="block recall-link">
      <b>${h(t.label)} · ${h(r.subject || t.general)}</b>
      <div class="recall-track">
        <div>${h(t.base)}${jump(r.override_of)}</div>
        <div>${h(t.label)}<small>${stamp(r.time)}</small></div>
        <div>${h(t.recheck)}<small>${stamp(r.until)}</small></div>
      </div>
    </section>`;
  }
  if (r.part !== 'contacts' || r.kind !== 'preference') return '';
  const linked = records.filter((x) =>
    x.override_of === r.id && !x.archived && ['live', 'conditional'].includes(x.state),
  );
  if (!linked.length) return '';
  return `<section class="block recall-link"><b>${h(t.label)}</b>
    ${linked.map((x) => `<div class="cluster">${jump(x.id)}
      <small>${h(x.subject || t.general)} · ${stamp(x.time)} – ${stamp(x.until)}</small>
    </div>`).join('')}</section>`;
}

/** 功能名：显示一项召回计数。适用条件：已有计数和标签。子功能：转义名称并与数量并列。不适用条件：不计算质量分。 */
const metric = (label, n) => `<div><dt>${h(label)}</dt><dd>${n}</dd></div>`;

/** 功能名：解释本次召回结果。适用条件：已有可见结果和条数及字节限额。
 * 子功能：区分命中、弱线索、展示与依据数量，提示歧义、争议、遗漏并提供调整入口。不适用条件：不因缺材料自行解除限额。 */
export function summary(result, limits) {
  const limited = limits.limit !== 50 || limits.bytes !== 262144;
  const warnings = [
    result.ambiguous && t.ambiguity,
    result.disputed && (result.review_limited ? t.held : t.dispute),
    result.omitted && `${t.omitted} · ${result.omitted}`,
    result.weak && t.weak,
  ].filter(Boolean);
  return `<section class="paper recall-review" aria-label="${h(t.summary)}">
    <div class="recall-line">
      <strong>${h(t.summary)}</strong>
      ${!result.ids.length && warnings.length ? `<span>${h(t.inspect)}</span>` : ''}
      ${result.subject ? `<span>${h(t.confirm)} · ${h(result.subject)}</span>` : ''}
    </div>
    <dl class="recall-metrics">
      ${metric(t.matched, result.matched)}
      ${metric(t.weakCount, result.weak)}
      ${metric(t.displayed, result.ids.length)}
      ${metric(t.sources, result.evidence_count)}
    </dl>
    <p class="tiny">${h(t.help)}${result.duplicates ? `　${h(t.copies)} · ${result.duplicates}` : ''}</p>
    ${warnings.length ? `<div class="caution" role="status">${warnings.map(x=>`<p>${h(x)}</p>`).join('')}</div>` : ''}
    <details ${limited ? 'open' : ''}><summary>${h(t.budget)}</summary>
      <form id="recall-limits">
        <label>${h(t.items)}<input type="number" name="limit" min="1" max="100" required value="${limits.limit}"></label>
        <label>${h(t.bytes)}<input type="number" name="bytes" min="1" max="262144" required value="${limits.bytes}"></label>
        <div class="cluster"><button class="btn" type="submit">${h(t.apply)}</button>
        <button class="btn link" type="reset">${h(t.restore)}</button></div>
      </form>
    </details></section>`;
}

/** 功能名：绑定阅读限额操作。适用条件：已绘制限额表单。
 * 子功能：提交用户选择，重置时恢复五十条和二十六万二千一百四十四字节。不适用条件：不直接访问账本。 */
export function bindLimits(form, apply) {
  if (!form) return;
  form.onsubmit = (e) => {
    e.preventDefault();
    apply({ limit: form.elements.limit.valueAsNumber, bytes: form.elements.bytes.valueAsNumber });
  };
  form.onreset = (e) => {
    e.preventDefault();
    apply({ limit: 50, bytes: 262144 });
  };
}
