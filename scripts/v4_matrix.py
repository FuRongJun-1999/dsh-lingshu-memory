"""在两份可信源码各跑一遍功能基线，逐个比对测试名、通过与平台跳过。"""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


def matrix():
    """功能名：读取功能清单。适用条件：F01 至 F45 均有对照模块，F46 为未提供的能力。
    子功能：拒绝漏行、重复和无模块条目。不适用条件：不把测试名称当作产品验收证据。
    """
    plan = (ROOT / "docs/V4_BASELINE.md").read_text(encoding="utf8")
    rows = [row.split("|") for row in plan.splitlines() if row.startswith("| F")]
    assert [row[1].strip() for row in rows] == [f"F{i:02d}" for i in range(1, 47)]
    assert "未提供" in rows[-1][3]
    pairs = {}
    for row in rows[:-1]:
        name, = re.findall(r"\]\(\.\./tests/(test_\w+)\.py\)", row[3])
        pairs[row[1].strip()] = name
    return pairs


class Record(unittest.TextTestResult):
    def addSuccess(self, test):
        """功能名：登记成功用例。适用条件：隔离模块执行结束。
        子功能：保留完整名称，重复登记即失败。不适用条件：跳过不登记为通过。
        """
        assert test.id() not in self.passed
        self.passed.add(test.id())
        super().addSuccess(test)

    def startTestRun(self):
        """功能名：初始化记录。适用条件：单个测试进程。
        子功能：清空上轮测试名。不适用条件：不保存测试资料。
        """
        self.passed = set()


def collect():
    """功能名：实跑基线。适用条件：子进程的工作目录是指定可信检出。
    子功能：一次性加载去重后的模块并登记跳过项。不适用条件：不在同一个解释器混用新旧代码。
    """
    cwd = Path.cwd()
    sys.path[:1] = [str(cwd / "tests"), str(cwd)]
    names = sorted(set(matrix().values()))
    suite = unittest.defaultTestLoader.loadTestsFromNames(names)
    result = unittest.TextTestRunner(resultclass=Record, verbosity=1).run(suite)
    assert result.wasSuccessful() and result.testsRun == len(result.passed) + len(result.skipped)
    assert all(Path(sys.modules[name].__file__).resolve() == (cwd / "tests" / (name + ".py")).resolve()
               for name in names)
    assert Path(sys.modules["lingshu"].__file__).resolve().is_relative_to(cwd / "lingshu")
    print(json.dumps(dict(ok=sorted(result.passed), skipped=sorted(t.id() for t, _ in result.skipped))))


def run(root):
    """功能名：隔离执行一侧。适用条件：解释器依赖就绪。
    子功能：只取子进程实际报告的测试名。不适用条件：不忽略退出错误。
    """
    result = subprocess.run([sys.executable, "-X", "utf8", "-B", str(Path(__file__).resolve()), "--collect"],
                            cwd=root, stdout=subprocess.PIPE, check=True, encoding="utf8")
    return json.loads(result.stdout.splitlines()[-1])


def compare(baseline):
    """功能名：对照未变的旧用例。适用条件：已独立导出改造前源码。
    子功能：核对每个测试文件、具体用例名、成功及跳过清单，按行输出。不适用条件：不保证旧 UI 与新 UI 等效。
    """
    assert ROOT != baseline.resolve()
    rows = matrix()
    for name in set(rows.values()):
        path = Path("tests") / (name + ".py")
        assert (ROOT / path).read_bytes() == (baseline / path).read_bytes(), name
    old = run(baseline)
    new = run(ROOT)
    assert old == new, "基线用例或平台跳过清单变化"
    counts = Counter(x.split(".", 1)[0] for x in new["ok"])
    skips = Counter(x.split(".", 1)[0] for x in new["skipped"])
    for key, name in rows.items():
        assert counts[name], name
        print(key, name, "passed", counts[name], "skipped", skips[name])
    print("F46 N/A")
    print("SKIPPED", new["skipped"])
    print("PASS both trees", len(counts), "distinct modules", sum(counts.values()),
          "passed", sum(skips.values()), "skipped per tree")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--baseline", type=Path)
    group.add_argument("--collect", action="store_true", help=argparse.SUPPRESS)
    options = parser.parse_args()
    if options.collect:
        collect()
    else:
        compare(options.baseline)
