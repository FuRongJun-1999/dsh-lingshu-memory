"""同一脚本分别测开发版与已安装的历史版本。只建临时合成账户，标准输出只有统计与摘要。"""

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import platform
import random
import sqlite3
from statistics import median
import string
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

from lingshu.adapters import issued_access, record_store, records
from lingshu.adapters.record_index import maintain
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import digest
from lingshu.record_channel import RecordChannel

TABLE = dict(
    account="synthetic",
    revision=1,
    status="current",
    public=False,
    sessions={"a": "author", "r": "reader", "v": "reviewer", "x": "external"},
    identities=[],
    projects={"P": ["a", "r", "v"], "N": ["a", "r", "v"], "X": ["a", "x", "v"]},
    shares={},
    withdrawn={},
    maintainers=["a"],
    rights={"project:" + k: {"write": ["a"], "review": ["v"]} for k in ("P", "N", "X")},
)
PARTS = ("library", "diary", "contacts")
WORD = (
    "联调会议",
    "采购复盘",
    "夜间观测",
    "气象测站",
    "更新日程",
    "审阅报告",
    "联络窗口",
    "行程规划",
    "资料交接",
    "场馆预约",
    "变更说明",
    "运行日志",
)
TOPIC = (
    "西山",
    "北海",
    "南安",
    "中环",
    "西港",
    "清溪",
    "江畔",
    "晴川",
    "远山",
    "松林",
    "云台",
    "竹桥",
    "花溪",
    "青石",
    "长堤",
    "城北",
    "青松",
)
PEOPLE = (
    "周岚",
    "小林",
    "陈小林",
    "罗云",
    "赵同",
    "齐阳",
    "何昭",
    "宁霜",
    "方青",
    "顾照",
    "谢时",
    "柳明",
    "李秋",
)
START = datetime(2025, 1, 1, tzinfo=timezone.utc)


def make(i):
    """功能名：生成确定的练习原话。适用条件：正整数序号。
    子功能：交错范围、部件、标题、正文长度与中英词面。不适用条件：推断真实内容分布。
    """
    rng = random.Random(i + 731)
    site = rng.choice(TOPIC)
    subject = rng.choice(WORD)
    name = rng.choice(PEOPLE)
    group = "X" if i % 5 == 0 else "N" if i % 101 == 0 else "P"
    part = rng.choice(PARTS)
    tag = "蚀月" if i == 7 else "松鸦" if i % 1729 == 0 else ""
    code = "雪隼" if i % 5 == 0 else ""
    title = f"{site}{subject} {i:06d} {tag}".rstrip()
    text = f"合成记录｜{name}在{site}核对{subject}，单号 R-{i:06d}，批次 {rng.randrange(5000):04d}，预算 {i % 357 + 2} 元。{code}"
    if i % 109 == 0:
        text += "Straße β🙂。"
    for _ in range(rng.choice((1, 1, 2, 2, 3, 4, 6, 8))):
        text += f"{rng.choice(PEOPLE)}复查了{rng.choice(TOPIC)}的{rng.choice(WORD)}，{rng.choice(('等候补充', '提出修订', '下周再议', '已经收到', '尚无结论', '仍需核实'))}。"
    return dict(
        scope="project:" + group,
        token=f"synthetic-{i}",
        part=part,
        title=title,
        content=text,
    )


def steps(i):
    """功能名：生成练习动作。适用条件：按序创建和更改同一件记录。
    子功能：混入订正、核验和撤回。不适用条件：当成读者权限声明。
    """
    data = make(i)
    yield "add", data
    if i % 37 == 0:
        yield (
            "edit",
            dict(
                token="edit-" + str(i),
                scope=data["scope"],
                title="修订 " + data["title"],
                content="订正 " + data["content"],
            ),
        )
    if i % 7 == 0:
        yield (
            "verify",
            dict(
                token="check-" + str(i),
                scope=data["scope"],
                basis="核对合成单据",
                evidence="demo-" + str(i),
            ),
        )
    if i % 53 == 0:
        yield "withdraw", dict(token="cancel-" + str(i), scope=data["scope"])


def bind(home, s="r"):
    """功能名：为合成会话获取受管连接。适用条件：脚本的固定试验账户。
    子功能：按名单绑定当前授权。不适用条件：用户账户或真实身份。
    """
    return Records(home, TABLE["account"], TABLE["sessions"][s], s)


def start(home):
    """功能名：建立独立合成账户。适用条件：尚不存在的空目录。
    子功能：先签发再建库。不适用条件：打开已有账户。
    """
    home.mkdir()
    policy = issued_access.issue(home, TABLE, expected=None)
    record_store.initialize(home, expected=policy.stamp)


