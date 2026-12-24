// 功能名：生成离线设计选样。
// 适用条件：在源码树中比较三套布局和安装向导。
// 子功能：仅读取共享图标、语言包与内置练习记录，生成物放在忽略目录。
// 不适用条件：不读取个人资料，不执行安装或修改系统。
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const read = (name) => readFileSync(new URL(name, import.meta.url), 'utf8');
const practice = JSON.parse(read('../../native/assets/practice.json'));
const notes = practice.flatMap((row) => row.changes)
  .filter((entry) => entry.note)
  .map(({ note: n }) => ({
    id: n.id, kind: n.kind, part: n.part, title: n.title, body: n.body, event: n.event,
    tags: n.tags ?? [], paths: n.paths ?? [],
    when: n.occurred.slice(5, 10).replace('-', '.') + '  ' + n.occurred.slice(11, 16),
  }));
const parts = {
  icons: read('../../lingshu/studio/icons.js'),
  locale: read('../../lingshu/studio/locale.js'),
  data: JSON.stringify(notes).replaceAll('<', '\\u003c'),
  style: read('style.css'),
  ui: read('preview.js'),
};
const html = read('concept.html').replace(/%%(\w+)%%/g, (_, key) => parts[key]);
const module = html.split('<script type="module">')[1].split('</script>')[0];
const syntax = spawnSync(process.execPath, ['--input-type=module', '--check'], {
  input: module, encoding: 'utf8',
});
if (syntax.status !== 0) throw Error(syntax.stderr || '脚本校验失败');
const output = new URL('../../.work/songjian-design.html', import.meta.url);
mkdirSync(new URL('.', output), { recursive: true });
writeFileSync(output, html, 'utf8');
console.log('已生成设计选样', fileURLToPath(output));
