// 只装入登记过的页面，地址不取自输入、记忆正文或网址片段。
const loaders = new Map([
  ['atlas', () => import('./atlas.js').then(m => m.mountAtlas)],
  ['planner', () => import('./planner.js').then(m => m.mountPlanner)],
  ['working', () => import('./working.js').then(m => m.mountWork)],
  ['events', () => import('./event-tree.js').then(m => m.mountEvents)],
  ['episodes', () => import('./episodes.js').then(m => m.mountEpisodes)],
  ['handover', () => import('./checklist.js').then(m => m.mountChecklist)],
  ['notebook', () => import('./notebook.js').then(m => m.mountNotebook)],
  ['evolution', () => import('./evolution.js').then(m => m.mountEvolution)],
  ['map', () => import('./map.js').then(m => m.drawMap)],
]);
const ready = new Map();

// 功能名：为首次打开的页面准备显示函数。
// 适用条件：工作台已经决定当前页面和可用部件。
// 子功能：已装入或常驻的页面返回空值，首次装入只缓存函数，由调用方复查页面版本。
// 不适用条件：不缓存原文、快照或权限，不自行显示迟到的页面。
export function prepareView(name) {
  if (ready.has(name) || !loaders.has(name)) return null;
  return loaders.get(name)().then(mount => {
    if (typeof mount !== 'function') throw new Error('页面组件不可用');
    ready.set(name, mount);
  });
}

// 功能名：挂载已准备好的页面。
// 适用条件：调用者已确认页面仍在前台，传入当次使用的显示与读取接口。
// 子功能：把本次上下文交给对应页面，原样返回清理函数或异步结果。
// 不适用条件：不借用其他页面的处理函数，不替代宿主的读写资格核对。
export function mountView(name, context) {
  return ready.get(name)(context);
}
