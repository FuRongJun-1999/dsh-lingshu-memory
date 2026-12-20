// A filing slip belongs to an edition. Reuse identity by choosing a heading;
// typing the same name into a new heading deliberately creates a different ID.
import { esc as h, icon } from './icons.js';
import { ui } from './locale.js';
import { codeLabels, shortCode } from './catalog.js';

const t = ui.catalog;
const option = (value, label, selected) =>
  `<option value="${h(value)}" ${selected ? 'selected' : ''}>${h(label)}</option>`;
// Store whole terms even if a title from a programmatic client includes a comma.
const encode = (word) => word.replace(/[\\,，]/g, '\\$&');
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
export const hasFiling = (v) =>
  !!(v?.session || ['objects', 'collections', 'purposes', 'tags', 'function_name', 'identity', 'aliases'].some((k) => v?.[k]?.length));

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
        `<dt>${key}</dt><dd>${vs.map((v) => h(typeof v === 'string' ? v : v.name + ' · #' + shortCode(v.id))).join('、')}</dd>`,
    )
    .join('')}</dl>`;
}

export function mountFiling(details, options, value = empty, submit = null) {
  let read,
    pending = false;
  const original = value || empty;
  function fields(headings) {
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
    const q = (s) => box.querySelector(s);
    const add = q('.file-add');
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
