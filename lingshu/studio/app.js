import { states as taskStates } from './tasks.js';
import { openShare } from './share.js';
import { layoutRail } from './desk.js';
import { mountPersona, personaPages, watchApprovals, mountPaused, usageLine, beside } from './persona.js';
import { sessionPost } from './transport.js';
import { quickFind } from './quick-find.js';
import { indexRecords, pageRows, onExpand, renderOriginal } from './record-list.js';
import { whileSaving, confirmAction } from './panel-write.js';
import { prepareView, mountView } from './pages.js';
import { icon as i, esc as h, logo, landscape } from './icons.js';
import { ui } from './locale.js';
import { mountHeat, mountSignals, rankTag, searchTools, findWithHeat, bindSearch } from './heat.js';
import { bindLimits, exceptionLabel, summary as recallSummary } from './recall.js';
import { activeFilters, inherited, mountCatalog, upgradeNote } from './catalog.js';
import { filingLabel, mountFiling } from './filing.js';

/** 功能名：选页面节点。适用条件：已有工作台文档。子功能：取首个匹配元素。不适用条件：不等待异步挂载。 */
const $ = (s) => document.querySelector(s),
  main = $('#main'),
  panel = $('#panel');
const { errors, views, labels, origins, statuses, marks } = ui;
/** 功能名：向本机提交一次操作。适用条件：会话已取得页面标记。
 * 子功能：发送配置和参数，允许取消后台读取，保留错误码。不适用条件：不重试写入，不代替服务端核验。 */
const api = (op, params = {}, signal) => sessionPost({ op, config: data?.config, ...params }, errors, signal);
let data = null,
  records = [],
  page = ['#network', '#life', '#home', '#map', '#search', '#notebook', '#planner', '#working', '#episodes', '#events', '#heat'].includes(location.hash)
    ? location.hash.slice(1)
    : 'atlas',
  at = '',
  asKnown = '',
  phrase = '',
  workFilter = '',
  rangeFilter = '',
  history = false,
  grouped = true,
  focus = '',
  mode = 'related',
  order = 'all',
  recallLimits = { limit: 50, bytes: 262144 },
  recallResult = null,
  filters = {},
  directory = {},
  activeSkill = 0,
  signed = false,
  reads = 3,
  bytes = 4096,
  topic = '',
  mapAll = false;
let snapshotTime = 0,
  atlas = {},
  evolution = {},
  contactNotes = false,
  chosenContact = null,
  network = {},
  life = {},
  notebook = {};
let checklistView = null, planner = {}, working = {}, episodeView = {}, eventView = {};
let searchIntent=null, useHeat=true, usageView={};
let trail = [], selfEvent = '';
let { byId, caption, batchLabel, clearIndex } = indexRecords(records);
let revision = 0, timer, detailSerial = 0, stopApprovals;
let approvedCards = new Set(), approvedPlans = new Set();
/** 功能名：初始化卸载回调。适用条件：尚未挂载任何页面。子功能：允许首次切页走统一清理流程。不适用条件：实际页面需自行登记释放动作。 */
let unmount = () => {};
/** 功能名：取当前双时间与版本。适用条件：已有会话状态。子功能：带上账本头、适用日和获知日。不适用条件：不刷新页面或查权。 */
const context = () => ({ head: data.head, at: data.at, known: data.known });
// 功能名：绑定热层操作的当前范围。
// 适用条件：当前资料库和开关版本均已核对。
// 子功能：固定日期、部件与记录开关，避免旧页面跨版本写回。
// 不适用条件：不允许从历史回看页新增使用。
function heatPort() {
  const scope={...context(), config:data.config}, epoch=data.heat?.epoch;
  return input=>api('heat',{...scope,input:{...input,epoch}});
}
/** 功能名：保存一次编目调整。适用条件：持有人已选定原件及改动。
 * 子功能：附当前视图和新的操作令牌请求修改。不适用条件：不依据推荐词自动保存。 */
const catalogEdit = (input) =>
  api('catalog_edit', { ...context(), input, token: crypto.randomUUID() });
/** 功能名：补充检索范围。适用条件：准备查阅详情。子功能：只在搜索页带入本次查询主体。不适用条件：不沿用离开前一页的检索主体。 */
const readContext = () => ({
  ...context(),
  ...(page === 'search' && recallResult?.subject ? { subject: recallResult.subject } : {}),
});
/** 功能名：显示日期。适用条件：已有标准日期文本。子功能：取年月日，以点分隔。不适用条件：不转换时区。 */
const pretty = (s) => s?.slice(0, 10).replaceAll('-', '.') || '';
/** 功能名：显示时分。适用条件：时间文本含日期。子功能：按位置取时分，缺值留空。不适用条件：不计算持续时间。 */
const clock = (s) => s?.slice(11, 16) || '';
/** 功能名：判断当前活动条目。适用条件：卡片来自本次视图。子功能：要求生效且未归档。不适用条件：不判断正文能否调阅。 */
const current = (r) => r.state === 'live' && !r.archived;
/** 功能名：判断普通列表资格。适用条件：已核对卡片状态。子功能：另列仍有条件且未归档的条目。不适用条件：不把有条件视为已证实。 */
const listed = (r) => current(r) || (!r.archived && r.state === 'conditional');
/** 功能名：取部件开关。适用条件：快照已有部件表。子功能：按编号查是否启用。不适用条件：找不到不推定已开启。 */
const on = (id) => data.plugins.find((p) => p.id === id)?.enabled;
/** 功能名：取工作台当前日期。适用条件：已载入服务端时间。子功能：只截取日期部分。不适用条件：不改用浏览器本地时钟。 */
const today = () => data.now.slice(0, 10);
/** 功能名：判断回看状态。适用条件：两个查询日期均已选定。子功能：任一偏离服务端当天就进入回看逻辑。不适用条件：不核验时间参数合法性。 */
const isPast = () => data.at !== today() || data.known !== today();
/** 功能名：简写数值。适用条件：输入为有限数字。子功能：保留至多两位小数。不适用条件：不用于判定阈值。 */
const fmt = (n) => Number(n.toFixed(2));
/** 功能名：展示评分或区间。适用条件：已有分数上下界。子功能：相等显示单值，否则并列两端。不适用条件：不以中点替代未知评分。 */
const scoreLabel = (s) => (s.low === s.high ? String(fmt(s.low)) : fmt(s.low) + '–' + fmt(s.high));
/** 功能名：生成文字按钮。适用条件：动作和样式由页面指定。子功能：转义提示和标识，按需插图标。不适用条件：不直接发起请求。 */
const btn = (act, text, icon, cls = '', id = '') =>
  `<button type="button" class="btn ${cls}" data-action="${act}" data-id="${h(id)}">${icon ? i(icon, 16) : ''}${h(text)}</button>`;
/** 功能名：生成紧凑图标按钮。适用条件：可见空间有限。子功能：为鼠标提示和辅助阅读提供同一文字。不适用条件：不省略动作名称。 */
const mini = (act, icon, label, id = '') =>
  `<button type="button" class="ib" aria-label="${h(label)}" title="${h(label)}" data-action="${act}" data-id="${h(id)}">${i(icon)}</button>`;
/** 功能名：生成状态标记。适用条件：类别样式由页面提供。子功能：将可见文字转义后包入标签。不适用条件：不接收正文中的样式声明。 */
const tag = (text, cls = '') => `<span class="tag ${cls}">${h(text)}</span>`;
/** 功能名：解释已保存记忆的使用限制。适用条件：当前视图中尚未核实的原件。
 * 子功能：优先说明反证、失效和争议，再解释保存与核实的区别。不适用条件：不改变原件、权限或核准状态。 */
function verification(r) {
  if (r.objections.length || ['conflict','refuted'].includes(r.belief))
    return {label:'内容有争议', note:'有其他记录提出了不同说法。请先查看下方的反证。'};
  if (r.paths.length && r.paths.every(p => p.state === 'missing' || p.refs.some(id => byId.get(id)?.archived)))
    return {label:'缺少可用依据', note:'引用的材料可能已更新、撤回、归档或无法查看。请先核对下方的依据。'};
  if (r.paths.length && r.paths.every(p => p.refs.some(id => byId.get(id)?.objections.length)))
    return {label:'依据有争议', note:'这条记忆引用的材料存在不同说法。请先打开下方的依据，核对原文和反证。'};
  if (!data.persona) return {label:statuses.incomplete, note:'这条记录的内容或依据还需要核实，使用前请核对原文。'};
  return {label:'已保存 · 待核实', tone:'', note:'这条记忆已保存，无需再次批准。内容尚未核实，' +
    (r.paths.length ? '使用前请核对下方的依据。' : '重要事项请先核对原文。')};
}

/** 功能名：区分记录所处状态。适用条件：本次卡片含争议和读取口径。
 * 子功能：先提示争议和归档，将已保存待核实与失效分开。不适用条件：仅有依据不代表可公开原文。 */
const stateTag = (r) => {
  if (r.dispute) return tag(`${ui.recall.group} ${r.dispute}`, 'amber');
  if (r.archived) return tag('已归档');
  if (r.use === 'incomplete') {
    const {label, tone = 'amber'} = verification(r);
    return tag(label, tone);
  }
  if (r.use !== 'ready') return tag(statuses[r.use] || r.use, 'amber');
  return r.readable ? tag(statuses[r.belief], 'good') : tag('有据 · 调阅受限', 'amber');
};
/** 功能名：生成部件的导航标识。适用条件：输入是登记的部件号。
 * 子功能：三种基础部件保留原号，其他部件加前缀。不适用条件：不以显示文字作编号。 */
const navKey = (id) => (['diary', 'library', 'contacts'].includes(id) ? id : 'part:' + id);
/** 功能名：找出当前部件。适用条件：已有导航位置。子功能：在部件表中按导航标识查找。不适用条件：通用页面可以没有对应部件。 */
const activePart = () => data.plugins.find((p) => navKey(p.id) === page);
// 功能名：取得当前页面名称。
// 适用条件：导航和部件已初始化。
// 子功能：区分工作记忆、经历核对、计划日历、分类总览和各部件。
// 不适用条件：不以可见名称判断操作权限。
const pageName = () => Object.hasOwn(personaPages, page) ? personaPages[page][0] : page === 'heat' ? '常用与最近' : page === 'events' ? '事件关系' : page === 'episodes' ? '经历核对' : page === 'working' ? '工作记忆' : page === 'planner' ? '计划日历' : page === 'search' && !phrase ? ui.catalog.title : activePart()?.label || views[page] || '我的记忆';
/** 功能名：显示记录类型。适用条件：已知部件和类型号。
 * 子功能：先查部件自有名称，再查通用表，最后保留编号。不适用条件：不根据名称推断处理方式。 */
const kindLabel = (id, kind) => {
  const map = data.plugins.find((p) => p.id === id)?.labels || {};
  return Object.hasOwn(map, kind) ? map[kind] : Object.hasOwn(labels, kind) ? labels[kind] : kind;
};
/** 功能名：显示所属部件。适用条件：当前卡片有部件号。子功能：优先使用登记名称，缺省保留原号。不适用条件：不因此启用部件。 */
const partName = (r) => data.plugins.find((p) => p.id === r.part)?.label || r.part;
/** 功能名：绘制条目标识。适用条件：样式由内置类型选定。子功能：显示指定或默认图标。不适用条件：不显示记录全文。 */
const tile = (kind, ic = kind) => `<span class="tile ${kind}">${i(ic, 19)}</span>`;
/** 功能名：解释空白区域。适用条件：已知标题、原因和可选操作。
 * 子功能：转义标题及提示，追加页面生成的按钮。不适用条件：不从条数猜测空缺原因。 */
const empty = (title, help, action = '') =>
  `<div class="empty">${i('folder', 30)}<h3>${h(title)}</h3><p>${h(help)}</p>${action}</div>`;
/** 功能名：生成原件跳转。适用条件：已按当前视图建表。
 * 子功能：仅在明确要求时打开复核详情，找不到只显示状态。不适用条件：不因有编号就放行读取。 */
const jump = (id, inspect = false) =>
  byId.has(id)
    ? `<button class="jump" data-action="${inspect === true ? 'review-detail' : 'detail'}" data-id="${h(id)}">${i('link', 14)}${h(caption(id))}</button>`
    : tag('依据不可用', 'amber');
/** 功能名：排列依据入口。适用条件：已有按序引用。子功能：逐一生成跳转或缺件提示。不适用条件：不提前取回正文。 */
const references = (ids) => ids.map(jump).join('');
const areaNames={common:'人格共同',work:'工作范围',session:'本会话'};
// 功能名：说明原件的范围和工作身份。
// 适用条件：当前单人格实例里有可见原件或历史版本。
// 子功能：核对同一版的创建者和修订者，区分本机记录。
// 不适用条件：不从事项名、搜索词或正在使用的聊天推断归属。
function scopeLabel(record, detail=false) {
  const info=byId.get(record.id)?.assignment;
  const now=currentInfo(record);
  const state=!now.share_label && taskStates[now.state];
  const original=detail&&now.original_title?now.original_title:'';
  if (!info) return '';
  const name=info.author||info.name;
  const editor=info.actor==='local' && info.job!=='desktop'?'本机人工':
    info.origin && info.origin!==info.job?info.name:'';
  const label=areaNames[info.area]||'范围待核对';
  return `<small class="v4-belongs" data-area="${h(info.area)}">
    ${usageLine(now,false) ? tag(usageLine(now,now.verification==='已核实')) : ''}
    ${tag(label,info.area==='session'?'violet':'')}
    ${state?tag(state):''}
    ${now.share_label?tag(now.share_label):''}
    ${original?`<span>原题　${h(original)}</span>`:''}
    <span>${detail?'工作身份　':''}${h(name)}${editor?` · ${h(editor)} 修订`:''}</span>
  </small>`;
}
/** 功能名：核对当前题目与事项。适用条件：单人格工作台显示当前原件。
 * 子功能：使用后端校验过的当前版本字段。不适用条件：历史浏览仍展示原题和原事项。 */
function currentInfo(r) {
  return history || isPast() ? {} : byId.get(r.id)?.current_info || {};
}
/** 功能名：绘制记录列表项。适用条件：卡片已进入本次列表。
 * 子功能：合并类型、标题、时间与状态，可读时才显示角色标记。不适用条件：不在列表内自动展开全文。 */
const row = (
  r,
  sub = '',
) => beside(`<button class="record" data-action="detail" data-id="${h(r.id)}">${tile(r.part, r.role === 'personal' ? 'heart' : r.kind === 'promise' ? 'duty' : r.part)}
  <span class="grow"><strong>${h(currentInfo(r).title||r.title)}</strong><small>${h(sub || [partName(r), currentInfo(r).matter_name||r.event, pretty(r.time) + ' ' + clock(r.time)].join(' · '))}</small>${scopeLabel(r)}</span>
  ${rankTag(r.usage)}${r.readable && marks[r.role] ? tag(marks[r.role], r.role === 'duty' ? 'amber' : 'violet') : stateTag(r)}${i('right', 15)}</button>`, r.id, currentInfo(r).can_verify && !data.paused && !data.upgrade_required &&
    !(page === 'search' && recallResult?.flags?.[r.id]?.use === 'candidate'));

/** 功能名：展示短时提示。适用条件：当前页面或侧栏已有提示区。子功能：覆盖上一条文字并重设计时。不适用条件：不把文字解释成页面代码。 */
function notice(text) {
  const node = panel.open ? $('#panel-message') : $('#notice');
  if (!node) return;
  node.textContent = text;
  node.classList.add('show');
  clearTimeout(timer);
  timer = setTimeout(() => node.classList.remove('show'), 3600);
}
/** 功能名：关闭详情或编辑面板。适用条件：退出当前查看。子功能：递增请求序号，清空回退路径和面板。不适用条件：不撤销已提交操作。 */
function dismiss() {
  detailSerial++;
  trail = [];
  if (panel.open) panel.close();
  panel.innerHTML = '';
}
/** 功能名：呈现操作失败。适用条件：本机请求返回错误。
 * 子功能：快照或配置过期、已暂停时关面板并重读，再显示提示。不适用条件：不自动重做失败写入。 */
