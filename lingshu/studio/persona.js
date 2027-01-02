import { esc as h, icon } from './icons.js';
import { mountMatters } from './matters.js';
import { mountTasks, states as taskStates } from './tasks.js';
import { mountPeople } from './people.js';
import { watchSources } from './conflicts.js';
import { mountDirectory, backupChoices, monitorBackup } from './directory.js';
import { mountProfile, profileHint } from './profile.js';
import { personCodes, personLabel } from './person-labels.js';

export const personaPages = {
  persona: ['首页', 'home'], directory: ['人格管理', 'contacts'], profile: ['当前人格', 'heart'], tasks: ['任务', 'target'], matters: ['事项', 'atlas'], inbox: ['待我批准', 'check'], identities: ['工作身份', 'working'], connect: ['连接 AI', 'plugin'],
};
/** 功能名：暂停后供持有人核对原件。适用条件：当前配置已确认暂停。
 * 子功能：只在主动请求后按页显示正文和申请。可恢复、断开或查看其他工作台。不适用条件：不提供编辑、批准或分享。 */
export function mountPaused(root, request, active, load) {
  root.innerHTML = `<section class="paper config">
    <h1>记忆已暂停</h1>
    <p>人格照常生效。AI 不会查阅、记录或联想记忆。之前已进入聊天的内容仍在，恢复后不会补做暂停期间的操作。</p>
    <button class="btn primary" type="button" data-action="pause">恢复记忆</button>
    <h2>只读查看</h2>
    <div class="pr-buttons"><button type="button" class="btn" data-tab="records">已保存的记忆</button>
    <button type="button" class="btn" data-tab="people">联系人</button>
    <button type="button" class="btn" data-tab="pending">待我批准</button>
    <button type="button" class="btn" data-tab="profile">当前人格</button>
    <button type="button" class="btn" data-tab="list">其他工作台</button>
    <button type="button" class="btn" data-tab="export">导出加密备份</button>
    <button type="button" class="btn" data-tab="links">断开助手</button></div>
    <form hidden><label>查找内容 <input type="search" maxlength="128" /></label> <button class="btn" type="submit">查找</button></form>
    <div data-paused-content aria-live="polite">选择上面的内容查看。恢复前不能编辑、批准或分享。</div></section>`;
  const form = root.querySelector('form'), filter = form.querySelector('input');
  const output = root.querySelector('[data-paused-content]');
  let tab, newest = 0;
  /** 功能名：显示一次主动查看。适用条件：仍是暂停时的当前实例。
   * 子功能：切页按请求编号防止倒序更新。不适用条件：不在切换后继续显示旧库。 */
  const show = async (offset=0) => {
    const ticket = ++newest;
    /** 功能名：核对只读页是否还在。适用条件：暂停后切换工作台、分页或重复查找。
     * 子功能：比对当前请求序号和视图有效性。不适用条件：不作为后台读权限证明。 */
    const valid = () => ticket === newest && active();
    output.textContent='正在核对…';
    form.hidden = !['records','people','pending'].includes(tab);
    try {
      if (tab === 'export') {
        const list = await request('personas',{action:'list'});
        if (!valid()) return;
        output.innerHTML = backupChoices(list.items.find(row=>row.id===list.selected)?.name);
        for (const button of output.querySelectorAll('[data-pm]')) {
          button.onclick=async()=>{
            if (!valid()) return;
            try {
              await request('personas',{action:button.dataset.pm});
              if (valid()) output.textContent='请在本机灵枢窗口选择位置。工作库仍然暂停。';
            } catch {
              if (valid()) output.textContent='请在本机灵枢桌面程序中核对是否有未完成的导出。';
            }
          };
        }
      } else if (tab === 'links') {
        output.innerHTML = '<div class="pr-assistants"><div data-assistant="dsh"></div><div data-assistant="codex"></div></div>';
        await bindAssistants(output, request, valid, 'paused');
      } else if (tab === 'list') {
        const list = await request('personas',{action:'list'});
        if (!valid()) return;
        output.replaceChildren();
        for (const item of list.items) {
          if (item.unavailable || item.id === list.selected) continue;
          const button = document.createElement('button');
          button.className='btn'; button.type='button';
          button.textContent='打开 '+item.name+' · '+item.id.slice(-6);
          button.onclick = async () => {
            if (!valid()) return;
            button.disabled = true;
            try { await request('personas', {action:'open',id:item.id}); }
            finally { if (valid()) await load(); }
          };
          output.append(button);
        }
        if (!output.childElementCount) output.textContent='还没有其他工作台。';
      } else {
        const result = await request('paused_view', {tab, query:filter.value, offset});
        if (!valid()) return;
        output.innerHTML = '<p>共 '+result.total+' 项 · 只读</p>'+result.items.map(item =>
          '<details class="pr-read"'+(tab==='profile'?' open':'')+'><summary>'+h(item.title)+'</summary><p class="pre">'+h(item.content)+'</p></details>').join('');
        for (const [to,label] of [[offset-20,'上一页'],[offset+20,'下一页']]) {
          if (to < 0 || to >= result.total) continue;
          const button=document.createElement('button');
          button.type='button'; button.className='btn'; button.textContent=label;
          button.onclick=()=>show(to); output.append(button);
        }
      }
    } catch (error) {
      if (valid() && error.code==='stale_settings') await load();
      else if (valid()) output.textContent='暂时无法查看，请重新点选。原有内容保留。';
    }
  };
  form.onsubmit=e=>{e.preventDefault();show()};
  for (const button of root.querySelectorAll('[data-tab]')) button.onclick=()=>{
    for (const b of root.querySelectorAll('[data-tab]')) b.setAttribute('aria-pressed', b===button);
    tab=button.dataset.tab; filter.value=''; show();
  };
}

const areas = {common:'人格共同', work:'工作', session:'本会话'};
const actions = {remember:'新增', update_memory:'订正', forget:'撤回', reflect:'提炼经验'};
const reasons = {new:'新工作', exact:'旧版同名续接', resume:'已明确续接', ambiguous:'请点选要继续的工作',
  separate:'同名已分开', corrected:'已调整工作', host:'随聊天自动识别'};
const actors = {automatic:'AI 自主', approved:'经批准', edited:'批准前修改', human:'本机人工', local:'未核实操作人'};

/** 功能名：列出原件用途、核实结果与具体限制。适用条件：工作台收到当前原件。
 * 子功能：同一原件在列表和详情使用相同口径。不适用条件：不从标题推断保护或是否已核实。 */
export function usageLine(row, includeVerification = true) {
  if (!row?.purpose) return '';
  const policy = row.protection;
  const limits = policy ? [policy.protected && '不可遗忘',policy.immutable && '不可覆盖'].filter(Boolean) : [];
  const protection = !policy ? '保护状态待核对' : limits.length ? '受保护记忆（'+limits.join('、')+'）' : '';
  return [row.purpose,includeVerification && row.verification,protection].filter(Boolean).join(' · ');
}

/** 功能名：在列表中提供人工核对。适用条件：服务端指明支持人工核对的原件。
 * 子功能：把入口紧邻原件放置，保留详情按钮的原有行为。不适用条件：不在候选、历史或只读页开启写操作。 */
export function beside(text, id, valid) {
  return valid ? `<div class="pr-verify-pair">${text}<button class="btn subtle" type="button" data-action="verify-local" data-id="${h(id)}">我来核对</button></div>` : text;
}

/** 功能名：列出本机记忆。适用条件：本机人类打开首页或工作页。
 * 子功能：附带时间、出处，沿用原件详情。不适用条件：不能使用候选编号。 */
function recent(rows) {
  if (!rows.length) return '<p class="pr-empty">还没有记忆。连接 AI 后试着说「记住，下雨时在一楼大厅见」。</p>';
  return rows.map(row => beside(`<button class="pr-row" data-action="detail" data-id="${h(row.id)}">
    ${icon(row.part,20)}<span><b>${h(row.title)}</b>${row.purpose?`<small>${h(usageLine(row))}</small>`:''}<small>${row.review_only?'请核对原件 · ':''}${h(row.share_label||taskStates[row.state]||'')}${row.share_label||row.state?' · ':''}${row.author && row.origin!==row.job?`原作者 ${h(row.author)} · 修订者 `:''}${h(row.task)} · ${areas[row.area]} · ${actors[row.actor]}</small></span>
    <time>${h(new Date(row.time).toLocaleString('zh-CN',{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}))}</time>
    ${icon('right',16)}</button>`,row.id,row.can_verify)+
    (row.has_drafts?`<details class="pr-versions" data-past="${h(row.id)}"><summary>查看申请修改历史</summary><div></div></details>`:'')).join('');
}

const originalFields = new WeakMap();

/** 功能名：提供单项编辑操作。适用条件：可修改的待批原件或人物卡。
 * 子功能：为未保存的改动保留就地提示与还原按钮。不适用条件：还原不得发起任何审批或存储请求。 */
function editActions() {
  return `<p class="pr-edit-help" aria-live="polite" hidden></p>
  <div class="pr-bar">
    <button class="btn primary" data-v4="edit">保存修改并批准</button>
    <button type="button" class="btn" data-restore-draft hidden>还原修改</button>
  </div>`;
}

/** 功能名：预览新人物卡。适用条件：本机待批申请已通过人物页字段校验。
 * 子功能：分别展示姓名、备注、别名和保存位置，允许批准前编辑。不适用条件：不新增普通联系人记录或覆盖同名人物。 */
