import { identify,notesOnly } from './duty.js';
import { sessionPost } from './transport.js';
import { icon as i, esc as h, logo } from './icons.js';
import { parts, actions, scopeLabel, when, rowsOf, detailOf, originalOf, timelineOf } from './managed-view.js';

/** 功能名：生成限定的选择项。适用条件：服务器已确认范围。子功能：转义标签和选项值。不适用条件：自行增加范围。 */
function choices(entries, selected) {
  return entries.map(([k, label]) => `<option value="${h(k)}" ${selected === k ? 'selected' : ''}>${h(label)}</option>`).join('');
}

/** 功能名：准备受管界面。适用条件：已选择受管模式。
 * 子功能：固定查找、筛选、阅读和编辑区域。不适用条件：请求账户目录或显示个人示例。 */
function layout() {
  return `<div class="vm-shell">
    <header class="vm-top"><div class="vm-brand">${logo}<strong>灵枢</strong><span>受管记忆</span></div>
      <div class="vm-account">${i('lock',16)}<span id="vm-account">核对账户中</span></div>
      <button class="sq-start" data-vm="self" hidden>${i('contacts',17)} 自我六问</button>
      <button class="vm-primary" data-vm="add" hidden>${i('plus')} 新增记忆</button></header>
    <main class="vm-space" id="main">
      <section class="vm-directory" aria-label="记忆目录">
        <form id="vm-search" role="search">
          <div class="vm-lookup">${i('search',20)}<input type="search" maxlength="128" autocomplete="off" aria-label="搜索标题、正文或旧库线索" placeholder="搜正文、标签、别名或功能名" />
            <button type="submit" title="搜索" aria-label="搜索">${i('arrow')}</button></div>
          <div class="vm-facets"><label>${i('folder',16)}<select id="vm-scope" aria-label="读取范围"></select>${i('down',14)}</label>
            <label>${i('box',16)}<select id="vm-part" aria-label="记忆分类"><option value="">全部分类</option>${choices(Object.entries(parts))}</select>${i('down',14)}</label></div>
          <details id="vm-conditions">
            <summary><span>日期、用途与旧件条件</span><small id="vm-applied">不限</small>${i('down',14)}</summary>
            <div class="vm-criteria">
              <label>日期依据<select id="vm-date-by">
                <option value="known">本版记入日 · UTC</option>
                <option value="occurred">事件发生日</option>
              </select></label>
              <label>用途<input id="vm-purpose" maxlength="64" autocomplete="off" placeholder="精确匹配"></label>
              <label>起始日<input type="date" id="vm-since" min="0001-01-01" max="9999-12-31"></label>
              <label>截止日<input type="date" id="vm-through" min="0001-01-01" max="9999-12-31"></label>
            </div>
            <div class="vm-criteria vm-old-filters">
              <label>旧件观测位置<input id="vm-position" maxlength="128" placeholder="如 海岸" autocomplete="off"></label>
              <label>观测工具<input id="vm-tool" maxlength="128" placeholder="如 望远镜" autocomplete="off"></label>
              <label>旧件观测日 · UTC<input type="date" id="vm-observed" min="0001-01-01" max="9999-12-31"></label>
              <small>只排除明确不符的旧件。缺条件时请查原件。</small>
            </div>
            <div class="vm-apply"><button type="button" class="vm-link" data-vm="reset-conditions">清除条件</button>
              <button type="submit" class="vm-primary">应用筛选</button></div>
          </details>
          <p id="vm-rebuild" role="status" hidden>旧词目录缺失或未同步，当前只查标题和正文。请整户维护者在副本上重建索引。</p>
          <p id="vm-duty" hidden></p>
          <p id="vm-upgrade" role="status" hidden>旧格式仅可查阅。请持有人先备份整个目录，再在副本上运行 <code>lingshu1 originals managed plan</code>。</p>
          <div class="vm-filters" role="group" aria-label="验证状态">
            <button type="button" data-vm="filter" value="" aria-pressed="true">全部</button>
            <button type="button" data-vm="filter" value="unverified" aria-pressed="false">未验证</button>
            <button type="button" data-vm="filter" value="verified" aria-pressed="false">已验证</button>
          </div>
        </form>
        <div id="vm-summary"></div>
        <div id="vm-items" aria-label="当前页"></div>
        <footer id="vm-pages"></footer>
      </section>
      <article class="vm-page" id="vm-detail" tabindex="-1" aria-label="记忆详情"></article>
    </main>
    <div class="vm-toast" hidden role="status" aria-live="polite"></div>
    <dialog id="vm-box" aria-labelledby="vm-dialog-title"></dialog>
  </div>`;
}

