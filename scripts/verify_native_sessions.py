"""按原始先后顺序采集内存会话，保留各次请求遇到的配置、时钟和账本版本。"""
from functools import wraps
import sys
import unittest
from unittest.mock import patch

from verify_native_workflows import (ROOT, MemoryStore, Rejected, TraceResult,
                                     canonical, current)
from lingshu.studio.session import Session

TESTS = (
    "test_recall_cues", "test_lingshu_life_example", "test_lingshu_catalog", "test_lingshu_reading",
    "test_lingshu_recall", "test_lingshu_trial", "test_trial_safeguards",
    "test_studio_wiring", "test_independent_review", "test_journal_open",
    "test_heat", "test_lingshu_studio", "test_search_routes", "test_term_search",
    "test_chat_budget", "test_chat_recall", "test_chat_lookup", "test_studio_boundary",
    "test_lingshu_network", "test_lingshu_biography", "test_lingshu_contact_history",
    "test_lingshu_notebook", "test_episodes", "test_planner", "test_working",
    "test_checklist", "test_event_tree", "test_reconstruction", "test_lingshu_attention",
    "test_activation", "test_turn_session", "test_context_review", "test_lingshu_levels",
    "test_lingshu_knowledge", "test_lingshu_inquiry", "test_lingshu_assets",
)


def capture():
    """功能名：跟录会话。适用条件：内置搜索和原仓合成数据。
    子功能：收集完整输出与拒绝码，保存真实请求时刻。不适用条件：不录入文件库及自定义插件。
    """
    original = Session.request
    clock = Session.now
    snapshots, sessions, seen, entries = {}, {}, {}, []
    skipped = 0

    @wraps(clock)
    def tick(s):
        """功能名：观测读时。适用条件：原会话内部取时。
        子功能：保存本次请求首个时刻。不适用条件：不主动读取时钟。
        """
        t = clock(s)
        seen.setdefault(s, t)
        return t

    @wraps(original)
    def record(s, args):
        """功能名：记录请求。适用条件：内存账本的标准操作。
        子功能：按会话保留顺序与上下文。不适用条件：无法编码的输入不作跨进程对照。
        """
        nonlocal skipped
        if (type(s.store) is not MemoryStore or not s._builtin_search or s._review_resolver
                or type(args) is not dict or type(args.get("op")) is not str):
            return original(s, args)
        seen.pop(s, None)
        log = s.store._log
        context = dict(case=current.get(), session=sessions.setdefault(s, len(sessions)),
                       ledger=log.head, demo=s.demo, parts=s.enabled, paused=s.paused,
                       level=s.chat_level, config=s.config, query=args)
        answer = None
        try:
            result = original(s, args)
            answer = {"result": result}
            return result
        except Rejected as error:
            answer = {"error": str(error)}
            raise
        finally:
            if answer is not None:
                try:
                    row = canonical(dict(context, time=seen.get(s, s._start), answer=answer))
                    if log.head not in snapshots:
                        snapshots[log.head] = log.dump().strip()
                except (TypeError, ValueError, OverflowError):
                    skipped += 1
                else:
                    entries.append(row)

    modules = sys.argv[1:] or TESTS
    if not all(name in TESTS for name in modules):
        raise ValueError("只能选择已登记的仓库测试")
    with patch.object(Session, "request", record), patch.object(Session, "now", tick):
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "sessions.jsonl").write_text(
        "\n".join([*snapshots.values(), *entries]) + "\n", encoding="utf8")
    print(f"会话 {len(sessions)} 个，原操作 {len(entries)} 次，无法序列化 {skipped} 次。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