def summary(readings):
    """功能名：统计耗时。适用条件：同一试验项的毫秒计时。
    子功能：用中位数和最近秩报告尾延迟。不适用条件：将重复读数当成不同用户。
    """
    vals = sorted(readings)
    return dict(
        n=len(vals),
        p50=round(median(vals), 3),
        p95=round(vals[math.ceil(len(vals) * 0.95) - 1], 3),
        p99=round(vals[math.ceil(len(vals) * 0.99) - 1], 3),
        max=round(vals[-1], 3),
    )


def now():
    """功能名：记录耗时。适用条件：同进程内的真实单调计时。
    子功能：换算毫秒。不适用条件：将合成资料的逻辑时间当成计时依据。
    """
    return perf_counter_ns() / 1e6


class Stamp:
    at = START

    @classmethod
    def now(cls, zone):
        """功能名：固定业务时间。适用条件：单进程合成写入。
        子功能：用同一时区与递增时刻复现版号。不适用条件：修改系统时钟或计量延迟。
        """
        return cls.at.astimezone(zone)


def varied_suffix(i):
    """功能名：增加低重复文本。适用条件：额外的容量压力对照。
    子功能：生成固定序列的汉字和字母数字混合行。不适用条件：模拟真实聊天内容的频率。
    """
    rng = random.Random(i + 859)
    count = rng.choice((3, 5, 6, 9, 10, 12, 16, 20, 32))
    lines = []
    for _ in range(count):
        han = "".join(chr(rng.randrange(0x4E00, 0x5A00)) for _ in range(12))
        code = "".join(rng.choices(string.ascii_letters + string.digits, k=28))
        lines.append(han + " " + code)
    return "\n" + "\n".join(lines)


def populate(home, size, sparse, varied):
    """功能名：逐笔走受管写入和复核。适用条件：空白合成账户。
    子功能：固定业务时间，可限制部件分布或增加低重复正文。另计真实写延迟及全程耗时。不适用条件：批量迁入速度。
    """
    author, reviewer = bind(home, "a"), bind(home, "v")
    samples = []
    versions = 0
    began = now()
    with patch.object(records, "datetime", Stamp):
        for i in range(1, size + 1):
            receipt = None
            for j, (action, data) in enumerate(steps(i)):
                Stamp.at = START + timedelta(seconds=i * 10 + j)
                if receipt is not None:
                    data.update(id=receipt["id"], expected=receipt["version"])
                else:
                    if sparse:
                        data["part"] = (
                            "contacts" if i == 7 else ("library" if i % 2 else "diary")
                        )
                    if varied:
                        data["content"] += varied_suffix(i)
                actor = reviewer if action == "verify" else author
                before = now()
                receipt = actor.submit(action, **data)
                elapsed = now() - before
                versions += 1
                if action == "add":
                    samples.append(elapsed)
    return dict(
        versions=versions,
        load_seconds=round((now() - began) / 1000, 3),
        add=summary(samples),
    )


