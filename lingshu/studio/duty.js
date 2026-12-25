// 仅用于界面说明，授权台、签发和实际读写分别核对。
export const posts = {
  designer: ['设计者','可登记、订正和撤回。复核仅限获权人类。无发证权。'],
  orchestr: ['仲裁者','可以追加调度日记，不裁定事实。'],
  record: ['记录','可在三个部件登记、订正和撤回。'],
  reflect: ['反思','可以追加复盘日记，不能改写原件。'],
  verify: ['验证','仅获权人类能核准、重开。无正文写权。'],
  output: ['输出','只读可见材料，不自动对外发布。'],
  sustain: ['维生','可以追加维护日记，不能维护整户或改写人格。'],
  guest: ['访客','只读可见材料。'],
};
export const levels={public:'公开',internal:'内部',restricted:'受限（错误处置）',private:'私人（本会话）',secret:'机密'};
/** 功能名：显示可选密级。适用条件：选择任务岗位。子功能：错误处置限三岗。不适用条件：签发授权。 */
export function permitsLevel(role,level) {
  return role==='designer' || ['public','internal'].includes(level) ||
    (level==='restricted' && ['orchestr','verify'].includes(role));
}
/** 功能名：提示岗位动作上限。适用条件：签发前编辑勾选项。
 * 子功能：显示写入、复核和批量限制。不适用条件：代替受管服务端核权。 */
export function admits(role,action) {
  if (!role) return true;
  if (action==='write') return !['guest','output','verify'].includes(role);
  return action==='review' && ['designer','verify'].includes(role);
}
/** 功能名：列出本次任务。适用条件：展示签发或准备签发的工作身份。
 * 子功能：返回纯文本岗位与密级上限。不适用条件：授予操作者权利。 */
export function identify(item) {
  return item ? `${posts[item.role][0]} · 任务 ${item.task} · ${levels[item.level]}` : '普通会话';
}
/** 功能名：区分仅可追加日记的工作身份。适用条件：受管表单准备写入。
 * 子功能：限制界面编辑入口。不适用条件：决定原件实际写权。 */
export function notesOnly(item){
  return !!item && !['designer','record'].includes(item.role);
}
