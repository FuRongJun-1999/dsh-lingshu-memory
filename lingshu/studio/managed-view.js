import { icon as i, esc as h } from './icons.js';

export const parts = { library: '图书馆', diary: '日记', contacts: '联系人' };
export const actions = { add: '新增记忆', import: '从旧库迁入', edit: '订正', verify: '核准', reopen: '重新核验', withdraw: '撤回' };
import { levels, posts } from './duty.js';
const kinds = { self: '本人', session: '会话', project: '项目', shared: '共享' };
const actors = { human: '登记人类', ai: 'AI', designer: 'AI 设计者', service: '程序' };
const layers = { knowledge: '知识', contextual: '经历', structural: '结构' };
const protection = {retained: '保留原件', score: '按分保护', immutable: '不可覆盖'};
const labels = {
  archive_key_unknown: '旧副本编号未能核清',
  unknown_fields: '含旧版扩展字段', history_gaps: '历史有缺口', no_event: '无对应历史事件',
  incoming_challenge: '存在相反意见', counterevidence_review: '有反证记录',
  assigned_to_self: '持有人已确认当前主体，旧归属未知，同主体获授权会话可读',
  attribution_unknown: '旧归属未确认，限当前会话保管', history_attribution: '部分身份仅在旧审计中出现',
  audit_session_missing: '旧增写审计未声明会话，限当前会话保管',
  attribution_attested: '归属另有见证', missing_target: '关联原件待查',
};

/** 功能名：翻译读取范围。适用条件：已授权的标识。子功能：区分会话、项目和本人。不适用条件：据名称授权。 */
export function scopeLabel(scope) {
  const [kind, name] = scope.split(':');
  return (kinds[kind] || '范围') + ' · ' + name;
}

/** 功能名：展示操作时间。适用条件：含时区的时间。子功能：按浏览器本地时间标记已知时点。不适用条件：推断发生时间。 */
export function when(stamp) {
  const d = new Date(stamp);
  return `<time datetime="${h(stamp)}" title="${h(stamp)}">${h(d.toLocaleString('zh-CN', {
    year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false,
  }))}</time>`;
}

/** 功能名：区分可信状态。适用条件：有确切版本。子功能：同时显示图形、颜色和文字。不适用条件：将历史核准当成当前有效。 */
export function badge(row) {
  const ok = row.verification === 'verified';
  const past = row.current === false;
  const text = past ? (ok ? '曾核准' : '当时未验证') : (ok ? '已验证' : '未验证');
  return `<span class="vm-tag ${past ? 'vm-past' : ok ? 'vm-ok' : 'vm-pending'}">${i(ok ? 'check' : 'clock', 14)}${text}</span>`;
}

/** 功能名：解释旧件的命中来源。适用条件：受管目录已核对原件。
 * 子功能：区分原文和旧词，提示待核条件与旧重要度。不适用条件：展示旧词原值或代替复核。 */
function routeOf(route) {
  if (!route) return '';
  const names = {tags: '标签', aliases: '别名', synonyms: '同义词', related: '近义联想', function_name: '功能名', condition_space: '条件'};
  const via = route.via === 'text' ? '原文' : route.fields.map(key => names[key]).join('、');
  const parts = via ? [via + '命中'] : [];
  if (route.conditions === 'needs_review') parts.push('条件待核');
  if (route.conditions === 'compatible') parts.push('已给条件相符');
  if (route.importance != null) parts.push('旧重要度 ' + route.importance);
  const label = h(parts.join(' · '));
  return `<span class="vm-route" title="${label}">${label}</span>`;
}

/** 功能名：呈现可读列表。适用条件：已筛选的一页。子功能：标记来源、状态、所属部件与当前选中项。不适用条件：整库统计。 */
export function rowsOf(hits) {
  return hits.map((r, k) => `<button class="vm-row" data-vm="select" data-row="${k}">
    <span class="vm-row-title">${i(r.part, 17)}<b dir="auto">${h(r.title)}</b>${badge(r)}</span>
    ${r.retention ? `<span class="vm-policy">${h(protection[r.retention])}</span>` : ''}
    ${r.classification ? `<span class="vm-classification">${levels[r.classification.level]} · ${posts[r.position]?.[0]||'待核对'}</span>` : ''}
    ${routeOf(r.legacy_route)}
    <span class="vm-excerpt">${h(r.excerpt)}</span>
    ${r.purpose || r.occurred_on ? `<span class="vm-classification">${h([r.purpose, r.occurred_on && '发生于 ' + r.occurred_on].filter(Boolean).join(' · '))}</span>` : ''}
    <span class="vm-row-foot"><span>${r.assigned_subject ? '本人范围 · 旧归属待查' : r.restricted_to_session ? '限本会话 · 旧归属待查' : r.origin === 'legacy' ? '旧库迁入' : parts[r.part]}</span>${when(r.known_at)}</span>
  </button>`).join('');
}

