"""仅从仓库内 DSH 合成会话采集阅读和复核的对照值。"""
from dataclasses import asdict
from contextlib import ExitStack
from unittest.mock import patch
from functools import wraps
import json
import sys
import unittest
from verify_native_workflows import ROOT, TraceResult, current, Rejected
from verify_native_recall import encode
from lingshu import dsh_mcp, dsh_read


def capture():
    """功能名：观察只读输入。适用条件：一次性工作区和模拟授权。
    子功能：保留每个来源的独立提交链、候选限制和预期结果。不适用条件：不连接宿主或日常资料库。
    """
    logs, samples = {}, []
    original, review = dsh_read.Reader.page, dsh_mcp.ManagedChannel._review

    def store(engine):
        """功能名：保存测试用版本。适用条件：本次测试的提交链。
        子功能：按头摘要去重。不适用条件：不保存路径或连接参数。
        """
        ledger = engine.store.read()
        logs.setdefault(ledger.head, ledger.dump())
        return ledger.head

    def save(data):
        """功能名：冻结读请求。适用条件：预期返回可表示成 JSON。
        子功能：保留时间和实例编号。不适用条件：不写入回放目标。
        """
        data["case"] = current.get()
        samples.append(json.dumps(data, default=encode, ensure_ascii=False, separators=(",", ":")))

    @wraps(original)
    def page(reader, sources, moment, exact, args, **kw):
        """功能名：采集一页。适用条件：合成私库和发布库。
        子功能：核对精确编号、检索或翻页状态。不适用条件：不改变可读集合。
        """
        data = dict(kind="page", indexed=reader.indexed, moment=asdict(moment), exact=exact, args=args, kw=kw)
        try:
            result, state = original(reader, sources, moment, exact, args, **kw)
            copy = result.copy()
            if "inventory" in copy:
                copy["inventory"] = sorted([list(key), value] for key, value in copy["inventory"].items())
            data["result"] = [copy, state]
            return result, state
        except Rejected as error:
            data["error"] = str(error)
            raise
        finally:
            if "result" in data or "error" in data:
                try:
                    data["sources"] = [dict(scope=s.scope, namespace=s.namespace, ledger=store(s.engine),
                         transfer_head=s.transfer_head, transfers=s.transfers, ticket=s.transfer_ticket) for s in sources]
                    save(data)
                except (OSError, ValueError, TypeError):
                    pass

    @wraps(review)
    def inspect(channel, access, now, args):
        """功能名：观察事项复核。适用条件：已固定范围的合成会话。
        子功能：保存每条原件的授权结果和证据路径。不适用条件：不保存浏览器令牌。
        """
        scope = channel.review_scope
        if scope is None:
            return review(channel, access, now, args)
        if scope == "session":
            engine, scope, namespace = channel.engine, "session:" + channel.session, channel.source
        else:
            folder = dsh_mcp.scope_directory(channel.home, channel.account, scope)
            engine, namespace = dsh_mcp._open_engine(folder), folder.name
        data = dict(kind="review", scope=scope, namespace=namespace, account=channel.account,
                    ledger=store(engine), stamp=access.stamp, args=args, at=now,
                    denied=access.withdrawn.get(scope, ()))
        try:
            data["result"] = review(channel, access, now, args)
            return data["result"]
        except Rejected as error:
            data["error"] = str(error)
            raise
        finally:
            if "result" in data or "error" in data:
                data["after"] = channel.access.stamp
                save(data)

    with ExitStack() as stack:
        stack.enter_context(patch.object(dsh_read.Reader, "page", page))
        stack.enter_context(patch.object(dsh_mcp.ManagedChannel, "_review", inspect))
        suite = unittest.defaultTestLoader.loadTestsFromNames((
            "test_dsh_mcp", "test_context_review", "test_compound_recall", "test_recall_cues",
            "test_migration_access", "test_legacy_import", "test_dsh_receipt", "test_legacy_partitions"))
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    with (folder / "dsh.jsonl").open("w", encoding="utf8") as out:
        for line in (*logs.values(), *samples):
            out.write(line.rstrip() + "\n")
    print(f"已采集 {len(logs)} 份合成提交链与 {len(samples)} 次查询。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