function personDraft(d) {
  return `<h3>将新建人物卡</h3>
    <p>姓名　<span class="pr-person-name">${h(d.name)}</span></p><p>备注　${h(d.caption || '未填写')}</p>
    <p>别名　${h(d.aliases?.join('、') || '未填写')}</p>
    <small>批准后可在「联系人关系网」查看。同名也会新建一张卡。</small>
    <details><summary>修改后批准</summary>
      <label>姓名或代称<input name="name" required maxlength="48"></label>
      <label>备注（选填）<input name="caption" maxlength="64"></label>
      <label>别名（每行一个，最多 12 个）<textarea name="aliases" maxlength="640"></textarea></label>
      ${editActions()}
    </details>`;
}

const labels = {
  pieces:'各项用途',effective:'生效时间',occasion:'建卡原因',person:'人物卡',left:'发起方',right:'另一方',topic:'主题',role:'参与角色',statement:'说明',origin:'来源',
  conflicts:'有矛盾的资料',correction:'更正原记载',commitment:'涉及承诺',symmetric:'双向关系',label:'关系',into:'归入',items:'选中条目',
  title:'标题',content:'正文',name:'名称',caption:'备注',area:'范围',part:'分类',matter:'主要事项',
  related:'关联事项',reason:'修改原因',condition:'适用条件',basis:'依据',cross:'涉及其他工作身份',
  source_date:'资料日期',target:'原件',operation:'操作',aliases:'别名',merge:'合并归档',
  version:'所见版本',parent:'上一级',priority:'优先级',assignee:'负责人',date:'日期',
  plan:'计划',state:'状态',at:'登记时间',done:'已完成数量',total:'总量',unit:'单位',estimate:'估计百分比',owner:'负责人',
  urgent:'紧急',important:'重要',day:'计划日',time:'计划时间',purpose:'目标',wait:'等待条件',blocker:'阻碍',note:'进展说明',
  pin:'固定工作位置',check:'验收条件',depends:'前置任务',tests:'实测',deliverables:'交付物',candidates:'候选分工',
  status:'进展',next:'下一步',progress:'进度',blocked:'阻碍',impact:'影响',evidence:'凭证',
};
const changes = {rename:'改名',move:'移动',restore:'恢复',merge:'合并',split:'拆分',archive:'归档',
  todo:'待办',active:'进行中',waiting:'等待中',blocked:'受阻',paused:'暂停',review:'待验收',done:'已完成',cancelled:'已取消',
  draft:'修订申请',progress:'更新任务',cancel:'取消任务',accept:'核对验收',person:'人物卡',matter:'事项',
  correct:'订正原记载',change:'登记现实变化',reclassify:'订正分类',split_record:'拆出多种用途',
  deduplicate:'归并重复项',expire:'归档过期资料',dispute:'登记反证',undo_correction:'撤销整理',
  explicit:'明确要求',long_term:'长期互动',cooperation:'重要合作',commitment:'存在承诺',
  self_report:'本人自述',user:'用户提供',observed:'实际观察',third_party:'第三方转述',inference:'AI 推断',
  merge_people:'合并人物',split_person:'调整资料归属',undo_people:'撤销人物整理',edit_person:'修改人物卡',relation:'登记关系',
  person_info:'关联资料',experience:'关联经历',change_relation:'登记关系变化',correct_relation:'更正关系',
  end_relation:'结束关系',withdraw_relation:'撤回关系',remove_person_info:'解除人物关联',
  plan:'计划',diary:'日记',library:'知识',contacts:'联系人记录',self:'自我',...areas};

/** 功能名：按可读字段展示本次改动。适用条件：普通草稿、历史版本和变更提醒。
 * 子功能：原样显示人写的内容和换行，已知状态和操作转成文字。不适用条件：不执行正文中的网页片段或指令。
 */
function changeText(data) {
  return Object.entries(data).map(([k,v])=>{
    const value = typeof v==='boolean' ? (v?'是':'否') : Array.isArray(v) ?
      v.map(x=>typeof x==='object' && x ? changeText(x) : x).join('、') :
      v && typeof v==='object' ? changeText(v) :
      ['area','operation','part','state','occasion','origin'].includes(k) && Object.hasOwn(changes,v) ? changes[v] : v;
    return (Object.hasOwn(labels,k)?labels[k]:k)+'　'+value;
  }).join('\n');
}

/** 功能名：核对各版申请。适用条件：同一张卡片已发生过修改。
 * 子功能：按提交先后显示完整原稿与每次修改。不适用条件：不把这些版本交给其他聊天。
 */
function priorDrafts(row) {
  if (!row.history?.length) return '';
  return `<details data-draft-history><summary>查看 ${row.history.length} 版申请</summary>
    ${row.history.map(v=>`<b>第 ${v.number} 版 · ${v.actor==='edited'?'人类修改并批准 · ':''}${h(new Date(v.at).toLocaleString())}</b><pre>${h(changeText(v.data))}</pre>`).join('')}</details>`;
}

/** 功能名：概括批准后的实际动作。适用条件：已显示当前版本和可选去向。
 * 子功能：选择后即时写明归属，复用、另建与普通保存分别说明。不适用条件：不凭名字代选。 */
function finalAction(row,item) {
  const chosen=row.querySelector('[data-choice]:checked');
  let action;
  if (item.choices?.length) {
    const picked=item.choices.find(o=>o.id===chosen?.value);
    if (!picked) action='请先选择去向';
    else action=item.data.part==='matter'?'批准并'+picked.label:'批准并存到「'+picked.label+'」';
  } else if (item.data.part==='matter') action='批准新建「'+item.data.name+'」';
  else if (item.action==='forget') action=item.data.operation==='cancel'?'批准取消任务':'批准撤回';
  else if (item.data.operation) action='批准'+(changes[item.data.operation]||'修改');
  else if (item.action==='update_memory') action='批准保存新版本';
  else if (item.data.part==='person') action='批准保存人物卡';
  else action='批准保存到'+(areas[item.area]||'当前范围');
  row.querySelector('[data-v4=accept]').textContent=action;
}

/** 功能名：生成当前引用、去向和处理说明。适用条件：申请复算或收到他处的修改。
 * 子功能：内容一律按文字转义，明确指向不能批准时的下一步。不适用条件：不计算审批权。 */
function liveDescription(item) {
  if (item.data.part==='matter' && item.choices?.length && !item.inactive && !item.unavailable) {
    const targets=item.choices.filter(x=>x.id!=='separate').map(x=>x.label.slice(2));
    if (targets.length) return '已有同名或曾用名相同的事项 · '+targets.join('、');
    return (item.preview||[]).join('\n') || '已有同名或曾用名相同的事项，这次只能另建。';
  }
  const linked=(item.linked||[]).map(x=>x.kind+' · '+x.title+(x.info?' · '+x.info:''));
  const steps=(item.preview||[]).join('\n');
  return [...linked, steps, ...(item.choices||[]).map(x=>x.label),
    item.before?'原文 · '+item.before.title:'',
    ...(item.sources||[]).map(x=>'依据 · '+x.title),
    item.inactive?'原聊天已停用':item.unavailable?'关联资料已失效，不能批准':''].filter(Boolean).join('\n');
}

/** 功能名：在同一张卡中标明改动。适用条件：本页收到与上次实际显示不同的版本。
 * 子功能：对比被更正的字段和关联内容，旧勾选只在该卡清除。不适用条件：不显示已撤回原文的内容。 */
function difference(node, before, item) {
  if (!before) return;
  const changed = Object.keys({...before.data,...item.data}).filter(k=>
    JSON.stringify(before.data[k])!==JSON.stringify(item.data[k]));
  const lines=changed.map(k=>{
    /** 功能名：显示当前字段的前后值。适用条件：待批卡片中的内容有改动。
     * 子功能：沿用本地字段名并指出缺项。不适用条件：不把空字段解释成批准或删除。 */
    const show = obj=>Object.hasOwn(obj,k)?changeText({[k]:obj[k]}):((labels[k]||k)+'　未填写');
    return show(before.data)+' → '+show(item.data);
  });
  const old=liveDescription(before), next=liveDescription(item);
  if (old!==next) lines.push('上次　'+(old||'没有关联内容')+'\n现在　'+(next||'没有可用的关联内容'));
  for(const field of node.querySelectorAll('[type=checkbox],[data-choice]')) field.checked=false;
  const delta=node.querySelector('[data-difference]');
  delta.hidden=false;
  delta.textContent='这项申请有变化，请核对后再批准。\n'+(lines.join('\n')||'关联版本已更新。');
}

/** 功能名：显示更新后的事项选择和依据。适用条件：本卡版本或关联变化。
 * 子功能：替换动态说明和选项，编辑控件留在原处。不适用条件：不沿用旧选择。 */
function updateDestination(row,item) {
  const changed = !row.querySelector('[data-difference]').hidden;
  const impact=changed && item.data.part==='matter' && item.choices?.length ? [] : item.preview || [];
  row.querySelector('[data-placement]').innerHTML =
    (item.linked||[]).map(x=>`<p class="pr-linked">${h(x.kind)} · ${h(x.title)} ${h(x.info)}</p>`).join('')+
    impact.map(line=>`<p class="pr-impact">${h(line)}</p>`).join('')+
    (item.choices?.length ? `<fieldset><legend>请选择正确的事项</legend>
    ${item.choices.map(option=>`<label><input type="radio" name="choice-${h(item.id)}" data-choice value="${h(option.id)}"> ${h(option.label)}</label>`).join('')}</fieldset>` : '');
  finalAction(row,item);
}

