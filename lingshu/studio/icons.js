const paths = {
  heat: 'M2 12h5l3-8 4 16 3-8h5',
  events: 'M9 2h6v5H9zM2 17h6v5H2zM16 17h6v5h-6zM12 7v5M5 17v-5h14v5',
  episodes: 'M6 7v10M10 5h10M10 18h4M16 15l2 2 4-5M8.5 5A2.5 2.5 0 1 1 3.5 5a2.5 2.5 0 1 1 5 0M8.5 18a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0',
  working: 'M5 7v7q0 3 3 3h6M5 7a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm0 4h9m1-4h6v8h-6zM14 17l3 3-3 2',
  box: 'M3 7 12 2l9 5v10l-9 5-9-5z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  message: 'M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H9l-6 4V5a2 2 0 0 1 1-2Z M7 8h10M7 13h6',
  label: 'M3 3h9l10 10-9 9L3 12z M7 7h2v2H7z',
  atlas: 'M3 3h6v7H3zM3 14h6v7H3zM15 6h6v12h-6zM9 6.5c3 0 3 3 6 3m-6 8c3 0 3-3 6-3',
  home: 'M3 10 12 3l9 7v10H3z M9 20V13h6v7',
  diary: 'M6 3h14v18H6a3 3 0 0 1-3-3V6a3 3 0 0 1 3-3Z M3 18a3 3 0 0 1 3-3h14 M9 8h6',
  library: 'M4 4v16M8 4v16m4-15v15m2-15 4-1 3 15-4 1z',
  life: 'M6 3v14q0 2 2 2h2M6 9h4M13 6h8v6h-8zM13 16h8v6h-8z',
  network: 'M12 2a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM5 15a3 3 0 1 0 0 6 3 3 0 0 0 0-6Zm14 0a3 3 0 1 0 0 6 3 3 0 0 0 0-6ZM6.5 15.2 10.4 8m3.2 0 3.9 7.2M8 18h8',
  contacts:
    'M15 20v-2a5 5 0 0 0-5-5H8a5 5 0 0 0-5 5v2M9 10a3.5 3.5 0 1 1 0-7 3.5 3.5 0 1 1 0 7ZM16 4q5 3 0 6m1 4q5 1 4 6',
  map: 'M4 10a3 3 0 1 1 0 6 3 3 0 0 1 0-6Zm14-9a3 3 0 1 1 0 6 3 3 0 0 1 0-6Zm0 15a3 3 0 1 1 0 6 3 3 0 0 1 0-6ZM6.5 11.5 15.5 6M7 14l8.3 4',
  skills: 'm12 2 10 5-10 5L2 7z M2 12l10 5 10-5 M2 17l10 5 10-5',
  evolution: 'M5 3v11a6 6 0 0 0 6 6h4M5 10h6a6 6 0 0 0 6-6 M14 7l3-3 3 3 M12 17l3 3-3 3',
  handover: 'M3 7h17l-4-4m5 14H4l4 4',
  notebook: 'M6 3h14v18H6zM3 7h5M3 12h5M3 17h5M12 3v9l2.5-2 2.5 2V3',
  plugin:
    'M3 6h8m5 0h5M3 18h4m5 0h9M13.5 3.5a2.5 2.5 0 1 1-.01 5 2.5 2.5 0 1 1 .01-5Zm-4 12a2.5 2.5 0 1 1-.01 5 2.5 2.5 0 1 1 .01-5Z',
  search: 'M10.5 3a7.5 7.5 0 1 1 0 15 7.5 7.5 0 1 1 0-15ZM16 16l5 5',
  plus: 'M4 12h16M12 4v16',
  minus: 'M4 12h16',
  close: 'm5 5 14 14M19 5 5 19',
  left: 'm15 5-7 7 7 7',
  right: 'm9 5 7 7-7 7',
  down: 'm5 9 7 7 7-7',
  arrow: 'M3 12h17m-6-6 6 6-6 6',
  edit: 'm4 15 12-12 5 5L9 20l-6 1z M13 6l5 5',
  check: 'm4 13 5 5L21 6',
  planner: 'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18M8 15l3 3 5-5',
  calendar: 'M3 5h18v16H3zM7 3v4m10-4v4M3 10h18m-14 4h2m3 0h2m3 0h1M7 17h2m3 0h2',
  clock: 'M12 3a9 9 0 1 1 0 18 9 9 0 1 1 0-18Zm0 4v5l4 2',
  spark: 'M10 3q0 9 8 10-8 0-8 9 0-9-8-9 8-1 8-10ZM19 2v6m-3-3h6',
  duty: 'M5 21V4h6l2 2h7l-2 4 2 4h-7l-2-2H5',
  heart: 'M12 21 4 13C-3 6 6-1 12 7c6-8 15-1 8 6Z',
  paper: 'M5 2h9l5 5v15H5z M14 2v6h5M9 12h6m-6 4h4',
  pin: 'M8 3h8l-1 7 4 4H5l4-4ZM12 14v8',
  lock: 'M5 10h14v11H5zm3-1V7a4 4 0 1 1 8 0v2m-4 5v3',
  menu: 'M3 6h18M3 12h18M3 18h18',
  fit: 'M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5',
  undo: 'M3 11h12a5 5 0 0 1 0 10h-4M9 5l-6 6 6 6',
  archive: 'M3 4h18v4H3zM5 8v12h14V8m-9 4h4',
  warn: 'M12 3 2 20h20zM12 9v5m0 3v.2',
  link: 'M10 7l2-2a5 5 0 0 1 7 7l-2 2m-3 3-2 2a5 5 0 0 1-7-7l2-2m2 5 6-6',
  filter: 'M3 5h18l-7 8v6l-4 2v-8z',
  target:
    'M12 4a8 8 0 1 1 0 16 8 8 0 1 1 0-16ZM12 9a3 3 0 1 1 0 6 3 3 0 1 1 0-6ZM12 1v3m0 16v3M1 12h3m16 0h3',
  folder: 'M2 6a2 2 0 0 1 2-2h5l3 3h10v13H2Z',
  refresh: 'M4 9a8 8 0 0 1 14-3l2 3m0-6v6h-6M20 15A8 8 0 0 1 6 18l-2-3m0 6v-6h6',
  addnote: 'M12 4H4v16h16v-8M9 15l1-4 9-9 3 3-9 9z',
};
/** 功能名：取本机图标。适用条件：调用方给出图标名和显示尺寸。
 * 子功能：仅查内置路径，未登记时用纸张图标。不适用条件：不以图标替代按钮的文字说明。 */