function fail(error) {
  if (['stale_snapshot', 'stale_settings', 'paused'].includes(error.code)) {
    dismiss();
    load().catch(() => {});
  }
  notice(error.message || '无法连接本机工作台');
}
/** 功能名：显示对话面板。适用条件：内容由页面组件构造。子功能：切换宽度，预留反馈区，回到面板开头。不适用条件：不直接接收未转义原文。 */
function showPanel(html, wide = false) {
  panel.className = wide ? 'editor' : 'drawer';
  panel.innerHTML = html + '<div role="status" id="panel-message"></div>';
  if (!panel.open) panel.showModal();
  panel.scrollTop = 0;
}
/** 功能名：生成面板标题栏。适用条件：有标题和可选的返回按钮。子功能：转义标题并附关闭操作。不适用条件：不处理返回路径。 */
const panelHead = (title, back = '') =>
  `<div class="panel-head">${back}<h2 id="panel-title">${h(title)}</h2>${mini('dismiss', 'close', '关闭')}</div>`;

/** 功能名：开关窄屏侧栏。适用条件：页面已有主区与导航。
 * 子功能：同步可访问状态，打开时停用背景，关闭可还原焦点。不适用条件：不改变选中的页面。 */
function menu(open, refocus = true) {
  document.body.classList.toggle('menu-open', open);
  document.querySelector('.page').inert = open;
  const trigger = $('#top [data-action="menu"]');
  trigger?.setAttribute('aria-expanded', String(open));
  if (open) $('#rail [data-action="menu"]').focus();
  else if (refocus) trigger?.focus();
}
window.matchMedia('(min-width:1001px)').addEventListener('change', (e) => {
  if (e.matches) menu(false, false);
});
let renderedBar = null;
// 功能名：按当前页面和读取范围更新顶栏。
// 适用条件：工作台已取得本轮状态，使用者可能正在输入检索词。
// 子功能：在同一页面、配置和双时间范围内沿用仍有焦点的原控件，保留输入法与选区。
// 不适用条件：暂停、换范围或更换已提交的查询时重建控件，不保存或自动发送草稿。
function renderTop() {
  const writable = !data.upgrade_required && !data.paused && !isPast() && data.plugins.some((p) => p.enabled);
  const query = page === 'search' ? phrase : '';
  const view = !data.paused && JSON.stringify([
    data.config, data.scope.project, data.scope.owner, data.at, data.known, today(),
    page, pageName(), writable,
  ]);
  const editing = $('#find input:focus');
  if (view && view === renderedBar && editing?.defaultValue === query) return;
  $('#top').innerHTML =
    `<div class="crumb">${mini('menu', 'menu', '打开菜单')}<span>工作台</span>${i('right', 14)}<strong>${h(pageName())}</strong></div>
   <div class="top-actions"><form id="find" role="search">${i('search', 17)}<input aria-label="搜索记忆" placeholder="搜索原话、事项或标签" maxlength="256" value="${h(query)}" ${data.paused ? 'disabled' : ''}><kbd>/</kbd>
    <button type="submit" title="${h(ui.catalog.narrow)}" aria-label="${h(ui.catalog.narrow)}" ${data.paused ? 'disabled' : ''}>${i('filter', 16)}</button></form>
   ${mini('reload', 'refresh', '重新核对当前资料')}${writable ? btn('new', '记一笔', 'plus', 'primary') : ''}</div>`;
  renderedBar = view;
}
// 功能名：按可用部件渲染工作台导航。
// 适用条件：已取得当前会话配置。
// 子功能：按部件挂接复盘、工作记忆、经历核对和日历，暂停时收起对应入口。
// 不适用条件：不从导航推断任务数或验收进度。
function renderRail() {
  /** 功能名：生成侧栏入口。适用条件：页面标识已登记。子功能：输出图标、名称、可选数量和当前页标记。不适用条件：不凭按钮允许读写。 */
  const nav = (k, label = views[k], count = '') =>
    `<button data-action="view" data-id="${k}" class="nav-item ${page === k ? 'selected' : ''}" ${page === k ? 'aria-current="page"' : ''}>${i(k, 19)}${h(label)}<span>${count}</span></button>`;
  $('#rail').innerHTML =
    `<div class="brand">${logo}<div><b>灵枢</b><small>${h(data.release)} 本机版</small></div>${mini('menu', 'close', '收起菜单')}</div>
   <nav><p class="eyebrow">工作台</p>${nav('atlas')}${data.self_view && !isPast() ? `<button data-action="self-view" class="nav-item">${i('contacts',19)}自我六问</button>` : ''}${data.experience && !isPast() ? `<button data-action="experience" class="nav-item">${i('evolution',19)}经验复盘</button>` : ''}${data.working ? nav('working', '工作记忆', data.has_work ? '●' : '') : ''}${data.planner ? nav('planner','计划日历') : ''}${data.events ? nav('events', '事件关系') : ''}${data.episodes ? nav('episodes', '经历核对') : ''}${nav('search', ui.catalog.title)}${nav('heat','常用与最近')}${data.notebook ? nav('notebook') : ''}${['home', 'map', 'evolution', 'skills', 'handover'].map((k) => nav(k)).join('')}
   <p class="eyebrow">我的记忆</p>${data.plugins
     .filter((p) => p.enabled)
     .map((p) =>
       nav(
         navKey(p.id),
         p.label,
         data.paused ? '' : p.id === 'contacts' && data.contact_count != null ? data.contact_count : records.filter((r) => r.part === p.id && listed(r)).length,
       ),
     )
     .join(
       '',
     )}${data.life ? nav('life') : ''}${data.network ? nav('network') : ''}</nav>
   <div class="rail-foot">${nav('plugin')}
    <details class="about-build"><summary>关于灵枢 · ${h(data.release)}</summary>
      <b>${h(data.build_label)}</b>
      <p>反馈时请带上版本和构建信息。请用虚构例子，不要附上个人资料或连接信息。</p>
    </details><div class="workspace">${tile('local', data.demo ? 'spark' : 'lock')}<div><b>${h(data.demo ? '示例空间' : data.scope.project)}</b><small>${data.paused ? '记忆已暂停' : data.demo ? '合成数据 · 仅本次' : '本地文件 · ' + h(data.scope.owner)}</small></div></div></div>`;
  const current = data;
  layoutRail(data.navigation, !data.persona && ['atlas','working'].includes(page) && !data.paused && !isPast(), async (mode, expected) => {
    try {
      const result = await api('navigation', {mode, expected, config:current.config});
      if (data !== current) return;
      data.navigation = result;
      menu(false, false);
      renderRail();
      notice('已更新常用入口');
    } catch (error) { fail(error); }
  });
  if (data.persona) {
    $('#rail .workspace b').textContent = data.persona_name || '本机记忆';
    $('#rail .workspace small').textContent = data.paused ? '记忆已暂停' : '私有库 · ' + data.scope.owner.slice(-6);
    $('#rail .brand small').textContent = '记忆工作台';
    if (!data.paused && !isPast()) {
      $('#rail nav').insertAdjacentHTML('afterbegin', Object.entries(personaPages).map(([id,[label,pic]]) =>
        `<button data-action="view" data-id="${id}" class="nav-item ${page === id ? 'selected' : ''}">${i(pic,19)}${label}${id==='inbox'?'<span></span>':''}</button>`).join(''));
    }
  }
  renderTop();
  const privacy = $('#workspace-privacy');
  privacy.hidden = !data.privacy_notice;
  privacy.textContent = data.privacy_notice || '';
  const ribbon = $('#time-ribbon');
  ribbon.hidden = data.paused || !isPast();
  ribbon.innerHTML = ribbon.hidden
    ? ''
    : `<div>${i('clock', 16)} 回看 ${pretty(data.at)}　·　依据截至 ${pretty(data.known)} 已知的材料</div>${btn('today', '回到今天', 'undo')}`;
  $('#find').onsubmit = (e) => {
    e.preventDefault();
    openCatalog(e.target.querySelector('input').value.trim());
  };
  if ((page === 'search' && activeFilters(filters)) || ['life', 'network'].includes(page) || activePart())
    $('#find input').placeholder = ui.catalog.narrow;
}
/** 功能名：从当前位置打开检索。适用条件：用户提交词句或进入目录。
 * 子功能：继承人物、部件或会话条件，仅为允许记录的新查询生成标识。不适用条件：回看与查旧版本不增加使用热度。 */
function openCatalog(term) {
  if (page !== 'search') {
    filters = inherited(page, { life, atlas, network, active: activePart()?.id, data });
    if (page === 'notebook' && notebook.session) filters.include.session = [notebook.session];
    directory = {};
    order = 'all';
    if (!activePart() && page !== 'all') history = false;
  }
  if (term && window.matchMedia('(max-width: 800px)').matches) directory.open = false;
  searchIntent = data.heat?.enabled && term && !isPast() && !history ? crypto.randomUUID() : null;
  phrase = term;
  navigate('search');
}
/** 功能名：切换工作台位置。适用条件：目标页面已经选定。
 * 子功能：进入原件列表时重读其他聊天刚保存的资料，换页时清理旧视图。不适用条件：不改变历史时点，不在编辑期间轮询重画。 */
function navigate(next) {
  contactNotes = next === 'contact-notes';
  if (contactNotes) next = 'contacts';
  menu(false, false);
  if (next !== 'search') history = false;
  if (page !== next) workFilter = rangeFilter = '';
  if (page !== next) window.scrollTo(0, 0);
  const reread = data.persona && !isPast() &&
    (next === 'all' || (next === 'search' && page !== next) ||
     data.plugins.some(p => p.enabled && navKey(p.id) === next));
  page = next;
  dismiss();
  if (reread) {
    unmount();
    unmount = () => {};
    main.innerHTML = '<p role="status">正在读取最新资料…</p>';
    void load();
  } else render();
  main.focus({ preventScroll: true });
}
// 功能名：按最新账本和部件装入页面。
// 适用条件：页面启动或提交后重读。
// 子功能：审批后原位更新记忆快照，切换配置、暂停或回看时清除旧选择与当前页的卡片入口。
// 不适用条件：不在重载时自动确认任何原件。
async function load(initial = false, keepInbox = false, receipt = '') {
  $('#frame').classList.remove('quick-open');
  if (!keepInbox) stopApprovals?.();
  const serial = keepInbox ? revision : ++revision;
  const started = performance.now();
  try {
    const d = await api('state', { ...(initial ? { initial: true } : {}), ...(at ? { at } : {}), ...(asKnown ? { known: asKnown } : {}) });
    if (serial !== revision) return;
    const sameScope = d.config === data?.config && d.scope?.owner === data?.scope?.owner;
    const retain = keepInbox && page === 'inbox' && d.persona && !d.paused && sameScope && d.network === data?.network;
    if (initial && d.directory_changes) {
      quickFind(main, d, api, load);
      return;
    }
    if (d.config !== data?.config || d.at !== data?.at || d.known !== data?.known || d.paused)
      atlas = {};
    if (!sameScope || !d.persona || !d.network || d.paused || at || asKnown) approvedCards = new Set();
    if (!sameScope || !d.persona || !d.planner || d.paused || at || asKnown) approvedPlans = new Set();
    if (d.config !== data?.config || d.paused) {
      directory = {};
      filters = {};
      recallResult = null;
    }
    if (d.paused || checklistView?.config !== d.config || d.at !== data?.at || d.known !== data?.known)
      checklistView = null;
    if (!d.notebook || d.config !== data?.config || d.at !== data?.at || d.known !== data?.known)
      notebook = {};
    if (d.head !== data?.head) notebook.selected = new Set();
    if (!d.planner || planner.config !== d.config || d.at !== d.known)
      planner = { config: d.config };
    if (!data && !location.hash && d.persona) page = 'persona';
    else if (!data && !location.hash && d.working && d.has_work) page = 'working';
    if (!d.working || d.config !== data?.config || d.at !== data?.at || d.known !== data?.known)
      working = {};
    if (!d.episodes || d.config !== data?.config || d.at !== data?.at || d.known !== data?.known)
      episodeView = {};
    if (!d.events || d.config !== data?.config || d.at !== data?.at || d.known !== data?.known)
      eventView = {};
    if (page === 'events' && !d.events) page = 'home';
    if (page === 'episodes' && !d.episodes) page = 'home';
    if (page === 'working' && !d.working) page = 'home';
    if (page === 'planner' && !d.planner) page = 'home';
    if (page === 'notebook' && !d.notebook) page = 'home';
    snapshotTime = started;
    data = d;
    records = d.records || [];
    clearIndex();
    ({ byId, caption, batchLabel, clearIndex } = indexRecords(records));
    // 换日期时保留正在查看的编号，换部件配置时清空。目录、关系图和详情随读取时点重新核对。
    if (!data.network || network.scope !== data.config) network = { scope: data.config };
    if (!data.life || life.scope !== data.config) life = { scope: data.config };
    if (!data.life && page === 'life') page = 'home';
    const day = [data.at, data.known].join('/');
    if (network.day && network.day !== day) network.changedDay = true;
    network.day = day;
    if (!data.network && page === 'network') page = 'home';
    if (data.paused) page = 'plugin';
    if (data.plugins.some((p) => navKey(p.id) === page && !p.enabled)) page = 'home';
    if (focus && !byId.has(focus)) focus = '';
    if (retain && !isPast()) {
      for (const p of data.plugins.filter(p=>p.enabled)) {
        const count = $('#rail [data-id="' + CSS.escape(navKey(p.id)) + '"] span');
        if (count) count.textContent = p.id === 'contacts' && data.contact_count != null ? data.contact_count : records.filter(r=>r.part===p.id && listed(r)).length;
      }
      return;
    }
    render();
    return true;
  } catch (e) {
    if (serial !== revision) return;
    if (keepInbox) throw e;
    unmount();
    dismiss();
    records = [];
    clearIndex();
    menu(false, false);
    $('#time-ribbon').hidden = true;
    $('#top').replaceChildren();
    $('#rail').replaceChildren();
    if (receipt) {
      // 写入已收到明确回执。刷新失败只保留一条结果，按钮不携带写请求。
      main.innerHTML = empty(receipt, '页面暂时没更新。无需再提交。', btn('reload', '重新加载', 'refresh'));
      const saved = main.querySelector('h3');
      saved.dataset.savedReceipt = '';
      saved.setAttribute('role', 'status');
      return false;
    }
    main.innerHTML = empty('不能读取当前资料', e.message, btn('reload', '重新加载', 'refresh'));
    fail(e);
  }
}

/** 功能名：显示带星期的日期。适用条件：输入是年月日。子功能：以本地正午格式化中文日期和星期。不适用条件：不据此认定事件所属时区。 */
const dayLabel = (d) =>
  new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: 'long',
    day: 'numeric',
    weekday: 'long',
  }).format(new Date(d + 'T12:00:00'));
/** 功能名：生成翻日栏。适用条件：已取得当前日期及可查看上限。
 * 子功能：给出前一天、日期框和可用时的后一天。不适用条件：不提供未来日期选项。 */
const dates = () => `<div class="date-tools">
 ${mini('prev', 'left', '前一天')}<label class="date-field">${i('calendar', 16)}<input type="date" id="at" aria-label="查看哪一天" min="1900-01-01" max="${today()}" value="${data.at}"></label>
 ${data.at < today() ? mini('next', 'right', '后一天') : ''}
 ${data.at !== today() ? btn('today', '今天', '', 'subtle') : ''}
 </div>`;
/** 功能名：显示当时已知选项。适用条件：查看指定日期。子功能：反映获知日是否随查看日变化。不适用条件：不改变事实生效日。 */
const timeChoice = () =>
  `<label class="check"><input type="checkbox" id="as-known" ${asKnown ? 'checked' : ''}>只用当日已知材料</label>`;
/** 功能名：显示旧版本开关。适用条件：列表允许查看历史。子功能：复现当前选择。不适用条件：不在此处恢复归档条目。 */
const archive = () =>
  `<label class="check"><input type="checkbox" id="history" ${history ? 'checked' : ''}>含归档与旧版本</label>`;
