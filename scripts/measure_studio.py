"""Reproducible local synthetic load and context-meter experiments. No workspace inputs."""

from __future__ import annotations

import argparse
import platform
import sys
import tempfile
from dataclasses import replace
from datetime import datetime, timedelta
from importlib.metadata import version
from math import ceil
from pathlib import Path
from time import perf_counter_ns

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import FileStore
from lingshu.demo import ZONE
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Scope
from lingshu.kernel.ledger import canonical
from lingshu.kernel.model import check
from lingshu.plugins import heat
from lingshu.plugins.context import Request, prepare
from lingshu.plugins.importance import Review
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 50, tzinfo=ZONE)


def message(i):
    """功能名：构造合成日记消息。
    适用条件：索引表示距离当前时刻的三分钟间隔数。
    子功能：生成独立编号、可重复分组和已知格式的文字。
    不适用条件：不读取用户消息，不模拟自然语言分布。
    """
    event = f"观察第{i % 40:02d}组"
    when = NOW - timedelta(minutes=3 * i)
    item = Note(
        f"item-{i}",
        "diary",
        "message",
        event,
        f"第{i:05d}号记录，今天观察小树叶片，共有{i % 23}片新叶。",
        event,
        when,
        "self",
    )
    return Change("add", note=item)


def latency(call, n):
    """功能名：记录同一操作的耗时分位数。
    适用条件：提供可以重复执行的调用和正样本数。
    子功能：用单调时钟逐次计时，返回最后一次结果及按近秩法计算的毫秒数。
    不适用条件：不消除机器负载、缓存预热或进程切换造成的波动。
    """
    costs = []
    for _ in range(n):
        start = perf_counter_ns()
        value = call()
        costs.append((perf_counter_ns() - start) / 1e6)
    costs.sort()
    return value, {
        "p50": round(costs[ceil(n * 0.5) - 1], 3),
        "p95": round(costs[ceil(n * 0.95) - 1], 3),
    }


def measure(size, samples):
    """功能名：在临时工作台比较整库读取、回顾和单条热度计算。
    适用条件：规模一至四千零九十六条，采样一至一百次。
    子功能：核对同一快照上的整库与单条分数，分别记录开库、查询和首页输出成本。
    不适用条件：不计真实网络、用户操作和模型调用，不能推算生产吞吐。
    """
    check(1 <= size <= 4096 and 1 <= samples <= 100, "range")
    with tempfile.TemporaryDirectory() as temp:
        scope = Scope("measure", "synthetic")
        store = FileStore(temp, scope, create=True)
        engine = Engine(store, scope, builtins())
        batch = tuple(message(i) for i in range(size - 1, -1, -1))
        head = store.read().head
        start = perf_counter_ns()
        engine.submit(batch, expected=head, token="one", known=NOW)
        write = (perf_counter_ns() - start) / 1e6
        h = Horizon(NOW, NOW)
        session = Session(store, clock=lambda: NOW)
        query = Query("小树今天长了多少片新叶", 10, 3600)

        def reopened():
            return FileStore(temp, scope).read().head

        current = store.read().head
        results = {"single_batch_commit": round(write, 3)}
        opened, results["reopen"] = latency(reopened, samples)
        check(opened == current, "reopen")
        view, results["project"] = latency(lambda: engine.snapshot(h), samples)
        report, results["impressions"] = latency(lambda: Review(view), samples)
        check(len(report.scores) == size, "messages")
        for label, pos in (("first", size - 1), ("middle", size // 2), ("last", 0)):
            target = f"item-{pos}"
            signal, results[f"heat_{label}"] = latency(
                lambda k=target: heat.signal(view, k, "mention", NOW), samples
            )
            check(
                signal["importance"] == round(report.scores[target].low / 100, 5),
                "score",
            )
        found, results["lookup"] = latency(
            lambda: engine.search("diary", query, h), samples
        )
        check(len(found.hits) == min(10, size) and found.bytes_used <= 3600, "lookup")
        result, results["state_json"] = latency(
            lambda: canonical(session.request({"op": "state"})).encode("utf8"), samples
        )
        check(store.read().head == current, "unexpected_write")
        db = store.path.parent / "journal.sqlite3"
        index_bytes = db.stat().st_size if db.exists() else 0
        docs = [p.stat().st_size for p in (store.path.parent / "originals").rglob("*.md")]
        return {
            "messages": size,
            "samples": samples,
            "ms": results,
            "journal_bytes": store.path.stat().st_size,
            "sqlite_bytes": index_bytes,
            "md_files": len(docs),
            "md_bytes": sum(docs),
            "total_bytes": store.path.stat().st_size + index_bytes + sum(docs),
            "state_bytes": len(result),
            "hit_count": len(found.hits),
            "selected_body_bytes": found.bytes_used,
            "omitted": found.omitted,
            "body_bytes_examined": sum(len(c.note.body.encode("utf8")) for c in batch),
        }


def token_check():
    """功能名：核对可选分词器的材料用量。
    适用条件：明确选择词元测试，且分词器及其编码可用。
    子功能：遍历不同上限，对照实际交付文本的编码长度与报告值。
    不适用条件：不代表其他模型的计数方式，不参与默认离线性能对照。
    """
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")

    def count(raw):
        """功能名：取得整段材料的词元个数。
        适用条件：使用本次选定的普通文本编码。
        子功能：编码完整字符串后计数，与交付材料对照。
        不适用条件：不包括对话封装的额外开销。
        """
        return len(enc.encode_ordinary(raw))

    e = Session.practice(clock=lambda: NOW).engine()
    request = Request(
        e.scope, "周报交接", ("rule", "signed", "owner"), ("readback", "same")
    )
    full = prepare(e, request, now=NOW, count_tokens=count)
    check(full.status == "ready" and count(full.append) == full.tokens_used, "full")
    thresholds = {}
    for cap in range(full.tokens_used + 1):
        item = prepare(e, replace(request, max_tokens=cap), now=NOW, count_tokens=count)
        check(len(enc.encode(item.append)) <= cap, "overspend")
        if item.append:
            check(
                item.added[:3] == request.required
                and item.tokens_used == count(item.append),
                "alignment",
            )
        thresholds.setdefault(item.status + "|" + ",".join(item.added), cap)
    return {
        "encoding": enc.name,
        "version": version("tiktoken"),
        "tested_caps": full.tokens_used + 1,
        "full_bytes": full.bytes_used,
        "full_tokens": full.tokens_used,
        "minimum_by_set": thresholds,
    }


def main():
    """功能名：按指定规模输出实测记录。
    适用条件：从命令行运行，使用临时合成库。
    子功能：记录环境并逐个执行规模测量，按选项附加词元核对。
    不适用条件：不改写用户账本，不把单机读数当成通过门槛。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="*", type=int, default=[128, 512, 2048])
    parser.add_argument("--samples", type=int, default=7)
    parser.add_argument(
        "--tokens",
        action="store_true",
        help="Optional tiktoken experiment. May retrieve the encoding on first use.",
    )
    options = parser.parse_args()
    print(
        canonical(
            {
                "os": platform.system(),
                "python": platform.python_version(),
                "machine": platform.machine(),
            }
        ),
        flush=True,
    )
    for size in options.sizes:
        print(canonical(measure(size, options.samples)), flush=True)
    if options.tokens:
        print(canonical(token_check()), flush=True)


if __name__ == "__main__":
    main()
