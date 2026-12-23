import { icon, esc, logo, landscape } from './icons.js';

/** 功能名：展示大库的首次查阅入口。
 * 适用条件：本机持有人首次打开已建立检索目录的个人库。
 * 子功能：按问题查阅已核对的原文，或明确请求完整工作台。切换和失败时清空旧结果。
 * 不适用条件：不把变更数当作可用记忆数，不展示争议内容或自动登记搜索历史。 */
export function quickFind(main, info, api, load) {
  const frame = document.getElementById('frame');
  frame.classList.add('quick-open');
  const { config, head, scope, privacy_notice: notice } = info;
  const names = new Map(info.plugins.map(p => [p.id, p.label]));
  main.innerHTML = `<section class="quick" aria-labelledby="quick-title">
    <header><div>${logo}<strong>灵枢</strong><span>个人记忆</span></div>
      <button type="button" class="btn" id="quick-all">打开完整工作台 ${icon('right',16)}</button>
    </header>
    <div class="quick-hero">${landscape()}
      <p>${icon('box',16)} ${esc(scope.project)} · ${esc(scope.owner)}</p>
      <h1 id="quick-title">想查哪段记忆？</h1>
      <p>目录已打开，含 ${Number(info.directory_changes).toLocaleString('zh-CN')} 次变更。</p>
    </div>
    <form id="quick-query" role="search">
      <div>${icon('search',20)}
        <input type="search" name="phrase" aria-label="查找记忆" autocomplete="off" required maxlength="128" placeholder="输入原话、标题或关键词">
        <button class="btn primary">查找</button>
      </div>
      <fieldset><legend>匹配方式</legend>
        <label><input type="radio" name="mode" value="related" checked> 关联查找</label>
        <label><input type="radio" name="mode" value="exact"> 精确包含</label>
      </fieldset>
    </form>
    <p role="status" id="quick-status"></p><div id="quick-results"></div>
    <footer>${icon('check',18)}<div><strong>按需核对原件</strong>
      <p>只展示当前可用、已核对原件和依据的结果。打开完整工作台将核验全库，可查看争议、历史和画布。</p></div></footer>
    ${notice ? `<aside>${esc(notice)}</aside>` : ''}
  </section>`;
  const form = main.querySelector('form');
  const status = main.querySelector('#quick-status');
  const results = main.querySelector('#quick-results');
  const all = main.querySelector('#quick-all');
  form.addEventListener('input', () => {
    results.replaceChildren();
    status.textContent = '';
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const phrase = form.elements.phrase.value.trim();
    if (!phrase || all.disabled) return;
    const mode = form.elements.mode.value;
    results.replaceChildren();
    status.textContent = '正在核对提交记录和关联原件…';
    all.disabled = true;
    for (const el of form.elements) el.disabled = true;
    try {
      const r = await api('find', { config, head, phrase, mode, history: false, order: 'verified',
        limit: 6, bytes: 8192, preview: true });
      if (r.ambiguous) status.textContent = '提到了多个对象，请只查询一位。';
      else if (r.failed.length) status.textContent = '部分检索未完成，请在完整工作台中核对。';
      else {
        const rows = r.previews;
        const partial = r.omitted || r.review_limited || r.weak || r.disputed || rows.length < r.ids.length;
        status.textContent = (rows.length ? `已核对 ${rows.length} 条结果。` : '没有可直接展示的结果。')
          + (partial ? '另有待核或超出预览范围的材料。' : '');
        results.innerHTML = rows.map(row => `<article><div>${icon(row.part,16)} ${esc(names.get(row.part))}
          <time>${esc(row.at.slice(0,16).replace('T',' '))}</time></div>
          <h2>${esc(row.title)}</h2><p>${esc(row.body)}</p></article>`).join('');
      }
    } catch (err) {
      results.replaceChildren();
      status.textContent = err.code === 'stale_snapshot'
        ? '资料库已更新，请刷新后重查。' : '查阅未完成，未展示原文。' + err.message;
    } finally {
      for (const el of form.elements) el.disabled = false;
      all.disabled = false;
      form.elements.phrase.focus();
    }
  });
  all.addEventListener('click', async () => {
    if (all.disabled) return;
    main.innerHTML = '<p role="status">正在逐件核验并载入完整工作台…</p>';
    await load();
  });
}
