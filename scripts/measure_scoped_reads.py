"""以合成库对照原件读取次数和延迟。命令与统计口径见 docs/MANAGED_SEARCH.md。"""

import argparse
from contextlib import nullcontext
from dataclasses import asdict
from datetime import date, timedelta
from hashlib import sha256
import inspect
import json
from multiprocessing import get_context
from pathlib import Path
import random
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import measure_studio as personal
import measure_managed as managed
from lingshu.adapters import journal, originals
from lingshu.kernel.model import check
from lingshu.plugins.catalog_records import Filing, Heading, file_change


def measure(cases, rounds, *, shuffle=False):
    """功能名：按请求统计原件读取、返回内容与计时。
    适用条件：独立运行、固定业务时刻、查询执行中无其他写入。
    子功能：分开首次和后续中位数。摘要和统计在计时外计算，不打印记忆内容。
    不适用条件：操作系统物理读盘计数、并发吞吐或真实聊天质量。
    """
    results = {name: [] for name in cases}
    read = originals._read_bytes
    rng = random.Random(340)

    def counted(*args):
        """功能名：逐次计数。适用条件：读取一件原文。
        子功能：保留正式文件校验。不适用条件：缓存字节或改变返回。
        """
        nonlocal reads
        reads += 1
        return read(*args)

    with patch.object(originals, "_read_bytes", counted):
        for _ in range(rounds):
            order = list(cases)
            if shuffle:
                rng.shuffle(order)
            for name in order:
                reads = 0
                start = perf_counter()
                result = cases[name]()
                ms = 1000 * (perf_counter() - start)
                if isinstance(result, personal.FileStore):
                    value = (
                        result.published_head
                        if hasattr(result, "published_head")
                        else result._cached.log.head
                    )
                else:
                    value = (
                        result if isinstance(result, (dict, list)) else asdict(result)
                    )
                key = sha256(
                    json.dumps(
                        value, default=str, ensure_ascii=False, sort_keys=True
                    ).encode()
                ).hexdigest()
                results[name].append((key, reads, ms))
    for name, rows in results.items():
        check(len({row[0] for row in rows}) == 1, "changed_result")
        print(
            json.dumps(
                dict(
                    case=name,
                    checksum=rows[0][0],
                    calls=len(rows),
                    first_ms=round(rows[0][2], 3),
                    first_reads=rows[0][1],
                    repeated_ms=round(median(r[2] for r in rows[1:]), 3)
                    if len(rows) > 1
                    else None,
                    repeated_reads=median(r[1] for r in rows[1:])
                    if len(rows) > 1
                    else None,
                )
            ),
            flush=True,
        )
    return results


def cold(home, scope, head, options, mode, originals_count):
    """功能名：在新进程拆开测量目录、首次搜索、热查和完整核验。
    适用条件：父进程已用合成材料生成固定库，子进程只读。
    子功能：首次查询前不构造投影、不预读原件。完整核验后比对原版号。
    不适用条件：操作系统清缓存、包含解释器启动时间或访问用户目录。
    """
    store = None
    horizon = personal.Horizon(personal.NOW, personal.NOW)
    phrase = "第00127号记录" if mode == "exact" else "小树今天长了多少片新叶"
    query = personal.Query(phrase, 10, 3600)

    def opening():
        """功能名：仅打开目录。
        适用条件：已有发布点。
        子功能：保存本次句柄。
        不适用条件：提前请求内容。
        """
        nonlocal store
        store = personal.FileStore(home, scope, checkpoint=head, **options)
        return store

    def lookup():
        """功能名：按问句调阅。
        适用条件：同一文件句柄与查询。
        子功能：保留原有排序和交付检查。
        不适用条件：注入自定义排序器。
        """
        engine = personal.Engine(store, scope, personal.builtins(mode))
        return engine.search("diary", query, horizon)

    def verify():
        """功能名：检查所有原件。
        适用条件：本轮交付已完成。
        子功能：逐件核验并对照版号。
        不适用条件：把打开目录当作全量自检。
        """
        check(store.read().head == head, "changed_result")
        return {"head": head}

    result = measure(dict(open=opening, first=lookup, repeat=lookup, full=verify), 1)
    check(result["first"][0][0] == result["repeat"][0][0], "changed_result")
    check(result["full"][0][1] == originals_count, "missing_verification")
    check(result["first"][0][1] == result["repeat"][0][1] > 0, "missing_delivery")