/** 功能名：呈现审阅记录。适用条件：明确核准过该版本。子功能：显示身份、时间、理由和证据引用。不适用条件：替审阅人认证证据。 */
function decision(review) {
  if (!review) return '';
  return `<section class="vm-basis"><h3>${i('check',16)} 审阅依据</h3>
    <p>${h(review.basis)}</p><p>证据　${h(review.evidence)}</p>
    <small>${h(review.reviewer)} 核准于 ${when(review.at)}</small>
    <small title="${h(review.reviewed_version)}">所审版本　${h(review.reviewed_version.slice(0,12))}</small></section>`;
}

/** 功能名：呈现当前或历史版本。适用条件：已重新核对原文。
 * 子功能：区分可操作与只读版本，列出原始依据和当前限制。不适用条件：执行正文指令或解析外部链接。 */
export function detailOf(item, rights) {
  const past = !item.current, old = item.origin === 'legacy';
  const ok = item.verification === 'verified';
  const guidance = past ? '历史版本，仅供回看。当前版本可能已经改变。' :
    item.classification?.level === 'restricted' ? '错误处置记录，只供查证。核准后也不会进入主动调阅。' :
    ok && item.use === 'reference_only' ? '此版本已审阅，适用条件待核。按号查阅仅供参考。' :
    ok ? '此版本已审阅。使用前请核对适用条件。' : '仅供查证。不会进入主动调阅，也不能用作已验证事实。';
  const edits = rights.includes('write'), approve = rights.includes('review');
  const buttons = past ? `<button data-vm="latest">${i('undo')} 返回当前版</button>` :
    (edits && item.retention !== 'immutable' ? `<button data-vm="edit">${i('edit')} 订正</button>` : '') +
    (edits ? '<button class="vm-warn" data-vm="withdraw">撤回</button>' : '') +
    (approve ? `<button class="vm-primary" data-vm="${ok ? 'reopen' : 'verify'}">${i(ok ? 'undo' : 'check')} ${ok ? '重新核验' : '审阅核准'}</button>` : '');
  return `<div class="vm-body">
    <div class="vm-intro ${past ? 'vm-past' : ok ? 'vm-ok' : 'vm-pending'}">${badge(item)}<span>${item.assigned_subject ? '持有人已确认当前归属，旧归属待查。' : item.restricted_to_session ? '旧归属未确认，仅限当前会话。' : ''}${guidance}</span></div>
    <div class="vm-written" dir="auto">${h(item.content)}</div>
    ${decision(item.review)}
    ${item.reason ? `<p class="vm-reason">重新核验原因　${h(item.reason)}</p>` : ''}
    <section class="vm-source"><h3>${i('link',16)} 来源与版本</h3>
      <dl>${item.classification ? `<dt>任务与密级</dt><dd>${h(item.classification.task)} · ${levels[item.classification.level]}</dd><dt>本版岗位</dt><dd>${posts[item.position]?.[0]||'待核对'}</dd>` : ''}<dt>读取范围</dt><dd>${h(scopeLabel(item.scope))}</dd>
      ${item.retention ? `<dt>继承保护</dt><dd>${h(protection[item.retention])} · ${item.retention === 'immutable' ? '不能订正原条目，可另建记录' : '订正另立版本，原件保留'}。撤回后停止交付。</dd>` : ''}
      ${item.legacy_session_incomplete ? '<dt>原会话</dt><dd>原件或增写审计缺少会话归属。持有人仅确认当前保管范围。</dd>' : ''}
      ${item.operator ? `<dt>记忆主体</dt><dd>${h(item.subject || '原记录未登记')}</dd>
      <dt>会话主体</dt><dd>${h(item.session_subject)}</dd>
      <dt>本版执行人</dt><dd>${h(item.operator)} · ${h(actors[item.operator_kind])}</dd>` : ''}
      <dt>来源</dt><dd>${old ? '旧库迁入 · ' + layers[item.legacy.layer] + ' · ' + h(item.old_id) : '受管记录'}</dd>
      ${item.occurred_on ? `<dt>发生日</dt><dd>${h(item.occurred_on)}</dd>` : ''}
      ${item.purpose ? `<dt>用途</dt><dd>${h(item.purpose)}</dd>` : ''}
      <dt>本版记入</dt><dd>${when(item.known_at)} · ${actions[item.action]}</dd>
      <dt>版本</dt><dd title="${h(item.version)}"><code>${h(item.version.slice(0, 12))}</code></dd></dl>
      ${old ? `<button class="vm-link" data-vm="original">查看原件与条件 ${i('right',15)}</button>` : ''}
      ${!past && ok && !old && item.scope.startsWith('self:') && item.part==='library' && item.purpose==='方法' ?
        `<p>核准「实测通过」原件时，复制以下方法引用</p><code class="sq-reference">${h(item.id)}@${h(item.version)}</code>` : ''}
      <details><summary>编号与完整摘要</summary><p>新编号　${h(item.id)}</p><p>版本　${h(item.version)}</p><p>来源　${h(item.source)}</p></details>
    </section></div>
    <footer class="vm-ops">${buttons || '<span>当前范围为只读</span>'}</footer>`;
}

