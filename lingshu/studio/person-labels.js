/** 功能名：取人物显示编号。适用条件：已有可见的人物卡。子功能：优先采用本轮编号，缺失时保留完整编号。不适用条件：不自行截取尾号。 */
export const personCode = (p) => p.code || p.id;

/** 功能名：生成人物完整标签。适用条件：可见的人物资料。子功能：将可选备注与编号附在姓名后。不适用条件：不以显示名作为主键。 */
export const personLabel = (p) => [p.name, p.caption, '#' + personCode(p)].filter(Boolean).join(' · ');

/** 功能名：标出同名人物。适用条件：只传入本次参与显示的人物，同一人在多条记录中可以重复。
 * 子功能：按编号去重，再统计规范化姓名，只给重名者附辨认编号。不适用条件：不改写原名，不以重名合并身份。 */
export function personCodes(people) {
  const counts = new Map();
  const unique = new Map(people.map((p) => [p.id, p]));
  /** 功能名：比较界面上的姓名。适用条件：姓名为文本。子功能：统一宽窄与大小写，合并连续空白。不适用条件：不处理谐音与别名。 */
  const folded = (name) => name.normalize('NFKC').toLowerCase().trim().replace(/\s+/g, ' ');
  for (const p of unique.values()) {
    const key = folded(p.name);
    counts.set(key, (counts.get(key) || 0) + 1);
  }
  const codes = new Map();
  for (const p of unique.values()) {
    if (counts.get(folded(p.name)) > 1) codes.set(p.id, personCode(p));
  }
  return codes;
}

/** 功能名：生成紧凑人物名。适用条件：本次范围已有重名编号表。子功能：只给表中人物附编号。不适用条件：不作为身份凭证。 */
export const shortName = (p, codes) => codes.has(p.id) ? p.name + ' #' + codes.get(p.id) : p.name;