/** 功能名：展示人工尚未处理的更新。适用条件：正在编辑的原申请被助手修订。
 * 子功能：保持原输入框和选择位置，明确拦截过期裁决，允许持有人主动比对新版。不适用条件：不自动重新提交。
 */
function conflict(row,item,n) {
  if (row.waiting?.item.stamp === item.stamp && row.waiting.item.context === item.context &&
      row.waiting.item.inactive === item.inactive) return;
  difference(row,row.snapshot,item);
  row.waiting = {item,n};
  updateDestination(row,item);
  row.querySelector('input[type=checkbox]').disabled=true;
  const box = row.querySelector('[data-draft-conflict]');
  box.hidden = false;
  box.innerHTML = `<strong>助手已修改申请。你的输入还在，旧版不能批准。</strong>
    <p>请对照下方的新内容，核对后再决定。</p><pre>${h(changeText(item.data))}</pre>
    ${priorDrafts(item)}
    <button type="button" class="btn" data-use-latest>打开新版并保留我的修改</button>`;
  for (const button of row.querySelectorAll('[data-v4]')) button.disabled=true;
  syncEditHelp(row);
}

/** 功能名：在新版本上继续人工编辑。适用条件：持有人已点选核对新版。
 * 子功能：未改过的字段跟随新内容，保留手动输入，重新勾选后才可批准。不适用条件：不把手改内容从这项移到另一项。
 */
function useLatest(old) {
  const {item,n}=old.waiting;
  const edits=[...old.querySelectorAll('details [name]')].filter(f=>f.value!==originalFields.get(f).shown);
  old.insertAdjacentHTML('afterend',card(item,n));
  const row=old.nextElementSibling;
  bindDraft(row,item.data);
  for (const original of edits) {
    const field=[...row.querySelectorAll('details [name]')].find(f=>f.name===original.name);
    if (field) {
      field.value=original.value;
      field.closest('details').open=true;
    } else {
      const note=document.createElement('p');
      note.textContent='新版没有这一栏。以下修改只留在当前页面，不会提交。';
      const saved=document.createElement('textarea');
      saved.value=original.value;
      saved.readOnly=true;
      row.append(note,saved);
    }
  }
  const position=old.getBoundingClientRect().top;
  old.replaceWith(row);
  syncContext(row,item);
  difference(row,old.snapshot,item);
  window.scrollBy(0,row.getBoundingClientRect().top-position);
  syncEditHelp(row);
  row.querySelector('details[open] [name],input[type=checkbox]')?.focus();
}

/** 功能名：展示提案和批准前编辑。适用条件：本机未决变更。
 * 子功能：标明计划去向，以请求号标记卡片，多行标题用文本区，编辑值在节点建立后赋入。不适用条件：序号不能指定批准目标。 */
function card(row,n) {
  const d = row.data;
  const label = (Object.hasOwn(changes,d.operation)?changes[d.operation]:'') ||
    {person:'人物卡',person_info:'关联资料',experience:'关联经历',relation:'登记关系',contacts:'新增联系人记录',plan:'新增计划',matter:'新增事项'}[d.part] || actions[row.action];
  const structured=(!d.title || d.operation) && d.part!=='person' && (row.action!=='forget' || ['withdraw_relation','remove_person_info'].includes(d.operation));
  const extra=Object.fromEntries(Object.entries(d).filter(([key])=>![
    'title','content','part','area','source_date','condition','merge','basis','aliases','name','caption','target','version'
  ].includes(key)));
  const summary=d.part==='matter' && !d.operation ?
    Object.fromEntries(Object.entries(d).filter(([key])=>!['part','name'].includes(key))) : d;
  const destination = d.part === 'person' ? '联系人关系网' : areas[row.area];
  const title = /[\r\n]/.test(d.title || '') ?
    '<textarea name="title" aria-label="修改标题" maxlength="96" rows="2"></textarea>' :
    '<input name="title" aria-label="修改标题" maxlength="96">';
  return `<article class="pr-card" data-row="${h(row.id)}" data-stamp="${h(row.stamp)}">
    <p class="pr-problem" aria-live="polite" hidden></p>
    <label><input type="checkbox" aria-label="选择第 ${n+1} 项"> ${label} · ${h(row.task)} · ${destination}</label>
    <small class="pr-chat-code">聊天标记 ${h(row.chat_code)}</small>
    <div class="pr-problem" data-draft-conflict hidden></div>
    <p data-difference class="pr-difference" aria-live="polite" hidden></p>
    <div data-placement></div>
    <div data-before></div>
    ${row.steps?.length ? `<details data-task-steps><summary>同时保存的 ${row.steps.length} 条进展</summary>
        ${row.steps.map(s=>`<pre>${h(changeText(s))}</pre>`).join('')}</details>` : ''}
    ${!structured && Object.keys(extra).length ? `<pre>${h(changeText(extra))}</pre>` : ''}
    ${structured ? (Object.keys(summary).length ? `<pre>${h(changeText(summary))}</pre>` : '') : d.part === 'person' ? personDraft(d) : row.action === 'forget' ? d.operation==='cancel' ? '<p>取消这条任务并保留历史。需要时可重新开启。</p>' : '<p>撤回后不再交付这条记忆。</p>' :
      `<h3>${h(d.title)}</h3><p>${h(d.content)}</p>
      ${d.part === 'plan' ? '<small>批准后可在「任务」和「计划日历」查看。没有日期时列在「待排日期」。未安排日期也没有截止时间时，不会自动提醒。在 Windows 上，可到「任务」开启本机提醒。</small>' : ''}
      ${d.part === 'contacts' ? '<small>保存原件后会自动整理联系人。只有线索时会等更多依据。</small>' : ''}
      ${d.source_date ? `<p>资料标注日期（AI 转录）　${h(d.source_date)}</p>` : ''}
      ${d.condition ? `<p>适用条件　${h(d.condition)}</p>` : ''}
      <details><summary>修改后批准</summary>
        ${title}
        <textarea name="content" aria-label="修改正文" maxlength="16000"></textarea>
        ${editActions()}
      </details>`}
    ${d.merge ? `<p>合并后将同时归档下列 ${d.merge.length} 条旧笔记。原件和历史仍保留。</p>` : ''}
    <div data-sources></div>
    ${priorDrafts(row)}
    <div class="pr-actions"><button class="btn primary" data-v4="accept">批准</button>
      <button class="btn" data-v4="deny">拒绝</button></div></article>`;
}

/** 功能名：从服务端原申请填入编辑值。适用条件：刚创建的卡片。
 * 子功能：保留原始文本及其在控件里的换行形式，用于逐项还原和比较。不适用条件：不持久化草稿或再解析 HTML。 */
function bindDraft(row, data) {
  for (const field of row.querySelectorAll('details [name]')) {
    const raw = field.name === 'aliases' ? (data.aliases || []).join('\n') : (data[field.name] ?? '');
    field.value = raw;
    originalFields.set(field, {raw, shown:field.value});
  }
}

/** 功能名：更新当前申请的原文、依据和可批状态。适用条件：申请内容及编号未被替换。
 * 子功能：只更新变化的说明，失效时保留输入、焦点和勾选，可拒绝申请。不适用条件：不代替服务端重新核对。 */
function syncContext(row, item) {
  const inactive = String(!!item.inactive);
  const context = item.context || '';
  if (row.dataset.inactive === inactive && row.dataset.context === context) return;
  const previous=row.snapshot;
  difference(row,previous,item);
  row.snapshot=item;
  if (row.dataset.context !== context || row.dataset.inactive !== inactive) {
    updateDestination(row,item);
    row.querySelector('[data-before]').innerHTML = item.before ?
      `<div class="pr-old">原文 · ${h(item.before.title)}<p>${h(item.before.content)}</p></div>` : '';
    const sources = row.querySelector('[data-sources]');
    const opened = new Set([...sources.querySelectorAll('details[open]')].map(x => x.dataset.source));
    sources.innerHTML = item.sources.map(s => `<details data-source="${h(s.id)}" ${opened.has(s.id)?'open':''}>
      <summary>${item.data.merge?'合并撤回':'依据'} · ${h(s.title)}</summary><p>${h(s.content)}</p>
      <small>${h(s.id)}</small></details>`).join('');
  }
  row.dataset.inactive = inactive;
  row.dataset.context = context;
  const problem = row.querySelector('.pr-problem');
  problem.textContent = item.inactive ? '这个会话已停用或更换工作，不能再批准这项申请。你可以拒绝它。' :
    item.unavailable ? ({
      matter_archived:'原事项已归档。这项不能批准，请恢复该事项或让助手更正存放位置。',
      matter_missing:'找不到原事项。请让助手更正这份申请的存放位置。',
      ambiguous_target:'这条记忆对应多个人或多个主题，无法确定要改哪一条。请先核对原件。',
      person_target:'人物卡已经变更，请核对人物归属，再让助手修改原申请。',
      cannot_overwrite:'这条原件不可覆盖，请保留原件。',
      cannot_forget:'这条原件不可遗忘，请保留原件。',
    }[item.blocked] || '原文或依据已变更、撤回或暂不可用。不能批准这项申请，请核对后让助手修订原申请，或拒绝它。') : '';
  problem.hidden = !problem.textContent;
  for (const button of row.querySelectorAll('[data-v4=accept], [data-v4=edit]')) button.disabled = !problem.hidden;
  syncEditHelp(row);
}

