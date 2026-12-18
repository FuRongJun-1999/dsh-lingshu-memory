"""本机文件库的同题检索成本。仅使用合成临时资料，输出不包含查询原文。"""

import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median, quantiles
from tempfile import TemporaryDirectory
from time import perf_counter

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.activity import ActivityStore
from lingshu.adapters.journal import FileStore
from lingshu.kernel import Change, Horizon, Note, Scope
from lingshu.plugins import heat, heat_actions
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
QUERY = {
    "phrase": "资料",
    "mode": "related",
    "order": "all",
    "filters": {},
    "limit": 50,
    "bytes": 262144,
}


def setup(root):
    """功能名：建立固定规模的检索样本。
    适用条件：独立临时目录。
    子功能：建立一百条合成日记，开启记录，保留同一账本快照。
    不适用条件：不连接真实工程资料。
    """
    store = FileStore(root, Scope("sample", "reader"), create=True)
    s = Session(store, clock=lambda: NOW)
    entries = tuple(
        Change(
            "add",
            note=Note(
                f"m{i}",
                "diary",
                "message",
                f"资料目录{i}",
                f"校对原文{i}",
                "核对",
                NOW - timedelta(minutes=i),
                f"s{i}",
            ),
        )
        for i in range(1, 101)
    )
    s.engine().submit(entries, expected=store.read().head, known=NOW, token="trial")
    base = {"head": store.read().head, "config": s.config}
    s.request({**base, "op": "heat", "input": {"action": "enable", "epoch": "initial"}})
    return s, base


def populate(s, n):
    """功能名：在计时前填充指定条数的历史。
    适用条件：全新合成工作台，时间不前进。
    子功能：为每次搜索附一个使用标记，按十二分钟间隔复用五十个原件。
    不适用条件：不将构造耗时混入检索时间，也不替代真实点击测试。
    """
    a = ActivityStore(s.store)
    view = s.engine().snapshot(Horizon(NOW, NOW))
    state, stamp = a.read(view.head)
    state["rows"] = []
    query = heat.recipe(QUERY)
    for j in range(n):
        at = NOW - timedelta(minutes=12 * (n - j))
        marks = {
            f"m{1 + j % 50}": {"kind": "used", "at": at.isoformat(), "importance": 0.7}
        }
        heat_actions.append(state, view, at, f"t{j}", query, "found", marks)
    heat_actions.validate(state)
    a.write(state, head=view.head, expected=stamp)
    return state["epoch"], a.path.stat().st_size


def measure(s, base, epoch, op):
    """功能名：计量工作台请求处理耗时。
    适用条件：固定问题、预算和时刻，每次计时前已建好样本。
    子功能：核对条数，报告二十一次的中位数和包含端点的第九十五百分位。
    不适用条件：不计网络与浏览器绘制时间，不代表多用户吞吐量。
    """
    samples = []
    for i in range(21):
        if op == "find":
            args = {**base, "op": "find", "history": False, **QUERY}
        else:
            cmd = (
                {"action": "inspect"}
                if op == "board"
                else {
                    "action": "search",
                    "query": QUERY,
                    "warm": True,
                    "token": f"sub{i}" if op == "save" else None,
                    "epoch": epoch,
                }
            )
            args = {**base, "op": "heat", "input": cmd}
        t = perf_counter()
        result = s.request(args)
        samples.append((perf_counter() - t) * 1000)
        if op != "board" and len(result["ids"]) != 50:
            raise RuntimeError("unexpected candidate count")
    return round(median(samples), 2), round(
        quantiles(samples, n=20, method="inclusive")[18], 2
    )


def main():
    """功能名：比较使用记录从空到满的增量。
    适用条件：本机具备临时文件读写权限。
    子功能：从同一规模起步比较基础检索、重绘、查看和主动保存，保存最后执行。
    不适用条件：不据此判定端到端答题质量。
    """
    with TemporaryDirectory() as wd:
        s, base = setup(wd)
        print("初始历史条数 初始字节 请求 中位毫秒 P95毫秒")
        for n in (0, 32, 256):
            epoch, size = populate(s, n)
            for op in ("find", "preview", "board", "save"):
                print(n, size, op, *measure(s, base, epoch, op), flush=True)


if __name__ == "__main__":
    main()
