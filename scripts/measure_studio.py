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

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import FileStore
from lingshu.demo import ZONE
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Scope
from lingshu.kernel.ledger import canonical
from lingshu.kernel.model import check
from lingshu.plugins.context import Request, prepare
from lingshu.plugins.importance import Review
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 15, 22, 50, tzinfo=ZONE)


def message(i):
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
        found, results["lookup"] = latency(
            lambda: engine.search("diary", query, h), samples
        )
        check(len(found.hits) == min(10, size) and found.bytes_used <= 3600, "lookup")
        result, results["state_json"] = latency(
            lambda: canonical(session.request({"op": "state"})).encode("utf8"), samples
        )
        check(store.read().head == current, "unexpected_write")
        return {
            "messages": size,
            "samples": samples,
            "ms": results,
            "journal_bytes": store.path.stat().st_size,
            "state_bytes": len(result),
            "hit_count": len(found.hits),
            "selected_body_bytes": found.bytes_used,
            "omitted": found.omitted,
            "body_bytes_examined": sum(len(c.note.body.encode("utf8")) for c in batch),
        }


def token_check():
    import tiktoken

    enc = tiktoken.get_encoding("o200k_base")

    def count(raw):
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
