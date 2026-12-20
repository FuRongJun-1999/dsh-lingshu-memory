// A filing slip belongs to an edition. Reuse identity by choosing a heading;
// typing the same name into a new heading deliberately creates a different ID.
import { esc as h, icon } from './icons.js';
import { ui } from './locale.js';
import { codeLabels } from './record-list.js';

const t = ui.catalog;
/** 功能名：生成编目选项。适用条件：值和显示名称已分开。子功能：转义并标明选中状态。不适用条件：不解析名称。 */
const option = (value, label, selected) =>
  `<option value="${h(value)}" ${selected ? 'selected' : ''}>${h(label)}</option>`;
// Store whole terms even if a title from a programmatic client includes a comma.
/** 功能名：转写单个分类词。适用条件：词中可能含分隔符。子功能：保护反斜线和中英文逗号。不适用条件：不合并多个词。 */
const encode = (word) => word.replace(/[\\,，]/g, '\\$&');
/** 功能名：还原分类词列表。适用条件：输入采用编目分隔规则。
 * 子功能：识别转义，按中英文逗号分隔，去空并按原顺序去重。不适用条件：不拆分层级路径。 */
function split(value) {
  const words = new Set();
  let word = '';
  for (let i = 0; i < value.length; i++) {
    const c = value[i];
    if (c === '\\' && /[\\,，]/.test(value[i + 1])) word += value[++i];
    else if (c === ',' || c === '，') {
      if (word.trim()) words.add(word.trim());
      word = '';
    } else word += c;
  }
  if (word.trim()) words.add(word.trim());
  return [...words];
}
const empty = { session: null, objects: [], collections: [], purposes: [], tags: [] };
/** 功能名：判断是否有编目信息。适用条件：新旧版本字段均可缺省。子功能：查会话与物品、分类及检索线索。不适用条件：不验证编号归属。 */
export const hasFiling = (v) =>
  !!(v?.session || ['objects', 'collections', 'purposes', 'tags', 'function_name', 'identity', 'aliases'].some((k) => v?.[k]?.length));

/** 功能名：展示某一版的编目。适用条件：详情只有这条记录的编目。
 * 子功能：隐藏空行，转义文字并列出完整会话和物品编号。不适用条件：不假定尾号能排除其他同名记录。 */
export function filingLabel(value) {
  if (!hasFiling(value)) return '';
  const rows = [
    [t.session, value.session ? [value.session] : []],
    [t.object, value.objects],
    [t.collection, value.collections],
    [t.purpose, value.purposes],
    [t.functionName, value.function_name ? [value.function_name] : []],
    [t.writerRole, value.identity ? [value.identity] : []],
    [t.aliases, value.aliases ?? []],
    [t.extraTags, value.tags],
  ];
  return `<dl class="meta cat-metadata">${rows
    .filter(([, vs]) => vs.length)
    .map(
      ([key, vs]) =>
        `<dt>${key}</dt><dd>${vs.map((v) => h(typeof v === 'string' ? v : v.name + ' · #' + v.id)).join('、')}</dd>`,
    )
    .join('')}</dl>`;
}

/** 功能名：准备编目表单。适用条件：已有折叠区和获取可选条目的方法。
 * 子功能：展开时加载，返回读取当前选择的函数，可单独提交改编。不适用条件：不在展开时写入。 */
