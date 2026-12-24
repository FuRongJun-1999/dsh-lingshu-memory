"""采集仓库合成的独立复核、项目调阅和单轮问答回执，供原生回放。"""
from dataclasses import asdict
import sys
import unittest
from unittest.mock import patch
from verify_native_workflows import ROOT, MemoryStore, TraceResult, canonical, current, Rejected
from lingshu import codex_mcp
from lingshu.plugins import project_recall, turn_receipt
from lingshu.codex_mcp import _Batch


def capture():
    """功能名：旁观合成资料交付。适用条件：内存库及内置测试。
    子功能：保留原件请求、独立凭据和人工构造的日志。不适用条件：不记录或启动真实宿主。
    """
    original = project_recall.recall
    verify, resolve = turn_receipt.verify, turn_receipt.resolve_questions
    cases, logs = [], {}

    def read(engine, **kw):
        """功能名：记录一次调阅。适用条件：合成账本。
        子功能：保留宿主确认内容和版本变化。不适用条件：不改变返回值。
        """
        if type(engine.store) not in (MemoryStore, _Batch):
            return original(engine, **kw)
        log = engine.store._log if type(engine.store) is MemoryStore else engine.store.ledger
        options = kw.copy()
        provider = options.pop("_resolve", None)
        recent = options.pop("recent", None)
        proofs = []
        data = dict(kind="read", case=current.get(), ledger=log.head, options=options,
                    parts=list(engine.registry.readers), proofs=proofs, reviewed=provider is not None)
        if recent is not None:
            data["recent"] = list(recent.items)
        if provider is not None:
            def lookup(subject):
                """功能名：观察独立复核。适用条件：原始宿主回调。
                子功能：记录受核版本及返回凭据。不适用条件：不替代真实校验。
                """
                receipt = provider(subject)
                proofs.append((asdict(subject), asdict(receipt) if receipt is not None else None))
                return receipt
            kw["_resolve"] = lookup
        try:
            result = original(engine, **kw)
            data["result"] = result
            return result
        except Rejected as err:
            data["error"] = str(err)
            raise
        finally:
            if "result" in data or "error" in data:
                data["changed"] = type(engine.store) is MemoryStore and log.head != engine.store._log.head
                if log.head not in logs:
                    logs[log.head] = log.dump().strip()
                cases.append(canonical(data))

    def observe(fn, kind, raw, expected, tool, **kw):
        """功能名：保留人工日志的原始字节。适用条件：合成回执。
        子功能：保留非法编码和空行。不适用条件：不处理用户日志。
        """
        data = dict(kind=kind, case=current.get(), raw=raw.hex() if type(raw) is bytes else None,
                    expected=expected, tool=tool, options=kw)
        try:
            result = fn(raw, expected, tool, **kw)
            data["result"] = result
            return result
        except Rejected as err:
            data["error"] = str(err)
            raise
        finally:
            if "result" in data or "error" in data:
                cases.append(canonical(data))

    def check_log(*args, **kw):
        """功能名：核对日志。适用条件：旧版测试。
        子功能：观测明确请求。不适用条件：不生成对话。
        """
        return observe(verify, "log", *args, **kw)

    def answer(*args, **kw):
        """功能名：复核六问。适用条件：旧版测试。
        子功能：检查补查结果。不适用条件：不代填答案。
        """
        return observe(resolve, "resolve", *args, **kw)

    with (patch.object(project_recall, "recall", read),
          patch.object(codex_mcp, "recall", read),
          patch.object(turn_receipt, "verify", check_log),
          patch.object(turn_receipt, "resolve_questions", answer)):
        suite = unittest.defaultTestLoader.loadTestsFromNames(
            ("test_project_recall", "test_independent_review", "test_checklist", "test_episodes",
             "test_value_route", "test_value_cache"))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    (folder / "codex.jsonl").write_text("\n".join([*logs.values(), *cases]) + "\n", encoding="utf8")
    print(f"独立版本 {len(logs)} 个，调阅及日志 {len(cases)} 次。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
