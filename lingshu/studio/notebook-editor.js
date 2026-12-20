// Never determine a citation by looking up the first occurrence of a string.
import { esc as h, icon } from './icons.js';
import { codeLabels } from './record-list.js';
import { ui } from './locale.js';

const t = ui.notebook;
export const categories = ['key', 'goal', 'constraint', 'progress', 'question', 'next'];
/** 功能名：生成笔记选项。适用条件：值与名称已分开。子功能：转义并标明默认选择。不适用条件：不校验归属。 */
export const option = (v, label, yes) =>
  `<option value="${h(v)}" ${yes ? 'selected' : ''}>${h(label)}</option>`;
/** 功能名：生成笔记操作按钮。适用条件：操作和附加属性由页面提供。子功能：附图标并转义标题。不适用条件：不接收外部原始属性。 */
export const button = (key, text, image, cls = '', extra = '') =>
  `<button type="button" class="btn ${cls}" data-note="${key}" ${extra}>${image ? icon(image, 16) : ''}${h(text)}</button>`;
/** 功能名：提醒笔记格式变化。适用条件：首次保存前可展示备份提示。子功能：在个人库提示旧版读取限制。不适用条件：不执行迁移。 */
export const upgrade = (data) =>
  data.demo
    ? ''
    : '<p class="caution nb-upgrade">首次保存笔记或阅读位置前请备份资料库，旧版不能打开写入新记录的资料库。</p>';

/** 功能名：定位本次摘录。适用条件：已知原件节点及精确正文。
 * 子功能：无划选时取全文，有划选时核对两端和正文，按字符数计算起点。不适用条件：拒绝跨原件和纯空白选区。 */
function selection(node, body) {
  const selected = window.getSelection();
  if (!selected?.rangeCount || selected.isCollapsed) return { start: 0, quote: body };
  const range = selected.getRangeAt(0);
  if (!node.contains(range.startContainer) || !node.contains(range.endContainer)) return null;
  const prefix = range.cloneRange();
  prefix.selectNodeContents(node);
  prefix.setEnd(range.startContainer, range.startOffset);
  const quote = range.toString();
  if (!quote.trim() || node.textContent !== body) return null;
  return { start: [...prefix.toString()].length, quote };
}

/** 功能名：呈现原文及引文位置。适用条件：已有正文与可选的原始字符区间。
 * 子功能：按文字展示，区间和引文都相符时才标记并滚动到该处。不适用条件：不凭相同文字寻找其他位置。 */
export function renderOriginal(node, body, mark) {
  // textContent preserves CRLF. HTML parsing would change offsets after the first break.
  node.textContent = body;
  if (!mark) return;
  const chars = [...body];
  if (chars.slice(mark.start, mark.end).join('') !== mark.quote) return;
  const highlighted = document.createElement('mark');
  highlighted.textContent = mark.quote;
  node.replaceChildren(
    chars.slice(0, mark.start).join(''),
    highlighted,
    chars.slice(mark.end).join(''),
  );
  requestAnimationFrame(() => {
    if (highlighted.isConnected) highlighted.scrollIntoView({ block: 'center' });
  });
}

// One document listener, no stored text or detached drawer references.
/** 功能名：更新划选工具位置。适用条件：窗口、滚动或选区发生变化。
 * 子功能：只通知当前已打开的原件面板。不适用条件：不读取其他面板的选区。 */
function syncClip() {
  document.querySelector('#panel[open] #note-tools')?.syncClip?.();
}
document.addEventListener('selectionchange', syncClip);
document.addEventListener(
  'scroll',
  (e) => {
    if (e.target.id === 'panel') syncClip();
  },
  true,
);
window.addEventListener('resize', syncClip);

/** 功能名：为原件挂接笔记操作。适用条件：详情已展示，已知这版原文和会话归属。
 * 子功能：按可写状态提供划选与续接入口，指针按下时保留选区，显示已有笔记入口。不适用条件：不在划选时自动保存。 */