/** 功能名：原位更新待批项。适用条件：已收到本次工作台的完整待批列表。
 * 子功能：按申请号保持位置、草稿、焦点和选择，明确告知其他地方移除了尚在修改的申请。
 * 不适用条件：不保留已取消的正文，不把旧选择移给新提案。 */
function showPending(root, pending, notice, settled={}) {
  const list=root.querySelector('.pr-list'), rows = new Map(pending.map(x=>[x.lineage||x.id,x]));
  const current=new Map(), resolved=[];
  const focus=document.activeElement;
  const top=list.contains(focus)?focus.getBoundingClientRect().top:null;
  for (const node of [...list.children]) {
    const id=node.dataset.row, lineage=node.snapshot?.lineage||id;
    if(rows.has(lineage)) {
      current.set(lineage,node);
      continue;
    }
    if(!node.dataset.submitted) {
      const status=({cancelled:'助手已取消',rejected:'已在其他窗口拒绝',saved:'已在其他窗口保存'})[settled[id]]||'已在其他窗口处理';
      resolved.push(status);
      if (draftChanged(node)) {
        const saved=document.createElement('textarea');
        saved.value=changeText(draftEdits(node));
        saved.readOnly=true;
        saved.setAttribute('aria-label','只保留本页未提交的修改');
        const label=document.createElement('p');
        label.textContent=status+'，这份申请已不能提交。以下仅保留你在本页写的修改，离开前可以复制。';
        root.querySelector('[data-unsent]').append(label,saved);
      }
    }
    node.remove();
  }
  if(resolved.length) {
    const banner=root.querySelector('[data-queue-notice]');
    const message=`${resolved.length} 项申请${[...new Set(resolved)].join('、')}，已移出待批，不能继续提交。`;
    banner.querySelector('span').textContent=message;
    banner.hidden=false;
    notice(message);
  }
  pending.forEach((item,n)=>{
    let node=current.get(item.lineage||item.id);
    const before=node?.snapshot;
    const replaced=!!node && (node.dataset.stamp!==item.stamp || node.dataset.row!==item.id);
    const hold=replaced && !node.dataset.submitted && (draftChanged(node)||node.waiting||
      node.contains(focus) && focus.matches('textarea, input:not([type=checkbox]):not([type=radio])'));
    if (!node || replaced && !hold) {
      const fragment=document.createElement('template');
      fragment.innerHTML=card(item,n).trim();
      const next=fragment.content.firstElementChild;
      if(node) {
        node.replaceChildren(...next.childNodes);
        node.dataset.row=item.id;
        node.dataset.stamp=item.stamp;
        delete node.dataset.context;
        delete node.dataset.inactive;
        node.snapshot=null;
      } else node=next;
      bindDraft(node,item.data);
    }
    if (list.children[n]!==node) list.insertBefore(node,list.children[n]||null);
    if (hold) conflict(node,item,n);
    else {
      syncContext(node,item);
      if(replaced) difference(node,before,item);
    }
    node.querySelector('input[type=checkbox]').setAttribute('aria-label',`选择第 ${n+1} 项`);
  });
  if(top!==null && focus.isConnected && document.activeElement===focus) {
    const delta=focus.getBoundingClientRect().top-top;
    if(Math.abs(delta)>1) window.scrollBy(0,delta);
  }
  root.querySelector('h1').textContent=`待我批准 · ${pending.length}`;
  root.querySelector('.pr-actions').hidden=!pending.length;
  root.querySelector('.pr-empty').hidden=!!pending.length;
}

/** 功能名：判断本项是否有未保存改动。适用条件：当前待批卡片。
 * 子功能：按原件填入后控件实际显示的值比较，忽略选择框。不适用条件：不比较别的卡片。 */
function draftChanged(row) {
  return [...row.querySelectorAll('details [name]')].some(field => field.value !== originalFields.get(field).shown);
}

/** 功能名：同步未保存的修改提示。适用条件：正在编辑或还原某一项待批申请。
 * 子功能：在原字段下方显示操作提示和还原入口，停用后说明不能提交。
 * 不适用条件：不覆盖输入区，不改动另一项或代替持有人批准。 */
function syncEditHelp(row) {
  const restore = row?.querySelector('[data-restore-draft]');
  if (!restore) return;
  const hidden = !draftChanged(row);
  restore.hidden = hidden;
  const help = row.querySelector('.pr-edit-help');
  help.hidden = hidden;
  if (!hidden) help.textContent = row.querySelector('[data-v4=edit]').disabled ?
    '这项修改还在当前页面，申请已不能批准。离开前请先核对。' :
    '这项有未保存的修改。请点「保存修改并批准」。想用原来的内容，先点「还原修改」。';
}

/** 功能名：只提交持有人实际修改的字段。适用条件：单项点按保存修改并批准。
 * 子功能：人物卡按行拆分别名。未改变的字段由服务端沿用原值，保留开头换行和回车。
 * 不适用条件：不能修改记录类型、编号或工作归属。 */
function draftEdits(row) {
  const edits = {};
  for (const field of row.querySelectorAll('details [name]')) {
    if (field.value === originalFields.get(field).shown) continue;
    if (field.name === 'aliases') edits.aliases = field.value.split(/\r?\n/).map(s => s.trim()).filter(Boolean);
    else edits[field.name] = ['caption','name'].includes(field.name) ? field.value.trim() : field.value;
  }
  return Object.keys(edits).length ? edits : undefined;
}

/** 功能名：为本次批准的人物卡保留可点击入口。适用条件：持有人查看当前实例的待批页。
 * 子功能：按批准回执的编号对照当前可见人物，与任一可见人物重名时显示备注和人物编号，最近批准的排在前面。
 * 不适用条件：不缓存姓名或草稿，不以姓名定位，不显示已不可见的卡片。 */
function showApprovedCards(links, ids, people) {
  const cards = new Map(people.map(item => [item.id, item]));
  const saved = [...ids].reverse().map(id => cards.get(id)).filter(Boolean);
  const codes = personCodes(people);
  links.hidden = !saved.length;
  links.replaceChildren();
  if (!saved.length) return;
  const heading = document.createElement('p');
  heading.textContent = '本次打开工作台后已批准的联系人 · ' + saved.length;
  const buttons = document.createElement('div');
  for (const card of saved) {
    const link = document.createElement('button');
    link.className = 'btn';
    link.dataset.action = 'approved-person';
    link.dataset.id = card.id;
    link.textContent = '查看联系人 · ' + (codes.has(card.id) ? personLabel(card) : card.name);
    buttons.append(link);
  }
  links.append(heading, buttons);
}

/** 功能名：从批准结果直接打开对应计划。适用条件：当前工作台已重新读入原件。
 * 子功能：用保存回执的编号核对现行目标，按最新题名和事项生成日历入口。
 * 不适用条件：不按题名查找，不保留申请正文，不显示未保存或失效的计划。 */
function showApprovedPlans(links, ids, planFor) {
  const saved = [...ids].reverse().map(planFor).filter(row => row?.kind === 'goal');
  links.hidden = !saved.length;
  links.replaceChildren();
  if (saved.length) {
    const heading = document.createElement('p');
    heading.textContent = '本次打开工作台后批准的计划 · ' + saved.length;
    const buttons = document.createElement('div');
    const counts = new Map();
    for (const plan of saved) {
      const key = plan.title + '（' + plan.event + '）';
      counts.set(key, (counts.get(key) || 0) + 1);
    }
    for (const plan of saved) {
      const link = document.createElement('button');
      link.className = 'btn';
      link.dataset.action = 'plan-item';
      link.dataset.id = plan.id;
      const label = plan.title + '（' + plan.event + '）';
      const code = counts.get(label) > 1 ? ' · #' + plan.id.split('.')[1].slice(0, 8) : '';
      link.textContent = '查看计划 · ' + label + code;
      buttons.append(link);
    }
    links.append(heading, buttons);
  }
}

/** 功能名：提交持有人亲自选择的变更。适用条件：当前工作台，用户点击审批按钮。
 * 子功能：按固定编号和摘要提交，单项修改附上编辑字段，只记成功回执的卡号和计划编号，分别告知受阻与过期结果。
 * 不适用条件：禁止按列表下标选取目标、自动批准或重试写入。 */
