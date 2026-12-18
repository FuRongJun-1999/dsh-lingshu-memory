"""独立枚举可行顺序，并用合成等近候选检查重复需求和目标切换的代价。"""

import sys
from datetime import UTC, datetime, timedelta
from itertools import permutations, product
from pathlib import Path

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Note, Scope
from lingshu.plugins.heat import bounded
from lingshu.studio.session import Session

NOW = datetime(2026, 12, 1, 12, tzinfo=UTC)
Q = {
    "phrase": "交接",
    "mode": "related",
    "order": "all",
    "filters": {},
    "limit": 50,
    "bytes": 262144,
}


def exhaustive():
    """功能名：独立验证每个原位置的保护与调序优先级。
    适用条件：一到六条连续可动记录，分数严格有序或全部相同。
    子功能：枚举全部偏好和错配组合，五条以内穷尽可行输出，取分数序列字典序最高者。
    不适用条件：只验证给定权重后的排序，不证明权重选择最优。
    """
    cases = optimal = 0
    for n in range(1, 7):
        indices = tuple(range(n))
        orders = list(permutations(indices))
        for wrong in product((False, True), repeat=n):
            if n <= 5:
                legal = [
                    p
                    for p in orders
                    if all(wrong[k] or j <= k + 1 for j, k in enumerate(p))
                ]
            assert tuple(bounded([(i, 1, wrong[i]) for i in indices])) == indices
            for scores in orders:
                result = tuple(bounded([(i, scores[i], wrong[i]) for i in indices]))
                assert sorted(result) == list(indices)
                assert all(wrong[k] or result.index(k) <= k + 1 for k in indices)
                if n <= 5:
                    best = max(legal, key=lambda p: tuple(scores[k] for k in p))
                    assert result == best, (wrong, scores, result, best)
                    optimal += 1
                cases += 1
    return cases, optimal


def desk():
    """功能名：创建九条词面相近的独立材料。
    适用条件：同一个词可对应九个不同目标。
    子功能：保留确定的原始新近次序，建立本次会话的启用回执。
    不适用条件：不代表真实用户对目标的分布。
    """
    s = Session(MemoryStore(Scope("experiment", "reader")), clock=lambda: NOW)
    notes = [
        Note(
            f"r{i}",
            "diary",
            "event",
            f"交接条目{i}",
            f"核对原件{i}",
            "周报",
            NOW - timedelta(minutes=i),
            f"src{i}",
        )
        for i in range(1, 10)
    ]
    receipt = s.engine().submit(
        tuple(Change("add", note=n) for n in notes),
        expected=s.store.read().head,
        known=NOW,
        token="sample",
    )
    base = {"op": "heat", "config": s.config, "head": s.store.read().head}
    assert not receipt.duplicate
    epoch = s.request({**base, "input": {"action": "enable", "epoch": "initial"}})[
        "epoch"
    ]

    def op(action, **fields):
        """功能名：在同一快照上发起本地操作。
        适用条件：已开启记录且不再改动账本。
        子功能：固定配置和持有人，调用工作台入口。
        不适用条件：不复用其他会话的回执。
        """
        return s.request(
            {**base, "input": {"epoch": epoch, "action": action, **fields}}
        )

    return op


def choices():
    """功能名：度量过去采用的目标与下一目标关系改变时的影响。
    适用条件：历史使用一条，随后重复、切换或独立选择下一条。
    子功能：逐一比较原排序与热排序的首位、前三命中和最大后退位数。
    不适用条件：纯构造反事实，切换包含全部异目标配对，各情形共享材料。
    """
    stats = {key: [0] * 5 for key in ("repeat", "switch", "independent")}
    for prior in range(9):
        use = desk()
        raw = use("search", query=Q, token="first", warm=False)
        base = raw["ids"]
        assert base == [f"r{i}" for i in range(1, 10)]
        use("feedback", ticket="first", kind="used", target=base[prior])
        after = use("search", query=Q, token=None, warm=True)
        assert raw["flags"] == after["flags"] and set(base) == set(after["ids"])
        assert all(after["ids"].index(k) <= i + 1 for i, k in enumerate(base))
        for name, targets in [
            ("repeat", [prior]),
            ("switch", [j for j in range(9) if j != prior]),
            ("independent", range(9)),
        ]:
            counts = stats[name]
            for j in targets:
                index = after["ids"].index(base[j])
                counts[0] += 1
                counts[1] += j == 0
                counts[2] += index == 0
                counts[3] += j < 3
                counts[4] += index < 3
        explicit = use(
            "search", query={**Q, "phrase": "交接条目1"}, token=None, warm=True
        )
        assert explicit["ids"][0] == "r1"
    assert stats["repeat"] == [9, 1, 9, 3, 9]
    assert stats["switch"] == [72, 8, 0, 24, 18]
    assert stats["independent"] == [81, 9, 9, 27, 27]
    use = desk()
    for i in range(2, 10):
        use("touch", target=f"r{i}", kind="associate", token=f"t{i}")
    ranked = use("search", query=Q, token=None, warm=True)
    assert ranked["ids"][:2] == ["r2", "r1"]
    return stats


def main():
    """功能名：输出可复查的对照读数。
    适用条件：本机或独立安装包允许 Python 断言。
    子功能：检查组合排序、固定名单和独立需求得失。
    不适用条件：不报告模型答题分数。
    """
    if not __debug__:
        raise RuntimeError("请启用断言")
    cases, optimal = exhaustive()
    print(f"位置约束 {cases} 组，独立最优解 {optimal} 组")
    print("情形 总数 原始首位 热度首位 原始前三 热度前三")
    for name, values in choices().items():
        print(name, *values)


if __name__ == "__main__":
    main()