/** 功能名：生成页面标题。适用条件：已备好标题与说明。子功能：转义两段文字，附上本页生成的工具。不适用条件：不接收正文作为控件。 */
const heading = (title, desc, tools = '') =>
  `<div class="heading"><div><h1>${h(title)}</h1><p>${h(desc)}</p></div>${tools}</div>`;

/** 功能名：展示材料缺失的影响。适用条件：工作台已有抽去材料的估算。
 * 子功能：分开列出责任、纪念、待核与未计价项，标出已知净节省。不适用条件：不为感受或未知代价代填数值。 */
function impacts(value) {
  /** 功能名：列出一类受影响条目。适用条件：同类编号已归组。子功能：只显示有条目的组并给出原件入口。不适用条件：不补造缺少的引用。 */
  const each = (name, ids, cls) =>
    ids.length
      ? `<div class="impact-item ${cls}"><small>${name}</small><div class="cluster">${references(ids)}</div></div>`
      : '';
  return `${each('需要保住的责任', value.duties, 'gold')}${each('本人想留住的纪念', value.keepsakes, 'pink')}${each('待复查线索', value.checks, '')}
 ${each(
   '失去依据的其他条目',
   value.lost.filter(
     (id) =>
       !value.duties.includes(id) && !value.checks.includes(id) && !value.keepsakes.includes(id),
   ),
   '',
 )}
 ${each('同批涉及的目标卡（估价时保留目标定义）', value.goal_cards, '')}
 ${each('尚未估计成本的目标', value.unpriced, '')}
 <div class="money"><span>保留这些材料的已知净节省</span><b>${fmt(value.minutes)} 分钟</b></div>
 <p class="muted tiny">仅含已填的重复使用机会、重建、核验与维护费。责任和感受单列。</p>`;
}
/** 功能名：绘制待复核入口。适用条件：收到知识或技能的复核摘要。
 * 子功能：区分试验变化、依据缺口和仍可用的替代路线。不适用条件：不凭一个失效前提否定全部路线。 */
function pendingRow(item) {
  const skill = item.name !== undefined;
  const label = skill ? item.name : byId.get(item.id)?.title;
  const minor = !skill && item.status === 'alternative';
  const explanation = skill
    ? item.reason === 'review'
      ? '试验有变化，需重核版本'
      : '试验依据需复核'
    : minor
      ? '部分依据失效，仍有可用路线'
      : item.usable
        ? '结论待核对，前提仍有依据'
        : '结论缺少完整依据';
  const meta = skill
    ? '技能 · ' + item.version
    : '知识 · ' + item.usable + '/' + item.total + ' 套前提齐全';
  return `<button class="ev-pending-row" data-action="followup" data-id="${h(item.id)}">
    <span class="grow"><small>${h(meta)}</small><b>${h(label)}</b><small>${h(explanation)}</small></span>
    ${i('right', 15)}</button>`;
}

/** 功能名：整理选定日的回顾。适用条件：当天摘要与卡片来自同一快照。
 * 子功能：列出复核项、经历、评分有重叠的候选和约定。不适用条件：不把评分上界当成实际影响。 */
function home() {
  const pending = [
    ...data.followups.entries.filter((x) => x.status === 'review'),
    ...data.followups.skills,
    ...data.followups.entries.filter((x) => x.status === 'alternative'),
  ];

  const todayIds = new Set(data.day.keys);
  const items = records
    .filter((r) => current(r) && todayIds.has(r.id))
    .sort((a, b) => Date.parse(b.time) - Date.parse(a.time));
  const events = new Map();
  for (const r of items) {
    if (!events.has(r.event)) events.set(r.event, []);
    events.get(r.event).push(r);
  }
  const entries = grouped ? [...events.values()] : items.map((r) => [r]);
  const d = data.day,
    spoken = items.filter((r) => r.score);
  const lower = spoken.reduce((v, r) => Math.max(v, r.score.low), 0);
  const candidates = spoken
    .filter((r) => r.score.high >= lower)
    .sort((a, b) => b.score.low - a.score.low);
  const peak = candidates[0];
  const goals = d.impact.duties,
    memories = d.impact.keepsakes;
  const next = records
    .filter((r) => current(r) && r.kind === 'promise' && r.due)
    .sort((a, b) => Date.parse(a.due) - Date.parse(b.due));
  /** 功能名：绘制回顾中的一组经历。适用条件：组中至少有一条当前记录。
   * 子功能：优先选消息作为详情入口，标出组内需留意的使用状态。不适用条件：不把多条原件合并写回。 */
  const line = (group) => {
    const r = group.find((t) => t.kind === 'message') || group[0],
      warn = group.find((m) => m.use !== 'ready');
    return `<button class="entry" data-action="detail" data-id="${r.id}">
    <time>${clock(r.time)}</time><span class="track">${tile(r.part, r.role === 'personal' ? 'heart' : r.part)}</span>
    <span class="grow"><strong>${h(r.title)}</strong>
    <small>${h(grouped ? r.event : partName(r))}${group.length > 1 ? ' · ' + group.length + ' 条关联记忆' : ''}${r.score ? ' · 印象 ' + scoreLabel(r.score) : ''}</small></span>
    ${warn ? stateTag(warn) : group.some((t) => t.role === 'duty') ? tag('责任依据', 'amber') : r.role === 'personal' ? tag('珍藏', 'violet') : tag(kindLabel(r.part, r.kind), r.part)}${i('right', 15)}</button>`;
  };
  const score = peak ? scoreLabel(peak.score) : '—';
  main.innerHTML = `<section class="landscape">${landscape()}
  <div class="hero-copy"><div class="date-caption">${i('calendar', 15)} ${dayLabel(data.at)}</div>
    <h1>${data.at === today() ? '今天' : '这一天'}，留下了什么？</h1>
    <div class="hero-stats"><span><b>${events.size}</b> 件事</span><span><b>${items.length}</b> 条记忆</span><span><b>${items.filter((r) => r.score).length}</b> 句原话</span></div>
  </div></section>
  <div class="day-bar">${dates()}${timeChoice()}</div>
  <div class="home-grid">
    <section class="paper timeline">
      <div class="section-top"><h2>经历与变化</h2><div class="toggle">${[true, false].map((g) => `<button type="button" aria-pressed="${g === grouped}" data-action="group" data-id="${g ? 'event' : 'all'}">${g ? '按事件' : '逐条看'}</button>`).join('')}</div></div>
      <div class="timeline-items">${entries.length ? '' : empty('这一天还没有记录', '可以先写一句话，也可以选其他日期查看。', btn('view', '全部记忆', 'diary', '', 'all'))}</div>
      <div class="section-foot">${btn('view', '查看全部记忆', 'arrow', 'link', 'all')}${items.length ? btn('view', '打开画布', 'map', 'link', 'map') : ''}</div>
    </section>
    <div class="side-stack">
    ${
      pending.length
        ? `<section class="paper insight ev-pending"><h2>${i('refresh')}待复核 · ${pending.length} 项</h2>
      <div id="ev-pending-list"></div></section>`
        : ''
    }
    ${
      peak
        ? `<section class="paper insight"><div class="section-top"><h2>${i('spark')}${candidates.length > 1 ? '印象较深的候选' : '印象最深的原话'}</h2><span class="score">${score}<small> 分</small></span></div>
    <button data-action="detail" data-id="${peak.id}" class="primary-jump">${h(peak.title)}${i('right', 16)}</button>
    <div class="meter"><b style="width:${70 * peak.score.novelty}%"></b><em style="width:${30 * (peak.score.deviation ?? 0)}%"></em></div>
    <div class="legend"><span>文字新颖度 ${fmt(peak.score.novelty)}</span><span>情绪偏差 ${peak.score.deviation === null ? '未知' : fmt(peak.score.deviation)}</span></div>
    ${
      candidates.length > 1
        ? `<details class="more-candidates"><summary>另有 ${candidates.length - 1} 句可能并列或更高</summary><div></div></details>`
        : ''
    }</section>`
        : ''
    }
    <section class="paper insight"><h2>${i('link')}如果忘掉这一天</h2>
    ${goals.length ? `<p class="muted">${goals.length} 项责任会少了依据</p>${references(goals.slice(0, 2))}` : '<p class="muted">未发现已有责任会丢失依据。</p>'}
    ${memories.length ? `<p class="muted">还有 ${memories.length} 条本人指定珍藏</p>` : ''}
    ${btn('day-impact', '查看遗漏影响', 'arrow', 'link')}</section>
    ${
      next.length
        ? `<section class="paper insight"><h2>${i('clock')}未结约定</h2>${next
            .slice(0, 3)
            .map(
              (r) =>
                `<button class="promise" data-action="detail" data-id="${r.id}"><b>${h(r.title)}</b><small>${pretty(r.due)} · ${clock(r.due)}${Date.parse(r.due) < Date.parse(data.valid_at) ? ' · 需复核' : ''}</small></button>`,
            )
            .join('')}</section>`
        : ''
    }
    </div>
  </div>`;
  if (entries.length) pageRows($('.timeline-items'), entries, line);
  pageRows($('#ev-pending-list'), pending, pendingRow, 4);
  onExpand($('.more-candidates'), candidates.slice(1), (r) =>
    row(r, '印象 ' + scoreLabel(r.score)),
  );
}

// 功能名：显示部件中的原件和可用工具。
// 适用条件：用户选择一个已启用部件或全部记录。
// 子功能：按筛选渲染列表，日记提供经历核对入口，联系人区分记录数与人物卡。
// 不适用条件：列表本身不作为经历证明或隐含授权。
async function list(serial) {
  const active = activePart()?.id;
  let shown = records.filter(
    (r) => (page === 'all' || page === 'search' || r.part === active) && (history || listed(r)),
  );
  let extra = '', showSummary = false;
  if (page === 'search') {
    if (history || isPast() || (order === 'attention' && !on('contacts'))) order = 'all';
    main.innerHTML = `<section class="paper recall-review" role="status">${h(ui.recall.checking)}</section>`;
    const browse = !phrase && order === 'all';
    const base = { ...context(), history, filters };
    /** 功能名：请求基础搜索。适用条件：检索范围和预算已定。子功能：把本轮词句、模式、顺序及上限传给查询端。不适用条件：不附加热度操作。 */
    const plain=()=>api('find', { ...base, phrase, mode, order, ...recallLimits });
    const token=searchIntent;
    searchIntent=null;
    const useLedger=data.heat?.enabled && phrase && !history && !isPast();
    const result = await (browse ? api('catalog', base) :
      useLedger ? findWithHeat(heatPort(),plain,{filters,phrase,mode,order,...recallLimits},token,useHeat) : plain())
      .catch((error) => {
        if (serial === revision) {
          main.innerHTML = empty(ui.catalog.none, error.message, btn('view', ui.catalog.clear, 'undo', '', 'search'));
          fail(error);
        }
      });
    if (!result || serial !== revision) return;
    recallResult = result;
    shown = result.ids.filter((k) => byId.has(k)).map((k) => ({ ...byId.get(k), ...result.flags[k], usage:result.boost?.[k] }));
    const names = { related: '关联', exact: '精确', broad: '放宽' };
    const desc = {
      related: ui.recall.stage,
      exact: '仅查标题、事项、标签或原话中的连续片段。',
      broad: '单字重合也可进入候选，请核对原文。',
    };
    if (phrase && data.match_modes.length > 1)
      extra = `<div class="search-modes"><div class="toggle">${data.match_modes.map((m) => `<button data-action="match" data-id="${m}" aria-pressed="${mode === m}">${names[m]}</button>`).join('')}</div><span>${desc[mode]}</span></div>`;
    if (!history && !isPast()) {
      const sorts = { all: '全部可见', verified: '只看可用', attention: '按关注排序' };
      extra += `<div class="search-modes ev-order"><div class="toggle">${Object.entries(sorts)
        .filter(([k]) => k !== 'attention' || on('contacts'))
        .map(
          ([k, name]) =>
            `<button data-action="order" data-id="${k}" aria-pressed="${order === k}">${name}</button>`,
        )
        .join(
          '',
        )}</div><span>${order === 'all' ? '含待复核的材料。' : '只看有可读依据的记录。关注设置只改变顺序。'}</span></div>`;
    }
    if (!history && !isPast()) extra += searchTools(data.heat,result,useHeat,order,phrase);
    if (browse) extra += `<p class="cat-browse">${ui.catalog.browse}</p>`;
    else showSummary = true;
    if (result.review_outside && (browse || activeFilters(filters)))
      extra += `<p class="caution" role="status">${ui.catalog.outside}</p>`;
    if (result.failed?.length) extra += '<p class="caution">有插件未完成检索。</p>';
  }
  if (data.persona) {
    const jobs = new Map();
    for (const {assignment:entry} of records) {
      if (!entry) continue;
      jobs.set(entry.job,entry.name);
      if(entry.origin) jobs.set(entry.origin,entry.author);
    }
    if (!jobs.has(workFilter)) workFilter='';
    if (workFilter) shown=shown.filter(r=>r.assignment?.job===workFilter||r.assignment?.origin===workFilter);
    if (rangeFilter) shown=shown.filter(r=>r.assignment?.area===rangeFilter);
    extra=`<div class="v4-criteria">
      <label class="v4-search">记忆范围<select id="area-filter"><option value="">全部范围</option>
        ${Object.entries(areaNames).map(([k,v])=>`<option value="${k}" ${k===rangeFilter?'selected':''}>${h(v)}</option>`).join('')}
      </select></label>
      <label class="v4-search">工作身份<select id="work-filter"><option value="">全部工作</option>
        ${[...jobs].map(([k,v])=>`<option value="${h(k)}" ${k===workFilter?'selected':''}>${h(v)}</option>`).join('')}
      </select></label>
      ${rangeFilter||workFilter?'<button type="button" class="btn subtle" data-action="clear-scopes">清除范围与身份筛选</button>':''}
    </div>`+extra;
  }
  if (page === 'search') {
    if (rangeFilter || workFilter) {
      extra += `<p class="cat-browse" role="status">本次检索返回 ${recallResult.ids.length} 条，按范围和工作身份筛选后显示 ${shown.length} 条。筛选只作用于本次返回的结果。</p>`;
      recallResult = { ...recallResult, ids: shown.map(r => r.id) };
    }
    if (showSummary) extra += recallSummary(recallResult, recallLimits);
  }
  const desc = {
    diary: '经历、原话、感受和试验结果，按获知顺序排列。',
    library: '查看保存的知识和经验。标有「待核实」的内容，使用前请先核对。',
    contacts: data.persona && data.network
      ? '这里是自述、约定、偏好和承诺的原始记录。联系人名录按可见人数统计。'
      : '自述、约定、偏好与尚未结案的承诺。',
  };
  const withheld = page === 'search' &&
    (recallResult.matched || recallResult.ambiguous || recallResult.failed?.length);
  const output = shown.length
    ? '<section class="paper list"></section>'
    : (rangeFilter || workFilter)
      ? '<section class="paper list"><p>这些结果里没有符合当前范围和工作身份的记录。可清除筛选再找。</p></section>'
    : withheld
      ? ''
      : `<section class="paper list">${page === 'search' && activeFilters(filters) ?
        empty(ui.catalog.none, ui.catalog.resetHint) :
        empty('没有找到匹配的记录', '检查日期、归档范围和启用的插件。', btn('view', '查看插件', 'plugin', '', 'plugin'))}</section>`;
  const content = `<div class="list-filters">${page === 'contacts' && data.persona && !isPast() ? btn('view', '联系人名录', 'contacts', '', 'contacts') : ''}${page === 'diary' && data.episodes && !isPast() ? btn('view', '经历核对', 'episodes', '', 'episodes') : ''}${['contacts', 'diary'].includes(page) && data.life ? btn('view', '人物经历树', 'life', '', 'life') : ''}${page === 'contacts' && data.network ? btn('view', '打开关系网', 'network', '', 'network') : ''}<b>${shown.length} 条记录</b>${archive()}${timeChoice()}</div>${extra}${output}`;
  main.innerHTML =
    heading(
      page === 'search' && phrase ? '“' + phrase + '”' : pageName(),
      page === 'search' ? ui.catalog.subtitle : desc[page] || '仅展示当前插件和所选时间范围内可查的记忆。',
      dates(),
    ) +
    (page === 'search' ? '<div id="directory"></div>' : content);
  if (page === 'search') mountCatalog($('#directory'), content, {
    filters, phrase, data, result: recallResult, state: directory, load, notice,
    recipe: { filters, phrase, mode, order, history },
    edit: catalogEdit,
    sample: async () => {
      const serial = revision;
      try {
        await api('life_example', { head: data.head, token: crypto.randomUUID() });
        if (serial !== revision) return;
        directory = {open:true, field:'collection'};
        await load();
      } catch (error) {
        if (serial === revision) fail(error);
      }
    },
    /** 功能名：更新当前筛选。适用条件：目录返回新条件及可选词句。子功能：替换条件后重新显示。不适用条件：不自动保存为常用检索。 */
    change(next, query = phrase) {
      filters = next;
      phrase = query;
      render();
    },
    /** 功能名：恢复已保存的检索。适用条件：目录已经核对条件格式。
     * 子功能：复原顺序和历史选择，仅在当日且可记热度时登记新查询。不适用条件：不恢复旧查询的原件列表。 */
    restore(saved) {
      ({ filters, phrase, mode, order, history } = saved);
      searchIntent=data.heat?.enabled && phrase && !isPast() && !history ? crypto.randomUUID() : null;
      directory = {open: !window.matchMedia('(max-width: 800px)').matches};
      render();
    },
  });
  bindLimits($('#recall-limits'), (limits) => {
    recallLimits = limits;
    render();
  });
  if (page==='search') bindSearch(main,recallResult,heatPort(),(enabled,submit=false)=>{
    if (!submit) useHeat=enabled;
    searchIntent=submit ? crypto.randomUUID() : recallResult.ticket || null;
    render();
  });
  if (shown.length) pageRows($('.paper.list'), shown, row);
}

