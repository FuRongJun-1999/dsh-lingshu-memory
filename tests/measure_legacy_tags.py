"""在空白临时目录复测受管旧标签。只打印合成读数和顺序摘要。"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
import platform
import sqlite3
from statistics import median
import sys
from time import perf_counter_ns
from unittest.mock import patch

# 从可信检出运行。-I 只从已安装的包加载产品，复用本目录的旧件生成器。
HERE = Path(__file__).resolve().parent
if not sys.flags.isolated:
    sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE))

from test_managed_import import Trial
from lingshu.adapters import originals
from lingshu.adapters.records import Records


def populate(trial: Trial, start: int, stop: int) -> None:
    """功能名：写入一段合成旧件。适用条件：本次临时库和独立的合成来源。
    子功能：令所有旧件共用标签，其余字段分组，分批迁入后核对数量。不适用条件：读取或覆写已有账户。
    """
    t = Trial()
    try:
        t.setUp()
        t.account, t.policy = trial.account, trial.policy
        for i in range(start, stop):
            t.node(
                f"y{i:06d}",
                aliases=[f"AT-{i:06d}"],
                tags=["北港航行", f"测站-{i % 100:02d}"],
                importance=(i % 65) / 100,
                condition_space={"observation_position": "灯塔" if i % 13 else "码头"},
                non_applicable_conditions=[],
            )
        plan, report = t.plan(batch_size=1024)
        assert plan and report["selected"] == stop - start
        done = plan.execute("apply")
        assert done["status"] == "READY" and done["written"] == stop - start
    finally:
        t.doCleanups()


def sample(
    reader: Records, query: str, options: dict, expected: int, rounds: int
) -> dict:
    """功能名：对照首查与复用位置。适用条件：合成库无并发写入，最多返回五件。
    子功能：每轮新建读者，连查两次，核对每次读件数、资格、完整页和排序摘要。
    不适用条件：清理系统缓存、观测物理磁盘读次数或以毫秒阈值裁决持续集成。
    """
    first, repeat = [], []
    reference = None
    for _ in range(rounds):
        reader = Records(
            reader.home, "home", reader.actor.subject, reader.actor.session
        )
        for times in (first, repeat):
            with patch.object(originals, "read", wraps=originals.read) as reads:
                start = perf_counter_ns()
                page = reader.search(query, limit=5, **options)
                times.append((perf_counter_ns() - start) / 1e6)
            assert len(page["hits"]) == expected == reads.call_count
            assert all(
                h["use"] == "reference_only" and h["verification"] == "unverified"
                for h in page["hits"]
            )
            if reference is None:
                reference = page
            assert page == reference
    # 不同临时库的授权、快照和修订号可以不同。跨库只比对交付字段和顺序。
    fields = ("old_id", "title", "content", "verification", "use", "legacy_route")
    values = [
        reference["truncated"],
        [[h[k] for k in fields] for h in reference["hits"]],
    ]
    return dict(
        first_ms=round(median(first), 3),
        repeat_ms=round(median(repeat), 3),
        reads=expected,
        checksum=sha256(json.dumps(values, sort_keys=True).encode()).hexdigest(),
    )


def measure(size: int, rounds: int) -> dict:
    """功能名：测量共享词与对照。适用条件：可容纳两份合成数据的临时目录。
    子功能：对比整词、问句、独有词、范围外和未核准主动调阅。不适用条件：真实业务数据或模型质量验收。
    """
    t = Trial()
    try:
        t.setUp()
        cut = min(10000, size)
        populate(t, 0, cut)
        if size > cut:
            populate(t, cut, size)
        q = "关于北港航行的情况"
        return dict(
            rows=size,
            rounds=rounds,
            system=platform.system(),
            python=platform.python_version(),
            sqlite=sqlite3.sqlite_version,
            phrase=sample(t.peer, q, {}, 5, rounds),
            exact=sample(t.peer, "北港航行", {}, 5, rounds),
            alias=sample(t.peer, "AT-000123", {}, 1, rounds),
            outside=sample(t.foreign, q, {}, 0, rounds),
            automatic=sample(
                t.peer,
                "北港航行",
                dict(automatic=True, verification="verified"),
                0,
                rounds,
            ),
        )
    finally:
        t.doCleanups()


def main() -> None:
    """功能名：选择合成规模与轮数。适用条件：可信检出，已启用断言。
    子功能：逐库输出中位数、读取数与摘要。不适用条件：指定已有数据路径或输出原件。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows", type=int, nargs="+", choices=(512, 10000, 100000), default=[512]
    )
    parser.add_argument("--rounds", type=int, default=5)
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.rounds <= 100:
        parser.error("请启用断言并使用 1 到 100 轮")
    for size in args.rows:
        print(json.dumps(measure(size, args.rounds), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