def diary(home, count, rounds, *, launch=False):
    """功能名：重开个人合成库，比较首次搜索、热层和条件交集。
    适用条件：空白临时目录。十万条试验允许 64 MiB 还原账本。
    子功能：一次性生成日记与编目，以现场搜索、反馈和再次查找检查热度复用。
    不适用条件：扩大实际工作台限制或读取已有用户文件。
    """
    scope = personal.Scope("measure", "synthetic")
    horizon = personal.Horizon(personal.NOW, personal.NOW)
    memory = journal.MemoryStore(scope)
    writer = personal.Engine(memory, scope, personal.builtins())
    for pos in range(0, count, 4096):
        batch = tuple(
            personal.message(i)
            for i in range(count - pos - 1, max(-1, count - pos - 4097), -1)
        )
        writer.submit(
            batch, expected=memory.read().head, token=f"batch-{pos}", known=personal.NOW
        )
    cards = tuple(
        file_change(
            scope,
            f"card-{i}",
            personal.message(i).note,
            Filing(purposes=("复核",), session=Heading(f"r{i % 300}", "审查会话")),
        )
        for i in range(0, count, 100)
    )
    writer.submit(
        cards, expected=memory.read().head, token="batch-cards", known=personal.NOW
    )
    log = memory.read()
    head = log.head
    options = {}
    if count == 100000:
        if "logical_limit" in inspect.signature(personal.FileStore).parameters:
            options["logical_limit"] = 64 * 1024 * 1024
        else:
            # 对照仍用旧版的单进程常量。仅该临时基准进程生效。
            journal.MAX_BYTES = 64 * 1024 * 1024
    draft = personal.FileStore(home, scope, create=True, **options)
    with draft.lock:
        draft._save(log)
    del writer, draft, log, memory

    def reopen():
        """功能名：重新打开。适用条件：账本已发布。
        子功能：只绑定前述提交和目录。不适用条件：声称所有原件已核验。
        """
        nonlocal store
        store = personal.FileStore(home, scope, checkpoint=head, **options)
        return store

    if launch:
        for i in range(rounds):
            for mode in ("exact", "related"):
                print(json.dumps(dict(round=i + 1, match=mode, rows=count)), flush=True)
                worker = get_context("spawn").Process(
                    target=cold,
                    args=(home, scope, head, options, mode, count + len(cards)),
                )
                worker.start()
                worker.join()
                check(worker.exitcode == 0, "cold_run")
        return

    store = None
    reopen()
    session = personal.Session(store, clock=lambda: personal.NOW)
    req = dict(op="heat", config=session.config, head=head)
    state = session.request(dict(req, input=dict(action="inspect")))
    epoch = session.request(
        dict(req, input=dict(action="enable", epoch=state["epoch"]))
    )["epoch"]
    query = dict(
        mode="related", order="all", phrase="小树", filters={}, limit=10, bytes=3600
    )

    def go(action, **fields):
        """功能名：经工作台调阅。适用条件：固定版本。
        子功能：调用热层接口。不适用条件：记录真实活动。
        """
        return session.request(
            dict(req, input=dict(action=action, epoch=epoch, **fields))
        )

    warmup = go("search", query=query, token="seed", warm=False)
    go("feedback", ticket="seed", kind="used", target=warmup["ids"][1])
    # 另开连接计时，避免写入测试反馈时预热正式检索页。
    del session
    store = None
    measure(dict(open=reopen), 1)
    related = personal.Engine(store, scope, personal.builtins())
    exact = personal.Engine(store, scope, personal.builtins("exact"))
    session = personal.Session(store, clock=lambda: personal.NOW)
    req["config"] = session.config
    day = dict(since="2026-12-15", through="2026-12-15")

    def find(*, warm=True, **filters):
        """功能名：按条件搜索。适用条件：固定题面。
        子功能：禁止生成新活动。不适用条件：替代每次核验。
        """
        return go("search", query=dict(query, filters=filters), token=None, warm=warm)

    measure(
        dict(
            top10=lambda: related.search(
                "diary", personal.Query("小树今天长了多少片新叶", 10, 3600), horizon
            ),
            rare=lambda: exact.search(
                "diary", personal.Query("第00127号记录", 10, 3600), horizon
            ),
            none=lambda: exact.search(
                "diary", personal.Query("火星水文勘察", 10, 3600), horizon
            ),
            ordinary=lambda: find(warm=False),
            hot=find,
            day=lambda: find(**day),
            purpose=lambda: find(include=dict(purpose=["复核"])),
            combined=lambda: find(
                **day, include=dict(purpose=["复核"], session=["r0"])
            ),
            absent=lambda: find(include=dict(purpose=["不存在"])),
        ),
        rounds,
    )