/** 功能名：展开一次试验的明细。适用条件：存在本条记录的试验材料。
 * 子功能：展示分组、事前条件、实际结果和可对应的候选数变化。不适用条件：不为无对应学习步骤的记录推算信息量。 */
function trialFacts(r, t) {
  if (!t) return '';
  const split = { learn: '学习', check: '独立复核', transfer: '换任务' }[t.split];
  const skill = data.skills.find((s) => s.name === t.method && s.version === t.version);
  const index = skill?.training.indexOf(r.id) ?? -1;
  const before = skill?.alternatives[index],
    after = skill?.alternatives[index + 1];
  const counts =
    index >= 0 && after !== undefined
      ? `<p>按学习顺序，候选规则从 ${before} 种 → ${after} 种。${after && before ? '在既定候选中减少约 ' + fmt(Math.log2(before / after)) + ' 比特。' : '当前解释不能同时满足这些观察。'}</p>`
      : '';
  return `<section class="block trial-facts">
    <div class="spread"><h2 class="detail-heading">${h(t.method)} · ${h(t.version)}</h2>${tag(split)}</div>
    <p class="tiny">填写的事前可见条件</p>
    <dl class="trial-table">${t.inputs.map(([name, yes]) => `<div><dt>${h(name)}</dt><dd>${yes ? '具备' : '缺少'}</dd></div>`).join('')}</dl>
    <div class="spread"><b>实际结果</b>${tag(t.passed ? '通过' : '未通过', t.passed ? 'good' : 'amber')}</div>
    ${counts}
  </section>`;
}

/** 功能名：切换到笔记。适用条件：已有本次笔记选择或需要清空。子功能：替换选择后进入笔记页。不适用条件：不创建新笔记。 */
function openBook(choice = {}) {
  notebook = choice;
  navigate('notebook');
}
/** 功能名：装配笔记页所用接口。适用条件：当前快照可读。
 * 子功能：固定配置、版本与双时间，提供查看、保存和会话目录操作。不适用条件：不允许迟到的结果更新新页面。 */
function notebookContext() {
  const snapshot = { config: data.config, ...context() };
  const serial = revision;
  /** 功能名：提交笔记页操作。适用条件：参数来自当前笔记视图。子功能：附固定快照交给工作台。不适用条件：不悄悄换到最新版本重试。 */
  const request = (input) => api('work', { ...snapshot, input });
  return {
    main, panel, data, byId, state: notebook, past:isPast(), request,
    showPanel, panelHead, heading, btn, notice, fail, dismiss, load, openBook,
    active: () => serial === revision,
    choose: (next) => { notebook = next; },
    // 功能名：按发起位置保存笔记。适用条件：输入和提交编号已固定。
    // 子功能：面板操作在原面板等待回执。不适用条件：列表操作没有面板可锁。
    write: (input, token, owner) => {
      /** 功能名：递交笔记变更。适用条件：处于这次保存。子功能：复用快照与编号。不适用条件：不自动重试。 */
      const send = () => request({ action: 'notebook_edit', token, input });
      return owner ? whileSaving(panel, owner, send) : send();
    },
    record: (session) => action('new', '', session),
    detail: (k, mark) => detail(k, false, () => true, mark),
    headings: async () => (await api('catalog', snapshot)).catalog.options.session,
  };
}

// 功能名：显示本条记忆的调阅门槛和独立复核快照。
// 适用条件：已打开一个可见版本。
// 子功能：区分内容尚未核实、缺少依据和未接入，按失败位置回查依据。
// 不适用条件：不接受页面提交的证明。
function trustPanel(t, record) {
  if (t.local === 'incomplete') return `<p>${h(verification(record).note)}</p>`;
  /** 功能名：呈现复核时间。适用条件：原时间字符串带日期。子功能：分隔日期、时间与偏移，转义显示。不适用条件：不转换原时区。 */
  const stamp = value => h(value.replace('T', ' ').replace(/([+-]\d\d:\d\d)$/, ' $1'));
  const local = {
    eligible: '本事项依据齐全', outside: '本事项内找不齐依据', basis: '缺少可调阅的依据',
    disputed: '存在争议，暂停使用', excerpt: '旧库摘录，仅供查原话', indirect: '推测或转述，待核实',
    archived: '已归档',
  };
  const reason = {
    blocked: '暂不复核', historical: '回看时不使用当前凭据', offline: '宿主未接入', idle: '尚未查询',
    limit: '依据超过 64 条，未复核', missing: '缺少复核记录', mismatch: '版本或范围不匹配',
    self_review: '来源不能自证', purpose: '复核用途不符', time: '时间顺序不符', expired: '复核已到期',
    inactive: '凭据已失效', method: '方法未获准', invalid: '复核记录无效', unavailable: '复核服务不可用',
    verified: '本次调阅复核通过',
  };
  const canCheck = !['blocked','historical','offline','limit'].includes(t.status);
  const count = t.total ? ` · ${t.passed.length}/${t.total}` : '';
  const passed = (t.passed || []).map(p => `<div class="trust-proof">
    ${jump(p.id)}<p>复核者 ${h(p.verifier)} · 方法 ${h(p.method)}</p>
    <p>复核于 ${stamp(p.verified_at)}<br>有效至 ${stamp(p.expires_at)}</p></div>`).join('');
  return `<div class="trust-row"><b>本地调阅</b>${tag(local[t.local] || statuses[t.local] || '不可用', t.local === 'eligible' ? 'good' : 'amber')}</div>
    <div class="trust-row"><b>独立复核</b>${tag((reason[t.status] || '待核实') + count, t.status === 'verified' ? 'good' : canCheck && t.status !== 'idle' ? 'amber' : '')}</div>
    ${t.stopped_at ? `<div class="cluster">核对停在 ${jump(t.stopped_at, true)}，点击重新核对此条</div>` : ''}
    ${passed ? `<details><summary>查看通过的复核记录</summary>${passed}</details>` : ''}
    ${t.checked_at ? `<small>核对时点 ${stamp(t.checked_at)}<br>仅供本次调阅，不授予执行权限。</small>` : ''}
    ${canCheck ? `<button type="button" class="btn subtle" data-review>${t.status === 'idle' ? '核对整条依据链' : '重新复核'}</button>` : ''}`;
}

// 功能名：只对发起请求的面板交付工具。
// 适用条件：调用者从固定路径加载脚本，并提供原操作仍有效的检查。
// 子功能：返回当前工具，载入失败时提示使用者，但不影响其他工具。
// 不适用条件：离开原页面或更换面板后不交付，也不转发旧错误。
async function panelTool(pending, label, current) {
  let tools;
  try {
    tools = await pending;
  } catch {
    if (current()) notice(label + '未能载入，请刷新本机页面后重试。');
    return null;
  }
  return current() ? tools : null;
}