async function decide(root, button, api, notice, approvedCards, approvedPlans) {
  const cmd = button.dataset.v4, row = button.closest('[data-row]');
  const chosen = row ? [row] : [...root.querySelectorAll('[data-row]')].filter(x => x.querySelector('input[type=checkbox]:checked'));
  if (!chosen.length || chosen.length > 100) return notice('请勾选 1 到 100 项');
  if (!['deny','reject'].includes(cmd) && chosen.some(x=>x.querySelector('[data-choice]') && !x.querySelector('[data-choice]:checked'))) return notice('请先选择要归入的事项。');
  if (chosen.some(x=>x.waiting)) return notice('所选申请有新版，请先核对新版。');
  if (['accept','edit','many'].includes(cmd) && chosen.some(x => x.querySelector('[data-v4=accept]').disabled)) {
    return notice('所选申请中有不能批准的项目，请先核对卡片上的提示。');
  }
  if (cmd === 'accept' || cmd === 'many') {
    const edited = chosen.find(draftChanged);
    if (edited) {
      edited.querySelector('details').open = true;
      syncEditHelp(edited);
      edited.querySelector('[data-v4=edit]').focus();
      return;
    }
  }
  const items = chosen.map(x => ({
    id:x.dataset.row, stamp:x.dataset.stamp, context:x.dataset.context, choice:x.querySelector('[data-choice]:checked')?.value,
    edits:cmd === 'edit' ? draftEdits(x) : undefined,
  }));
  const accept = ['accept','edit','many'].includes(cmd);
  const result = await api('instance',{command:'batch',input:{items,accept}});
  result.forEach((record,i) => {
    if (record.id === chosen[i]?.dataset.row && record.status === (accept ? 'saved' : 'rejected')) {
      chosen[i].dataset.submitted = 'true';
    }
  });
  for (const record of result) {
    if (record.status === 'saved' && record.person_id) approvedCards.add(record.person_id);
    if (record.status === 'saved') for (const id of record.organization?.people||[]) approvedCards.add(id);
    if (record.status === 'saved' && record.part === 'plan') approvedPlans.add(record.id);
  }
  const blocked = result.filter(x => x.status === 'blocked');
  const deferred=result.filter(x=>x.status==='saved' && x.organization?.retry);
  if (result.some(x=>['unknown','pending','unprocessed'].includes(x.status))) {
    const labels={saved:'已保存',rejected:'已拒绝',cancelled:'已取消',pending:'未保存，仍待批准',unknown:'待核对',unprocessed:'未处理',blocked:'已阻止'};
    notice(result.map((x,i)=>'第 '+(i+1)+' 项'+(labels[x.status]||'待核对')).join('。')+'。请先核对处理结果，勿重复提交。');
  }
  else if (blocked.some(x => x.reason === 'private_value')) notice('内容里有会话凭据。请删除这段私密内容，再批准。');
  else if (blocked.some(x => x.reason === 'aliases')) notice('别名每行一个，最多 12 个，每个限 48 字。请去掉重复的别名和姓名。');
  else if (blocked.some(x => x.reason === 'person')) notice('请填写姓名，最多 48 字。备注可留空，最多 64 字。');
  else if (blocked.some(x => x.reason === 'plan_fields')) notice('计划标题限 1 到 96 字，请去掉换行和首尾空格。');
  else if (blocked.some(x => x.reason === 'disabled')) notice('对应功能已停用，申请仍在。请先查看工作台设置。');
  else if (blocked.length) notice(`已处理 ${result.length-blocked.length} 项。另有 ${blocked.length} 项未处理，请核对最新变化、依据和归属。`);
  else if (result.some(x => x.status === 'cancelled')) notice('助手已取消其中的申请，该申请没有生效。');
  else if (result.some(x => x.status !== (accept ? 'saved' : 'rejected'))) notice('有项目已在其他窗口处理，列表已更新。');
  else if (deferred.length) notice(`已保存 ${result.length} 项，其中 ${deferred.length} 项的联系人还在整理。无需再次提交。`);
  else notice(accept?`已批准并保存 ${result.length} 项。`:`已拒绝 ${result.length} 项。`);
}

/** 功能名：让待批数量和列表自动跟上助手。适用条件：未暂停的单人格工作台正在查看今天。
 * 子功能：待批页按版本刷新，保留编辑、人物卡及已批准计划的入口，回到前台立即检查，离页取消监听。
 * 不适用条件：不重试写操作，不让旧回复覆盖审批结果或其他页面。 */
export function watchApprovals({main, page, api, active, notice, load, fail, context, approvedCards, approvedPlans, planFor}) {
  const root = page === 'inbox' ? document.createElement('div') : null;
  let since = '', timer, reading, stopped = false, generation = 0, shown = 0;
  if (root) {
    root.className = 'pr';
    root.innerHTML = `<div class="pr-bar"><h1 aria-live="polite">待我批准</h1><button class="btn" data-refresh>刷新</button></div>
      <p>新申请会自动显示。批准后才会保存，内容是否准确还需要核实。</p>
      <small role="status">正在查看待批申请…</small>
      <div class="pr-actions" hidden><button class="btn" data-v4="many">批准所选</button>
      <button class="btn" data-v4="reject">拒绝所选</button></div>
      <div class="pr-problem" data-queue-notice aria-live="polite" hidden><span></span>
        <button type="button" class="btn" data-ack-change>知道了</button></div>
      <div class="pr-plan-links" aria-live="polite" hidden></div>
      <div data-unsent></div>
      <div class="pr-person-links" aria-live="polite" hidden></div>
      <div class="pr-list"></div><p class="pr-empty" hidden>暂无待处理的变更。</p>`;
    main.append(root);
    root.querySelector('[data-refresh]').onclick = () => refresh(true);
    root.querySelector('[data-ack-change]').onclick = () => { root.querySelector('[data-queue-notice]').hidden = true; };
    root.oninput = event => {
      const row=event.target.closest('[data-row]');
      if (row && !row.waiting && event.target.matches('[data-choice]')) finalAction(row,row.snapshot);
      syncEditHelp(row);
    };
    root.onclick = async event => {
      if (!active() || root.hasAttribute('aria-busy')) return;
      const use = event.target.closest('[data-use-latest]');
      if (use) {
        useLatest(use.closest('[data-row]'));
        return;
      }
      const restore = event.target.closest('[data-restore-draft]');
      if (restore) {
        const fields = restore.closest('details').querySelectorAll('input, textarea');
        for (const field of fields) field.value = originalFields.get(field).raw;
        syncEditHelp(restore.closest('[data-row]'));
        fields[0].focus();
        return;
      }
      const button = event.target.closest('[data-v4]');
      if (!button) return;
      generation++;
      root.setAttribute('aria-busy','true');
      try {
        await decide(root,button,api,notice,approvedCards,approvedPlans);
      } catch { if (active()) notice('操作未确认，请核对当前列表。'); }
      finally {
        root.removeAttribute('aria-busy');
        if (active()) void refresh(true);
      }
    };
  }
  /** 功能名：同步一次待批状态。适用条件：本页仍在前台，未提交人工决定。
   * 子功能：合并重复读取，按变动更新工作台记录和卡片入口，名录读取失败不阻断待批处理。
   * 不适用条件：暂停或配置变化必须重新核对工作台。 */
  async function refresh(force = false) {
    clearTimeout(timer);
    if (stopped || !active() || document.hidden || reading || root?.hasAttribute('aria-busy')) return;
    reading = new AbortController();
    const timeout = setTimeout(() => reading.abort(), 10000);
    const start = generation;
    try {
      const input = root ? {since:force ? '' : since} : {};
      if(root) input.known=[...root.querySelectorAll('[data-row]')].slice(0,500).map(row=>row.dataset.row);
      const state = await api('instance',{command:'pending',input},reading.signal);
      if (stopped || !active() || start !== generation) return;
      if (root) {
        const message = root.querySelector('[role=status]');
        if (message.textContent) message.textContent = '';
        if (state.pending) {
          const ids = new Set(state.pending.map(item => item.id));
          const removed = [...root.querySelectorAll('[data-row]')].some(node => !ids.has(node.dataset.row));
          if (removed) await load(false, true);
          if (stopped || !active() || start !== generation) return;
          showPending(root,state.pending,notice,state.settled);
          if (approvedPlans.size) showApprovedPlans(root.querySelector('.pr-plan-links'), approvedPlans, planFor);
          since = state.version;
        }
        if (approvedCards.size && (force || shown !== approvedCards.size)) {
          const links = root.querySelector('.pr-person-links');
          try {
            const directory = await api('instance',{command:'directory',input:{kind:'people',limit:'local'}},reading.signal);
            if (stopped || !active() || start !== generation) return;
            showApprovedCards(links, approvedCards, directory.items);
          } catch (error) {
            if (stopped || !active() || start !== generation) return;
            if (['paused','stale_settings'].includes(error.code)) throw error;
            links.textContent = '暂时无法显示已批准的联系人。请点「刷新」或去「联系人」查看。';
            links.hidden = false;
          }
          shown = approvedCards.size;
        }
      }
      const badge = document.querySelector('#rail [data-id=inbox] span');
      const label = state.count ? String(state.count) : '';
      if (badge && badge.textContent !== label) badge.textContent = label;
      const total = main.querySelector('.pr-stats [data-id=inbox] b');
      if (total && total.textContent !== String(state.count)) total.textContent = String(state.count);
    } catch (error) {
      if (stopped || !active() || start !== generation) return;
      if (['paused','stale_settings'].includes(error.code)) fail(error);
      else if (root) root.querySelector('[role=status]').textContent = '暂时无法更新，正在重试。你也可以点「刷新」。';
    } finally {
      clearTimeout(timeout);
      reading = null;
      if (!stopped && active() && !document.hidden) {
        timer = setTimeout(refresh, start !== generation ? 0 : 1500);
      }
    }
  }
  /** 功能名：在前台重查。适用条件：切回窗口或页面显示状态改变。
   * 子功能：合并同时触发的窗口事件。不适用条件：隐藏期间不轮询。 */
  function resume() { void refresh(); }
  document.addEventListener('visibilitychange',resume);
  window.addEventListener('focus',resume);
  resume();
  return () => {
    stopped = true;
    reading?.abort();
    clearTimeout(timer);
    document.removeEventListener('visibilitychange',resume);
    window.removeEventListener('focus',resume);
  };
}

