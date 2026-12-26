"""只用临时合成共库，比较同一问题的全链重放、原件读取和服务内耗时。"""

import argparse
import gc
import json
import sys
from collections import Counter
from contextlib import ExitStack
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter
from unittest.mock import patch

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters import journal, ntfs_version, originals, shared_journal as shared
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.kernel import Change, Note, Rejected, Scope
from lingshu.kernel.ledger import Ledger, canonical, digest, loads
from lingshu.kernel.model import check
from lingshu.kernel import parts
from lingshu.plugins import importance, term_search
from lingshu.studio.session import Session
from lingshu.studio.unified import UnifiedDesk

SCOPE = Scope("local", "lin")
NOW = datetime(2026, 12, 26, 4, tzinfo=timezone.utc)


def sample(count):
    """功能名：生成个人账本。适用条件：每批一百条合成日记。
    子功能：每条附原话，另设五个订正、反证和撤回用版本。不适用条件：真实对话分布。
    """
    first = datetime(2026, 1, 1, tzinfo=timezone.utc)
    n = Note(
        "A",
        "diary",
        "message",
        "木棉厅排练",
        "鹭湾排练时间为周三。",
        "排练",
        first,
        "notice",
    )
    edits = [
        Change("add", note=n, utterance="原来周三"),
        Change(
            "correct",
            "A",
            replace(n, id="B", body="鹭湾排练改至周六，上午十点在木棉厅集合。"),
            utterance="时间改到周六",
        ),
        Change(
            "add",
            note=replace(n, id="C", body="器材已签收", title="器材", source="receipt"),
        ),
        Change(
            "add",
            note=replace(
                n,
                id="D",
                body="器材未签收",
                title="器材异议",
                against=("C",),
                source="desk",
            ),
        ),
        Change("add", note=replace(n, id="E", body="仅为暂存", title="暂存")),
        Change("withdraw", "E"),
    ]
    log = Ledger(SCOPE)
    for i, change in enumerate(edits):
        log, _ = log.append(
            (change,), expected=log.head, token=f"p{i}", known=first + timedelta(days=i)
        )
    when = datetime(2026, 6, 1, tzinfo=timezone.utc)
    for i in range(count // 100):
        batch = tuple(
            Change(
                "add",
                note=Note(
                    f"day-{i}-{j}",
                    "diary",
                    "message",
                    f"合成试用{j}",
                    f"合成试用{i}-{j}\r\n记录测试🍃  \n",
                    "试用",
                    when,
                    "sample",
                ),
                utterance=f"原话{j}",
            )
            for j in range(100)
        )
        log, _ = log.append(batch, expected=log.head, token=f"trial{i}", known=when)
    return log.append(
        (Change("withdraw", "day-0-1"),), expected=log.head, token="drop", known=when
    )[0]


def measure(root, count, rounds):
    """功能名：试迁并计量。适用条件：新建的临时目录。
    子功能：先验默认上限，十万条仅在独立测试进程中暂设 64 MiB。不适用条件：修改产品或读取用户目录。
    """
    home, key, source = root / "account", root / "holder.key", root / "personal"
    home.mkdir(mode=0o700)
    source.mkdir(mode=0o700)
    auth = LocalAuthority(home, "demo", "lin", key, mode="new")
    rows = [
        dict(
            session=sid,
            subject=user,
            operator=user,
            subject_kind="human",
            operator_kind="human",
            maintain=False,
            grants={"session:" + sid: ["write"], "self:" + user: ["write", "review"]},
        )
        for sid, user in (("desk", "lin"), ("away", "lin"), ("other", "yu"))
    ]
    auth.confirm(auth.preview(None, dict(rows=rows, retire=[]))[0], None)
    managed = Records(home, "demo", "lin", "desk")
    store = shared.SharedJournal(managed, SCOPE, key)
    log = sample(count)
    head = log.head
    path = source / "journal.json"
    size = path.write_bytes(log.dump().encode("utf8"))
    path.chmod(0o600)
    del log
    limit = journal.MAX_BYTES
    if count == 100000:
        try:
            store.transfer(source)
        except Rejected as exc:
            check(str(exc) == "journal_limit", "unexpected_limit")
        else:
            raise AssertionError("expected journal_limit")
        limit = 64 * 1024 * 1024
    with (
        patch.object(journal, "MAX_BYTES", limit),
        patch.object(shared, "MAX_BYTES", limit),
    ):
        store.transfer(source, expect=store.transfer(source)["expect"])
        check(store.check_access() == head, "migration")
        desk = UnifiedDesk(Session(store, clock=lambda: NOW), managed, key, edit=True)
        err, raw = desk.request_json(
            canonical(dict(op="open", source="personal")).encode()
        )
        check(err is None, "open")
        body = dict(
            op="search",
            source="personal",
            ticket=loads(raw)["ticket"],
            params=dict(query="木棉厅排练"),
        )
        payload = canonical(body).encode()
        stats = []
        for _ in range(rounds):
            sample_stats, ref = query(desk, payload)
            stats.append(sample_stats)
        body.update(op="get", params=dict(ref=ref))
        details = [query(desk, canonical(body).encode())[0] for _ in range(2)]
        check(details[0]["digest"] == details[1]["digest"], "changed_detail")
        check(
            store.check_access() == head and len({s["digest"] for s in stats}) == 1,
            "changed_result",
        )
        return dict(
            rows=count,
            limit_mib=limit // (1024 * 1024),
            logical_bytes=size,
            head=head,
            median_ms=median(s["ms"] for s in stats),
            samples=stats,
            details=details,
        )


def query(desk, payload):
    """功能名：计量一次实际查询。适用条件：持有人已选定共库个人区。
    子功能：保留真实校验，分线程安全计数，去掉随机定位符后摘要对比。不适用条件：物理磁盘读数。
    """
    lock = Lock()
    counts = Counter()

    def watch(obj, name, label, position=None):
        """功能名：记录原路径的实际调用。适用条件：隔离单请求。
        子功能：按次数或输入集合大小计量。不适用条件：替换校验或打分结果。
        """
        original = getattr(obj, name)

        def counted(*args, **kwargs):
            """功能名：保留实际返回值。适用条件：已知调用签名。
            子功能：兼容原件并发复核。不适用条件：统计失败的部分结果。
            """
            result = original(*args, **kwargs)
            with lock:
                counts[label] += 1 if position is None else len(args[position])
            return result

        stack.enter_context(patch.object(obj, name, counted))

    gc.collect()
    with ExitStack() as stack:
        watch(originals, "verify_content", "reads")
        watch(ntfs_version.Probe, "inspect", "versions")
        watch(shared, "_restore", "restores")
        watch(parts, "_propose", "eligible", 2)
        watch(term_search, "_rank", "rank", 1)
        watch(parts, "_reopen", "hot")
        watch(importance.Deviation, "next", "scores")
        start = perf_counter()
        err, raw = desk.request_json(payload)
        ms = (perf_counter() - start) * 1000
    check(err is None, "query")
    reply = loads(raw)
    ref = None
    if "hits" in reply:
        for hit in reply["hits"]:
            handle = hit.pop("ref")
            if hit["id"] == "B":
                ref = handle
            check(hit["id"] not in ("E", "day-0-1"), "response")
        check(ref is not None, "response")
    else:
        check("周六" in reply["item"]["content"], "detail")
    fields = ("reads", "versions", "restores", "eligible", "rank", "hot", "scores")
    return dict(ms=round(ms, 2), digest=digest(reply), **{k: counts[k] for k in fields}), ref


def main():
    """功能名：运行隔离基准。适用条件：源码树或隔离安装包。
    子功能：只接受样本量和轮数，标准输出仅有计数与摘要。不适用条件：线上压力测试。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rows", type=int, choices=(1000, 10000, 100000), default=1000)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("轮数至少为 1")
    with TemporaryDirectory() as tmp:
        print(
            json.dumps(measure(Path(tmp).resolve(), args.rows, args.rounds)), flush=True
        )


if __name__ == "__main__":
    main()