// 功能名：打开一个可见版本的原件。
// 适用条件：用户选定当前仍可读取的条目。
// 子功能：列出原文、时间和依据，提供经历、工作和日程入口，有笔记工具栏时再为这版原件加载摘录操作。
// 不适用条件：不从回看或失效版本进入编辑。
async function detail(id, back = false, stillCurrent = () => true, mark = null, inspect = false) {
  if (!byId.has(id)) return;
  const serial = ++detailSerial;
  const d = await api('detail', { ...readContext(), id, ...(inspect ? {inspect_review: true} : {}) }).catch((err) => {
    if (serial === detailSerial && stillCurrent()) throw err;
    return null;
  });
  if (!d || serial !== detailSerial || !stillCurrent()) return;
  const r = d.card,
    s = r.score,
    live = r.state === 'live';
  if (!panel.open || !panel.classList.contains('drawer')) trail = [];
  if (back) trail.pop();
  if (trail.at(-1) !== id) trail.push(id);
  if (trail.length > 30) trail.shift();
  const supporting = records.filter((x) => x.paths.some((p) => p.refs.includes(id)));
  const available = live && !r.archived;
  // Atlas, graph and follow-up tools use the unqualified workspace projection.
  const onCanvas = live && byId.get(id)?.state === 'live';
  const offerTools = available && onCanvas;
  const associated = records.filter((x) => x.event === r.event && x.id !== id);
  const toggles = `<div class="toggle" id="segment-tabs">${['这条', '当天这件事', '跨天整件事'].map((name, j) => `<button type="button" data-scope="${j}" aria-pressed="${j === 0}">${name}</button>`).join('')}</div>`;
  const displayPaths = r.paths
    .map(
      (
        route,
        index,
      ) => `<div class="route"><div class="spread"><b>依据 ${index + 1}</b>${tag(route.state === 'clear' && !route.readable ? '齐全 · 调阅受限' : route.state === 'challenged' ? '需要核对' : statuses[route.state], route.readable ? 'good' : 'amber')}</div>
  <div class="cluster">${route.refs.map(jump).join('<span class="muted">和</span>')}</div></div>`,
    )
    .join('<div class="or">或者</div>');
  const canEdit = available && r.kind !== 'trial' && !r.override_of;
  const candidate = page === 'search' && recallResult?.flags[id]?.use === 'candidate';
  const canVerify = currentInfo(r).can_verify && data.persona && !data.paused && canEdit && !r.archive_only &&
    !r.complete && r.use === 'incomplete' && !r.objections.length && !r.against.length &&
    r.role==='normal' && ['message','event','claim','profile'].includes(r.kind) &&
    !r.tags.includes('自我') && !r.tags.includes('转述副本') && ['observed','stated'].includes(r.origin) &&
    !['conflict','refuted'].includes(r.belief) && !recallResult?.flags?.[id]?.dispute && !r.paths.length;
  const writable = !data.upgrade_required && !isPast() && (page !== 'map' || live);
  showPanel(
    panelHead(
      partName(r) + ' · ' + kindLabel(r.part, r.kind),
      trail.length > 1 ? mini('back', 'left', '上一条记忆') : '',
    ) +
      `<div class="panel-body"><div class="cluster">${stateTag(candidate ? { ...r, use: 'candidate' } : r)}${tag(r.archive_only ? '旧库摘录 · 内容未核实' : origins[r.origin])}${r.role !== 'normal' ? tag(marks[r.role], 'violet') : ''}</div>
 <h1>${h(currentInfo(r).title||r.title)}</h1>
 ${scopeLabel(r,true)}
 ${data.persona && !data.paused && writable && offerTools && (r.readable || r.use==='incomplete') && r.role==='normal' && !r.archive_only && !r.against.length && !r.objections.length && ['diary','library','contacts','plan','self'].includes(r.part) ? btn('share-original','分享独立副本','paper','subtle',id) : ''}
 <div class="cluster"><small>${h(currentInfo(r).matter_name||r.event)}　·　第 ${r.revision} 批</small>${offerTools && page !== 'atlas' ? btn('locate', '在全景中定位', 'atlas', 'subtle', id) : ''}</div>
 ${exceptionLabel(r, jump, records)}
 ${candidate ? `<p class="caution">${h(ui.recall.weak)}</p>` : ''}
 ${data.events && writable && offerTools && r.readable && ['event','message','goal','promise','agreement','claim'].includes(r.kind) ? btn('event-item','事件关系','events','subtle',id) : ''}
 ${data.episodes && writable && offerTools && r.part === 'diary' && r.kind === 'trial' && r.readable ? btn('episode-item','经历核对','episodes','subtle',id) : ''}
 ${data.working && writable && offerTools && r.kind === 'goal' && r.readable ? btn('work-item','工作记忆','working','subtle',id) : ''}
 ${data.planner && writable && offerTools && ['goal','promise','agreement','event'].includes(r.kind) ? btn('plan-item','安排日期','planner','subtle',id) : ''}
 <div class="original"></div>
 <section class="trust-panel" aria-label="记忆可信状态" aria-live="polite">${trustPanel(d.trust,r)}
 ${canVerify && writable && !candidate ? `<p>核对原文后可保存新版本。已有依据、争议和独立复核要求仍然有效。</p>${btn('verify-local','我来核对','check','subtle',id)}` : currentInfo(r).verify_reason && !r.complete ?
   `<p>${h(currentInfo(r).verify_reason)}</p>` : data.persona && !r.complete && !canVerify ?
   '<p>这条原件暂时不能直接核实。请先查看当前版本、争议和引用的依据。</p>' : ''}</section>
 ${writable && currentInfo(r).protectable && !candidate ? `<details class="block pr-guard"><summary>保护这条记忆</summary>
   <p>不可遗忘会阻止遗忘和归档。不可覆盖会阻止改写。保护与核实分开，后续修订保留原有保护。</p>
   <div class="cluster">${['protected','immutable'].map(field=>btn('guard-'+field,(currentInfo(r).protection[field]?'解除':'设为')+(field==='protected'?'不可遗忘':'不可覆盖'),'','',id)).join('')}</div></details>` : ''}
 ${data.heat?.enabled && writable && !history && offerTools && r.readable && !candidate ? '<div id="heat-actions"></div>' : ''}
 ${data.notebook && writable && (offerTools || d.notes) ? '<div id="note-tools"></div>' : ''}
 ${d.utterance ? `<details class="block"><summary>查看变更时的原话</summary><p class="raw-message">${h(d.utterance)}</p></details>` : ''}
 ${offerTools && writable ? `<div class="cluster">${btn('evolve', '追查依据', 'evolution', '', id)}${canEdit ? btn('change-review', '识别变化', 'edit', '', id) : ''}${r.role !== 'duty' && r.readable && on('contacts') ? btn('prefer', '调整关注', 'heart', '', id) : ''}</div>` : ''}
 <div class="cluster">${r.tags.map((t) => tag(t)).join('')}</div>
 ${filingLabel(d.filing)}
 ${offerTools && writable && data.plugins.some(p => p.id === r.part && p.filing)
    ? `<details class="block" id="refile"><summary>${h(ui.catalog.edit)}</summary>${upgradeNote(data)}<div class="file-inputs"></div></details>` : ''}
 <dl class="meta"><dt>发生</dt><dd>${pretty(r.time)} ${clock(r.time)}</dd><dt>获知</dt><dd>${pretty(r.known)} ${clock(r.known)}</dd>
 <dt>出处</dt><dd>${h(r.source)}</dd>${r.due ? `<dt>期限</dt><dd>${pretty(r.due)} ${clock(r.due)}</dd>` : ''}
 ${r.until ? `<dt>有效至</dt><dd>${pretty(r.until)} ${clock(r.until)} 前</dd>` : ''}</dl>
 ${
   s
     ? `<section class="block"><div class="spread"><h2 class="detail-heading">当时的印象</h2><b class="score">${scoreLabel(s)} 分</b></div>
 <p>新颖度 ${fmt(s.novelty)}，本人情绪偏差${s.deviation === null ? '未知，保留范围' : ' ' + fmt(s.deviation)}。</p>
 ${d.feeling.expression !== null ? `<p class="tiny">对外表达 ${fmt(d.feeling.expression)}，单列保存，不代替本人感受。</p>` : ''}
 <p class="tiny">${s.cold ? '第一条可比较原话，按全新计算。' : `${s.total} 组双字中，有 ${s.shared} 组在同一句前文中出现过。`}
 文字占 70%，情绪占 30%。</p>${s.previous ? jump(s.previous) : ''}</section>`
     : ''
 }
 ${trialFacts(r, d.trial)}
 ${r.prior ? `<div class="cluster">上一版 ${jump(r.prior)}</div>` : ''}
 <section class="block">
 <div class="spread"><h2 class="detail-heading">证据与使用</h2>${onCanvas ? btn('focus', '看关系', 'map', 'link', id) : ''}</div>
 ${r.use === 'incomplete' && !candidate ? '<p>可查看原文，不能直接当作已经核实的事实。</p>' :
 `<p>${h(statuses[r.belief])} · ${h(candidate ? statuses.candidate : r.use === 'ready' && !r.readable ? '依据仍在，当前无法完整调阅' : statuses[r.use])}。${candidate ? '' : r.paths.length ? '一组内的条件需同时满足。' : r.use === 'ready' ? '依据为这条直接记录，仍须核实适用范围。' : '保留原话，不能据此直接行动。'}</p>`}
 ${displayPaths}${r.paths.length && available ? btn('reading', '按预算复核', 'paper', '', id) : ''}${r.objections.length ? `<p class="danger-text">有反证</p>${references(r.objections)}` : ''}
 ${r.against.length ? `<p>这条记录反驳了</p>${references(r.against)}` : ''}
 ${supporting.length ? `<p>依赖这条记录的结论</p>${references(supporting.map((x) => x.id))}` : ''}
 </section>
 ${d.impact ? `<section class="block"><h2 class="detail-heading">如果拿掉</h2>${toggles}<div id="effects">${impacts(d.impact.impact)}</div></section>` : ''}
 ${data.life && offerTools ? '<details class="block" id="life-backlinks"><summary>在人物经历树中查看</summary><div></div></details>' : ''}
 ${data.network && offerTools ? '<details class="block" id="net-backlinks"><summary>此条关联的人物与关系</summary><div></div></details>' : ''}
 <details class="block"><summary>五维评价与已知费用</summary>
 <p>信息量 · ${d.trial ? '方法页按学习样本列出候选规则数量和变化。' : '未指定备选解释，无法按比特计量。文字新颖度单列。'}</p>
 <p>取得成本 · ${d.cost.acquisition === null ? '未测' : fmt(d.cost.acquisition) + ' 分钟'}</p>
 <p>重建成本 · ${d.cost.rebuild === null ? '未测' : fmt(d.cost.rebuild) + ' 分钟'}，复核${d.cost.verify === null ? '未测' : fmt(d.cost.verify) + ' 分钟'}。</p>
 <p>迁移价值 · ${r.kind === 'trial' ? '见方法与技能中的换任务结果。' : '跨任务效果未测。'}</p>
 <p>生存价值 · ${marks[r.role] || '未标记高影响后果'}。未知风险没有计入时间。</p></details>
 ${associated.length ? `<details class="block related"><summary>同一事项 · 另有 ${associated.length} 条</summary><div></div></details>` : ''}
 ${
   writable
     ? `<div class="actions">
 ${canEdit ? btn('correct', '更正', 'edit', '', id) + btn('change', '从现在改变', 'refresh', '', id) : ''}
 ${r.can_override ? btn('override', ui.recall.action, 'clock', '', id) : ''}
 ${available && r.kind === 'promise' ? btn('close', '结案', 'check', '', id) : ''}
 ${available ? btn('challenge', '补充反证', 'paper', '', id) : ''}
 ${live && (r.role !== 'duty' || r.archived) ? btn(r.archived ? 'restore' : 'archive', r.archived ? '移出归档' : '归档', 'archive', '', id) : ''}
 ${btn('withdraw', '撤回', 'undo', 'danger', id)}
 </div>`
     : data.upgrade_required ? '<p class="caution">' + h(errors.markdown_upgrade_required) + '</p>'
     : '<p class="caution">回看历史时只读，回到今天后再修订。</p>'
 }
 </div>`,
  );
  renderOriginal(panel.querySelector('.original'), d.body, mark);
  const trust = panel.querySelector('.trust-panel');
  trust.addEventListener('click', async (event) => {
    if (!event.target.closest('[data-review]')) return;
    trust.textContent = '正在核对当前版本与依据…';
    try {
      const updated = await api('detail', { ...readContext(), id, inspect_review: true });
      if (serial === detailSerial && stillCurrent() && trust.isConnected) {
        trust.innerHTML = trustPanel(updated.trust,updated.card);
      }
    } catch (error) {
      if (serial === detailSerial && trust.isConnected) {
        trust.textContent = '复核未完成，请重新打开这条记忆。';
        fail(error);
      }
    }
  });
  const tools=panel.querySelector('#heat-actions');
  if (tools) {
    const match=page==='search' && recallResult?.flags?.[id];
    const ticket=match?.readable && !match.dispute ? recallResult.ticket : null;
    mountSignals(tools,heatPort(),id,ticket,!back && !mark,()=>{
      if (page==='heat' && serial===detailSerial) render();
    });
  }
  const refile = panel.querySelector('#refile');
  if (refile) {
    const target = context();
    const token = crypto.randomUUID();
    mountFiling(refile, () => api('catalog', target), d.filing, async (filing) => {
      const owner = refile.closest('.panel-body');
      const saved = await whileSaving(panel, owner, () => api('catalog_edit', {
        ...target, input: {action:'refile', id, filing}, token,
      }));
      if (!saved || !panel.open || !panel.contains(refile) || serial !== detailSerial) return;
      dismiss();
      await load();
      notice(ui.catalog.savedEdit);
    });
  }
  const lives = panel.querySelector('#life-backlinks');
  if (lives) {
    const query = context();
    lives.ontoggle = async () => {
      if (!lives.open) return;
      try {
        const { backlinks } = await import('./life.js');
        if (serial !== detailSerial || !lives.open) return;
        await backlinks(lives, {
          read: (input) => api('contact_read', { ...query, input }),
          source: id,
          writable,
          fail,
          openLife,
          active: () => serial === detailSerial && lives.open && panel.open,
        });
      } catch (e) {
        if (serial === detailSerial) fail(e);
      }
    };
  }
  const related = panel.querySelector('#net-backlinks');
  if (related) {
    related.ontoggle = async () => {
      if (!related.open) return;
      const snapshot = context();
      try {
        const { references: showLinks } = await import('./network.js');
        if (serial !== detailSerial || !related.open) return;
        await showLinks(
          related,
          (offset) =>
            api('contact_read', {
              ...snapshot,
              input: { action: 'contact_references', source: id, offset },
            }),
          (choice) => {
            network = { ...network, ...choice, target: null, direction: 'both' };
            navigate('network');
          },
          fail,
        );
      } catch (err) {
        if (serial === detailSerial) fail(err);
      }
    };
  }
  onExpand(panel.querySelector('.related'), associated, row);
  if (d.impact)
    panel.querySelectorAll('[data-scope]').forEach(
      (el) =>
        (el.onclick = () => {
          panel
            .querySelectorAll('[data-scope]')
            .forEach((b) => b.setAttribute('aria-pressed', String(b === el)));
          $('#effects').innerHTML = impacts(
            [d.impact, d.day_episode, d.episode][Number(el.dataset.scope)].impact,
          );
        }),
    );
  const notes = panel.querySelector('#note-tools');
  if (notes) {
    const editor = await panelTool(
      import('./notebook-editor.js'),
      '笔记工具',
      () => serial === detailSerial && panel.open && panel.contains(notes) && stillCurrent(),
    );
    if (editor) editor.attachNotes(notebookContext(), d, offerTools);
  }
}

const skillStatus = {
  candidate: '可在原任务试用',
  ambiguous: '有多种解释',
  need_examples: '缺正反例',
  counterexample: '没有吻合的条件组合',
  failed_check: '独立复核未通过',
  need_check: '还要独立复核',
  same_source: '同源材料需复核',
  disputed: '依据受挑战',
  schema: '条件定义不一致',
};
let checkedFields = null;
/** 功能名：检阅方法和技能。适用条件：已取得各版本的试验摘要。
 * 子功能：区分学习、独立核验和换任务试验，允许时逐项核对本次条件。不适用条件：不由条件齐全推定本次交付完成。 */
function skills() {
  checkedFields = null;
  const group = data.skills;
  const entry = heading(
    '方法与技能',
    '从经历中提取条件，再用不同来源的样本核对。',
    isPast()
      ? ''
      : on('diary')
        ? btn('trial', '登记试验', 'plus')
        : btn('view', '启用日记', 'plugin', '', 'plugin'),
  );
  if (!group.length) {
    main.innerHTML =
      entry +
      empty('还没有可对照的试验', '先登记一次成功和一次失败。试验输入应来自当时可观察的条件。');
    return;
  }
  activeSkill = Math.min(activeSkill, group.length - 1);
  const s = group[activeSkill],
    ready = s.status === 'candidate';
  const usable = s.transfer.length - s.transfer_unverified.length,
    tryNow = ready && !isPast();
  const options = group
    .map(
      (k, n) =>
        `<button class="option ${n === activeSkill ? 'chosen' : ''}" data-action="skill" data-id="${n}">${tile('library', 'skills')}<span class="grow"><b>${h(k.name)}</b><small>${h(k.version)} · ${h(skillStatus[k.status])}</small></span>${i('right', 16)}</button>`,
    )
    .join('');
  /** 功能名：生成试验依据的折叠区。适用条件：已按试验用途分组。子功能：标出材料数并保留展开位置。不适用条件：不提前加载每条原文。 */
  const proof = (label, ids) =>
    `<details class="block trial-group"><summary>${label} · ${ids.length} 条</summary><div></div></details>`;
  main.innerHTML =
    entry +
    `<div class="two-col skill-grid"><div class="side-stack"><div class="paper menu-list">${options}</div> <section class="paper transfer"><h2>换任务以后</h2>
 <p>${usable && ready ? '与实际结果相符 ' + s.transfer_hits + ' / ' + usable + ' 次。' : '尚无可用的迁移读数。'}${usable !== s.transfer_hits && ready ? '存在错误类比，保留原适用范围。' : ''}</p>
 ${s.transfer_unverified.length ? `<p>下列换任务样本仍需核实，未计入命中率。</p>${references(s.transfer_unverified)}` : ''}
 ${ready && s.failures.length ? `<p class="danger-text">结果不符的例子</p>${references(s.failures)}` : ''}</section>
</div><article class="paper skill">
 <div class="spread"><h2>${h(s.name)}</h2>${tag(skillStatus[s.status], ready ? 'good' : 'amber')}</div>
 <p class="muted">学习 ${s.training.length} 条 · 独立复核 ${s.held.length} 条 · 版本 ${h(s.version)}</p>
 ${s.conditions.length ? `<div class="rule">${s.conditions.map((x) => `<b>${h(x)}</b>`).join(' <span>并且</span> ')}</div>` : ''}
 ${
   s.alternatives.length
     ? `<div class="narrow"><div class="spread"><b>候选规则 · ${s.alternatives[0]} 种 → ${s.alternatives.at(-1)} 种</b>
 ${s.reduction_bits === null ? tag('解释不通', 'amber') : tag('约 ' + fmt(s.reduction_bits) + ' 比特', 'good')}</div>
 <div class="samples">${s.alternatives.map((n, k) => `<button ${k ? 'data-action="detail" data-id="' + s.training[k - 1] + '"' : 'disabled'} title="${k ? '查看第 ' + k + ' 个学习样本' : '初始候选数'}"><b>${n}</b><span class="bar"><em style="width:${(100 * n) / s.alternatives[0]}%"></em></span><small>${k ? '第 ' + k + ' 条' : '学习前'}</small></button>`).join('')}</div>
 <p class="tiny">只比较已列条件的“同时满足”组合。假定各组合事前等可能、记录无误，在此范围估计不确定性减少量。</p></div>`
     : ''
 }
 ${
   s.probe
     ? `<section class="block probe"><h3>下一次，查哪一组最能区分？</h3>
  <div class="cluster">${s.probe.conditions.map(([name, yes]) => tag(name + ' · ' + (yes ? '具备' : '缺少'), yes ? 'good' : 'amber')).join('')}</div>
  <p>现存解释中，${s.probe.predict_success} 种预计成功，${s.probe.predict_failure} 种预计失败。这组条件能让较大一组剩下的解释尽量少。</p>
  <p class="tiny">这是一种待验证的情形。先确认条件可行，实际观察后再记结果。未计算试验成本。</p>
  ${isPast() ? '' : btn('probe', '记录实际观察', 'plus')}</section>`
     : ''
 }
 ${s.split_results.length ? `<section class="block"><h3>同样的条件，不同的结果</h3><p>先查记录是否准确、环境是否改变，或有没有遗漏条件。两条记录还不足以确定原因。</p>${references(s.split_results)}</section>` : ''}
 ${s.status === 'failed_check' && s.failures.length ? `<section class="block recheck"><h3>原任务的反例</h3><p>下列核验结果与候选规则不符，暂停试用。请检查条件和原始记录。</p>${references(s.failures)}</section>` : ''}
 ${s.gaps.length ? `<p class="caution">待补 · ${s.gaps.map(h).join('、')}</p>` : ''}
 ${
   tryNow
     ? `<section class="block"><h3>在本次任务中试用</h3><p class="tiny">逐项填写现在能确认的条件。这里不会替你执行或结案。</p>
 <form id="check-skill">${s.conditions.map((c, j) => `<label class="condition"><b>${h(c)}</b><select aria-label="${h(c)}" name="f${j}"><option value="">未知</option><option value="yes">具备</option><option value="no">缺少</option></select></label>`).join('')}
 <button class="btn primary" type="submit">核对条件</button>
 <div id="skill-result" aria-live="polite"></div></form></section>
 ${on('library') ? btn('asset', '整理为技能清单', 'library') : ''}`
     : ''
 }
 ${proof('提炼条件用的材料', s.training)}${proof('另留的核验材料', s.held)}${proof('换任务的试验', s.transfer)}</article></div>`;
  main
    .querySelectorAll('.trial-group')
    .forEach((section, index) =>
      onExpand(section, [s.training, s.held, s.transfer][index], (key) => row(byId.get(key))),
    );
  if (!tryNow) return;
  let token = 0;
  /** 功能名：撤下上一次试用结果。适用条件：用户正在编辑技能条件。子功能：更新序号，清空已核条件与提示。不适用条件：不撤销原始试验。 */
  const clear = () => {
    token++;
    checkedFields = null;
    $('#skill-result').replaceChildren();
  };
  $('#check-skill').oninput = clear;
  $('#check-skill').onchange = clear;
  $('#check-skill').onsubmit = async (e) => {
    clear();
    const seq = token;
    e.preventDefault();
    const form = e.target;
    const values = Object.fromEntries(
      s.conditions.map((c, j) => [
        c,
        { '': null, yes: true, no: false }[form.elements['f' + j].value],
      ]),
    );
    try {
      const r = await api('skill', { ...context(), name: s.name, version: s.version, values });
      if (!form.isConnected || seq !== token) return;
      const words = {
        review: '条件或版本有变化，请重新复核',
        missing: '缺少必要条件',
        unknown: '先补查',
        conditions_met: '条件齐全。请另行核对实际交付结果。',
      };
      checkedFields = ['conditions_met', 'missing'].includes(r.status) ? values : null;
      $('#skill-result').innerHTML =
        `<p class="callout">${h(words[r.status])} ${r.gaps.map(h).join('、')}</p>${checkedFields ? btn('outcome', '登记这次结果', 'plus') : ''}`;
    } catch (err) {
      fail(err);
    }
  };
}