/** 功能名：选择操作字段。适用条件：具备相应写入或审阅权。
 * 子功能：只允许新建时选范围，核准需填理由和证据，撤回说明完整影响。不适用条件：改动范围或自动署名。 */
function fields(action, current, writable, scope, part) {
  if (action === 'add' || action === 'edit') {
    const row = action === 'edit' ? current : null;
    return `${row ? '<p>订正将创建一个未验证的新版本，保留之前的原件。</p>' :
      `<div class="vm-pair"><label>保存范围<select name="scope" required>${choices([['','请选择范围'], ...writable.map(s => [s, scopeLabel(s)])], writable.includes(scope) ? scope : writable.length === 1 ? writable[0] : '')}</select></label>
        <label>分类<select name="part">${choices(Object.entries(parts), part || 'diary')}</select></label></div>`}
      <label>标题<input name="title" maxlength="96" required value="${h(row?.title)}"></label>
      <div class="vm-pair">
        <label>事件发生日（可选）<input type="date" name="occurred_on" min="0001-01-01" max="9999-12-31" value="${h(row?.occurred_on)}"></label>
        <label>用途（可选）<input name="purpose" maxlength="64" placeholder="如 项目验收" value="${h(row?.purpose)}"></label>
      </div>
      <label>正文<textarea name="content" rows="7" required maxlength="16000"></textarea></label>
      <p>保存后为未验证，仅供查证。请勿记录密钥或密码。</p>`;
  }
  if (action === 'withdraw') return '<p>撤回后，所有读者将无法再查阅本条、旧版本和旧库原件。本机仍保留记录和回执。此操作无法从页面撤销。</p>';
  const verify = action === 'verify';
  return `<p>${verify ? '请先独立核对来源、适用时间、条件和相反证据。本次核准只对下方版本有效。' : '重新核验会把当前内容标为未验证，停止主动调阅。'}</p>
    <p class="vm-check-version">本版 · ${h(current.version.slice(0,12))}　${when(current.known_at)}</p>
    <label>${verify ? '核准依据' : '重新核验原因'}<textarea name="basis" required rows="3" maxlength="1024"></textarea></label>
    ${verify ? '<label>独立证据引用<input name="evidence" required maxlength="512" placeholder="例如，公告编号或核验回执"></label>' : ''}`;
}

/** 功能名：挂载受管记忆工作台。适用条件：本机页面已绑定唯一会话。
 * 子功能：复核入口默认显示未验证条目，写入确认与版本绑定，权限改变后清空画面。不适用条件：同步、发证或自动审阅。 */
