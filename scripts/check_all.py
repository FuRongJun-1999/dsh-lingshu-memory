"""Run all local specification gates with explicit UTF-8 subprocesses."""
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONUTF8='1', PYTHONDONTWRITEBYTECODE='1')

COMMANDS = [
    [sys.executable, '-B', 'scripts/v4_tasks.py'],
    [sys.executable, '-B', '-m', 'scripts.verify_codex_path'],
    [sys.executable, '-B', 'scripts/spec_tools.py', 'check'],
    [sys.executable, '-B', 'scripts/spec_tree.py'],
    [sys.executable, '-B', 'scripts/capability_graph.py'],
    [sys.executable, '-B', 'scripts/memory_migration_status.py'],
    [sys.executable, '-B', 'scripts/ledger_check.py'],
    [sys.executable, '-B', 'scripts/release_gate.py'],
    [sys.executable, '-B', 'scripts/migration_gate.py'],
    [sys.executable, '-B', 'scripts/workspace_index.py'],
    [sys.executable, '-B', 'scripts/public_guard.py'],
    [sys.executable, '-B', 'scripts/layer_guard.py'],
    [sys.executable, '-B', '-m', 'unittest', 'discover', '-s', 'tests', '-v'],
]


def main():
    """功能名：完整执行规格验收。
    适用条件：解释器和子进程均保留断言。
    子功能：拒绝优化模式，逐项运行并汇总真实退出状态。
    不适用条件：不代表生产运行验收。
    """
    if not __debug__ or ENV.get('PYTHONOPTIMIZE', '') not in ('', '0'):
        raise SystemExit('验收需要启用断言，请关闭 -O、-OO 和 PYTHONOPTIMIZE')
    failures = 0
    for argv in COMMANDS:
        result = subprocess.run(argv, cwd=ROOT, env=ENV, shell=False, capture_output=True,
                                text=True, encoding='utf-8', errors='replace')
        print('GATE', ' '.join(argv[1:]), 'EXIT', result.returncode)
        print(result.stdout, end='')
        print(result.stderr, end='')
        failures += result.returncode != 0
    print('SPECIFICATION TOOLS:', 'PASS' if not failures else 'FAIL')
    # Static statement, not a runtime reading: this script only runs unit/spec gates
    # against synthetic stores. Say what it does not do so nobody reads the line as a
    # gate that ran and passed.
    print('PRODUCTION RUNTIME GATES: NOT_RUN (static statement, not a runtime reading: '
          'no production store, no power-loss test, no multi-host run)')
    return bool(failures)


if __name__ == '__main__':
    raise SystemExit(main())