// 功能名：并列提供按部件交接和按条件复核。
// 适用条件：图书馆已启用且处于当前时点，才允许编辑核对单。
// 子功能：连接日程交接表与核对单，核对单锁定配置、日期和摘要。
// 不适用条件：不更改原三步预览的取材和计费规则。
function handover() {
  if (!topic) topic = data.demo ? '周报交接' : records.find(current)?.event || '';
  const allowed = data.checklist && !isPast();
  if (allowed && checklistView) {
    const scope = { ...context(), config: data.config };
    mountView('handover', {
      main, heading, notice, fail, load,
      records: records.filter(current),
      state: checklistView,
      demo: data.demo,
      request: (input) => api('work', { ...scope, input }),
      original: (id) => api('detail', { ...scope, id }),
      back: () => { checklistView = null; render(); },
    });
    return;
  }
  main.innerHTML =
    heading('交接复核', '按完整事项名查找方法和直接观察。需要责任人时，必须找到未结承诺。',
      `<div class="cluster">${data.planner && !isPast() ? '<button class="btn" id="open-plan-table">日程交接表</button>' : ''}
       ${allowed ? `<button class="btn" id="open-checklist">${i('handover', 17)}Codex 核对单</button>` : ''}</div>`) +
    `<section class="paper handoff"><form id="bundle">
   <div class="fields"><label>要交接的事项<input required maxlength="96" name="topic" list="handover-events" value="${h(topic)}" placeholder="输入完整事项名"><datalist id="handover-events">${[...new Set(records.filter(current).map((r) => r.event))].map((x) => `<option value="${h(x)}"></option>`).join('')}</datalist></label>
   <label>读取次数 <output id="read-number">${reads} / 3</output><input name="reads" type="range" min="0" max="3" step="1" value="${reads}"></label>
   <label>正文上限（字节）<input type="number" name="bytes" min="0" max="262144" required value="${bytes}"></label></div>
   <div class="spread"><label class="check"><input name="signed" type="checkbox" ${signed ? 'checked' : ''}>必须有责任人</label>
   <button class="btn primary" type="submit">重新核对</button></div>
   </form><div id="receipts" aria-live="polite"></div></section>`;
  if ($('#open-plan-table')) $('#open-plan-table').onclick = () => {
    planner = { config: data.config, mode: 'handoff' };
    navigate('planner');
  };
  if (allowed) $('#open-checklist').onclick = () => {
    checklistView = { event: topic, config: data.config };
    render();
  };
  const form = $('#bundle'),
    report = $('#receipts');
  let seq = 0;
  /** 功能名：重算交接材料。适用条件：交接表的主题和预算有效。
   * 子功能：按本次参数取材，核对响应顺序，再按总容量预览附有出处的材料。不适用条件：不因预览成功将任务结案。 */
  const compute = async () => {
    const id = ++seq;
    if (!form.checkValidity() || !form.elements.topic.value.trim()) {
      report.innerHTML = '';
      return;
    }
    const v = form.elements;
    reads = Number(v.reads.value);
    bytes = Number(v.bytes.value);
    signed = v.signed.checked;
    topic = v.topic.value.trim();
    $('#read-number').textContent = reads + ' / 3';
    try {
      const result = await api('bundle', { ...context(), reads, bytes, signed, phrase: topic });
      if (id !== seq || !form.isConnected) return;
      const top = result.nodes[0],
        total = result.receipts.reduce((n, r) => n + r.cost, 0);
      const label = { method: '方法与前提', run: '实际经历', responsible: '责任归属' };
      report.innerHTML = `<div class="handover-result"><span class="tile ${top.state === 'found' ? 'diary' : 'contacts'}">${i(top.state === 'found' ? 'check' : 'warn')}</span>
    <div><h2>${{ blocked: '交接受阻', partial: '部分完成', found: '材料齐备' }[top.state]}</h2>
    <p class="tiny">尝试 ${top.reads} 次读取 · 取出 ${total} 字节正文 · 预留 1 份收尾工作量</p></div></div>
    <div class="flow">${result.nodes
      .filter((n) => label[n.id])
      .map((n, k) => {
        const part = ['library', 'diary', 'contacts'][k],
          receipt = result.receipts.find((x) => x.part === part);
        const state = n.state === 'found' ? n.state : receipt?.status || n.state;
        return `<div class="stage">${tile(part)}<h3>${label[n.id]} <small>${k === 2 && !signed ? '可选' : '必需'}</small></h3>
       ${tag(statuses[state] || '无匹配', state === 'found' ? 'good' : 'amber')}<div class="cluster">${references(n.hits)}</div>
       <small>${receipt ? '正文 ' + receipt.cost + ' 字节' + (receipt.omitted ? ' · 未取 ' + receipt.omitted + ' 条' : '') : '未读取'}</small></div>`;
      })
      .join('')}</div>
    <p class="tiny">材料命中只说明找到了候选。请打开原话核对事项与版本，再决定是否交付。这里没有发送任何消息。</p>
    ${
      top.state === 'blocked' || isPast()
        ? ''
        : `<section class="block"><h3>准备给下一轮的材料</h3><p>按最新版本另行复查已选条目，保留原文、来源和有效时间。此处只在本机预览。</p>
     <form class="packet-form"><label>上下文总上限（含出处，字节）<input type="number" name="capacity" min="0" max="262144" required value="4096"></label>
     <button class="btn" type="submit">复核并预览</button></form><div class="packet-result" aria-live="polite"></div></section>`
    }`;
      const preview = report.querySelector('.packet-form');
      if (preview) {
        let generation = 0;
        const target = report.querySelector('.packet-result');
        preview.oninput = () => {
          generation++;
          target.replaceChildren();
        };
        preview.onsubmit = async (ev) => {
          ev.preventDefault();
          target.replaceChildren();
          const counter = ++generation;
          const picked = result.nodes.flatMap((n) => n.hits);
          try {
            const packet = await api('packet', {
              ...context(),
              reads,
              bytes,
              signed,
              phrase: topic,
              picked,
              capacity: Number(preview.elements.capacity.value),
            });
            if (!preview.isConnected || generation !== counter) return;
            if (packet.status !== 'ready') {
              target.innerHTML = `<p class="caution">${packet.status === 'budget' ? '上限不足，无法连同出处完整装入。' : '必要材料已不可用，请重新核对。'}</p>`;
              return;
            }
            const cards = packet.append
              .trimEnd()
              .split('\n')
              .map((line) => JSON.parse(line));
            target.innerHTML = `${packet.source_state === 'partial' ? `<p class="caution">仅已选材料齐全，未取得 ${packet.unfilled.map((k) => label[k]).join('、')}。</p>` : ''}
        <p class="callout">已复核 ${packet.added.length} 条 · 完整占用 ${packet.bytes_used} 字节 · 实际使用情况未知</p>
        ${cards.map((value) => `<div class="packet-line">${jump(value.id)}<p>${h(value.body)}</p><small>来源 ${h(value.source)} · 第 ${value.revision} 批 · ${pretty(value.occurred)}</small></div>`).join('')}
        <details class="block"><summary>查看结构化原文</summary><pre>${h(packet.append)}</pre></details>`;
          } catch (err) {
            fail(err);
          }
        };
      }
    } catch (e) {
      report.innerHTML = '';
      fail(e);
    }
  };
  form.onsubmit = (e) => {
    e.preventDefault();
    compute();
  };
  form.oninput = () => {
    report.innerHTML = '';
    seq++;
    $('#read-number').textContent = form.elements.reads.value + ' / 3';
  };
  form.onchange = compute;
  compute();
}

// 功能名：选择对话档位。适用条件：当前工作台会话。
// 子功能：按事项试读、显示实际字符数。不适用条件：不改变搜索字节数或授权。
function chatBudget() {
  const events = [...new Set(records.filter(r => r.part === 'diary' && r.kind === 'message' &&
    r.origin === 'stated' && r.role === 'normal' && current(r) && r.readable && r.event).map(r => r.event))];
  const names = { low: '低 · 日常', medium: '中 · 回顾', high: '高 · 深查' };
  return `<section class="paper config chat-budget"><h2>对话记忆</h2>
    <p class="tiny">每次联想的材料上限，包含原话、日期和提示。按需取用，默认低档。仅当前服务会话有效。</p>
    <div class="chat-levels" role="group" aria-label="材料预算">${Object.keys(names).map(key =>
      `<button type="button" data-level="${key}" aria-pressed="${data.chat_level === key}" ${data.paused ? 'disabled' : ''}>
       <b>${names[key]}</b><span>${data.chat_limits[key].toLocaleString('zh-CN')} 字符</span></button>`).join('')}</div>
    ${events.length && !data.paused && !isPast() && on('diary') ?
      `<form id="chat-preview">
      <label>日记事项<select name="event">${events.map(e => `<option>${h(e)}</option>`).join('')}</select></label>
      <label>当前话题<input name="question" maxlength="3200" placeholder="例如：上次是怎么约的？" required></label>
      <button class="btn" type="submit">预览材料</button></form>
      <div id="chat-output" role="status"></div>` :
      '<p class="tiny">回到当前时间，启用日记并记录本人原话后可预览。</p>'}
    </section>`;
}

/** 功能名：管理本次工作台设置。适用条件：宿主已给出部件状态。
 * 子功能：显示停启和材料档位，根据当前选择预览会话原话。不适用条件：不删除停用部件的账本。 */
function plugins() {
  if (data.persona && data.paused) {
    const serial = revision, config = data.config;
    mountPaused(main, (command, input) => api('instance', {command, input, config}),
      () => serial === revision && data.config === config, load);
    return;
  }
  main.innerHTML =
    heading('插件管理', '停用后不再从该部件取材。已知的撤回和反证仍然有效。') +
    chatBudget() +
    `<div class="two-col"><div class="paper config"><h2>长期记忆</h2>${data.plugins
      .map(
        (p) => `<label class="setting">${tile(p.id)}
 <span class="grow"><b>${h(p.label)}</b><small>${p.kinds.map((k) => h(kindLabel(p.id, k))).join('、')}</small></span>
 <input type="checkbox" class="switch" aria-label="${h(p.label)}" data-enable="${p.id}" ${p.enabled ? 'checked' : ''} ${data.paused ? 'disabled' : ''}></label>`,
      )
      .join('')}
 <p class="tiny">开关仅作用于当前工作台会话。停用不会删除账本，也不会把权限交给其他使用者。</p>
 </div><section class="paper config"><h2>${i('lock')}工作台状态</h2><p>${data.paused ? '已暂停。当前页面不读取、不写入，也不会追补。' : '当前允许本人查看与记录。'}</p>
 ${btn('pause', data.paused ? '恢复记忆' : '暂停记忆', data.paused ? 'refresh' : 'lock', data.paused ? 'primary' : '')}
 <hr><p class="tiny">${data.demo ? '当前是内存示例，关闭本机服务后清空。' : '数据写入本地资料库，停用插件后原始资料仍保存在磁盘。'}本机单用户模式，不向他人发送内容。</p></section></div>`;
  const form = $('#chat-preview');
  const output = $('#chat-output');
  let serial = 0;
  for (const button of main.querySelectorAll('[data-level]')) {
    button.onclick = async () => {
      const level = button.dataset.level;
      if (level === data.chat_level) return;
      const buttons = main.querySelectorAll('[data-level]');
      buttons.forEach(b => b.disabled = true);
      ++serial;
      if (output) output.textContent = '';
      try {
        const r = await api('configure', { enabled:data.plugins.filter(p=>p.enabled).map(p=>p.id),
          paused:data.paused, chat_level:level });
        if (!button.isConnected) { await load(); return; }
        data.config = r.config;
        data.chat_level = r.chat_level;
        buttons.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.level === r.chat_level)));
        notice(r.refresh || '材料上限已设为 ' + r.chat_limits[r.chat_level].toLocaleString('zh-CN') + ' 字符');
      } catch (error) { fail(error); await load(); }
      finally { buttons.forEach(b => b.disabled = false); }
    };
  }
  if (!form) return;
  form.oninput = () => { ++serial; output.textContent = ''; };
  form.onsubmit = async event => {
    event.preventDefault();
    const request = ++serial;
    output.textContent = '正在核对日记原话…';
    try {
      const result = await api('chat_preview', {head:data.head, event:form.elements.event.value,
        question:form.elements.question.value.trim()});
      if (!form.isConnected || request !== serial) return;
      output.textContent = `已用 ${result.used} / ${result.limit} 字符 · ${result.sources.length} 条原话`;
      if (result.omitted_format) output.textContent += ' · 有 ' + result.omitted_format + ' 条长文或含保留标记的日记未参与预览';
      const body = document.createElement('pre');
      body.textContent = result.prompt || (result.status === 'budget' ? '原件超过上限，可提高档位。' : '没有适合带入的原话。');
      output.append(body);
    } catch (error) {
      if (request === serial) output.textContent = error.message;
    }
  };
}

/** 功能名：定位到人物经历。适用条件：已选起点或相关原件。子功能：带入当前配置、来源和查看方式。不适用条件：不自动确认参与关系。 */
function openLife(start, source, inference = false, annotate = false) {
  life = { scope: data.config, start, source, inference, annotate };
  navigate('life');
}
/** 功能名：定位到人物关系。适用条件：已选人物或关联事项。子功能：用当前配置建立双向浏览起点。不适用条件：不把关联当成双方互认。 */
function openNetwork(start, matter) {
  network = { scope: data.config, start, matter, direction: 'both' };
  navigate('network');
}
// Validity can change even if the journal head is unchanged. Recheck the host
// clock at the nearest visible boundary, never the browser's time zone. Keep
// open forms in place, then refresh the graph when the dialog closes.
// 功能名：到达日期、紧急或有效期边界时刷新。
// 适用条件：页面展示最新视图，没有提交中的表单。
// 子功能：选择最近边界并核对宿主时间，表单关闭后再复查。
// 不适用条件：不轮询历史视图，不主动关闭未保存的输入。
function watchDates(next) {
  if (isPast()) return;
  let boundary = Date.parse(data.at + 'T00:00:00+08:00') + 86400000;
  if (next) boundary = Math.min(boundary, Date.parse(next));
  const now = Date.parse(data.valid_at);
  for (const r of records) {
    if (!['live', 'conditional', 'overridden'].includes(r.state)) continue;
    const end = Date.parse(r.until);
    if (end > now) boundary = Math.min(boundary, end);
    // An edition expires at its endpoint. A promise only becomes late after it.
    const due = Date.parse(r.due);
    if (r.kind === 'promise' && due >= now) boundary = Math.min(boundary, due + 1);
  }
  const teardown = unmount;
  let timer,
    checking = false,
    pending = false,
    active = true;
  /** 功能名：核对下一次时间边界。适用条件：页面仍活动且未打开编辑面板。
   * 子功能：合并并发请求，向服务端对时，到期后重新读取。不适用条件：不在后台替用户提交表单。 */
  async function recheck() {
    if (!active) return;
    if (document.hidden || document.querySelector('dialog[open]')) return;
    // A resume can cross a deadline while the previous clock reply is in flight.
    if (checking) {
      pending = true;
      return;
    }
    checking = true;
    try {
      const clock = await api('clock');
      if (!active) return;
      if (document.querySelector('dialog[open]')) return;
      const remaining = boundary - Date.parse(clock.now);
      if (remaining <= 0) await load();
      else schedule(Math.max(100, remaining + 20));
    } catch (e) {
      if (active) fail(e);
    } finally {
      checking = false;
      if (pending && active) {
        pending = false;
        void recheck();
      }
    }
  }
  /** 功能名：恢复页面对时。适用条件：页面重新可见或面板已关闭。子功能：在前台触发一次边界核对。不适用条件：不在隐藏时轮询。 */
  function resume() {
    if (!document.hidden) recheck();
  }
  /** 功能名：预约一次对时。适用条件：已估算下一次等待时长。
   * 子功能：取消旧计时器，到时重核服务端时间。不适用条件：不以本地计时器认定到期。 */
  function schedule(wait) {
    clearTimeout(timer);
    timer = setTimeout(() => {
      timer = null;
      recheck();
    }, wait);
  }
  schedule(Math.max(0, boundary - now - (performance.now() - snapshotTime) + 30));
  document.addEventListener('visibilitychange', resume);
  document.addEventListener('close', resume, true);
  unmount = () => {
    active = false;
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', resume);
    document.removeEventListener('close', resume, true);
    teardown();
  };
}
// Both contact views share one request scope, including the view's date,
// config and head. Late imports may not paint another page.
/** 功能名：打开人物专页。适用条件：已选择经历或关系页面。
 * 子功能：装入对应脚本，复查导航序号后传入本次条件和操作接口。不适用条件：离开后不接管主区。 */