export function mountFiling(details, options, value = empty, submit = null) {
  let read,
    pending = false;
  const original = value || empty;
  /** 功能名：装入编目输入项。适用条件：已取得当前分类表。
   * 子功能：填回原值，构建会话与物品行，绑定读取和可选的改编提交。不适用条件：不重新生成既有编号。 */
  function fields(headings) {
    /** 功能名：生成多值输入框。适用条件：字段及对应的候选表已知。子功能：转写旧词和选项，关联输入提示。不适用条件：不据提示补填正文。 */
    const input = (field, text, hint = '') =>
      `<label>${text}<input name="cat-${field}" maxlength="9300" list="choices-${field}" value="${h(original[field].map(encode).join('，'))}" placeholder="${h(hint)}"></label>
      <datalist id="choices-${field}">${headings[{ purposes: 'purpose', collections: 'collection', tags: 'tag' }[field]].map((v) => option(encode(v.value), v.value, false)).join('')}</datalist>`;
    const box = details.querySelector('.file-inputs');
    box.innerHTML = `<p class="tiny">${t.editHint}</p>
      <div class="file-session"></div>
      <div class="file-objects"></div>
      <button type="button" class="btn subtle file-add">${icon('plus', 15)}${t.add}</button>
      ${input('collections', t.collections, t.examples)}
      <small>${t.terms}</small>
      ${input('purposes', t.purpose, t.purposeHint)}
      <label>${t.functionName}<input name="cat-function" maxlength="64" value="${h(original.function_name ?? '')}"></label>
      <label>${t.writerRole}<input name="cat-identity" maxlength="48" value="${h(original.identity ?? '')}"></label>
      <label>${t.aliases}<input name="cat-aliases" maxlength="1600" value="${h((original.aliases ?? []).map(encode).join('，'))}"></label>
      <small>${t.aliasHint}</small>
      ${submit ? input('tags', t.extraTags) : ''}
      <small>${t.bind}</small>
      ${submit ? `<div class="actions"><button type="button" class="btn primary file-apply">${t.store}</button></div>` : ''}
      <p class="file-error danger-text" role="alert"></p>`;
    /** 功能名：定位编目控件。适用条件：已绘制字段区。子功能：在本区选取首项。不适用条件：不跨表单查找。 */
    const q = (s) => box.querySelector(s);
    const add = q('.file-add');
    /** 功能名：添加会话或物品一行。适用条件：有分类表和可选的既有选择。
     * 子功能：保留已选编号，为新建项分配本行编号，读取时核对非空名称。不适用条件：不按同名自动合并。 */
    function field(key, selected, container) {
      const item = key === 'object';
      const items = headings[key].slice();
      if (selected && !items.some((x) => x.value === selected.id))
        items.push({ value: selected.id, name: selected.name });
      items.sort((a, b) => a.name.localeCompare(b.name, 'zh-CN'));
      const label = codeLabels(items);
      const el = document.createElement('div');
      el.className = 'file-row';
      el.innerHTML = `<label>${t[key]}<select class="file-${key}" aria-label="${t[key]}">
        ${option('', t.skip, !selected && !item)}${option('+', t.new + t[key], item && !selected)}
        ${items.map((v) => option(v.value, label(v), selected?.id === v.value)).join('')}</select></label>
        <label>${item ? t.itemName : t.conversation}<input class="file-name" maxlength="64" autocomplete="off"></label>
        ${item ? `<button class="ib" type="button" aria-label="${t.remove + t.object}">${icon('close', 16)}</button>` : ''}`;
      container.append(el);
      const select = el.querySelector('select');
      const name = el.querySelector('input');
      const fresh = crypto.randomUUID();
      /** 功能名：切换新建名称框。适用条件：当前行已选跳过、已有项或新建。
       * 子功能：切换可见及禁用状态，清除停用框的报错。不适用条件：不改其他行。 */
      const update = () => {
        name.parentElement.hidden = select.value !== '+';
        name.disabled = select.value !== '+';
        if (name.disabled) name.setCustomValidity('');
      };
      select.onchange = () => {
        update();
        if (!name.disabled) name.focus();
      };
      name.oninput = () => name.setCustomValidity('');
      update();
      if (item) {
        add.disabled = container.children.length >= 16;
        el.querySelector('button').onclick = () => {
          el.remove();
          add.disabled = false;
          add.focus();
        };
      }
      el.heading = () => {
        if (!select.value) return null;
        if (select.value === '+') {
          const text = name.value.trim();
          if (!text) {
            details.open = true;
            name.focus();
            throw new Error(ui.errors.heading);
          }
          return { id: fresh, name: text };
        }
        return { id: select.value, name: items.find((v) => v.value === select.value).name };
      };
      return el;
    }
    const conversation = field('session', original.session, q('.file-session'));
    for (const v of original.objects) field('object', v, q('.file-objects'));
    add.onclick = () => {
      const row = field('object', null, q('.file-objects'));
      row.querySelector('input').focus();
    };
    read = () => {
      const objects = [...q('.file-objects').children].map((el) => el.heading()).filter(Boolean);
      if (new Set(objects.map((x) => x.id)).size !== objects.length) throw new Error(ui.errors.heading);
      return {
        session: conversation.heading(),
        objects,
        function_name: q('[name=cat-function]').value.trim(),
        identity: q('[name=cat-identity]').value.trim(),
        aliases: split(q('[name=cat-aliases]').value),
        purposes: split(q('[name=cat-purposes]').value),
        collections: split(q('[name=cat-collections]').value),
        tags: submit ? split(q('[name=cat-tags]').value) : [],
      };
    };
    if (submit)
      q('.file-apply').onclick = async (e) => {
        const b = e.currentTarget;
        b.disabled = true;
        try {
          await submit(read());
        } catch (error) {
          if (!details.isConnected) return;
          q('.file-error').textContent = error.message;
          b.disabled = false;
        }
      };
  }
  /** 功能名：首次读取可选编目。适用条件：已展开且尚未初始化。
   * 子功能：阻止重入，成功后装入字段，失败提供重试。不适用条件：不向已离开的面板填充结果。 */
  const load = async () => {
    if (read || pending || !details.open) return;
    pending = true;
    const el = details.querySelector('.file-inputs');
    el.textContent = t.loading;
    try {
      const result = await options();
      if (details.isConnected) fields(result.catalog.options);
    } catch (error) {
      if (!details.isConnected) return;
      el.innerHTML = `<p class="danger-text">${h(error.message)}</p><button type="button" class="btn">${t.again}</button>`;
      el.querySelector('button').onclick = load;
    } finally {
      pending = false;
    }
  };
  details.ontoggle = load;
  return () => {
    // A conversation picked from the notebook is valid before the user opens the optional fields.
    if (pending && original.session) throw new Error(t.loading);
    const filing = read ? read() : original;
    return hasFiling(filing) ? filing : undefined;
  };
}
