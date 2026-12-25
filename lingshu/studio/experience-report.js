import {esc as h} from './icons.js';
import {button, originals, ref} from './experience-controls.js';

const kinds={tool_error:'工具失败',outdated_knowledge:'知识过期',missing_feature:'宿主缺功能'};
const stages={open:'待复验',resolved:'已结案',recheck:'依据失效 · 需复核'};

/** 功能名：展示问题和复验结论。适用条件：当前事项的缺口记录。
 * 子功能：保留两次时间和来源，允许打开原件。不适用条件：认定问题已由外部项目修复。 */
export function gapCard(r, editable) {
  const last=r.resolution;
  return `<article><div class="xp-line"><span class="xp-tag">${kinds[r.kind]}</span>
      <span>${h(r.channel)}</span><b class="xp-count">${stages[r.status]}</b></div>
      <h3>${h(r.title)}</h3><p class="xp-bodytext">${h(r.detail)}</p>
      <small>登记于 ${h(r.at)}</small>
      ${r.source?ref(r.source):'<span class="xp-ref">未附发现依据</span>'}
      ${last?`<p class="xp-note">复验结论 · ${h(last.result)}</p><small>登记于 ${h(r.known)}</small>${ref(last.source)}`:''}
      <footer>${r.source?button('view','查看发现依据',r.source.id):''}
        ${last?button('view','查看复验依据',last.source.id):editable?button('resolve','选择复验依据',r.id,'xp-primary'):''}</footer>
    </article>`;
}

/** 功能名：填写一件待核缺口。适用条件：用户选择了原件或在清单直接登记。
 * 子功能：分开缺失功能和两类错误，避免自动采集日志。不适用条件：启用外部反馈。 */
export function gapForm(source) {
  return `<form id="xp-gap">${source?originals([source]):'<p>未附发现依据。也可从「原件」选择一条记录来登记。</p>'}
    <label>问题类型<select name="kind">${Object.entries(kinds).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select></label>
    <label>标题<input required name="title" maxlength="96"></label>
    <label>当时遇到了什么？<textarea rows="4" required name="detail" maxlength="1200" placeholder="记录条件、预期和实际表现，不粘贴凭据或私人日志。"></textarea></label>
    <p>只保存在这个本机事项，不能作为事实依据。不会自动上传或提交工单。</p>
    <footer><button class="xp-btn xp-primary">保存缺口</button></footer></form>`;
}

/** 功能名：提交一次带回执的复验。适用条件：用户选择后续原件。
 * 子功能：同时展示问题和回执，确认后提交结论。不适用条件：用问题原件作结。 */
export function resolution(g,source) {
  return `<form id="xp-resolve"><h3>${h(g.title)}</h3><p>${h(g.detail)}</p>${originals([source])}
    <label>这次复验得到的结论<input required name="result" maxlength="240"></label>
    <footer><button class="xp-btn xp-primary">确认结案</button></footer></form>`;
}

/** 功能名：提示选择状态。适用条件：当前显示原件。
 * 子功能：明确区分复验用原件和作答用的引用集合。不适用条件：默认选中命中项。 */
export function sourceTools(gap, ids) {
  if (gap) return `<p class="xp-note">为「${h(gap.title)}」选择登记之后的新原件。${button('tab','取消','gaps')}</p>`;
  return `<div class="xp-selected"><small>已选 <b>${ids.size}</b> / 8</small>
    ${ids.size?button('clear','清空')+button('compose','核对引用并作答','','xp-primary'):'<span>勾选原件后可生成带出处的答复</span>'}</div>`;
}

/** 功能名：按原件用途列出操作。适用条件：当前列表内单个版本。
 * 子功能：选择引用、查看原文、登记问题或选作复验依据。不适用条件：将派生记录当原件。 */
export function sourceCard(r, result, gap, ids) {
  return `<article><div class="xp-line">
    ${r.corrected?'<span class="xp-tag">纠正</span>':''}<strong>${h(r.title)}</strong></div>
    ${ref(r)}
    <footer>${gap?'':`<label class="xp-radio xp-tick"><input type="checkbox" name="cite" value="${h(r.id)}" ${ids.has(r.id)?'checked':''}>本次引用</label>`}
      ${button('view','查看原件',r.id)}
      ${gap?button('receipt','用这份复验',r.id,'xp-primary'):result.editable?
        (result.gaps_enabled?button('gap','登记缺口',r.id):'')+button('record','从这条复盘',r.id,'xp-primary'):''}</footer></article>`;
}

/** 功能名：对照引用原文草拟本地答复。适用条件：整组已核对。
 * 子功能：标出序号和来源供逐句核对。不适用条件：替用户生成结论或保存答卷。 */
export function compose(rows) {
  return `<form id="xp-reply"><p>只列出明确选中的原件。可在正文中用 [1] 等序号指向对应出处。</p>
    ${rows.map((r,n)=>`<details><summary>[${n+1}] ${h(r.title)} · 来源 ${h(r.source)}</summary>${originals([r])}</details>`).join('')}
    <label>答复<textarea rows="5" name="response" maxlength="4000" required></textarea></label>
    <footer><small>仅本次显示，不写入记忆。</small><button class="xp-btn xp-primary">附上出处</button></footer></form>`;
}

/** 功能名：显示本次带出处的答复。适用条件：交付前已重新验证所选原件。
 * 子功能：提供可选取的完整文本。不适用条件：代为外发或自动核准断言。 */
export function answer(data) {
  return `<p>已附 ${data.references.length} 条明确引用。出处可以回查，答复内容仍需自行核对。</p>
    <label>带出处的答复<textarea id="xp-copy" readonly rows="10">${h(data.rendered)}</textarea></label>
    <footer><small>选中后可复制到本机剪贴板。</small>${button('select-reply','全选答复','','xp-primary')}</footer>`;
}

/** 功能名：列出本周事项的四项变化。适用条件：本周一至工作台当前时钟。
 * 子功能：分开原件归档与规则分层，交代时区及计数口径。不适用条件：解释为全库库存。 */
export function summary(w) {
  const values={新增:w.added,纠正:w.corrected,降级:w.downgraded,归档:w.archived};
  return `<p class="xp-line">${h(w.start.slice(0,10))} 至 ${h(w.end.slice(0,10))} · ${h(w.start.slice(-6))}</p>
    <div class="xp-stats">${Object.entries(values).map(([label,value])=>`<div><span>${label}</span><b>${value}</b></div>`).join('')}</div>
    <article><h3>本周发生的变化</h3>
      <p>持有人登记了 ${w.uses} 次规则引用。${w.manual_archives} 次为手动归档，${w.rule_archives} 次为规则满 90 天未用。</p>
      <p class="xp-meta">从周一零点算起。新增和纠正按登记时间统计，降级只计本周满 30 天未用的规则。恢复后再次归档另计。</p>
      <small>仅统计本事项仍能核对的历史。撤回、停用部件或原件失效后，读数可能改变。</small>
    </article>`;
}