def tagged(i, steps=managed.steps):
    """功能名：标注合成日期和用途。适用条件：新版受管样本。
    子功能：每 200 条换日，定期省略字段，订正和审阅沿用实际规则。不适用条件：推断原文标签。
    """
    for action, data in steps(i):
        if action == "add":
            if i % 17:
                data["occurred_on"] = (
                    date(2024, 4, 1) + timedelta(days=(i - 1) // 200)
                ).isoformat()
            if i % 13:
                data["purpose"] = (
                    "校对"
                    if i % 89 == 7
                    else ("项目验收", "书稿", "交接", "复查")[i % 4]
                )
        yield action, data


def conditions():
    """功能名：制定分桶检索集。适用条件：有标签的隔离样本。
    子功能：覆盖稀有与缺失标签、两个时间口径、授权与核验约束。不适用条件：问答评测。
    """
    first = dict(since="2024-04-01", through="2024-04-01", date_by="occurred")
    combined = dict(first, scope="project:P", purpose="校对")
    return {
        "purpose": dict(purpose="校对"),
        "day": dict(since="2025-01-01", through="2025-01-01"),
        "occurred": first,
        "combined": combined,
        "verified": dict(combined, verification="verified"),
        "denied-day": dict(first, query="雪隼"),
        "no-purpose": dict(purpose="未登记用处"),
        "no-authority": dict(scope="session:r", purpose="校对"),
        "missing": dict(since="2021-10-01", through="2021-10-01"),
        "sparse-filter": dict(
            first,
            purpose="项目验收",
            through="2024-04-03",
            verification="verified",
            part="library",
        ),
    }


def account(home, count, rounds, mode):
    """功能名：对照同一批受管样本。适用条件：空白临时目录。
    子功能：通过正式 API 逐笔写入，整库核验后复查查询返回摘要及耗时。
    不适用条件：将禁用分桶的对照当成旧版原生筛选功能。
    """
    managed.start(home)
    with patch.object(managed, "steps", tagged) if mode != "plain" else nullcontext():
        print(json.dumps(managed.populate(home, count, False, False)), flush=True)
    audit = managed.maintain(managed.bind(home, "a"))
    check(audit["status"] == "OK" and audit["records"] == count, "audit")
    print(json.dumps(audit), flush=True)
    reader = managed.bind(home)
    channel = managed.RecordChannel(home, "r", "synthetic", "reader", "project:P")
    stamp = reader.snapshot()

    def read(args):
        """功能名：执行同题检索。适用条件：已核对合成快照。
        子功能：复用原评测入口，排除随机游标。不适用条件：更新业务记录。
        """
        if mode in ("scan", "no-hot"):
            reader._hot.clear()
            channel.store._hot.clear()
        return managed.answer(reader, channel, stamp, args)

    def run(matrix):
        """功能名：打乱查询次序。适用条件：固定题集。
        子功能：用统一计数器测每类查询。不适用条件：推断外部宿主耗时。
        """
        measure(
            {name: lambda args=args: read(args) for name, args in matrix.items()},
            rounds,
            shuffle=True,
        )

    if mode != "scan":
        run(managed.matrix(count, False))
    if mode != "plain":
        if mode == "scan":
            from lingshu.adapters import record_buckets

            with patch.object(record_buckets, "ready", return_value=False):
                run(conditions())
        else:
            run(conditions())


def main():
    """功能名：执行纯合成对照。适用条件：具备临时磁盘空间。
    子功能：按规模分别建库，每次仅处理独立临时目录。不适用条件：连接日常库或为其修改配置。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--store", choices=("personal", "managed"), required=True)
    parser.add_argument(
        "--rows", type=int, nargs="+", default=[10000], choices=(1000, 10000, 100000)
    )
    parser.add_argument("--rounds", type=int, default=6)
    parser.add_argument(
        "--mode",
        choices=("current", "plain", "scan", "no-hot", "cold"),
        default="current",
        help="个人库 cold 独立进程重开。受管库 plain 无标签，scan 关闭分桶和热页，no-hot 仅关闭热页。",
    )
    args = parser.parse_args()
    if (
        args.rounds < 1
        or args.mode != "current"
        and (args.store == "personal") != (args.mode == "cold")
    ):
        parser.error("轮数至少为 1。个人库使用 current 或 cold，受管库不接受 cold。")
    for count in args.rows:
        print(
            json.dumps(dict(store=args.store, mode=args.mode, rows=count)), flush=True
        )
        with TemporaryDirectory() as tmp:
            home = Path(tmp).resolve() / "synthetic"
            if args.store == "personal":
                diary(home, count, args.rounds, launch=args.mode == "cold")
            else:
                account(home, count, args.rounds, args.mode)


if __name__ == "__main__":
    main()