async function mountContacts(view, serial) {
  const query = context();
  const personal = view === 'life';
  const title = views[view];
  main.innerHTML = '<p class="muted">正在打开' + title + '…</p>';
  try {
    const mount = personal
      ? (await import('./life.js')).mountLife
      : (await import('./network.js')).mountNetwork;
    if (serial !== revision || page !== view) return;
    unmount = mount({
      main,
      data,
      byId,
      heading,
      tag,
      jump,
      btn,
      dates,
      timeChoice,
      panel,
      panelHead,
      showPanel,
      dismiss,
      notice,
      fail,
      caption,
      kindLabel,
      selection: personal ? life : network,
      past: isPast(),
      reload: load,
      read: (input) => api('contact_read', { ...query, input }),
      original: (id) => api('detail', { ...query, id }),
      ask: (input) => api('work', { ...query, input }),
      example: () =>
        api(personal ? 'life_example' : 'contact_example', {
          head: query.head,
          token: crypto.randomUUID(),
        }),
      ...(personal
        ? {
            openNetwork,
            detail: (id, guard) => detail(id, false, guard),
            clock: () => api('clock'),
          }
        : { openLife }),
    });
  } catch {
    if (serial === revision) main.innerHTML = empty('无法打开' + title, '请刷新本机页面后重试。');
  }
}
// 功能名：等待本次导航选中的页面。
// 适用条件：旧页面已卸载，当前快照和导航状态可用。
// 子功能：只在需要时装入页面，成功或失败都先核对本次显示序号，再决定是否更新主区。
// 不适用条件：已暂停、只显示历史提示或尚未展开核对单时不启动对应页面。
function waitingForView() {
  if (data.paused ||
      (page === 'handover' && !(data.checklist && !isPast() && checklistView)) ||
      (isPast() && ['planner', 'working', 'episodes', 'events'].includes(page))) return false;
  const pending = prepareView(page);
  if (!pending) return false;
  const serial = revision, target = page;
  /** 功能名：核对导航。适用条件：页面装入已结束。子功能：比对序号和目标。不适用条件：旧任务不能更新当前页。 */
  const active = () => serial === revision && target === page;
  main.innerHTML = '<p role="status">正在载入页面…</p>';
  pending.then(() => {
    if (active()) renderMain();
  }, () => {
    if (active()) main.innerHTML = empty('无法载入页面', '请刷新本机页面后重试，其他页面仍可从侧栏打开。');
  });
  return true;
}
// 功能名：切换当前页面并挂接时间检查。
// 适用条件：已持有当前配置的工作台快照。
// 子功能：卸载旧视图，工作记忆、经历核对、计划日历与核对单在有效期边界重读。
// 不适用条件：不在后台刷新时提交草稿。
function render() {
  revision++;
  stopApprovals?.();
  unmount();
  unmount = () => {};
  renderRail();
  main.className = page === 'map' ? 'map-main' : '';
  document.title = pageName() + ' · 灵枢 ' + data.release + ' 本机版';
  if (!waitingForView()) renderMain();
}

// 功能名：在其他窗口恢复记忆后还原入口。
// 适用条件：单人格工作台当前处于暂停状态。
// 子功能：只在页面可见时查询暂停开关，恢复后再重新读取当前授权下的数据。
// 不适用条件：不查询待办与原件，不自动恢复记忆或批准申请。
function watchResume(serial) {
  let timer, reading, stopped = false;
  /** 功能名：核对一次暂停开关。适用条件：本页仍然停在暂停状态。
   * 子功能：恢复后重新读取工作台，切页或断开网络时忽略旧回复。不适用条件：不代替持有人操作。 */
  async function check() {
    clearTimeout(timer);
    if (stopped || serial !== revision || document.hidden || reading) return;
    reading = new AbortController();
    const deadline = setTimeout(() => reading.abort(), 8000);
    try {
      const result = await api('pause_status', {}, reading.signal);
      if (!stopped && serial === revision && !document.hidden && result.paused === false) {
        await load();
      }
    } catch {
      // 状态无法核实时保持暂停，稍后只重查开关。
    } finally {
      clearTimeout(deadline);
      reading = null;
      if (!stopped && serial === revision && !document.hidden) timer = setTimeout(check, 2000);
    }
  }
  timer = setTimeout(check, 2000);
  document.addEventListener('visibilitychange', check);
  return () => {
    stopped = true;
    reading?.abort();
    clearTimeout(timer);
    document.removeEventListener('visibilitychange', check);
  };
}

// 功能名：挂载当前页面主区。
// 适用条件：当前页面已准备好，或只需要显示状态提示。
// 子功能：按快照装入页面，同步本次批准的卡号、计划和待批状态，登记卸载和到期检查。
// 不适用条件：不重画导航栏，保留用户在等待期间输入的搜索词。
function renderMain() {
  main.innerHTML = '';
  if (data.persona && !data.paused && !isPast()) {
    const serial = revision;
    stopApprovals = watchApprovals({main, page, api, load, fail, notice, context, approvedCards, approvedPlans,
      planFor: id => data.planner && byId.has(id) && current(byId.get(id)) ? byId.get(id) : null,
      active: () => serial === revision});
    if (page === 'inbox') return;
  }
  if (data.persona && data.paused) stopApprovals = watchResume(revision);
  if (data.paused || page === 'plugin') plugins();
  else if (data.persona && (Object.hasOwn(personaPages, page) || (page === 'contacts' && !contactNotes)) && !isPast()) {
    const serial = revision;
    const person=page==='contacts'?chosenContact:null;
    chosenContact=null;
    mountPersona({main, page, api, notice, load, person, active: () => serial === revision}).catch(error => {
      if (serial === revision) fail(error);
    });
  }
  else if (page === 'heat') {
    if (isPast()) {
      main.innerHTML = empty('搜索历史只在今天查看', '回看时不记录、不显示也不使用当前热度。', btn('today','回到今天','undo'));
    } else if (!data.heat?.available) {
      main.innerHTML = empty('暂时无法核对使用记录','历史保留原样。你仍可使用基础搜索。', btn('view','回到搜索','search','','search'));
    } else {
      const serial = revision, scope = { ...context(), config:data.config };
      mountHeat({
        main, heading, state:usageView, caption, notice, demo:data.demo, redraw:render,
        impacts, omit:id=>api('omit',{...scope,ids:[id]}),
        active:()=>revision===serial && page==='heat' && data.config===scope.config,
        request:input=>api('heat',{...scope,input}),
        sync:({available,enabled,persistent,epoch})=>{ data.heat={available,enabled,persistent,epoch}; },
        reset:()=>{ phrase=''; filters={}; directory={}; recallResult=null; searchIntent=null; useHeat=true; },
        replay:q=>{
          ({filters,phrase,mode,order}=q);
          recallLimits={limit:q.limit,bytes:q.bytes};
          history=false;
          directory={open:!window.matchMedia('(max-width: 800px)').matches};
          searchIntent=data.heat.enabled ? crypto.randomUUID() : null;
          navigate('search');
        },
      }).catch(error=>{
        if (revision!==serial) return;
        main.innerHTML=empty('暂时无法查看搜索记录',error.message,btn('reload','重新核对','refresh'));
        fail(error);
      });
    }
  } else if (page === 'events') {
    if (isPast()) {
      main.innerHTML = empty('事件关系使用当前原件', '退出历史回看后再核对安排。', btn('today', '回到今天', 'undo'));
    } else {
      const serial = revision, scope = { ...context(), config: data.config };
      mountView('events', {
        main, heading, jump, notice, fail, load, empty, records, caption, state: eventView,
        phase: data.event_example, redraw: render,
        active: () => revision === serial && page === 'events' && scope.config === data.config,
        request: input => api('work', { ...scope, input }),
        example: (phase, token) => api('event_example', { config: scope.config, head: scope.head, token, phase }),
      }).catch(error => {
        if (revision !== serial) return;
        main.innerHTML = empty('未能读取事件关系', error.message, btn('reload', '重新核对', 'refresh'));
        fail(error);
      });
    }
  } else if (page === 'episodes') {
    if (isPast()) {
      main.innerHTML = empty('经历核对使用当前原件', '退出历史回看后再核对归属与结果。', btn('today', '回到今天', 'undo'));
    } else {
      const serial = revision, scope = { ...context(), config: data.config };
      mountView('episodes', {
        main, heading, panel, panelHead, showPanel, dismiss, notice, fail, load, jump, caption, empty,
        state: episodeView, example: data.episode_example, redraw: render, watch: watchDates,
        active: () => revision === serial && page === 'episodes' && scope.config === data.config,
        request: input => api('work', { ...scope, input }),
        practice: token => api('episode_example', { config: scope.config, head: scope.head, token }),
        work: data.working ? event => {
          if (!episodeView.fromWork || working.event !== event) working = { event };
          navigate('working');
        } : null,
      }).catch(error => {
        if (revision !== serial) return;
        main.innerHTML = empty('未能核对经历', error.message, btn('reload', '重新核对', 'refresh'));
        fail(error);
      });
    }
  } else if (page === 'working') {
    if (isPast()) {
      main.innerHTML = empty('工作记忆只看当前任务', '退出历史回看后再接着做。', btn('today', '回到今天', 'undo'));
    } else {
      const serial = revision, scope = { ...context(), config: data.config };
      mountView('working', {
        main, heading, panel, panelHead, showPanel, dismiss, notice, fail, load, jump, caption, empty,
        state: working, demo: data.demo, example: data.planner_example,
        cancelTask: data.persona ? input=>api('instance',{config:scope.config,command:'task',input}) : null,
        episode: data.episodes ? (event, id) => {
          episodeView = { event, id, fromWork: true };
          navigate('episodes');
        } : null,
        active: () => revision === serial && page === 'working' && scope.config === data.config,
        request: input => api('work', { ...scope, input }),
        practice: token => api('planner_example', { config: scope.config, head: scope.head, token }),
        redraw: render, watch: watchDates,
        handoff: event => { topic = event; checklistView = null; navigate('handover'); },
        calendar: event => { planner = {config: data.config, mode: 'tree', event}; navigate('planner'); },
      }).catch(error => {
        if (revision !== serial) return;
        main.innerHTML = empty('未能恢复工作位置', error.message, btn('reload', '重新核对', 'refresh'));
        fail(error);
      });
    }
  } else if (page === 'planner') {
    if (isPast()) {
      main.innerHTML = empty('日程按当前情况安排', '请先退出历史回看，再查看或调整日程。', btn('today', '回到今天', 'undo'));
    } else {
      const serial = revision, scope = { ...context(), config: data.config };
      mountView('planner', {
        main, heading, panel, panelHead, showPanel, dismiss, notice, fail, load, jump,
        state: planner, demo: data.planner_example, watch: watchDates, working: data.working,
        active: () => revision === serial && page === 'planner' && scope.config === data.config,
        request: input => api('work', { ...scope, input }),
        example: token => api('planner_example', { config:scope.config, head:scope.head, token }),
        handoff: event => { topic=event; checklistView=null; navigate('handover'); },
      }).catch(error => {
        if (revision !== serial) return;
        main.innerHTML = empty('日程未能载入', error.message, btn('reload','重新核对','refresh'));
        fail(error);
      });
    }
  } else if (page === 'notebook') {
    const c = notebookContext();
    mountView('notebook', c).catch(e => { if (c.active()) fail(e); });
  } else if (page === 'atlas') {
    unmount = mountView('atlas', {
      main,
      data,
      records: records.filter(current),
      selection: atlas,
      past: isPast(),
      dates,
      timeChoice,
      caption,
      kindLabel,
      btn,
      empty,
      heading,
    });
  } else if (page === 'home') home();
  else if ((page === 'life' && data.life) || (page === 'network' && data.network)) {
    mountContacts(page, revision);
  } else if (page === 'evolution') {
    const snapshot = { config: data.config, ...context() };
    unmount = mountView('evolution', {
      main,
      origins,
      data,
      records,
      byId,
      heading,
      empty,
      tag,
      jump,
      batchLabel,
      caption,
      btn,
      notice: (text) => {
        if (!panel.open && !data.paused && snapshot.config === data.config) notice(text);
      },
      on,
      isPast,
      fail,
      selection: evolution,
      request: (input) => api('work', { ...snapshot, input }),
      detail: (id) => api('detail', { ...snapshot, id }),
      reload: load,
      navigate,
    });
  } else if (page === 'skills') skills();
  else if (page === 'handover') handover();
  else if (page === 'map') {
    unmount = mountView('map', {
      main,
      partName,
      byId,
      caption,
      past: isPast(),
      records: records.filter((r) => r.state === 'live'),
      focus,
      mapAll,
      setFocus: (k) => {
        focus = k;
      },
      setAll: (v) => {
        mapAll = v;
      },
      empty,
      btn,
      mini,
      heading,
      fail,
      omit: (ids) => api('omit', { ...context(), ids }),
    });
  } else list(revision).catch(fail);
  if (!data.paused && (['atlas', 'map', 'home', 'contacts', 'all', 'search'].includes(page)
      || (page === 'handover' && checklistView))) watchDates();
}

// 功能名：切换部件或暂停工作台。
// 适用条件：本人确认新配置。
// 子功能：清除原有工作位置、经历、日程、人物、检索和笔记的选择状态，再读取新范围。
// 不适用条件：不移除磁盘记录。
async function configure(enabled, paused) {
  const r = await api('configure', { paused, enabled });
  data.config = r.config;
  atlas = {};
  filters = {};
  directory = {};
  recallResult = null;
  network = {};
  life = {};
  planner = {};
  working = {};
  episodeView = {};
  notebook = {};
  dismiss();
  if (paused) {
    records = [];
    clearIndex();
    evolution = {};
    phrase = '';
    topic = '';
    focus = '';
    at = '';
    asKnown = '';
  }
  await load();
  if (r.refresh) notice(r.refresh);
}
/** 功能名：已保存后重读工作台。适用条件：普通修改、保护或核对已明确成功。
 * 子功能：刷新成功才显示短提示，读失败在原页留一份回执和只读入口。不适用条件：不处理未确认的写入。 */
async function readAfterSave(receipt) {
  const saved = detailSerial;
  if (!await load(false, false, receipt) || saved !== detailSerial || panel.open) return false;
  notice(receipt);
  return true;
}
/** 功能名：送交工作台修改。适用条件：用户确认变更且有账本版本。
 * 子功能：锁定原面板等回执，回到当日重读，再提示提交状态。不适用条件：不覆盖新开的面板，不在失败后自行重试。 */
async function save(change, token = crypto.randomUUID(), filing = undefined, autoFile = false) {
  const owner = panel.querySelector('.panel-body');
  const result = await whileSaving(panel, owner, () =>
    api('write', { expected: data.head, token, change, filing, ...(autoFile ? {auto_file:true} : {}) }),
  );
  if (!result || !panel.open || !panel.contains(owner)) return null;
  dismiss();
  at = '';
  asKnown = '';
  if (page !== 'search' || !activeFilters(filters)) {
    phrase = '';
    if (page === 'search') page = 'all';
  }
  const updated = await readAfterSave(
    result.duplicate
      ? '该次修改已记录，无需重复提交'
      : data.demo
        ? '示例已更新 · 仅在本次运行中保留'
        : '已保存到本地资料库',
  );
  return updated ? result : null;
}
/** 功能名：切换原件的一项保护。适用条件：持有人查看当前真实版本。
 * 子功能：核对版本、申请的确切动作和确认前后状态。不适用条件：不由模型自动确认或改变权限。 */