function mountManaged() {
  document.title = '受管记忆 · 灵枢 1.0';
  document.body.className = 'vm';
  document.body.innerHTML = layout();
  /** 功能名：选取页面元素。适用条件：当前受管页面。子功能：按选择器取首项。不适用条件：等待跨文档元素。 */
  const $ = s => document.querySelector(s);
  const input = $('#vm-search input'), scope = $('#vm-scope'), part = $('#vm-part');
  const panel = $('#vm-detail'), list = $('#vm-items'), box = $('#vm-box'), toast = $('.vm-toast');
  const conditions = $('#vm-conditions');
  let filters = {};
  const compact = window.matchMedia('(max-width: 820px)');
  let active = true, serial = 0, state, item, history = [], writable = [], offset = 0;
  let view = 'get', status = '', noteTimer, polling = false, submitting = false, refreshOnClose = false, tick;

  /** 功能名：请求一项确定操作。适用条件：受管模式。子功能：不发送任何身份参数。不适用条件：授权与判真。 */
  const call = (action, params = {}) => sessionPost({ op: 'managed', action, params });

  /** 功能名：显示短提示。适用条件：页面仍有效。子功能：替换上一条提示，定时隐藏。不适用条件：代替持久回执。 */
  function notify(text) {
    clearTimeout(noteTimer);
    toast.textContent = text;
    toast.hidden = false;
    noteTimer = setTimeout(() => { toast.hidden = true; }, 4400);
  }

  /** 功能名：停止显示旧内容。适用条件：授权改变或读取状态不可确定。
   * 子功能：清空详情、弹窗和待处理结果，允许重新连接。不适用条件：代替服务端撤权。 */
  function stop() {
    active = false;
    serial++;
    clearInterval(tick);
    state = item = null;
    history = [];
    if (box.open) box.close();
    document.body.innerHTML = `<main class="vm-stop">${logo}<h1>已停止显示记忆</h1>
      <p>读取资格已变化，或暂时无法核对。请确认当前会话和权限后重新连接。</p>
      <button class="vm-primary" id="vm-retry">${i('refresh')} 重新连接</button></main>`;
    $('#vm-retry').onclick = () => location.reload();
  }

  /** 功能名：处理读取失败。适用条件：读取未成功。
   * 子功能：状态变更重新查询，身份和通信错误停止显示。不适用条件：无条件重试写入。 */
  function failed(e, epoch) {
    if (!active || epoch !== serial) return;
    if (e.code === 'stale_snapshot') {
      notify('资料已变化，已重新读取。');
      refresh();
    } else stop();
  }

  /** 功能名：更新目录与页脚。适用条件：本次查询已经完成。
   * 子功能：标记岗位、任务密级、本页件数和核准进度，锁定宿主指定的审阅范围。不适用条件：用本页推算总量。 */
  function drawList() {
    const {subject, account, session, scopes, hits, truncated} = state;
    $('#vm-account').textContent = `${subject} · ${session}`;
    $('#vm-account').title = `账户 ${account}　主体 ${subject}　会话 ${session}`;
    $('#vm-duty').hidden=!state.duty;
    if (state.duty) {
      const options = Object.values(scopes).flat();
      const write = options.includes('write') ? (notesOnly(state.duty) ? '仅追加日记' : '同级写入') : '';
      const rights = [write, options.includes('review') ? '同级复核' : ''].filter(Boolean);
      $('#vm-duty').textContent = identify(state.duty) + ' · ' + (rights.join('、') || '只读');
    } else $('#vm-duty').textContent = '';
    $('#vm-upgrade').hidden = state.markdown !== false;
    $('#vm-rebuild').hidden = state.legacy_index !== 'rebuild_required';
    writable = Object.keys(scopes).filter(s => scopes[s].includes('write'));
    $('[data-vm="add"]').hidden = !writable.length;
    $('[data-vm="self"]').hidden = !state.self_view;
    const last = scope.value;
    scope.disabled = !!state.review_scope;
    const ranges = Object.keys(scopes).map(s => [s, scopeLabel(s)]);
    if (state.review_scope) {
      scope.innerHTML = choices(ranges, state.review_scope);
      $('.vm-brand span').textContent = '待我复核';
    } else scope.innerHTML = choices([['', '全部范围'], ...ranges], last);
    const ok = hits.filter(x => x.verification === 'verified').length;
    $('#vm-summary').innerHTML = `<span>本页 ${hits.length} 条</span><span class="vm-progress">${hits.length ? `<meter min="0" max="${hits.length}" value="${ok}" aria-label="本页已验证"></meter>${ok} 条已验证` : ''}</span>`;
    list.innerHTML = rowsOf(hits) || `<div class="vm-empty">${i('search',28)}<b>没有符合条件的记录</b>
        <button class="vm-link" data-vm="clear">清空筛选</button></div>`;
    list.scrollTop = 0;
    $('#vm-pages').innerHTML = `<button data-vm="prev" aria-label="上一页" ${!offset ? 'disabled' : ''}>${i('left')}</button>
        <span>第 ${offset/12+1} 页</span><button data-vm="next" aria-label="下一页" ${!truncated ? 'disabled' : ''}>${i('right')}</button>
        <button data-vm="refresh" aria-label="刷新" title="刷新">${i('refresh',16)}</button>`;
  }

  /** 功能名：绘制选中记录。适用条件：已取得匹配版本。
   * 子功能：分开原文、版本和旧件，固定选择状态。不适用条件：历史版执行写入。 */
  function drawArticle(body) {
    const old = item.origin === 'legacy';
    panel.innerHTML = `<header class="vm-head"><button class="vm-back" data-vm="back">${i('left')} 目录</button>
      <div class="vm-caption">${i(item.part,18)} ${parts[item.part]} <span>·</span> ${old ? '旧库迁入' : '本库记录'}${state.markdown ? ' · Markdown 原件' : ' · 旧格式只读'}</div>
      <h1 dir="auto">${h(item.title)}</h1>
      <nav aria-label="查阅方式">${[['get', item.current ? '记忆详情' : '历史版本'],['history','版本记录'],...(old ? [['original','旧库原件']] : [])].map(([v,label]) =>
      `<button data-vm="${v}" aria-pressed="${view===v}">${label}</button>`).join('')}</nav></header>${body}`;
  }

  /** 功能名：按需查阅。适用条件：已有目录快照。
   * 子功能：按岗位收起不可用操作，按号查当前、历史、旧原件，过时响应丢弃。不适用条件：跨权限继续浏览缓存。 */
  async function show(id, kind = 'get', version, expand = false, older = false) {
    if (!active || !state) return;
    const epoch = ++serial;
    if (expand) {
      document.body.classList.add('vm-open');
      panel.focus({ preventScroll: true });
    }
    list.querySelectorAll('.vm-row').forEach((el,k) =>
      el.setAttribute('aria-current', String(state.hits[k].id === id)));
    panel.innerHTML = '<p class="vm-empty">正在核对原文…</p>';
    const params = { snapshot: state.snapshot, id };
    if (version) params.version = version;
    if (older) params.before = history.at(-1).version;
    try {
      const response = await call(kind, params);
      if (epoch !== serial || !active) return;
      view = kind;
      if (kind === 'get') {
        item = response.item;
        const rights=state.scopes[item.scope];
        const permitted=!state.duty ? rights : state.duty.level!==item.classification?.level ? [] :
          rights.filter(k=>k!=='write'||!notesOnly(state.duty));
        drawArticle(detailOf(item, permitted));
      } else if (kind === 'history') {
        history = (older ? history : []).concat(response.versions);
        drawArticle(timelineOf(history, response.truncated));
        if (older) panel.querySelector('.vm-body').scrollTop = panel.querySelector('.vm-body').scrollHeight;
      } else drawArticle(originalOf(response));
    } catch (e) { failed(e, epoch); }
  }

  /** 功能名：刷新目录。适用条件：筛选、翻页、订正或外部版本变化。
   * 子功能：先移除旧内容再查，保留同一次检索的翻页标记。不适用条件：沿用过期页码或拿预览当原文。 */
  async function refresh(next = 0, preferred = null) {
    if (!active || submitting) return;
    const epoch = ++serial;
    const args = { query: input.value.trim(), scope: scope.value || null, part: part.value || null,
      verification: status || null, ...filters, offset: next };
    if (next) args.snapshot = state?.snapshot;
    state = item = null;
    history = [];
    if (!preferred) document.body.classList.remove('vm-open');
    list.innerHTML = '<div class="vm-empty">正在读取目录…</div>';
    panel.replaceChildren();
    $('#vm-summary').replaceChildren();
    $('#vm-pages').replaceChildren();
    try {
      const result = await call('list', args);
      if (epoch !== serial || !active) return;
      state = result;
      offset = next;
      drawList();
      const match = result.hits.find(r => r.id === preferred);
      const row = match || result.hits[0];
      if (!match) document.body.classList.remove('vm-open');
      if (row && (!compact.matches || match)) await show(row.id, 'get', undefined, Boolean(match));
      if (!row) panel.innerHTML = `<div class="vm-empty">${i('notebook',44)}<b>这里会显示原文与审阅依据</b>
        <span>从左侧选择一条可读记忆。</span></div>`;
    } catch (e) { failed(e, epoch); }
  }

  /** 功能名：保留冲突草稿。适用条件：同一份仍可读的记录已被别人修改。
   * 子功能：锁定过期提交，保留可复制的输入，关闭后重新读取目录。不适用条件：撤权或撤回后保留内容。 */
  function changed(form) {
    refreshOnClose = true;
    form.querySelectorAll('button').forEach(b => { b.disabled = b.type === 'submit'; });
    const error = form.querySelector('.vm-error');
    error.textContent = '此记录已变化，无法继续提交。可先复制输入内容，再关闭窗口核对最新版本。';
    error.hidden = false;
  }

  /** 功能名：展开确认表单。适用条件：已取得当前版本和操作权。
   * 子功能：固定目标和版本，单独确认，保存后重新检索。不适用条件：跳过服务端权限与版本复查。 */
  function openDialog(action, defaults=null) {
    if (!state || submitting || (action !== 'add' && (!item?.current || view !== 'get'))) return;
    const target = item;
    if (action === 'edit' && target.content.length > 16000) {
      notify('此原件超过订正字数上限。请保留原文，另建一条记录。');
      return;
    }
    const title = actions[action], danger = action === 'withdraw';
    const token = crypto.randomUUID();
    box.innerHTML = `<form autocomplete="off">
      <header><h2 id="vm-dialog-title">${title}</h2><button type="button" data-vm="cancel" aria-label="关闭">${i('close')}</button></header>
      ${action !== 'add' ? `<strong>${h(target.title)}</strong>` : ''}
      ${state.duty ? `<p>${h(identify(state.duty))} · 此次操作仅适用于当前任务。</p>` : ''}
      ${fields(action,target,writable,scope.value,part.value)}
      <p class="vm-error" role="alert" hidden></p><footer>
        <button type="button" data-vm="cancel">取消</button>
        <button class="${danger ? 'vm-danger' : 'vm-primary'}" type="submit">${action === 'add' ? '保存为未验证' : '确认' + title}</button>
      </footer></form>`;
    const form = box.querySelector('form'), error = box.querySelector('.vm-error');
    form.dataset.action = action;
    if(action==='add' && notesOnly(state.duty)) {
      form.elements.part.innerHTML=choices([['diary',parts.diary]],'diary');
    }
    if (action === 'add' && defaults) {
      form.elements.scope.value = 'self:' + state.subject;
      form.elements.part.value = defaults[2];
      form.elements.purpose.value = defaults[1];
    }
    if (action === 'edit') form.elements.content.value = target.content;
    form.onsubmit = async e => {
      e.preventDefault();
      if (submitting || !active || !box.open || form.querySelector('[type=submit]').disabled) return;
      const data = { token, ...Object.fromEntries(new FormData(form)) };
      if (action === 'add' || action === 'edit') {
        data.purpose = data.purpose.trim();
        for (const field of ['purpose', 'occurred_on']) {
          if (!data[field]) {
            if (action === 'edit' && target[field]) data[field] = null;
            else delete data[field];
          }
        }
      }
      if (action !== 'add') Object.assign(data, { id: target.id, expected: target.version, scope: target.scope });
      submitting = true;
      form.querySelectorAll('button').forEach(b => { b.disabled = true; });
      try {
        const {receipt} = await call(action, { data, confirmed: true });
        if (!active) return;
        refreshOnClose = false;
        box.close();
        if (action === 'add') clear();
        notify(danger ? '已撤回，已停止交付本条及其历史。' :
          receipt.committed_state === 'verified' ? '已核准当前版本。' : '已保存，当前版本未验证。');
        submitting = false;
        await refresh(0, danger ? null : receipt.id);
      } catch (failure) {
        submitting = false;
        if (!active) return;
        if (['stale_snapshot','state','token_conflict'].includes(failure.code)) {
          changed(form);
        } else if (['content','basis','evidence','invalid','clock','version','date','purpose'].includes(failure.code)) {
          form.querySelectorAll('button').forEach(b => { b.disabled = false; });
          error.textContent = failure.code === 'clock' ? '请核对本机时间，不能倒序写入。' :
            '请核对输入。标题不能有首尾空白，证据须独立于本条编号。';
          error.hidden = false;
        } else stop();
      } finally { submitting = false; }
    };
    box.showModal();
    box.querySelector(danger ? 'footer [data-vm="cancel"]' : 'input, textarea, select')?.focus();
  }

  /** 功能名：切换核验分类。适用条件：选择筛选标签。子功能：同步可访问标记。不适用条件：改写验证状态。 */
  function filter(value) {
    status = value;
    document.querySelectorAll('[data-vm="filter"]').forEach(b => b.setAttribute('aria-pressed', String(b.value === status)));
  }

  /** 功能名：应用受管目录条件。适用条件：用户提交或清除筛选。
   * 子功能：闭合日期范围，区分记录日、发生日与观测日，独立保存已应用条件以供翻页。不适用条件：更改身份。 */
  function applyConditions(reset = false) {
    const first = $('#vm-since'), last = $('#vm-through'), use = $('#vm-purpose'), by = $('#vm-date-by');
    if (reset) {
      first.value = last.value = use.value = '';
      $('#vm-position').value = $('#vm-tool').value = $('#vm-observed').value = '';
      by.value = 'known';
    }
    if (first.value && last.value && first.value > last.value) {
      conditions.open = true;
      last.focus();
      notify('截止日应在起始日当天或之后。');
      return false;
    }
    filters = {};
    const text = [];
    if (first.value || last.value) {
      filters.date_by = by.value;
      if (first.value) filters.since = first.value;
      if (last.value) filters.through = last.value;
      const span = first.value === last.value ? first.value :
        (first.value || '最早') + ' 至 ' + (last.value || '不限');
      text.push((by.value === 'known' ? '记入 · UTC ' : '发生 ') + span);
    }
    if (use.value.trim()) {
      filters.purpose = use.value.trim();
      text.push(filters.purpose);
    }
    for (const [id, key, label] of [
      ['vm-position', 'observation_position', '位置'], ['vm-tool', 'observation_tool', '工具'],
      ['vm-observed', 'observed_on', '观测日 UTC'],
    ]) {
      const value = $('#' + id).value.trim();
      if (value) {
        filters[key] = value;
        text.push(label + ' ' + value);
      }
    }
    const summary = $('#vm-applied');
    summary.textContent = text.join(' / ') || '不限';
    summary.title = summary.textContent;
    if (conditions.open) {
      conditions.open = false;
      conditions.querySelector('summary').focus();
    }
    return true;
  }

  /** 功能名：重置筛选。适用条件：清空或新增。子功能：重置查询及分类。不适用条件：修改权限。 */
  function clear() {
    input.value = scope.value = part.value = '';
    applyConditions(true);
    filter('');
  }

  /** 功能名：复查会话。适用条件：本机页面打开时或恢复可见时。
   * 子功能：授权失效时清空，版本变化时重查或阻止旧表单提交。不适用条件：凭定时器授权。 */
  async function watch() {
    if (!active || polling || submitting || !state) return;
    polling = true;
    const epoch = serial;
    try {
      const {snapshot} = await call('watch');
      if (!active || epoch !== serial || submitting) return;
      if (snapshot !== state?.snapshot) {
        if (box.open) {
          refreshOnClose = true;
          list.replaceChildren();
          panel.replaceChildren();
          const form = box.querySelector('form');
          if (form.dataset.action !== 'add') {
            const {item: latest} = await call('get', {id: item.id, snapshot});
            if (active && box.open && form.isConnected && epoch === serial && !submitting &&
                latest.version !== item.version) changed(form);
          }
          return;
        }
        notify('账本有变更，已更新目录。');
        await refresh();
      }
    } catch (err) {
      if (active && epoch === serial && err.code !== 'stale_snapshot') stop();
    }
    finally { polling = false; }
  }

  $('#vm-search').onsubmit = ev => { ev.preventDefault(); if (applyConditions()) refresh(); };
  input.onsearch = () => { if (!input.value) refresh(); };
  scope.onchange = part.onchange = () => refresh();
  box.oncancel = e => { if (submitting) e.preventDefault(); };
  box.onclose = () => {
    if (box.open) return;
    box.replaceChildren();
    if (refreshOnClose && active) {
      refreshOnClose = false;
      refresh();
    }
  };
  document.body.addEventListener('click', async e => {
    const el = e.target.closest('[data-vm]');
    if (!active || !el || el.disabled || submitting) return;
    const op = el.dataset.vm;
    if (op === 'filter') { filter(el.value); refresh(); }
    if (op === 'refresh') refresh();
    if (op === 'clear') { clear(); refresh(); }
    if (op === 'reset-conditions') { applyConditions(true); refresh(); }
    if (!state) return;
    if (op === 'self' && state.self_view) {
      const epoch = serial;
      try {
        const { openSelf } = await import('./self-view.js');
        if (!active || epoch!==serial || !state || document.querySelector('dialog[open]')) return;
        const canWrite=writable.includes('self:'+state.subject);
        openSelf({call, create:canWrite ? defaults=>openDialog('add',defaults) : null});
      } catch {
        if (active) notify('六问页面未能打开，请刷新后重试。');
      }
      return;
    }
    if (op === 'select') show(state.hits[Number(el.dataset.row)].id, 'get', undefined, true);
    if (op === 'next') refresh(offset + 12);
    if (op === 'prev') refresh(offset - 12);
    if (op === 'back') {
      document.body.classList.remove('vm-open');
      list.querySelector('[aria-current="true"]')?.focus();
    }
    if (op === 'version') show(item.id, 'get', history[Number(el.dataset.row)].version);
    if (op === 'latest' || op === 'get') show(item.id);
    if (op === 'original' || op === 'history') show(item.id, op);
    if (op === 'older') show(item.id,'history',undefined,false,true);
    if (op === 'cancel') box.close();
    if (['add','edit','verify','reopen','withdraw'].includes(op)) openDialog(op);
  });
  compact.addEventListener('change', () => {
    if (active && !compact.matches && state?.hits.length && !item) show(state.hits[0].id);
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) watch(); });
  window.addEventListener('pageshow', ev => { if (ev.persisted) watch(); });
  tick = setInterval(watch, 4000);
  if (location.hash === '#review') filter('unverified');
  refresh();
}

mountManaged();