export function attachNotes(c, info, writable) {
  const { panel, openBook, notice } = c;
  const row = info.card;
  const node = panel.querySelector('.original');
  const tools = panel.querySelector('#note-tools');
  const session = info.filing.session;
  tools.innerHTML = `<div class="cluster">
      ${writable ? button('clip', t.clip, 'addnote', 'nb-clip') : ''}
      ${info.notes ? button('notes', t.view + ' · ' + info.notes, 'notebook', 'link') : ''}
      ${session && writable ? button('resume', t.resume, 'arrow', 'link') : ''}</div>
      ${writable ? '<small>可先划选一句，未划选时将引用整条原文。</small>' : ''}`;
  const clip = tools.querySelector('[data-note=clip]');
  if (clip) {
    let pressed;
    tools.syncClip = () => {
      const selected = window.getSelection();
      const bounds = tools.getBoundingClientRect();
      const outside = bounds.top > window.innerHeight - 55 || bounds.top < 60;
      tools.classList.toggle(
        'nb-floating',
        !!(
          outside &&
          selected &&
          !selected.isCollapsed &&
          node.contains(selected.anchorNode) &&
          node.contains(selected.focusNode)
        ),
      );
    };
    clip.onpointerdown = (e) => {
      pressed = selection(node, info.body);
      if (e.pointerType === 'mouse') e.preventDefault();
    };
    clip.onclick = (e) => {
      const range = e.detail && pressed !== undefined ? pressed : selection(node, info.body);
      if (!range) return notice('请只划选这条原文中的文字，或取消选择后保存整条。');
      editor(c, { info, range });
    };
  }
  const view = tools.querySelector('[data-note=notes]');
  if (view) view.onclick = () => openBook({ target: row.id });
  const resume = tools.querySelector('[data-note=resume]');
  if (resume) resume.onclick = () => openBook({ session: session.id });
}

// A typed comment is separate from the edition and its exact range.
// Edits cannot silently change the session, the source or the quote.
/** 功能名：编辑笔记或录入转述。适用条件：从原件划选、粘贴外部内容或修改既有笔记。
 * 子功能：固定引文和提交编号，核对会话选项，等待回执后再关闭，版本变化时允许复制自己的草稿。不适用条件：不把粘贴当成已核实原件，不自动重试。 */