async function markOriginal(id,field) {
  const policy = currentInfo(byId.get(id)).protection;
  if (!policy || data.paused || !panel.open || isPast()) return;
  const change={operation:'protect_local',target:id,field,value:!policy[field]};
  const config=data.config, seq=detailSerial;
  const seen=await api('instance',{config,command:'organize',input:{change}});
  if (!panel.open || seq!==detailSerial || seen.status!=='preview' || !window.confirm(seen.impact.join('\n'))) return;
  const saved=await api('instance',{config,command:'organize',input:{change,review:seen.review,confirmed:true}});
  if (saved.status==='saved') {
    dismiss();
    await readAfterSave('保护状态已更新。');
  }
}

// 功能名：由本人核对已保存的原件。适用条件：工作台选中仍有效的直接记录。
// 子功能：只展示原文、事项和影响，明确确认后保存新版本。不适用条件：不委托助手，也不更改文字、独立复核或任务状态。
async function verifyLocal(id) {
  if (data.upgrade_required) return notice(errors.markdown_upgrade_required);
  if (!data.persona || data.paused || isPast()) return notice('当前状态不能核对原件，请刷新后重试。');
  if (!panel.open) showPanel(panelHead('核对原件')+'<p>正在核对当前版本…</p>');
  const seq = ++detailSerial, current = revision, config = data.config;
  const change = {operation:'verify_local', target:id, reason:'持有人核对原件'};
  /** 功能名：说明本机核对停在哪一步。适用条件：原件或关联材料有变化。
   * 子功能：明确未写并给出重读入口。不适用条件：结果不确定时不擅称失败。 */
  const stopped = error => {
    if (seq !== detailSerial || !panel.open) return;
    const reason = {
      stale_snapshot:'原件或关联内容有了新版本，请重新打开核对。',
      stale_target:'原件可能已变更、归档或标为争议。请查看最新原件和相关记录。',
      cannot_overwrite:'原件已设为不可覆盖，请先查看最新保护状态。',
      protection_unknown:'保护状态暂时不明，请重新打开原件核对。',
      protected:'这条记录存在争议或需要单独处理，请先核对原件和反证。',
      dependency_unknown:'有相关资料暂时无法查看，请检查来源或已停用的功能。',
      scope:'当前范围无法核对这条原件，请查看来源和所属事项。',
    }[error.code];
    if (!reason) return fail(error);
    showPanel(panelHead('尚未完成核对') + `<div class="panel-body"><p role="alert">${h(reason)}本次未保存。</p>
      <button type="button" class="btn primary" data-action="reload">重新加载记录</button></div>`);
  };
  const seen = await api('instance',{config, command:'organize', input:{change}}).catch(stopped);
  if (!seen) return;
  if (seq !== detailSerial || revision !== current || !panel.open || seen.status !== 'preview') return;
  const [title, body, ...impact] = seen.impact;
  showPanel(panelHead('核对原件') + `<form class="panel-body" id="write">
    <div class="inputs-scroll" id="evidence">
      <h2>${h(title)}</h2><p class="raw-message">${h(body)}</p>
      ${impact.map(line=>`<p>${h(line)}</p>`).join('')}
      <p>确认后只更新核对状态，保留原文和历史。不会替代独立复核或任务验收。发现错误请先取消，再选「更正」。</p>
      <label class="check"><input type="checkbox" name="verified" required>我已核对这条内容和依据，确认无误</label>
    </div><div class="save-bar"><div class="actions">
      <button type="button" class="btn" data-action="dismiss">取消</button>
      <button class="btn primary" id="save" type="submit">确认核对并保存新版本</button>
    </div></div></form>`, true);
  const form=panel.querySelector('#write');
  form.onsubmit=async event=>{
    event.preventDefault();
    if (!form.elements.verified.checked) return;
    try {
      const saved=await whileSaving(panel,form,()=>api('instance',{
        config, command:'organize', input:{change,review:seen.review,confirmed:true},
      }));
      if (saved?.status !== 'saved' || !form.isConnected) return;
      dismiss();
      await readAfterSave('已核对并保存新版本。原件仍可在历史中查阅。');
    } catch(error) { if(form.isConnected) stopped(error); }
  };
}

// 功能名：把工作台按钮交给对应页面。
// 适用条件：点击带本机动作的按钮。
// 子功能：按原件打开复盘、经历与任务，按需加载阅读与编辑工具。登记试验只预填当前事项，写入后按回执回到登记页。
// 不适用条件：不能从过期或归档条目发起排期。
async function action(a, id, continuation) {
  if (a === 'menu') {
    menu(!document.body.classList.contains('menu-open'));
    return;
  }
  if (a === 'share-original' && data.persona && !data.paused && !isPast()) {
    const config=data.config;
    return openShare((action,extra)=>api('instance',{config,command:'personas',input:{action,...extra}}),id);
  }
  if (a === 'back' && trail.length > 1) return detail(trail.at(-2), true);
  if (a === 'dismiss') {
    dismiss();
    return;
  }
  if (a==='clear-scopes') {
    workFilter=rangeFilter='';
    return render();
  }
  if (a === 'reload') {
    dismiss();
    return load(false, false, main.querySelector('[data-saved-receipt]')?.textContent);
  }
  if (!data) return;
  if (a === 'experience' && data.experience && !isPast()) {
    menu(false);
    const events = [...new Set(records.filter(r => listed(r)).map(r => r.event))];
    if (!events.length) return notice('请先记一笔，再从原件复盘。');
    const config = data.config, opened = revision;
    const { openExperience } = await import('./experience.js');
    if (revision !== opened || !data || data.config !== config || document.querySelector('dialog[open]')) return;
    return openExperience({
      events, demo: data.demo, call: (op, params, event) => api(op, {config, event, params}),
      finish: changed => { if (changed) load(); },
    });
  }
  if (a === 'self-view' && data.self_view && !isPast()) {
    menu(false);
    const events = [...new Set(records.filter(r=>listed(r)).map(r=>r.event))];
    if (!events.length && !data.persona) return notice('请先记一笔，选定六问所属的事项。');
    const start = [episodeView.event, selfEvent, working.event].find(k=>events.includes(k));
    const config = data.config, opened = revision;
    const { openSelf } = await import('./self-view.js');
    if (revision!==opened || !data || data.config!==config || document.querySelector('dialog[open]')) return;
    return openSelf({
      events:data.persona && !on('library') ? [] : events, start, demo:data.demo, persona:!!data.persona,
      call: (op,params,event)=>data.persona && !event ?
        api('instance',{config,command:'six',input:{action:op,params}}) : api(op,{config,event,params}),
      finish: (event,changed)=>{ selfEvent=event; if (changed) load(); },
      create: (guide,event)=>{
        if (guide[4]==='network' && !data.network || guide[4]==='episodes' && !data.episodes)
          return notice('请先在部件设置中启用联系人和日记。');
        if (guide[4]==='episodes') episodeView={event};
        navigate(guide[4]);
      },
    });
  }
  if (a === 'approved-person' && data.persona && data.network && !data.paused && !isPast()) {
    if(id.startsWith('auto.')){chosenContact=id;return navigate('contacts');}
    network = { scope: data.config, start:id, direction:'both', requireStart:true };
    return navigate('network');
  }
  if (a === 'resume') return openBook({session:id});
  if (a === 'event-item' && data.events && !isPast() && byId.get(id)?.readable && current(byId.get(id))) {
    const selected = byId.get(id);
    eventView = { event: selected.event, anchor: id };
    return navigate('events');
  }
  if (a === 'episode-item' && data.episodes && !isPast() && byId.get(id)?.kind === 'trial' && current(byId.get(id))) {
    episodeView = { event: byId.get(id).event, source: id };
    return navigate('episodes');
  }
  if (a === 'work-item' && data.working && !isPast() && byId.get(id)?.kind === 'goal' && current(byId.get(id))) {
    working = { event: byId.get(id).event, target: id };
    return navigate('working');
  }
  if (a === 'view') {
    if (id === 'working') working = {};
    if (id === 'episodes') episodeView = {};
    if (id === 'notebook') notebook = {};
    if (id === 'search') {
      phrase = '';
      filters = {};
      directory = {};
      order = 'all';
      history = false;
    }
    return navigate(id);
  }
  if (a === 'plan-item' && data.planner && !isPast() && byId.has(id) && current(byId.get(id))) {
    planner = { config: data.config, edit: id };
    return navigate('planner');
  }
  if (a === 'locate') {
    const row = byId.get(id);
    if (!row || !current(row)) return;
    atlas = { days: atlas.days, key: row.event, locate: id };
    return navigate('atlas');
  }
  if (a === 'focus') {
    focus = id;
    mapAll = false;
    return navigate('map');
  }
  if (a === 'group') {
    grouped = id === 'event';
    home();
    return;
  }
  if (a === 'review-detail') return detail(id, false, () => true, null, true);
  if (a === 'detail') return detail(id);
  if (a === 'followup') {
    const skill = data.followups.skills.find((item) => item.id === id);
    if (skill) evolution = { tab: 4, asset: id, method: skill.name, version: skill.version };
    else {
      const entry = data.followups.entries.find((item) => item.id === id);
      if (!entry || !byId.has(id)) return;
      evolution = { tab: entry.status === 'alternative' ? 3 : 1, event: byId.get(id).event, id };
    }
    return navigate('evolution');
  }
  if (a === 'evolve' || a === 'prefer' || a === 'change-review') {
    const r = byId.get(id);
    evolution = { tab: a === 'prefer' ? 5 : a === 'change-review' ? 0 : 1, event: r?.event, id };
    return navigate('evolution');
  }
  if (a === 'reading') {
    const seq = ++detailSerial, version = revision;
    const reader = await panelTool(
      import('./reading.js'),
      '阅读计划',
      () => seq === detailSerial && version === revision,
    );
    if (!reader) return;
    return reader.openReading({
      panel,
      showPanel,
      panelHead,
      mini,
      start: id || focus,
      back: !!id,
      records,
      review: (q) => api('reading', { ...readContext(), ...q }),
      fail,
    });
  }
  if (a === 'order') {
    order = id;
    render();
    return;
  }
  if (a === 'match') {
    mode = id;
    render();
    return;
  }
  if (a === 'asset') {
    const skill = data.skills[activeSkill];
    evolution = { tab: 4, method: skill.name, version: skill.version };
    return navigate('evolution');
  }
  if (a === 'skill') {
    activeSkill = Number(id);
    skills();
    return;
  }
  if (a === 'day-impact') {
    showPanel(
      panelHead('拿掉这一天会怎样') +
        `<div class="panel-body"><p>${pretty(data.at)} · 同时拿掉 ${data.day.keys.length} 条当前有效记录。包括已归档但仍在提供依据的记录。仅作试算。</p>${impacts(data.day.impact)}</div>`,
    );
    return;
  }
  if (a === 'today') {
    at = '';
    asKnown = '';
    return load();
  }
  if (['prev', 'next'].includes(a)) {
    const d = new Date(data.at + 'T00:00:00Z');
    d.setUTCDate(d.getUTCDate() + (a === 'prev' ? -1 : 1));
    const target = d.toISOString().slice(0, 10);
    if (target < '1900-01-01' || target > today()) return;
    at = target;
    if (asKnown) asKnown = at;
    return load();
  }
  if (a === 'pause') {
    await configure(
      data.plugins.filter((p) => p.enabled).map((p) => p.id),
      !data.paused,
    );
    return;
  }
  if (['withdraw', 'archive', 'restore', 'close'].includes(a)) {
    if (await confirmAction(a, byId.get(id))) await save({ op: a, target: id });
    return;
  }
  if (a === 'guard-protected' || a === 'guard-immutable') return markOriginal(id,a.slice(6));
  if (a === 'verify-local') return verifyLocal(id);
  if (['correct', 'change', 'override', 'new', 'challenge', 'trial', 'probe', 'outcome'].includes(a)) {
    if (data.upgrade_required) return notice(errors.markdown_upgrade_required);
    const episodeTrial = a === 'trial' && page === 'episodes';
    if (episodeTrial && (!data.episodes || data.paused || isPast())) return;
    const application = a === 'outcome' ? checkedFields : null;
    if (a === 'outcome' && !application) return;
    const currentRevision = revision,
      seq = ++detailSerial,
      skill = data.skills[activeSkill];
    const editor = await panelTool(
      import('./forms.js'),
      '编辑表单',
      () => seq === detailSerial && currentRevision === revision,
    );
    if (!editor) return;
    const prior = id ? await api('detail', { ...readContext(), id }) : null;
    const { now } = await api('clock');
    if (
      currentRevision !== revision ||
      seq !== detailSerial ||
      (application && application !== checkedFields) ||
      data.skills[activeSkill] !== skill
    )
      return;
    if (now.slice(0, 10) !== today()) {
      await load();
      notice('已跨过午夜，日期已刷新，请核对后重新打开。');
      return;
    }
    editor.mountForm({
      panel,
      showPanel,
      panelHead,
      data: { ...data, now },
      prior,
      application,
      op: a === 'probe' || application ? 'trial' : a,
      selectedMethod: episodeTrial ? null : skill,
      initialEvent: episodeTrial ? episodeView.event : undefined,
      probe: a === 'probe',
      records,
      kindLabel,
      origins,
      marks,
      api,
      save: episodeTrial || continuation ? async (change, token, filing, autoFile) => {
        const result = await save(change, token, filing, autoFile);
        if (!result) return null;
        if (episodeTrial) {
          if (page === 'episodes' && data.episodes && !isPast() && data.head === result.digest) {
            const event = change.note.event, same = event === episodeView.event;
            episodeView = { event, created: change.note.id,
              ...(same ? { id: episodeView.id, fromWork: episodeView.fromWork } : {}) };
            navigate('episodes');
          }
        } else if (filing?.session?.id === continuation.id) {
          openBook({session:continuation.id,tab:'log'});
          await detail(change.note.id);
        }
        return result;
      } : save,
      fail,
      notice,
      propose: (event, prefill) => {
        evolution = { tab: 0, event, prefill };
        navigate('evolution');
      },
      defaultPart: activePart()?.id || 'diary',
      continuation,
    });
  }
}
document.addEventListener('click', (ev) => {
  const target = ev.target.closest('[data-action]');
  if (!target || target.disabled) return;
  action(target.dataset.action, target.dataset.id || '').catch(fail);
});
document.addEventListener('change', (ev) => {
  const el = ev.target;
  if (el.id === 'at' && el.value) {
    at = el.value;
    if (asKnown) asKnown = at;
    load();
  }
  if (el.id === 'as-known') {
    asKnown = el.checked ? data.at : '';
    load();
  }
  if (el.id === 'area-filter') {
    rangeFilter=el.value;
    return render();
  }
  if (el.id === 'work-filter') {
    workFilter = el.value;
    return render();
  }
  if (el.id === 'history') {
    history = el.checked;
    render();
  }
  if (el.dataset.enable) {
    const names = [...document.querySelectorAll('[data-enable]:checked')].map(
      (x) => x.dataset.enable,
    );
    configure(names, false).catch((e) => {
      fail(e);
      load();
    });
  }
});
document.addEventListener('keydown', (ev) => {
  if ($('#desk-more').open || $('#desk-settings').open) return;
  if (ev.key === 'Escape' && document.body.classList.contains('menu-open')) {
    menu(false);
    return;
  }
  if (
    ev.key === '/' &&
    !document.body.classList.contains('menu-open') &&
    !panel.open && !document.querySelector('dialog.sq[open]') &&
    !ev.target.closest('input,textarea,select') &&
    $('#find input')
  ) {
    ev.preventDefault();
    $('#find input').focus();
  }
});
panel.addEventListener('close', () => {
  if (!panel.open) panel.replaceChildren();
});
panel.addEventListener('cancel', (event) => {
  if (event.defaultPrevented) return;
  trail = [];
  detailSerial++;
});
window.addEventListener('pageshow', (e) => {
  if (e.persisted) {
    dismiss();
    load();
  }
});
load(!location.hash);
