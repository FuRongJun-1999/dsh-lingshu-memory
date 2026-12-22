"""Render the capability tri-state table from the capability graph (generated, machine-checked)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GRAPH = ROOT / 'spec' / 'capability_graph.json'
STATUS = ROOT / 'spec' / 'memory_migration_status.json'
OUT = ROOT / 'docs' / 'CAPABILITY_TRI_STATE.md'


def load():
    graph = json.loads(GRAPH.read_text(encoding='utf-8'))
    return graph['capabilities']


def classify(capability):
    """Return (entry, entry_exists, implementation_count, test_covered)."""
    entry = (capability.get('entry') or {}).get('path')
    implementations = [item.get('path') for item in (capability.get('implementation') or []) if item.get('path')]
    entry_exists = bool(entry) and (ROOT / entry).exists()
    stems = {Path(path).stem for path in implementations}
    if entry:
        stems.add(Path(entry).stem)
    tests = {path.stem for path in (ROOT / 'tests').glob('test_*.py')}
    covered = bool(stems & {stem[5:] for stem in tests}) or bool(stems & tests)
    return entry, entry_exists, len(implementations), covered


def render():
    capabilities = load()
    isolated = [c for c in capabilities if c['state'] == 'isolated']
    dependency = [c for c in capabilities if c['state'] == 'dependency']
    missing_entry = [c['id'] for c in capabilities if not classify(c)[1]]
    no_test = [c['id'] for c in capabilities if not classify(c)[3]]
    lines = [
        '# 历史能力图在现行源码中的位置（生成）',
        '',
        '> 旧运行时及专属用例已固定到 [研究快照](https://github.com/FuRongJun-1999/dsh-lingshu-memory/tree/823efd2bd1783814469f0f223b1eb9eb9862acc8)。入口存在和同名测试两列仅统计当前主线。',
        '',
        '> 由 `scripts/capability_tri_state.py` 从 `spec/capability_graph.json` 生成，`tests/test_capability_tri_state.py` 守漂移。',
        '> 本表只描述**代码位置**与**测试覆盖**，不构成发布资格；发布资格以 `docs/ACCEPTANCE.md` 与 `scripts/release_gate.py` 为准。',
        '',
        '## 汇总',
        '',
        '| 项 | 值 |',
        '|---|---|',
        '| 能力总数 | %d |' % len(capabilities),
        '| 隔离实现（isolated） | %d |' % len(isolated),
        '| 跨层依赖（dependency，无独立入口） | %d |' % len(dependency),
        '| 无独立入口 | %d |' % len(missing_entry),
        '| 无同名测试 | %d |' % len(no_test),
        '',
        '## 明细',
        '',
        '| 能力 | 状态 | 入口 | 入口存在 | 实现文件数 | 有同名测试 |',
        '|---|---|---|---:|---:|---|',
    ]
    for capability in capabilities:
        entry, entry_exists, implementations, covered = classify(capability)
        lines.append('| `%s` | %s | %s | %s | %d | %s |' % (
            capability['id'], capability['state'], ('`%s`' % entry) if entry else '（无）',
            '是' if entry_exists else '否', implementations, '是' if covered else '否'))
    lines.append('')
    if missing_entry:
        lines.append('## 无独立入口的依赖项')
        lines.append('')
        lines.append('以下能力没有单独入口文件，实现在依赖模块中；这是结构选择，不是缺口，但发布说明不得把它当作独立 API。')
        lines.append('')
        for ident in missing_entry:
            cap = next(c for c in capabilities if c['id'] == ident)
            impl = ', '.join(sorted({item.get('path') for item in (cap.get('implementation') or []) if item.get('path')}))
            lines.append('- `%s`：%s' % (ident, impl))
        lines.append('')
    return chr(10).join(lines) + chr(10)


def write():
    OUT.write_text(render(), encoding='utf-8', newline='\n')
    return OUT


def main(argv):
    if '--write' in argv:
        path = write()
        print('written:', path.relative_to(ROOT))
        return 0
    current = OUT.read_text(encoding='utf-8') if OUT.exists() else ''
    if current != render():
        print('TRI_STATE_DRIFT: docs/CAPABILITY_TRI_STATE.md differs from generator')
        return 1
    print('capability tri-state: PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))