export function editor(c, { info, range, item, session } = {}) {
  const { panel, panelHead, showPanel, data, dismiss, notice } = c;
  const paste = !item && !info;
  const fixed = info?.filing.session;
  const assign =
    item &&
    !item.filed_session &&
    item.status !== 'moved' &&
    c.byId.get(item.target)?.state === 'live' &&
    !c.byId.get(item.target)?.archived;
  const old = item?.comment || {};
  const title = item ? '编辑笔记' : paste ? (session ? t.append : t.paste) : t.clip;
  const categoriesMenu = categories.map((k) => option(k, t[k], k === old.category)).join('');
  const quote = item?.quote || range?.quote;
  const picked = info && [...range.quote].length !== [...info.body].length;
  const parent = info?.card || item;
  const token = crypto.randomUUID();
  const fresh = crypto.randomUUID();
  showPanel(
    panelHead(title) +
      `<form id="note-editor" class="panel-body nb-form" autocomplete="off">
    ${
      paste
        ? `<div class="fields">
      <label>摘录标题<input name="title" maxlength="96" placeholder="留空时取首行"></label>
      <label>粘贴原话<textarea name="body" maxlength="16000" rows="4" required placeholder="只粘贴希望留下的片段"></textarea></label>
      <p class="tiny">原话会同时存入日记，标作手动转述。时间取本次录入时间。</p></div>`
        : `<div class="nb-citation"><strong>${h(parent.title)}</strong>
      <blockquote>${h(quote)}</blockquote>
      <small>${item ? '引文固定' : picked ? '已选 ' + [...quote].length + ' 字' : '引用整条'} · 第 ${parent.revision} 批 · ${h(parent.source)}</small></div>`
    }
    <div class="fields">
      <label>${paste ? '出处（必填）' : t.locator}
        <input name="locator" maxlength="512" ${paste || (item?.origin === 'retold' && old.locator) ? 'required' : ''} placeholder="例如，书坊群 · 沈青 · 12 月 16 日，或资料页码、网址"></label>
      ${
        item && !assign
          ? ''
          : fixed
            ? `<p class="tiny">归入会话　${h(fixed.name)} · #${h(fixed.id)}</p>`
            : `<label>归入会话（同时为原文编目）<select name="session" disabled><option>正在读取会话…</option></select></label>
         <label hidden>新会话名称<input name="newSession" maxlength="64" disabled required placeholder="同名会话会分配不同编号"></label>`
      }
      <label>笔记类型<select name="category">${categoriesMenu}</select></label>
      <label>${t.why}<textarea name="remark" maxlength="2000" rows="2" placeholder="写下自己的理解，原话会单独保留"></textarea></label>
      <label>${t.next}<textarea name="follow" maxlength="600" rows="2" placeholder="下次从哪里继续？"></textarea></label>
    </div>
    ${upgrade(data)}
    <p class="danger-text nb-error" role="alert"></p>
    <div class="actions">
      ${info ? button('back', '重新划选', 'left', 'link') : button('cancel', '取消', '')}
      <button class="btn primary" type="submit">${icon('notebook', 16)}${t.save}</button>
    </div></form>`,
  );
  const form = panel.querySelector('#note-editor');
  const fields = form.elements;
  const error = form.querySelector('.nb-error');
  const submit = form.querySelector('[type=submit]');
  for (const key of ['remark', 'follow', 'locator']) fields[key].value = old[key] || '';
  form.querySelector('[data-note]').onclick = () =>
    info ? c.detail(info.card.id).catch(c.fail) : dismiss();
  let choices = [];
  if (fields.session) {
    submit.disabled = true;
    c.headings()
      .then((items) => {
        if (!form.isConnected) return;
        choices = items;
        if (session && !items.some((x) => x.value === session))
          throw new Error(ui.errors.session_missing);
        const label = codeLabels(items);
        const select = fields.session;
        select.innerHTML =
          option('', t.loose, !session) +
          option('+', '＋ 新建会话') +
          items.map((x) => option(x.value, label(x), x.value === session)).join('');
        select.disabled = false;
        select.onchange = () => {
          fields.newSession.parentNode.hidden = fields.newSession.disabled = select.value !== '+';
          if (!fields.newSession.disabled) fields.newSession.focus();
        };
        submit.disabled = false;
      })
      .catch((e) => {
        if (form.isConnected) error.textContent = e.message;
      });
  }
  if (paste) fields.body.focus();
  if (info && info.notes) {
    const link = document.createElement('button');
    link.type = 'button';
    link.className = 'btn link';
    link.textContent = t.view + ' · ' + info.notes;
    link.onclick = () => c.openBook({ target: info.card.id });
    form.querySelector('.nb-citation').append(link);
  }
  form.onsubmit = async (e) => {
    e.preventDefault();
    if (submit.disabled || !form.isConnected) return;
    const comment = { category: fields.category.value, done: !!old.done };
    for (const k of ['locator', 'remark', 'follow']) comment[k] = fields[k].value.trim();
    const action = item ? 'edit' : paste ? 'paste' : 'clip';
    const input = { action, comment };
    if (item) input.id = item.id;
    else if (paste) {
      input.body = fields.body.value;
      const line = input.body.trim().split('\n')[0].replace(/\s+/g, ' ');
      input.title = fields.title.value.trim() || [...line].slice(0, 36).join('').trim();
    } else Object.assign(input, { target: info.card.id, ...range });
    const sid = fields.session?.value;
    if (sid)
      input.session =
        sid === '+'
          ? { id: fresh, name: fields.newSession.value.trim() }
          : { id: sid, name: choices.find((x) => x.value === sid).name };
    submit.disabled = true;
    error.textContent = '';
    try {
      const saved = await c.write(input, token, form);
      if (!saved || !panel.open || !panel.contains(form)) return;
      dismiss();
      if (paste || (item && input.session)) c.choose({ session: input.session?.id });
      await c.load();
      if (info) await c.detail(info.card.id);
      notice(data.demo ? '笔记已保存到练习空间，结束服务后清空' : '笔记已保存，可从笔记与续接查看');
    } catch (err) {
      if (!form.isConnected) return;
      if (['stale_settings', 'paused'].includes(err.code)) return c.fail(err);
      if (err.code === 'stale_snapshot') {
        // Never retry against a new edition. Retain only owner input for manual recovery.
        form.querySelector('.nb-citation')?.remove();
        form.querySelector('[data-note]').onclick = dismiss;
        form.querySelector('[data-note]').textContent = '关闭';
        error.textContent = '资料已变化。请先复制自己填写的文字，关闭后刷新并核对原文。';
        return;
      }
      error.textContent = err.message;
      submit.disabled = false;
    }
  };
}