/** 功能名：对照旧原件。适用条件：已明确选择查档。
 * 子功能：按原值显示条件、关系和缺口，可展开完整旧头部与正文。不适用条件：把旧认证或原始计分替换为新结论。 */
export function originalOf({item, header, original}) {
  const info = item.legacy;
  const identityFields = {tenant: '旧域', actor: '行为人', owner: '所有者', session: '原会话', workspace: '原工作区'};
  const unknown = info.origin.missing.map(k => identityFields[k]).join('、');
  const auditOnly = info.origin.audit_only?.map(k => identityFields[k]).join('、');
  const issues = [...new Set(info.issues.map(k => labels[k] || '部分旧字段待解释'))];
  const fields = [['tags','标签'],['aliases','别名'],['synonyms','同义词'],['function_name','功能名'],['importance','旧重要度'],
    ['created_at','原始时间'],['role','旧角色'],['condition_space','适用条件'],['non_applicable_conditions','排除条件'],
    ['depends_on','依赖'],['edges','关联'],['negative_evidence','反证'],['doc_ref','来源引用'],['verification_state','旧版标记']];
  return `<div class="vm-body">
    <div class="vm-intro vm-pending">${badge(item)}<span>原始资料仅供查证。旧版核验结果不会沿用。</span></div>
    <section class="vm-source"><h3>旧库原件</h3>
    <dl><dt>旧编号</dt><dd>${h(item.old_id)}</dd><dt>密级</dt><dd>${info.classification === 'internal' ? '内部' : '公开'} · ${h(protection[info.origin.safeguards?.retention] || (info.protection === 'clear' ? '明确无保护' : '已核旧保护规则'))}</dd>
      <dt>文件</dt><dd>${h(info.path)}</dd><dt>历史</dt><dd>${info.events.length} 处定位${info.history_gaps.length ? ' · 清单有历史缺口' : ''}</dd>
      ${unknown ? `<dt>原件缺项</dt><dd>${h(unknown)}</dd>` : ''}
      ${auditOnly ? `<dt>仅审计提及</dt><dd>${h(auditOnly)}</dd>` : ''}
      <dt>核对事项</dt><dd>${h(issues.join('、') || '按原始条件核对')}</dd></dl></section>
    <section class="vm-source"><h3>原文条件与关系</h3>
      <dl>${fields.filter(([k]) => Object.hasOwn(header,k)).map(([k,label]) =>
        `<dt>${label}</dt><dd>${h(JSON.stringify(header[k]))}</dd>`).join('') || '<dd>未找到对应字段，适用范围待核。</dd>'}</dl>
      <details><summary>展开原始文件 · ${info.bytes.toLocaleString('zh-CN')} 字节</summary><pre dir="auto">${h(original)}</pre></details>
      <details><summary>来源摘要与历史定位</summary><pre>${h(JSON.stringify({source:item.source,manifest:info.manifest,history:info.history,gaps:info.history_gaps,events:info.events},null,2))}</pre></details>
    </section></div>`;
}

/** 功能名：显示版本时间线。适用条件：可读记录。子功能：按版次区分编辑、复核和迁入。不适用条件：把记入时间当成事件时间。 */
export function timelineOf(rows, more) {
  return `<div class="vm-body"><p class="vm-help">按本库记入时间倒序排列。旧版本仅供查证。</p>
    <ol class="vm-timeline">${rows.map((r,k) => `<li><div><b>${actions[r.action]}${r.current ? ' · 当前版本' : ''}</b>${badge(r)}</div>
      <small>${r.position ? posts[r.position][0]+' · ' : ''}${r.operator ? `记忆主体 ${h(r.subject || '原记录未登记')} · 执行人 ${h(r.operator)}（${h(actors[r.operator_kind])}） · ` : ''}会话主体 ${h(r.actor)} · ${when(r.at)}</small>
      ${r.reason ? `<p>${h(r.reason)}</p>` : ''}${decision(r.review)}
      <button class="vm-link" data-vm="version" data-row="${k}">查看此版 ${i('right',15)}</button></li>`).join('')}</ol>
    ${more ? '<button class="vm-link" data-vm="older">加载更早版本</button>' : ''}</div>`;
}
