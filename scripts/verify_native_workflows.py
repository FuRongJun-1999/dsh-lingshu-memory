"""只从仓库内存测试提取场景，验证 Rust 对旧账本和同一请求的判定。"""
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(1, str(ROOT / "tests"))

from lingshu import workflow
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Rejected
from lingshu.kernel.ledger import canonical
from lingshu.plugins.search import builtins

TESTS = (
    "test_planner", "test_checklist", "test_working", "test_lingshu_notebook",
    "test_episodes", "test_event_tree", "test_reconstruction", "test_lingshu_attention",
    "test_lingshu_network", "test_lingshu_contact_history", "test_lingshu_biography",
    "test_lingshu_levels", "test_lingshu_inquiry", "test_lingshu_knowledge",
    "test_lingshu_assets", "test_lingshu_evidence_skill", "test_activation",
    "test_context_review", "test_plugin_boundaries", "test_turn_session",
)
current = ContextVar("case", default="测试")


class TraceResult(unittest.TextTestResult):
    def startTest(self, test):
        """功能名：标记测试编号。适用条件：合成操作。
        子功能：提供定位信息。不适用条件：不记录终端或用户内容。
        """
        current.set(test.id())
        super().startTest(test)


def capture():
    """功能名：采集内置单元测试的持有人操作。适用条件：使用原版内置注册表和内存存储。
    子功能：保存输入、操作前的提交链和原版输出。不适用条件：不访问文件资料库、模拟器及私人插件。
    """
    original = workflow.run
    scenarios = {}
    entries = []
    count = 0
    standard = builtins()

    @wraps(original)
    def recorded(engine, request, *, expected, now):
        """功能名：观测工作流边界。适用条件：可独立序列化的测试。
        子功能：只旁观一次调用，保留原有返回值和异常。不适用条件：不能改变测试断言。
        """
        nonlocal count
        eligible = (type(engine.store) is MemoryStore and not engine.paused
                    and type(request) is dict and isinstance(request.get("action"), str)
                    and all(k in standard.readers and type(r) is type(standard.readers[k])
                            and r.kinds == standard.readers[k].kinds
                            for k, r in engine.registry.readers.items()))
        if not eligible:
            return original(engine, request, expected=expected, now=now)
        log = engine.store._log
        answer = None
        try:
            result = original(engine, request, expected=expected, now=now)
            answer = {"result": result}
            return result
        except Rejected as error:
            answer = {"error": str(error)}
            raise
        finally:
            if answer is not None:
                try:
                    row = canonical(dict(case=current.get(), ledger=log.head, query=request,
                                         expected=expected, time=now, parts=list(engine.registry.readers),
                                         answer=answer))
                    if log.head not in scenarios:
                        scenarios[log.head] = log.dump().strip()
                except (TypeError, ValueError, OverflowError):
                    count += 1
                else:
                    entries.append(row)

    modules = sys.argv[1:] or TESTS
    if not all(name in TESTS for name in modules):
        raise ValueError("只能选择已登记的仓库测试")
    with patch.object(workflow, "run", recorded):
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "workflows.jsonl").write_text(
        "\n".join([*scenarios.values(), *entries]) + "\n", encoding="utf8")
    print(f"独立版本 {len(scenarios)} 个，原操作 {len(entries)} 次，无法序列化 {count} 次。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