export const icon = (name, size = 18) =>
  '<svg class="ico" width="' +
  size +
  '" height="' +
  size +
  '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' +
  (Object.hasOwn(paths, name) ? paths[name] : paths.paper) +
  '"/></svg>';
/** 功能名：转义界面文字。适用条件：文字将写入页面文本或有引号的属性。
 * 子功能：空值显示为空，处理尖括号、引号和与号等字符。不适用条件：不处理网址、脚本或样式语法。 */
export const esc = (v) =>
  String(v ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
export const logo =
  '<svg viewBox="0 0 44 44" width="38" height="38" fill="none" aria-hidden="true"><rect width="44" height="44" rx="13" fill="#196b58"/><path d="M9 31c5-1 8-5 9-11S23 9 32 9c-1 11-7 16-15 18M10 14c6 0 8 1 10 5m-3 9c5 3 10 1 16-4-2 8-10 14-17 8" stroke="#e9f4df" stroke-width="2.3" stroke-linecap="round"/><circle cx="31" cy="15" r="2.5" fill="#ffdb91"/></svg>';

// A small landscape drawn entirely in local vector paths. No remote images or fonts.
/** 功能名：生成回顾页风景。适用条件：当前页面需要内置插画。子功能：组合本地绘图路径与树木位置。不适用条件：不请求外部图像或字体。 */
export function landscape() {
  /** 功能名：排列松树。适用条件：已给定画面位置和颜色。子功能：按各点的位置与比例生成树形路径。不适用条件：不读记忆条目。 */
  const pines = (points, col) =>
    points
      .map(
        ([x, y, k]) =>
          '<g transform="translate(' +
          x +
          ' ' +
          y +
          ') scale(' +
          k +
          ')" fill="' +
          col +
          '"><path d="M0 0v-52M-2 1l1-39h2L2 1zM0-63l-8 22 5-2-11 17 8-4-12 19L0-16l17 5L6-30l7 4-10-17 5 2Z"/></g>',
      )
      .join('');
  return `<svg aria-hidden="true" class="land" viewBox="0 0 600 236" preserveAspectRatio="xMaxYMid slice">
 <defs>
  <linearGradient id="air" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#b8dcd5"/><stop offset=".65" stop-color="#fcf2d8"/></linearGradient>
  <linearGradient id="landfade"><stop stop-color="#eff5ef"/><stop offset=".14" stop-color="#eff5ef" stop-opacity=".91"/><stop offset=".54" stop-color="#eff5ef" stop-opacity="0"/></linearGradient>
  <linearGradient id="water" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#fff0cc"/><stop offset="1" stop-color="#9ac6bc"/></linearGradient>
  <linearGradient id="sun" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ffc277"/><stop offset="1" stop-color="#ffdeaa"/></linearGradient>
 </defs>
 <path fill="url(#air)" d="M0 0h600v236H0z"/>
 <circle cx="410" cy="87" r="48" fill="#fff5d7" opacity=".42"/>
 <circle cx="410" cy="87" r="38" fill="url(#sun)"/>
 <g fill="#fffdf0" opacity=".77">
 <path d="M138 64q11-7 23-4 9-12 27-7 18-26 44-8 12-1 19 8 30-8 44 6l26 5z"/>
 <path d="M390 84q21-5 38-4 13-11 31-8 18-19 44-8 21-2 26 8 23-5 33 3l31 6z"/>
 <path d="M251 89q15-7 35-3 10-9 23-5 21-17 45 1l37 6z"/>
 </g>
 <path fill="#acc9c1" d="M0 110Q85 72 146 109T270 111Q322 90 362 111T457 108Q543 69 600 83V194H0Z"/>
 <path fill="#84b1a8" d="M0 141Q93 87 187 118T326 124Q374 106 415 132Q455 139 505 103T600 89V185H0Z"/>
 <path fill="#5c9388" d="M253 155Q330 149 388 144T470 118T530 107Q578 83 600 84V172H253Z"/>
 <path fill="#80ab9b" d="M0 136Q103 82 200 123T361 151L0 175Z"/>
 <path fill="url(#water)" d="M0 158h600v78H0z"/>
 <g fill="#fff7d9" opacity=".91"><path d="M357 159h105l-22 3h-71zM380 166h59l-30 3zM316 172h67l-23 2zM410 175l35-1-16 3zM364 183h51l-14 4zM396 194h37l-14 2zM369 200h84l-36 3z"/></g>
 <path fill="#498876" d="M0 143Q120 106 193 138T344 162L0 182Z"/>
 <path fill="#306e63" d="M600 119Q559 119 532 139T421 163Q482 168 600 165Z"/>
 ${pines(
   [
     [527, 158, 0.46],
     [513, 157, 0.35],
     [538, 157, 0.62],
     [554, 156, 0.94],
     [576, 153, 0.65],
     [596, 155, 1.08],
   ],
   '#306e63',
 )}
 <path fill="#295e54" d="M0 173Q110 144 190 179Q302 181 364 206Q250 198 197 222H0Z"/>
 ${pines(
   [
     [213, 193, 0.72],
     [242, 190, 0.95],
     [271, 194, 0.57],
     [256, 194, 0.4],
     [185, 184, 1.12],
   ],
   '#295e54',
 )}
 <path fill="#184e47" d="M600 165Q568 154 527 183T392 228L344 236H600Z"/>
 ${pines(
   [
     [477, 213, 0.38],
     [501, 208, 0.76],
     [548, 204, 1.41],
     [573, 200, 1.76],
     [594, 192, 1.28],
     [524, 213, 1.09],
     [454, 222, 0.57],
   ],
   '#184e47',
 )}
 <path fill="#103e3b" d="M600 207q-55-7-146 29h146z"/>
 <g fill="none" stroke="#37655c" stroke-width="1.65" stroke-linecap="round"><path d="M325 50q6-1 10 4 1-6 9-9M350 33q5 0 8 4 3-5 8-6M310 66q4-1 6 2 2-4 6-5"/></g>
 <g transform="translate(392 191)"><path fill="#24574e" d="M-10-1h24l-4 4H-6Z"/><path fill="#fffbea" d="M0-21v19H-9zM2-16l9 14H2z"/></g>
 <path fill="url(#landfade)" d="M0 0h600v236H0z"/>
 </svg>`;
}
