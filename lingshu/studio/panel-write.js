import { esc as h } from './icons.js';
import { locales } from './locale.js';

/** 功能名：核对即将生效的治理操作。适用条件：已取得当前卡片和动作。
 * 子功能：显示本次对象和影响，只接受明确肯定的返回值。不适用条件：不在确认框内写账本。 */
export function confirmAction(action, card, language) {
  const text = locales.select(language);
  const { questions, operations, buttons } = text;
  const dialog = document.querySelector('#confirm');
  dialog.lang = text.language;
  dialog.innerHTML = `<form method="dialog" class="panel-body"><h2 id="confirm-title">${h(questions[action])}</h2><b>${h(card.title)}</b><p>${h(operations[action])}</p>
 <div class="actions"><button class="btn" value="cancel" autofocus>${h(buttons.cancel)}</button><button class="btn ${action === 'withdraw' ? 'danger' : 'primary'}" value="yes">${h(buttons[action])}</button></div></form>`;
  dialog.returnValue = '';
  dialog.showModal();
  return new Promise((resolve) =>
    dialog.addEventListener('close', () => resolve(dialog.returnValue === 'yes'), { once: true }),
  );
}

// 功能名：等待当前面板提交完成。
// 适用条件：调用方已取好数据，提交中的表单或详情仍在当前对话框内。
// 子功能：暂时停用内容、标题按钮和退出键。成功或出错后都只恢复原来的节点。
// 不适用条件：不控制其他面板，不代替账本的版本检查或保证重复提交只写一次。
export async function whileSaving(panel, owner, submit) {
  if (!panel.open || !panel.contains(owner) || owner.inert) return null;
  const buttons = panel.querySelectorAll('.panel-head button:enabled');
  const status = panel.querySelector('#panel-message');
  const message = '正在保存，等待本机回执…';
  /** 功能名：暂缓退出。适用条件：提交未结束。子功能：仅阻止本轮面板的取消。不适用条件：不拦截后开的对话框。 */
  const hold = event => {
    if (panel.contains(owner)) event.preventDefault();
  };
  panel.addEventListener('cancel', hold, true);
  buttons.forEach(button => button.disabled = true);
  owner.setAttribute('aria-busy', 'true');
  owner.inert = true;
  if (status) {
    status.textContent = message;
    status.classList.add('show');
  }
  try {
    return await submit();
  } finally {
    panel.removeEventListener('cancel', hold, true);
    buttons.forEach(button => button.disabled = false);
    owner.removeAttribute('aria-busy');
    owner.inert = false;
    if (status?.textContent === message) {
      status.textContent = '';
      status.classList.remove('show');
    }
  }
}
