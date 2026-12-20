import { esc as h, icon as i } from './icons.js';
import { locales } from './locale.js';

// A local owner selects the questions. The server computes a grounded reading
// order. Titles are already visible in the workspace; bodies need a second click.
/** 功能名：打开阅读计划。适用条件：起点仍是未归档的当前记录。
 * 子功能：选目标、申请计划并提供单独调阅原文的入口。不适用条件：不把计划本身当成已经核实的结论。 */
export function openReading({
  panel, showPanel, panelHead, mini, start, back, records, review, fail, helpLanguage,
}) {
  const help = locales.select(helpLanguage);
  const live = records.filter((r) => r.state === 'live' && !r.archived);
  const cards = new Map(live.map((r) => [r.id, r]));
  if (!cards.has(start)) return;
  const targets = new Set([start]);
  let serial = 0;
  showPanel(
    panelHead('按预算复核', back ? mini('detail', 'left', '返回原条目', start) : '') +
      `<div class="panel-body plan">
 <p class="muted">给出想核实的结论。把所有可用路线放在一起比较，优先选正文总字节最少的完整组合。共同依据只读一次。</p>
 <form id="reading-form">
   <h3>想核实什么</h3>
   <div id="review-targets"></div>
   <label class="extra-goal"><span>一起核对</span><select id="add-target"></select></label>
   <div class="fields pair">
     <label>最多读几条<input name="items" type="number" min="0" max="64" value="3" required></label>
     <label>正文总字节<input name="capacity" type="number" min="0" max="262144" value="4096" required></label>
   </div>
   <details class="search-cost"><summary>限制搜索工作量</summary><label>最多检查几组候选<input name="states" type="number" min="0" max="8192" value="2048" required></label><p class="tiny" lang="${h(help.language)}">${h(help.parameters.states)}</p></details>
   <div class="actions"><button class="btn primary" type="submit">重算路径</button></div>
 </form>
 <section id="review-plan" aria-live="polite"></section>
 </div>`,
    true,
  );
  /** 功能名：查找阅读控件。适用条件：当前面板已打开。子功能：在面板内取首个匹配。不适用条件：不查主页面。 */
  const $ = (selector) => panel.querySelector(selector);
  const form = $('#reading-form'),
    result = $('#review-plan'),
    extra = $('#add-target');
  /** 功能名：显示目标标题。适用条件：持有当前编号。子功能：转义标题或提示记录已变化。不适用条件：不查旧正文。 */
  const label = (k) => h(cards.get(k)?.title || '记录已变化');
  /** 功能名：同步已选目标与候选。适用条件：目标集合已更新。
   * 子功能：排除已选项，保留至少一个目标，达到十六条或无候选时停用新增。不适用条件：不计算依据是否足够。 */
  function choices() {
    $('#review-targets').innerHTML = [...targets]
      .map(
        (k) =>
          `<div><strong>${label(k)}</strong>${targets.size > 1 ? `<button class="ib" type="button" data-remove="${k}" aria-label="移除${label(k)}">${i('close', 16)}</button>` : ''}</div>`,
      )
      .join('');
    extra.innerHTML =
      '<option value="">可再选一条，共用原件只计一次</option>' +
      live
        .filter((r) => !targets.has(r.id))
        .map((r) => `<option value="${r.id}">${h(r.title)} · ${h(r.event)}</option>`)
        .join('');
    extra.disabled = targets.size >= 16 || live.length === targets.size;
  }
  /** 功能名：使旧计划过期。适用条件：条件改变或准备重算。子功能：推进请求序号并清空结果。不适用条件：不取消已经发出的请求。 */
  const clear = () => {
    serial++;
    result.replaceChildren();
  };
  /** 功能名：显示一个阅读步骤。适用条件：取得计划和编号顺序表。子功能：标出前置步骤、正文用量及目标。不适用条件：不展开未经调阅的原件。 */
  function route(step, index, map) {
    const basis = step.via.map((k) => map.get(k)).join('、');
    return `<li><span class="step-id">${index + 1}</span><div class="grow">
   <strong>${label(step.id)}</strong>
   <small>${basis ? '需要第 ' + basis + ' 条' : '直接记录'} · ${step.body_bytes} 字节</small>
   </div>${targets.has(step.id) ? '<span class="tag good">待核</span>' : ''}</li>`;
  }
  /** 功能名：请求预算内的阅读计划。适用条件：表单有效且面板仍在使用。
   * 子功能：处理搜索限额、预算和阻塞，按确认顺序另行调阅原件，丢弃过期响应。不适用条件：没有就绪计划时不请求正文。 */
  async function compute() {
    clear();
    if (!form.checkValidity()) return;
    const ticket = serial;
    const ask = {
      targets: [...targets],
      items: Number(form.elements.items.value),
      capacity: Number(form.elements.capacity.value),
      states: Number(form.elements.states.value),
    };
    try {
      const p = await review(ask);
      if (!form.isConnected || ticket !== serial) return;
      if (p.status !== 'ready') {
        const reason = {
          limit: '搜索上限已到，尚不能确定是否有合适的组合。可分开复核。',
          budget: '当前预算不足，请增加条数或正文字节，或减少需要核实的结论。',
          blocked: '无法从当前可取用的原件中找到完整依据。请检查冲突、已归档材料和停用的部件。',
          paused: '当前已暂停。',
        };
        result.innerHTML = `<p class="caution">${reason[p.status] || '暂不能复核，未读取正文。'}</p>`;
        return;
      }
      const ids = p.steps.map((x) => x.id),
        numbers = new Map(ids.map((k, n) => [k, n + 1]));
      result.innerHTML = `<div class="spread"><h3>建议阅读顺序</h3><b>${ids.length} 条 · ${p.body_bytes} 字节</b></div>
       <ol class="plan-order">${p.steps.map((s, j) => route(s, j, numbers)).join('')}</ol>
       <p class="tiny">检查了 ${p.examined} 组。只在登记的条件内比较，字节上限约束本次取回的正文。页面标题和本机计算另计。</p>
       <button class="btn primary" id="read-originals" type="button">${i('paper', 16)}读这 ${ids.length} 条原文</button><div id="originals"></div>`;
      const open = $('#read-originals');
      open.onclick = async () => {
        open.disabled = true;
        try {
          const packet = await review({ ...ask, picked: ids });
          if (!open.isConnected || ticket !== serial) return;
          $('#originals').innerHTML = `<h3 tabindex="-1">已复核版本 · 原文</h3>${packet.originals
            .map((o, j) => {
              const r = cards.get(o.id);
              return `<article><strong>${j + 1}　${label(o.id)}</strong>
            <small>${h(r.time.slice(0, 16).replace('T', ' '))} · 来源 ${h(r.source)} · 第 ${r.revision} 批</small>
            <div class="original">${h(o.body)}</div></article>`;
            })
            .join('')}<p class="tiny">已取回原文。是否属实、是否适用，请根据原始材料核对。</p>`;
          open.hidden = true;
          const top = $('#originals h3');
          top.focus({ preventScroll: true });
          top.scrollIntoView({ block: 'start' });
        } catch (e) {
          if (open.isConnected && ticket === serial) {
            open.disabled = false;
            fail(e);
          }
        }
      };
    } catch (e) {
      if (form.isConnected && ticket === serial) fail(e);
    }
  }
  form.oninput = clear;
  form.onsubmit = (e) => {
    e.preventDefault();
    compute();
  };
  extra.onchange = () => {
    if (extra.value) {
      targets.add(extra.value);
      choices();
      compute();
    }
  };
  form.onclick = (event) => {
    const b = event.target.closest('button[data-remove]');
    if (b && targets.size > 1) {
      targets.delete(b.dataset.remove);
      choices();
      compute();
    }
  };
  choices();
  compute();
}