/** 功能名：选择要使用的助手。适用条件：首页或连接页。
 * 子功能：先说明共享范围，分开呈现两款助手的状态。不适用条件：不默认授权全部助手。 */
function assistantPanel() {
  return `<section class="pr-setup" aria-label="连接助手">
    <h2>连接与运行状态</h2>
    <p>选择你用的助手。两个助手可以共用一份记忆。</p>
    <button type="button" class="btn" data-check-links>检查与修复</button>
    <details><summary>检查哪些内容？</summary><p>核对当前人格和助手实际使用的入口。原程序找不到时，只接回已经授权的同一人格。换人格、下载程序或选择另一份程序前会先请你确认。重开助手后自动核对，不用发测试消息。</p></details>
    <div class="pr-assistants">${['dsh','codex'].map(host=>`<div data-assistant="${host}">
      <button type="button" class="btn primary" disabled>正在检查…</button>
      <small role="status"></small></div>`).join('')}</div>
    <details><summary>DSH 提示插件版本不兼容？</summary>
      <p>保留原程序和资料，无需降级。点上方对应的「连接 DSH」，重开 DSH，新聊天会使用这份灵枢。旧库仍从原入口查看，不会自动导入。</p></details>
    <small>DSH 连接后会按当前话题自动联想。Codex 连接后可点一次允许。相关资料会进入聊天，使用在线助手时可能发往云端。暂停记忆可停止后续查询。</small>
  </section>`;
}

/** 功能名：处理本机接入按钮。适用条件：已选择工作台的当前实例。
 * 子功能：核对现状、安装、明确确认后切换或断开。不适用条件：不把落盘当成助手已在线。 */
async function bindAssistants(root, request, active, manage) {
  const checkLinks=root.querySelector('[data-check-links]'), checks=[];
  if(checkLinks){
    checkLinks.hidden=manage==='paused';
    checkLinks.disabled=true;
    checkLinks.onclick=async()=>{
      checkLinks.disabled=true;
      checkLinks.textContent='正在检查…';
      try { for(const check of checks)if(active())await check(); }
      finally { checkLinks.disabled=false;checkLinks.textContent='检查与修复'; }
    };
  }
  for (const box of root.querySelectorAll('[data-assistant]')) {
    let sequence=0;
    const host = box.dataset.assistant, name = host === 'dsh' ? 'DSH' : 'Codex';
    const messages = {
      available: '', ready: host === 'dsh' ? '等待 DSH 接回。请退出再重开 DSH，接入后这里会自动更新。' : '现在打开 Codex。如果已打开，请退出后重新打开。',
      existing: '已有相同连接，原设置已保留。',
      elsewhere: '已连接另一个人格。切换只影响之后打开的助手。',
      moved: '灵枢的位置变了，点一下更新连接。',
      repair: '之前连到了系统默认版。若你用的是上面的网页版，点一下修复。',
      changed: '设置刚刚有变化，请重新检查。',
      busy: '设置正在使用中，请稍后重试。',
      conflict: '已有同名连接或设置无法识别。已保留原设置，可重新检查。',
      runtime: '灵枢程序不完整。请双击随包的「恢复完整程序」，恢复后重试。',
      unavailable: '暂时无法读写设置，请退出助手后重试。',
    };
    /** 功能名：提交选定的本机动作。适用条件：用户点击或进入页面。
     * 子功能：仅传固定选项和服务端签发的短期确认值，成功后复核各套状态。不适用条件：不重试未确认的变更。 */
    const run = async (action, choice = {}) => {
      const {target, stamp, label} = choice, title = label ? `${name}（${label}）` : name;
      if (action === 'disconnect' && !window.confirm(`断开 ${title} 与灵枢的连接？记忆会保留。请退出并重开助手使更改生效。`)) return;
      if (action === 'switch' && !window.confirm(`让 ${title} 改用当前灵枢？原记忆会保留。请退出并重开助手使更改生效。`)) return;
      if (action === 'repair' && !window.confirm(`连接 ${title} 并移除灵枢在系统默认版添加的这条连接？记忆和其他设置都会保留。`)) return;
      const serial=++sequence;
      for (const button of box.querySelectorAll('button')) {
        button.disabled = true;
        button.textContent = action === 'status' ? `正在检查 ${name}…` : '正在处理…';
      }
      let result;
      try {
        const data = {host, action};
        if (action !== 'status' && target) data.target = target;
        if (['switch','disconnect','repair','associate','silence'].includes(action)) data.stamp = stamp;
        result = await request('assistant', data);
        if ((data.target && ['ready','available','existing'].includes(result.state)) ||
            (!['status','check'].includes(action) && ['busy','changed','conflict','unavailable'].includes(result.state))) {
          if(!active()||serial!==sequence||!box.isConnected)return;
          if (['busy','changed'].includes(result.state)) {
            for(const control of box.querySelectorAll('button'))control.textContent='连接刚有变化，正在重新检查…';
          }
          result = await request('assistant', {host, action:'status'});
        }
      } catch { result = {state:'unavailable'}; }
      if (!active()||serial!==sequence||!box.isConnected) return;
      box.replaceChildren();
      const waiting=new Set();
      const confirmed='已连接。已核对七个工具，助手已成功查询记忆状态。';
      const phases={
        answered:confirmed,
        listed:'已连接。已核对七个工具，助手已接收当前人格的工具清单。尚未查询记忆状态。',
        unknown:'已设置。有程序请求了工具清单，还未核实是否是 '+name+'。',
        conflict:'已设置。请先到人格管理核对人格来源。',
        restart:'已设置。人格或入口有变化，请重开助手确认。'
      };
      if(result.repair_note){
        const hint=document.createElement('small');
        hint.textContent=result.repair_note==='restored'?'已接回原人格的程序。请重开 '+name+'。':'连接发生变化，已重新核对。请查看下方状态。';
        box.append(hint);
      }
      const items = result.choices || [result];
      box.dataset.state = items[0].state;
      for (const item of items) {
        const {state} = item, suffix = item.label ? `（${item.label}）` : '';
        const row = document.createElement('div');
        row.dataset.state = state;
        if (item.label === '系统默认版') {
          const other = document.createElement('details'), summary = document.createElement('summary');
          summary.textContent = '我用的是系统默认版 DSH';
          other.open = item.target === target;
          other.append(summary, row);
          box.append(other);
        } else box.append(row);
        const button = document.createElement('button'), note = document.createElement('small');
        row.append(button, note);
        button.type = 'button';
        note.setAttribute('role', 'status');
        const ready = state === 'ready' || state === 'existing';
        const change = state === 'elsewhere' || state === 'moved';
        const remove = manage && state === 'ready';
        const next = remove ? 'disconnect' : change ? 'switch' : ['available','repair'].includes(state) ?
          (state === 'repair' ? 'repair' : 'connect') : 'status';
        button.className = ready ? 'btn' : 'btn primary';
        button.disabled = ready && !remove;
        button.textContent = (remove ? `断开 ${name}` : ready ? `✓ ${name} ${item.responded || item.phase==='listed' ? '已连接' : '已设置'}` :
          state === 'available' ? `连接 ${name}` : state === 'repair' ? '修复 DSH 连接' :
          item.recovery === 'choose' ? `${name} · 接回这个人格` :
          change ? `${state === 'moved' ? '更新' : '切换'} ${name} 连接` : `重新检查 ${name}`) + suffix;
        note.textContent = item.recovery === 'choose' ? '当前人格仍由另一份程序提供。确认后可改用已恢复的程序。' :
          item.recovery ? '程序已恢复。原连接尚未核实，设置仍保留，请重新检查。' :
          action === 'disconnect' && target === item.target && state === 'available' ?
          '已断开。退出并重开助手后生效，记忆仍保留。' : item.alternative ?
          '无法确认插件与当前程序同版。点「连接 DSH」直接接入，保留原插件和资料。旧资料不会自动导入。' : phases[item.phase] || (remove?'已设置。':'')+(messages[state] || '');
        button.onclick = () => run(next, item);
        if (state === 'ready' && manage!=='paused')waiting.add({item,button,note,suffix});
        if (manage === 'paused' && !remove) {
          button.hidden = true;
          note.textContent = name + suffix + (state === 'available' ? ' 未连接' : ' 当前未发现可断开的连接');
        }
        if (manage !== 'paused' && host === 'codex' && state === 'ready') {
          const extra = document.createElement('div'), explain = document.createElement('small');
          const toggle = document.createElement('button');
          extra.className='pr-suggest';
          toggle.className='btn';
          toggle.type='button';
          toggle.textContent=item.association_disabled?'移除联想设置':item.association?'停止自动联想':'允许自动联想';
          toggle.onclick=()=>run(item.association?'silence':'associate',item);
          explain.textContent=item.association ?
            '已为本机 Codex 设置自动联想。请重开助手，在新聊天中使用。' :
            '允许本机 Codex 在每次发送时把这句话交给灵枢，自动查找相关记忆。不会自动保存这句话。';
          if (item.association_disabled) {
            explain.textContent='Codex 已停用这条设置或入口有变动。仍可按需查记忆。';
          } else if (item.association_error) {
            explain.textContent = item.association_error === 'changed' ?
              '连接刚有变动。请重新核对后再点。' : item.association_error === 'disabled' ?
              'Codex 已停用这项功能或已有同类设置，已保留原样。仍可按需查记忆。' :
              '本机暂时无法核对 Codex 的联想功能，仍可按需查记忆。更新并重开 Codex 后可以再试。';
          }
          extra.append(explain);
          if (!item.association) {
            const details=document.createElement('details'), summary=document.createElement('summary');
            summary.textContent='查看将信任的只读操作';
            const rule=document.createElement('small');
            rule.textContent='UserPromptSubmit → lingshu · recall（kind=associate，cue 为当前输入）。每次最多等 3 秒，不执行命令，不改变七个工具的权限。';
            details.append(summary,rule);
            extra.append(details);
          }
          extra.append(toggle);
          row.append(extra);
        }
      }
      /** 功能名：观察本次设置的回执。适用条件：首页和连接管理页存在尚未回应的助手。
       * 子功能：同一助手每轮只读取一次，逐一比对目标、版次和七工具回执，只改状态文字。
       * 不适用条件：离开、断开或换配置即停，不覆盖断开按钮和用户输入。 */
      async function observe(){
        if(!active()||serial!==sequence||!box.isConnected)return;
        let reply;
        if(document.visibilityState!=='hidden'){
          try { reply=await request('assistant',{host,action:'status'}); }
          catch { /* 暂时读不到状态，保留当前的文字与操作。 */ }
        }
        if(!active()||serial!==sequence||!box.isConnected)return;
        if(reply&&!['busy','unavailable'].includes(reply.state)){
          const list=reply.choices||[reply];
          for(const row of waiting){
            const current=list.find(v=>v.target===row.item.target);
            if(current&&['busy','unavailable'].includes(current.state))continue;
            if(current?.state!=='ready'||current.stamp!==row.item.stamp){
              row.note.textContent='连接已变化，请重新打开连接页核对。';
              waiting.delete(row);
              row.button.disabled=true;
            }else{
              const connected=current.responded || current.phase==='listed';
              if(!manage)row.button.textContent='✓ '+name+(connected?' 已连接':' 已设置')+row.suffix;
              row.note.textContent=phases[current.phase] || '已设置。'+messages.ready;
            }
          }
        }
        if(waiting.size)setTimeout(observe,3500);
      }
      if(waiting.size)setTimeout(observe,2500);
    };
    checks.push(()=>run('check'));
    await run(manage==='paused'?'status':'check');
    if (!active()) return;
  }
  if(checkLinks)checkLinks.disabled=false;
}

