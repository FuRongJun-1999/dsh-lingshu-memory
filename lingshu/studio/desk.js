import { icon, esc } from './icons.js';

const modes = {
  personal: ['个人助手', '记下日常，安排约定', 'planner', ['planner', 'notebook']],
  partner: ['长期伙伴', '了解自己，回顾经历', 'contacts', ['self-view', 'life', 'experience']],
  work: ['专注工作', '盯住手头的任务', 'working', ['working', 'planner', 'skills']],
  team: ['团队协作', '分工、交接与复核', 'handover', ['working', 'handover', 'network']],
};
const groups = [
  ['查找与回顾', ['home','heat','notebook','map']],
  ['人物与经历', ['self-view','network','life','episodes','events']],
  ['计划与交接', ['working','planner','handover']],
  ['方法与经验', ['skills','experience','evolution']],
];
const close = `<button class="ib" aria-label="关闭" data-desk="close">${icon('close')}</button>`;

/** 功能名：切换常用入口。适用条件：部件和时间范围已确定。
 * 子功能：保留基础导航，将其余入口按用途分组，当前页可见。不适用条件：启用部件或改变读写资格。 */
export function layoutRail(pref, firstVisit, save) {
  const rail = document.querySelector('#rail'), nav = rail.querySelector('nav');
  const more = document.querySelector('#desk-more'), settings = document.querySelector('#desk-settings');
  const first = document.querySelector('#desk-first');
  const all = new Map(Array.from(rail.querySelectorAll('.nav-item'), b => [b.dataset.id || b.dataset.action,b]));
  const [label,,,pins] = modes[pref.mode || 'personal'];
  nav.replaceChildren();
  /** 功能名：移动一组按钮。适用条件：已有可用入口。子功能：去重并省略空组。不适用条件：创建新能力。 */
  function section(parent, title, keys) {
    const buttons = keys.filter(k => all.has(k)).map(k => all.get(k));
    if (!buttons.length) return;
    const wrap = document.createElement('div');
    wrap.innerHTML = `<p class="eyebrow">${esc(title)}</p>`;
    wrap.append(...buttons);
    parent.append(wrap);
    keys.forEach(k => all.delete(k));
  }
  section(nav, '我的记忆', ['atlas','search','diary','library','contacts']);
  section(nav, pref.mode ? label : '常用', pins);
  section(nav, '当前页', [...all].filter(([,b]) => b.matches('.selected')).map(([k])=>k));
  nav.insertAdjacentHTML('beforeend',`<button class="nav-item desk-extra" data-desk="more">${icon('box',19)}更多功能<span>${icon('right',15)}</span></button>`);
  rail.querySelector('.rail-foot').insertAdjacentHTML('afterbegin',
    `<button class="nav-item" data-desk="settings" aria-label="设置">${icon('plugin',19)}设置<span>${pref.mode ? label : '选择模式'}</span></button>`);
  more.innerHTML = `<div class="desk-heading"><h2 id="desk-more-title">更多功能</h2>${close}</div>
    <p>侧栏已显示的入口不在这里重复。</p><div class="desk-groups"></div>`;
  const body = more.querySelector('.desk-groups');
  for (const [title,keys] of groups) section(body,title,keys);
  section(body,'其他部件',[...all.keys()].filter(k=>k!=='plugin'));
  section(body,'管理',['plugin']);
  first.hidden = !!pref.mode || !firstVisit;
  first.innerHTML = first.hidden ? '' : `<div>${icon('spark',20)}<div><strong>你想怎样使用灵枢？</strong><p>选择常用入口，随时可以在设置里更改。</p></div></div>
    <button class="btn primary" data-desk="settings">选择使用模式 ${icon('arrow',16)}</button>`;
  /** 功能名：选择工作台布局。适用条件：初次选择或后续改选。
   * 子功能：列出预设、存放位置和权限边界，提交显示偏好。不适用条件：任职或授权。 */
  function choose() {
    const storage = {workspace:'保存在这个资料夹，下次打开仍然生效。',session:'只在本次工作台运行期间记住选择。',fallback:'原偏好文件不可用，本次选择不会覆盖它。'};
    settings.innerHTML = `<div class="desk-heading"><h2 id="desk-title">设置 · 使用模式</h2>${close}</div>
      <p>日记、图书馆和联系人始终优先。其余入口可在「更多功能」找到。</p>
      <form><div class="desk-options">${Object.entries(modes).map(([key,[name,desc,pic,keys]])=>`
        <label><input type="radio" name="layout" value="${key}" ${key===(pref.mode||'personal')?'checked':''}>
        ${icon(pic,24)}<strong>${name}</strong><small>${desc}</small>
        <span>${keys.map(k=>railLabel(k)).join(' · ')}</span></label>`).join('')}</div>
        <p class="desk-note">${icon('lock',17)}只调整导航。岗位、任务和密级由持有人在独立授权台确认。</p>
        <div class="desk-save"><small>${storage[pref.storage]}</small><button class="btn primary" type="submit">保存模式</button></div>
      </form>`;
    settings.querySelector('form').onsubmit = async e => {
      e.preventDefault();
      const mode = new FormData(e.currentTarget).get('layout');
      e.currentTarget.querySelector('button').disabled = true;
      await save(mode, pref.revision);
      settings.close();
    };
    settings.showModal();
  }
  /** 功能名：列出常用功能。适用条件：模式预览。子功能：标注当前不可用的功能。不适用条件：据名称启用部件。 */
  function railLabel(k) {
    const b = [rail,more].map(p=>p.querySelector(`[data-id="${k}"],[data-action="${k}"]`)).find(Boolean);
    return b ? esc([...b.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join('').trim()) : '暂不可用';
  }
  rail.querySelector('[data-desk=settings]').onclick = choose;
  if (!first.hidden) first.querySelector('button').onclick = choose;
  nav.querySelector('[data-desk=more]').onclick = () => more.showModal();
  for (const dialog of [more,settings]) {
    dialog.onclick = e => {
      if (e.target.closest('[data-desk=close],[data-action]')) dialog.close();
    };
  }
}