def matrix(n, sparse):
    """功能名：固定查询集。适用条件：指定规模的授权练习库。
    子功能：覆盖查空、稀有、常见、窄授权、状态、部件和翻页。不适用条件：语义或答题准确率。
    """
    cases = {
        "browse": {},
        "common": dict(query="合成记录"),
        "topic": dict(query="气象测站"),
        "one": dict(query="复"),
        "two": dict(query="蚀月"),
        "rare": dict(query="R-000007"),
        "miss": dict(query="高原水文"),
        "miss2": dict(query="量子"),
        "miss1": dict(query="鲸"),
        "numeric": dict(query="000007"),
        "hidden": dict(query="雪隼"),
        "sparse": dict(query="松鸦"),
        "narrow": dict(query="合成", scope="project:N"),
        "part": dict(query="联调", part="diary"),
        "review": dict(query="R-000007", verification="verified"),
        "unreviewed": dict(query="R-000007", verification="unverified"),
        "folded": dict(query="STRASSE"),
        "page": dict(query="合成", offset=min(n // 5, 3000)),
        "dsh": dict(channel="memory_read", query="R-000007"),
        "auto": dict(channel="memory_recall", query="松鸦"),
        "next": dict(channel="memory_read", query="合成", pages=12),
    }
    if sparse:
        cases.update(
            only_contact=dict(part="contacts"),
            contact_text=dict(part="contacts", query="合成"),
            reviewed_contact=dict(part="contacts", verification="verified"),
            empty_scope=dict(scope="session:r"),
        )
    return cases


def answer(reader, channel, stamp, args):
    """功能名：按实际入口调阅。适用条件：固定数据和授权。
    子功能：既测显式检索也测主动调阅与逐页读取，剔除随机游标后比对结果。
    不适用条件：绕过旧格式、核验或读取门槛。
    """
    if "channel" in args:
        row = channel.call(args["channel"], {"query": args["query"]})
        rows = [row]
        for _ in range(1, args.get("pages", 1)):
            row = channel.call("memory_next", {"cursor": row.pop("cursor")})
            rows.append(row)
        row.pop("cursor", None)
        return rows
    return [reader.search(**args, snapshot=stamp if args.get("offset") else None)]


def query(home, n, count, sparse):
    """功能名：对同一组合成题混排计时。适用条件：不再写入的试验库。
    子功能：预热一次，每轮洗牌，比较全部返回值并保存摘要。不适用条件：代表冷启动硬盘或并发服务。
    """
    reader = bind(home)
    channel = RecordChannel(home, "r", "synthetic", "reader", "project:P")
    stamp = reader.snapshot()
    cases = matrix(n, sparse)
    rows = {}
    rng = random.Random(340)
    for attempt in range(count + 1):
        names = list(cases)
        rng.shuffle(names)
        for name in names:
            t = now()
            result = answer(reader, channel, stamp, cases[name])
            dt = now() - t
            got = digest(result)
            if not attempt:
                rows[name] = dict(
                    digest=got,
                    hits=sum(len(p["hits"]) for p in result),
                    more=result[-1]["truncated"],
                    times=[],
                )
            else:
                assert got == rows[name]["digest"], name
                rows[name]["times"].append(dt)
    for row in rows.values():
        row.update(summary(row.pop("times")))
    return rows


def measure(size, rounds, sparse, varied=False):
    """功能名：在独立临时目录测量一个规模。适用条件：已安装对应实现。
    子功能：计账本占用、查询、原件复核和重建，用同题摘要复核重建前后结果。
    不适用条件：指定个人目录、把合成结果当成对话得分或保证掉电安全。
    """
    with TemporaryDirectory() as folder:
        home = Path(folder).resolve() / "synthetic"
        start(home)
        result = populate(home, size, sparse, varied)
        admin = bind(home, "a")
        before = now()
        audit = maintain(admin)
        result.update(
            rows=size,
            sparse=sparse,
            varied=varied,
            audit_ms=round(now() - before, 3),
            index=audit.get("terms_before", "legacy"),
            bytes=(home / record_store.FILE).stat().st_size,
        )
        assert audit["status"] == "OK" and (audit["records"], audit["revisions"]) == (
            size,
            result["versions"],
        )
        rows = query(home, size, rounds, sparse)
        assert rows["rare"]["hits"] == rows["review"]["hits"] == 1
        assert not any(rows[k]["hits"] for k in ("miss", "hidden", "unreviewed"))
        if sparse:
            assert rows["empty_scope"]["hits"] == 0
            assert all(
                rows[k]["hits"] == 1
                for k in ("only_contact", "contact_text", "reviewed_contact")
            )
        before = now()
        report = maintain(admin, rebuild=True)
        result["rebuild_ms"] = round(now() - before, 3)
        assert report["status"] == "REBUILT"
        replay = query(home, size, 1, sparse)
        assert all(rows[k]["digest"] == replay[k]["digest"] for k in rows)
        # 不把目录统计计入查询、复验和重建计时。文件逻辑长度不含卷分配和目录开销。
        md_files = md_bytes = 0
        for path in (home / "originals").rglob("*.md"):
            md_files += 1
            md_bytes += path.stat().st_size
        if getattr(record_store, "FORMAT", "") == "lingshu-managed/2":
            assert md_files == size + size // 37
        result.update(
            queries=rows,
            checksum=digest({k: v["digest"] for k, v in rows.items()}),
            md_files=md_files,
            md_bytes=md_bytes,
            total_bytes=result["bytes"] + md_bytes,
        )
        return result


def main():
    """功能名：执行可重放的规模试验。适用条件：开发机可写的临时目录。
    子功能：拒绝关闭断言，逐规模输出毫秒统计、大小与摘要。不适用条件：日常宿主或收费答题。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--rows", type=int, choices=(512, 10000, 100000), nargs="+", default=[10000]
    )
    parser.add_argument("--rounds", type=int, default=31)
    parser.add_argument(
        "--sparse", action="store_true", help="只留第七条在联系人，再测部件与空会话"
    )
    parser.add_argument(
        "--varied", action="store_true", help="追加低重复混合文本，观察空间和写入代价"
    )
    args = parser.parse_args()
    if not __debug__ or not 1 <= args.rounds <= 200:
        parser.error("请启用断言并选用 1 至 200 轮")
    for size in args.rows:
        out = measure(size, args.rounds, args.sparse, args.varied)
        out.update(
            system=platform.system(),
            python=platform.python_version(),
            sqlite=sqlite3.sqlite_version,
        )
        print(json.dumps(out, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