/** 功能名：复制单项连接信息。适用条件：已生成只读字段或完整配置。
 * 子功能：剪贴板不可用时选中原文。不适用条件：不读取现有剪贴板或替用户执行命令。 */
async function copySetting(output, notice) {
  if (!output.value) return;
  try { await navigator.clipboard.writeText(output.value); notice('配置已复制'); }
  catch { output.select(); notice('请用系统复制快捷键复制已选文字'); }
}

/** 功能名：分行复制同一份 MCP 配置。适用条件：客户端按名称、命令和参数分别添加服务。
 * 子功能：按参数原始顺序显示，不加引号或额外转义。不适用条件：不生成宿主专属参数。 */
function showFields(box, text, notice) {
  const {command, args} = JSON.parse(text).mcpServers.lingshu;
  box.innerHTML = '<p>在助手里选「本地命令」或「stdio」。每个参数单独添加一行，无需加引号。</p>';
  const rows = [['名称', 'lingshu'], ['启动命令', command], ...args.map((arg, i) => [`第 ${i+1} 个参数`, arg])];
  for (const [label, value] of rows) {
    const row = document.createElement('div');
    row.className = 'pr-field';
    row.innerHTML = `<label>${label}<input readonly></label><button class="btn" aria-label="复制${label}">复制</button>`;
    const input = row.querySelector('input');
    input.value = value;
    row.querySelector('button').onclick = () => copySetting(input, notice);
    box.append(row);
  }
}

/** 功能名：连接助手。适用条件：本机已安装。
 * 子功能：管理两个助手，展开高级选项后按格式复制。不适用条件：不向其他程序提供自动配置。 */
async function connect(root, request, notice, active, load) {
  root.innerHTML = `<h1>连接 AI</h1><div data-pm-alert aria-live="polite"></div>${assistantPanel()}
    <h2>试着记一件事</h2><ol><li>在助手里说「请把这条存成共同记忆，读书会下雨时在一楼大厅见」。</li>
    <li>默认需要你同意。到「待我批准」看过内容，点「批准」。</li>
    <li>新开聊天，问「明天读书会碰上下雨，大家在哪里集合？」。只有这个聊天能看的便签会留在原聊天里。</li></ol>
    <details class="pr-advanced"><summary>其他助手与高级选项</summary>
    <p>只在其他客户端需要时选用下列格式。配置包含本机路径，请妥善保管。</p>
    <div class="pr-card"><div class="pr-bar"><select aria-label="客户端配置格式">
      <option value="mcpServers">通用 JSON</option><option value="fields">按字段复制 · 本地命令</option>
      <option value="toml">Codex · TOML</option><option value="vscode">VS Code · JSON</option>
    </select><button class="btn primary">${icon('copy')}复制 MCP 配置</button></div>
    <div class="pr-fields"></div><textarea rows="11" readonly aria-label="MCP 配置"></textarea></div>
    </details>`;
  const advanced = root.querySelector('.pr-advanced');
  const style = root.querySelector('select'), output = root.querySelector('textarea');
  const fields = root.querySelector('.pr-fields'), copy = advanced.querySelector('.pr-bar button');
  copy.onclick = () => copySetting(output, notice);
  style.onchange = async () => {
    const choice = style.value, separate = choice === 'fields';
    output.value = '';
    fields.replaceChildren();
    copy.disabled = true;
    copy.hidden = output.hidden = separate;
    try {
      const result = await request('config', {style:separate ? 'mcpServers' : choice});
      if (!active() || style.value !== choice) return;
      if (separate) showFields(fields, result.text, notice);
      else { output.value = result.text; copy.disabled = false; }
    } catch { if (active() && style.value === choice) notice('缺少运行组件，请检查安装包是否完整'); }
  };
  advanced.ontoggle = () => {
    if (advanced.open && !output.value && style.value !== 'fields') style.onchange();
  };
  watchSources(root,request,active,load);
  await bindAssistants(root, request, active, true);
}

/** 功能名：挂载本机单人格控制页。适用条件：已有 Studio 临时会话，非历史日期。
 * 子功能：按页处理开关、归属与配置，显示聊天标记供停用前核对，退出后丢弃旧请求。
 * 不适用条件：待批列表由独立的自动刷新入口管理。 */
