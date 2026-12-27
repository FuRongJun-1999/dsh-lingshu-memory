"""在同一合成磁盘样本上比较原检索接口和单人格工作范围检索。"""
import argparse
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json

from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import FileStore, MAX_BYTES
from lingshu.kernel import Change, Horizon, Note, Query, Rejected
from lingshu.kernel.ledger import Ledger
from lingshu.persona import Persona


def measure(root, count):
    """功能名：对照两条检索路径。适用条件：新建临时合成磁盘样本。
    子功能：计量冷暖查询、内存及损坏拒绝。不适用条件：不改变正式容量上限。
    """
    import psutil
    proc = psutil.Process()
    base = open_instance(root, create=True)
    log = Ledger(base.scope)
    now = datetime(2026, 1, 1, tzinfo=UTC)
    needle = "紫杉庭院"
    for start in range(0, count, 4000):
        batch = tuple(Change("add", note=Note(f"day-{i}", "diary", "message",
                        "排练" if i else needle, f"合成内容{i}", "演示", now, "sample"))
                      for i in range(start, min(start + 4000, count)))
        log, _ = log.append(batch, expected=log.head, token=f"batch-{start}", known=now)
    size = len(log.dump().encode())
    print(json.dumps(dict(count=count, bytes=size, legacy_limit=MAX_BYTES, persona_limit=base._capacity)), flush=True)
    if size > MAX_BYTES:
        try:
            legacy = FileStore(root, log.scope)
            with legacy.lock:
                legacy._save(log)
        except Rejected as error:
            assert str(error) == "journal_limit"
        else:
            raise AssertionError("default limit")
    limit = max(MAX_BYTES, 64 * 1024 * 1024 if size > MAX_BYTES else 0)
    source = base
    with source.lock:
        source._save(log)
    print("saved", count, flush=True)
    for label in ("original_engine", "persona"):
        started = perf_counter()
        store = open_instance(root) if label == "persona" else FileStore(root, log.scope, logical_limit=limit)
        agent = Persona(store)
        handle = agent.agent("identity", dict(task="演示"))["conversation"]
        elapsed = round(perf_counter() - started, 3)
        for repeat in range(2):
            started = perf_counter()
            if label == "persona":
                results = agent.agent("recall", dict(conversation=handle, query=needle))["items"]
                ids = [row["id"] for row in results]
            else:
                hits = agent.engine.search("diary", Query(needle, 8, 16384, inspect=True),
                                           Horizon(now, now)).hits
                ids = [hit.document.id for hit in hits]
            duration = round(perf_counter()-started, 3)
            assert ids == ["day-0"], ids[:5]
            print(json.dumps(dict(count=count, path=label, opened=elapsed, repeat=repeat,
                                  seconds=duration, rss=proc.memory_info().rss, hits=ids)), flush=True)
    from lingshu.adapters.originals import location
    bucket, key, *_ = source._cached.sources[0]
    (root / location(bucket, key)).write_bytes(b"damaged")
    try:
        agent.agent("recall", dict(conversation=handle, query=needle))
    except Rejected as error:
        print("tamper stopped", count, str(error), flush=True)
    else:
        raise AssertionError("damaged originals")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, choices=(100, 10000, 100000))
    with TemporaryDirectory() as tmp:
        measure(Path(tmp), parser.parse_args().count)
