"""独立检查出行组合和层次关系，不依赖固定示例或模型。"""

import random
from datetime import datetime, timedelta, timezone
from itertools import permutations, product

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins.catalog_records import annotation
from lingshu.plugins.event_links import Register
from lingshu.plugins.event_tree import tree
from lingshu.plugins.search import builtins

scope = Scope("offline", "owner")
at = datetime(2026, 11, 2, 10, tzinfo=timezone(timedelta(hours=8)))
now = at + timedelta(hours=1)


def start(rows, edges=()):
    """功能名：按独立次序恢复一份图。
    适用条件：所有点均是合成日记。
    子功能：将手工编写的连接集和日记一次性放入内存，减少批次影响。
    不适用条件：不检验每次登记的表单约束。
    """
    e = Engine(MemoryStore(scope), scope, builtins())
    notes = tuple(
        Change(
            "add",
            note=Note(
                f"n{i}",
                "diary",
                "message",
                f"消息{i}",
                s,
                "外出",
                at + timedelta(seconds=31 * i),
                f"item{i}",
            ),
        )
        for i, s in enumerate(rows)
    )
    links = tuple(
        annotation(
            scope,
            f"file{i}",
            "diary",
            "event_link",
            "关系",
            "外出",
            now,
            {"source": f"n{a}", "target": f"n{b}", "relation": typ},
        )
        for i, (a, b, typ) in enumerate(edges)
    )
    e.submit(notes + links, expected=e.store.read().head, token="init", known=now)
    return e.snapshot(Horizon(now, now))


def plans():
    """功能名：按组合变换测试材料的顺序。
    适用条件：同一场次中分别说明购票、车费和随行，加入其他场次的干扰。
    子功能：逐个核对原话版本、有效状态、时间跨度和缺口。
    不适用条件：组合数量不等于自然语言独立样本数量。
    """
    n = 0
    for name, order, stage, noise in product(
        ["花展", "音乐会", "研讨会"], permutations(range(3)), range(3), range(4)
    ):
        rows = [name + "明天上午九点在北门集合"]
        fields = [name + "门票已经买好", name + "车费对半分", name + "，小满就不带了"]
        rows.extend(fields[k] for k in order)
        rows.append(
            (
                "摄影展门票六十元",
                "后天的" + name + "门票七十元",
                "这周四" + name + "门票八十元",
                "如果拼车取消，" + name + "取消了",
            )[noise]
        )
        rows.append("明天的" + name + "门票十五元")
        if stage >= 1:
            rows.append(name + "改到后天上午十点集合")
        if stage == 2:
            rows.append(name + "活动取消了")
        result = tree(start(rows), event="外出", message_id="n0")
        assert (
            result["appointment"]["state"]
            == ("planned", "rescheduled", "cancelled")[stage]
        ), (rows, result)
        f = {
            entry["field"]: entry for br in result["branches"] for entry in br["items"]
        }
        assert f["price"]["value"] == "十五元" and f["price"]["sources"] == ["n5"], (
            rows,
            f["price"],
        )
        for idx, (name2, status) in enumerate(
            [("order", "purchased"), ("fare", "split"), ("bring", "leave")]
        ):
            profile = f[name2]
            assert profile["status"] == status and profile["sources"] == [
                "n" + str(1 + order.index(idx))
            ], (rows, profile)
            assert (
                profile["impact"]
                == ("none", "recheck", "check_refund" if idx == 0 else "paused")[stage]
            )
        assert f["ride"]["status"] == f["offer"]["status"] == "unknown"
        n += 1
    print("出行组合全部匹配", n)


def graph():
    """功能名：按所有可达点独立复算应当展示的边。
    适用条件：固定种子生成无环有向边，允许双向相关环。
    子功能：逐点递推最短距离，再按定义枚举原登记，核对方向、深度、消重与不可达边。
    不适用条件：不使用被测实现的遍历过程计算期望。
    """
    rng = random.Random(71029)
    cases = 0
    for _ in range(180):
        size = rng.randint(4, 18)
        ids = list(range(size))
        rng.shuffle(ids)
        edges = []
        assigned = set()
        for i, a in enumerate(ids):
            for b in ids[i + 1 :]:
                if rng.random() > 0.27:
                    continue
                kind = rng.choice(["related", "exclude", "requires", "contains"])
                if kind == "contains":
                    if b in assigned:
                        kind = "requires"
                    assigned.add(b)
                if kind in ("related", "exclude") and rng.random() < 0.5:
                    edges.append((b, a, kind))
                else:
                    edges.append((a, b, kind))
        v = start(["观察"] * size, edges)
        obj = Register(v, "外出")
        for source in range(size):
            distance = {source: 0}
            for _ in range(size):
                for a, b, k in edges:
                    if a in distance and k in ("contains", "requires"):
                        distance[b] = min(distance.get(b, size + 1), distance[a] + 1)
            expected = {}
            for a, b, k in edges:
                choices = []
                if a in distance:
                    choices.append(distance[a] + 1)
                if k != "exclude" and (
                    b == source or (b in distance and k == "related")
                ):
                    choices.append(distance[b] + 1)
                if choices:
                    expected[(a, b, k)] = min(choices)
            got = {}
            listed = obj.branch("n" + str(source))
            for r in listed:
                a, b = int(r["source"][1:]), int(r["target"][1:])
                if r["incoming"]:
                    a, b = b, a
                key = (a, b, r["relation"])
                assert key not in got
                got[key] = r["depth"]
            assert got == expected, (source, edges, expected, got)
            cases += 1
    print("180 张图逐起点遍历全部匹配", cases)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言，请关闭 -O、-OO 和 PYTHONOPTIMIZE")
    plans()
    graph()