export async function mountPersona({main, page, api, notice, load, person, active}) {
  const root = document.createElement('div');
  root.className = 'pr';
  root.innerHTML = '<p>正在核对当前记忆…</p>';
  main.append(root);
  /** 功能名：传送本机指令。适用条件：已打开实例。子功能：附工作台配置。不适用条件：不自动重试。 */
  const request = (command, input={}) => api('instance', {command, input});
  if (page === 'connect') return connect(root, request, notice, active, load);
  if (page === 'matters') return mountMatters(root, request, notice, active);
  if (page === 'tasks') return mountTasks(root, request, notice, active);
  if (page === 'contacts') return mountPeople(root, request, notice, active, person);
  if (page === 'directory') return mountDirectory(root, request, active, load);
  if (page === 'profile') return mountProfile(root, request, notice, active);
  const state = await request('dashboard');
  if (!active()) return;
  const {mode, records, conversations, pending} = state;
  /** 功能名：按需展开申请修改记录。适用条件：持有人核对已保存的原件。
   * 子功能：显示申请各版和最终人工修订。不适用条件：不经由助手或普通查询交付草稿。 */
  root.addEventListener('toggle',async event=>{
    const box=event.target;
    if(!box.matches('details[data-past]') || !box.open) return;
    const out=box.querySelector('div');
    out.textContent='正在读取修改历史…';
    try {
      const result=await request('draft_history',{id:box.dataset.past});
      if(!active() || !box.isConnected) return;
      out.innerHTML=priorDrafts(result);
      if (out.firstElementChild) out.firstElementChild.open=true;
      else out.textContent='这条记录没有可用的申请历史。';
    } catch {
      if(active()) out.textContent='暂时读不到申请历史，请收起后重试。';
    }
  },true);
  const jobs = new Map(conversations.map(x=>[x.job,x.label]));
  for (const item of records) {
    if (item.job) jobs.set(item.job,item.task);
    if (item.origin && item.author) jobs.set(item.origin,item.author);
  }
  if (page === 'persona') {
    root.innerHTML = `<div class="pr-bar"><h1>我的灵枢</h1>
      <button class="btn" data-action="view" data-id="directory">人格管理</button>
      <button class="btn" data-action="view" data-id="connect">${icon('plugin')}连接 AI</button></div>
      <div data-pm-alert aria-live="polite"></div>
      <p data-backup-live hidden role="status"><span></span></p>
      ${assistantPanel()}
      <section data-profile-home></section>
      <section class="pr-permission"><div><h2>记忆权限</h2>
      <p>${mode==='ask'?'AI 可以查询记忆。每次更改都由你批准。':'AI 可以直接更改记忆。原有待办仍需你处理。'}</p></div>
      <div class="pr-switch" role="group" aria-label="记忆权限">
      ${['ask','full'].map(m=>`<button data-v4="${m}" aria-pressed="${m===mode}" ${m===mode?'disabled':''}>${m==='ask'?'人类批准':'完全访问'}</button>`).join('')}</div></section>
      <div class="pr-stats">${[['全部记忆',records.length,'atlas'],['工作身份',jobs.size,'identities'],['待我批准',pending.length,'inbox']].map(([name,n,id])=>
        `<button data-action="view" data-id="${id}"><span>${name} ${icon('right',15)}</span><b>${n}</b></button>`).join('')}</div>
      <div class="pr-bar"><h2>最近记忆</h2><button class="btn" data-action="reload">${icon('refresh')}刷新</button></div>
      ${recent(records.filter(r=>!r.review_only).slice(0,10))}`;
    monitorBackup(root,request,active,true);
    void bindAssistants(root, request, active, false);
    void profileHint(root, request, active);
    watchSources(root,request,active,load);
  } else {
    const legacy = conversations.filter(x=>x.reason!=='host');
    const chats = new Map(conversations.map(x=>[x.chat_code,x.label]));
    for (const r of records) if (r.chat_code && !chats.has(r.chat_code)) chats.set(r.chat_code,r.author||r.task);
    const matters = new Map(records.filter(r=>r.matter).map(r=>[r.matter,r.matter_name]));
    const duplicates = new Set(), seen = new Set();
    for (const name of matters.values()) {
      if (seen.has(name)) duplicates.add(name);
      seen.add(name);
    }
    const undecided = conversations.some(item => item.reason === 'ambiguous' || item.reason === 'separate');
    root.innerHTML = `<h1>工作身份</h1><p>每个聊天有固定的聊天标记。当前身份随任务、对象和限制改变，仍是原人格和原权限。同一聊天能处理多个事项。你可以直接让助手改换角度，或在对应聊天旁点「纠正」。换聊天接手时，请它查阅已有成果。</p>
      <div class="pr-filters"><label>工作身份 <select aria-label="按工作筛选"><option value="">全部工作</option>${[...jobs].map(([key,name])=>`<option value="${h(key)}">${h(name)}</option>`).join('')}
        ${legacy.length?`<optgroup label="按原聊天查看">${legacy.map(x=>`<option value="chat.${h(x.chat_code)}">${h(x.label)} · ${h(x.chat_code)}</option>`).join('')}</optgroup>`:''}</select></label>
      <label>会话 <select aria-label="按会话筛选"><option value="">全部会话</option>${[...chats].map(([code,label])=>`<option value="${h(code)}">${h(label)} · ${h(code)}</option>`).join('')}</select></label>
      <label>事项 <select aria-label="按事项筛选"><option value="">全部事项</option>${[...matters].map(([key,name])=>`<option value="${h(key)}">${h(name)}${duplicates.has(name)?' · '+h(key.slice(-6)):''}</option>`).join('')}</select></label>
      <button class="btn" type="button" data-clear-filters>清除筛选</button></div>
      <p data-selected-scope role="status"></p>
      <details ${undecided || conversations.some(x=>x.reason==='host') ? 'open' : ''}><summary>会话与匹配依据 · ${conversations.length}</summary>
      <p>问助手「这个聊天正在做什么工作？聊天标记是什么？」再对照下方标记。无需复制或填写凭据。</p>
      <p>聊天标记只说明连接的是哪段聊天，不能判断电脑前是谁。找不到连接时，请在助手中重新打开原聊天，或新开聊天继续其他工作。原来的记忆会保留。</p>
      ${conversations.some(x=>x.reason!=='host')?'<p>旧版或无法识别聊天的其他助手中，一个窗口可能误开多个会话。请按聊天标记核对，用上方「按原聊天查看」找回原记录。新聊天不能读取旧聊天的私有记忆和待批。纠正旧工作只影响以后的记录。</p>':''}
      <p>会话凭据泄露时，请停用对应会话。新聊天会自动换用新凭据，旧聊天的私有内容仍由你保管。</p>
      ${conversations.map((item,n)=>`<div class="pr-bar" data-row="${n}"><span>${h(item.label)} · ${reasons[item.reason]}<small class="pr-chat-code">聊天标记 ${h(item.chat_code)}</small><small>${h(new Date(item.created).toLocaleString('zh-CN'))}</small></span>
      <div class="pr-role"><span>当前身份 <b>${h(item.work_role.role)}</b></span>
        <small>${h([item.work_role.via, ...item.work_role.conditions].join(' · '))}</small>
        <details><summary>纠正</summary>
        <p>只对这个聊天在相同条件下生效。不会修改原件、人格或权限。</p>
        <div class="pr-actions">${[...state.roles,'auto'].map(role=>
          `<button type="button" class="btn" data-v4="role" data-role="${h(role)}">${role==='auto'?'恢复自动识别':h(role)}</button>`).join('')}</div></details>
      </div>
      <div class="pr-job-actions">${item.reason!=='host' && state.choices.length > 1 ? '<button class="btn" data-v4="pick">选择已有工作</button>' : ''}
      <button class="btn" data-v4="revoke">停用会话</button></div>
      ${item.reason==='host'?'':`<div class="pr-job-edit"><input value="${h(item.name)}" aria-label="调整工作" maxlength="80"><button class="btn" data-v4="correct">纠正</button></div>`}</div>`).join('')}</details>
      <h2>工作记录</h2><div class="pr-history">${recent(records)}</div>`;
    const filters = [...root.querySelectorAll('.pr-filters select')];
    /** 功能名：交叉筛选本人格的原件。适用条件：持有人工作身份页。
     * 子功能：保留原作者和旧工作入口，显示工作、会话、事项交集。不适用条件：不变更 AI 读取范围或记忆归属。 */
    function filterRecords() {
      const [job,chat,matter] = filters.map(el=>el.value);
      const matches = records.filter(r=>(!job || r.job===job || r.origin===job || r.chat_code && job===`chat.${r.chat_code}`) &&
        (!chat || r.chat_code===chat) && (!matter || r.matter===matter));
      root.querySelector('.pr-history').innerHTML = recent(matches);
      root.querySelector('[data-selected-scope]').textContent = '当前人格 · ' +
        filters.map(el=>el.selectedOptions[0].textContent).join(' · ') + ' · ' + matches.length + ' 条';
    }
    for (const el of filters) el.onchange=filterRecords;
    root.querySelector('[data-clear-filters]').onclick=()=>{ for(const el of filters) el.value=''; filterRecords(); };
    filterRecords();
  }
  root.onclick = async event => {
    const button = event.target.closest('[data-v4]');
    if (!button || !active() || root.hasAttribute('aria-busy')) return;
    const cmd = button.dataset.v4, row = button.closest('[data-row]');
    root.setAttribute('aria-busy','true');
    try {
      if (cmd === 'ask' || cmd === 'full') {
        await request('switch', {mode:cmd, expected:state.revision});
      } else if (cmd === 'role') {
        const who = conversations[+row.dataset.row];
        const changed = await request('correct_role', {sid:who.sid, expected:who.work_role.revision, role:button.dataset.role});
        notice('当前身份为' + changed.role + '。只影响这个聊天的当前场景。');
      } else if (cmd === 'revoke') {
        const who = conversations[+row.dataset.row];
        if (!window.confirm(`停用「${who.name}」在 ${new Date(who.created).toLocaleString('zh-CN')} 开启的会话（聊天标记 ${who.chat_code}）？旧凭据立即失效，已有记忆保留。未处理的申请只能拒绝。这个操作不能撤销。`)) return;
        await request('revoke', {sid:who.sid, expected:who.job});
        notice('会话已停用。请在助手里新开聊天。');
      } else if (cmd === 'pick') {
        const who = conversations[+row.dataset.row];
        root.querySelector('.pr-choose')?.remove();
        const chooser = document.createElement('div');
        chooser.className = 'pr-choose';
        chooser.innerHTML = `<select aria-label="要继续的工作"><option value="">请选择</option>
          ${state.choices.filter(x => x.job !== who.job).map(x => `<option value="${h(x.job)}">${h(x.name)}${x.created?' · '+h(new Date(x.created).toLocaleString('zh-CN')):''}</option>`).join('')}
          </select><button class="btn primary" data-v4="choose">继续这项工作</button>`;
        row.querySelector('.pr-job-edit').before(chooser);
        chooser.querySelector('select').focus();
        return;
      } else if (cmd === 'choose') {
        const who = conversations[+row.dataset.row], target = row.querySelector('select').value;
        if (!target) return notice('请先在这一行选择要继续的工作。');
        await request('correct', {sid:who.sid, expected:who.job, target});
        notice('已切换工作。原记录不移动，请让助手重新查找。');
      } else if (cmd === 'correct') {
        const who = conversations[+row.dataset.row];
        await request('correct', {sid:who.sid, expected:who.job, task:row.querySelector('input').value});
      }
      if (active()) await load();
    } catch { notice('操作未确认，请刷新后核对版本和当前状态'); }
    finally { root.removeAttribute('aria-busy'); }
  };
}
