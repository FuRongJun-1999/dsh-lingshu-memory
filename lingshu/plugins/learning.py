"""根据已标注试验推导技能候选，不执行步骤，也不调用模型。"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from math import log2

from ..kernel.model import Horizon, check


@dataclass(frozen=True)
class Probe:
    conditions: tuple[tuple[str, bool], ...]
    predict_success: int
    predict_failure: int


def _probe(fields, rules):
    """功能名：寻找最能区分现有候选的一组布尔输入。
    适用条件：已有同字段的正条件合取规则。
    子功能：统计各输入能满足的规则数，使较大一组尽量少，并列时优先条件较少再按掩码选择。
    不适用条件：只建议观察，不把预测结果记为已发生事实。
    """
    # 对每个条件遍历输入子集，累加该输入能满足的候选数量。
    bits = {field: 1 << i for i, field in enumerate(fields)}
    counts = [0] * (1 << len(fields))
    for rule in rules:
        counts[sum(bits[k] for k in rule)] = 1
    for bit in bits.values():
        for mask in range(len(counts)):
            if mask & bit:
                counts[mask] += counts[mask ^ bit]
    mask = min(
        range(len(counts)),
        key=lambda m: (abs(2 * counts[m] - len(rules)), m.bit_count(), m),
    )
    return Probe(
        tuple((k, bool(mask & bits[k])) for k in fields),
        counts[mask],
        len(rules) - counts[mask],
    )


@dataclass(frozen=True)
class Skill:
    name: str
    version: str
    status: str
    conditions: tuple[str, ...]
    training: tuple[str, ...]
    held: tuple[str, ...]
    transfer: tuple[str, ...]
    failures: tuple[str, ...]
    gaps: tuple[str, ...]
    transfer_hits: int
    transfer_unverified: tuple[str, ...]
    alternatives: tuple[int, ...]
    reduction_bits: float | None
    probe: Probe | None
    split_results: tuple[str, ...]

    def inspect(self, values, *, version, engine, view, now):
        """功能名：在当前本机视图复查一条候选的适用条件。
        适用条件：提供候选版本、输入、引擎、视图和当前时刻。
        子功能：先核对账本与时点，重新学习确认候选还存在，判断输入后再核对版本。
        不适用条件：不允许把历史候选当作当前技能，不预测执行一定成功。
        """
        engine.validate(view)
        if view.horizon != Horizon(now, now) or self not in learn(view):
            return "review", ()
        result = self._compare(values, version)
        engine.validate(view)
        return result

    def _compare(self, values, version):
        """功能名：对同版候选逐项判断所需条件。
        适用条件：候选状态可用，填写的是必需字段及其布尔值或未知值。
        子功能：版本不符先要求复核，优先报告明确缺失项，再列仍未知项，全部满足才返回条件具备。
        不适用条件：不评估未声明的额外变量，不执行技能。
        """
        if self.status != "candidate" or self.version != version:
            return "review", ()
        check(
            type(values) is dict
            and values.keys() <= set(self.conditions)
            and all(type(v) is bool or v is None for v in values.values()),
            "inputs",
        )
        missing = tuple(k for k in self.conditions if values.get(k) is False)
        unclear = tuple(k for k in self.conditions if values.get(k) is None)
        if missing:
            return "missing", missing
        if unclear:
            return "unknown", unclear
        return "conditions_met", ()


def learn(view):
    """功能名：在给定视图内按方法与版本评估试验。
    适用条件：有标记为学习、检查或迁移的试验记录。
    子功能：按历史记录核对来源归属，将现行版本分组，并依据当前可读性逐组评估。
    不适用条件：同一来源换版不能充当独立留出样本，其他视图的结论不能直接沿用。
    """
    groups = defaultdict(list)
    roots = defaultdict(set)
    for row in view.history:
        n = row.note
        if n.trial:
            # 不能把同一观察改版后当作新的独立留出样本。
            roots[n.source].add((n.trial.method, n.trial.version, n.trial.split))
            if row.state == "live":
                groups[n.trial.method, n.trial.version].append(n)
    readable = view.readable()
    return tuple(
        _assess(name, version, group, roots, readable)
        for (name, version), group in sorted(groups.items())
    )


def _assess(name, version, group, roots, ready):
    """功能名：核定当前同名同版的一组试验还支持哪些规则。
    适用条件：试验、来源归组和可读集合来自同一次视图。
    子功能：先用学习组排除不符的非空合取式，再用检查组验正例与逐项反例，另列迁移命中和失败。
    不适用条件：不靠验证组挑选规则，不把字段不明、来源重复或无可用依据当作成功。
    """
    splits = {
        k: tuple(n for n in group if n.trial.split == k)
        for k in ("learn", "check", "transfer")
    }
    train, held, extra = splits.values()

    counts = []
    probe = None
    split_results = ()

    def result(status, *, conditions=(), errors=(), gaps=(), hits=0, unverified=()):
        """功能名：封装一次评估到目前阶段的结果。
        适用条件：已经知道本阶段状态，可以附上条件、反例、缺口和迁移记录。
        子功能：保留三组编号、候选数量变化及建议观察，仅在剩余候选非零时计算减少的比特数。
        不适用条件：不跨规则空间比较信息量，不把建议观察写成证据。
        """
        ids = [tuple(n.id for n in rows) for rows in splits.values()]
        return Skill(
            name,
            version,
            status,
            tuple(conditions),
            *ids,
            tuple(errors),
            tuple(gaps),
            hits,
            tuple(unverified),
            tuple(counts),
            round(log2(counts[0] / counts[-1]), 6) if counts and counts[-1] else None,
            probe,
            split_results,
        )

    original = train + held
    if any(n.id not in ready for n in original):
        return result("disputed")
    if (
        any(n.paths for n in original)
        or len({n.source for n in original}) < len(original)
        or any(len(roots[n.source]) != 1 for n in original)
    ):
        return result("same_source")
    inputs = {n.id: dict(n.trial.inputs) for n in group}
    if not train:
        return result("need_examples")
    fields = tuple(inputs[train[0].id])
    if any(set(inputs[n.id]) != set(fields) for n in original):
        return result("schema")

    def predict(n, rule):
        """功能名：判断一个试验输入是否满足所选合取式。
        适用条件：试验含有规则所需的全部布尔字段。
        子功能：检查所有要求的输入是否为真。
        不适用条件：不解释因果，不处理缺失字段。
        """
        return all(inputs[n.id][k] for k in rule)

    def errors(rows, rule):
        """功能名：定位与候选预测不一致的试验。
        适用条件：试验输入已经核对，规则已固定。
        子功能：逐条比较合取式的输出与实际标注，保留不一致的原件编号。
        不适用条件：不根据这些反例重新挑选同一轮的候选。
        """
        return tuple(n.id for n in rows if predict(n, rule) != n.trial.passed)

    # 只衡量已声明的无噪声规则集合，即使最短规则唯一也保留其他符合观察的规则数量。
    viable = [
        r for size in range(1, len(fields) + 1) for r in combinations(fields, size)
    ]
    counts.append(len(viable))
    for observation in train:
        viable = [
            r for r in viable if predict(observation, r) == observation.trial.passed
        ]
        counts.append(len(viable))
    if not viable:
        # 有相同输入而结果不同的用例时，保留第一对供复核。
        by_input = {}
        for n in train:
            mask = tuple(inputs[n.id][k] for k in fields)
            twin = by_input.setdefault(mask, n)
            if n.trial.passed != twin.trial.passed:
                split_results = (twin.id, n.id)
                break
        return result("counterexample")
    if len(viable) > 1:
        probe = _probe(fields, viable)
    if len({n.trial.passed for n in train}) < 2:
        return result("need_examples")
    matches = [r for r in viable if len(r) == len(viable[0])]
    if len(matches) > 1:
        return result("ambiguous")
    rule = matches[0]
    bad = errors(held, rule)
    tested = tuple(
        k
        for k in rule
        if any(
            not n.trial.passed
            and not inputs[n.id][k]
            and all(inputs[n.id][x] for x in rule if x != k)
            for n in held
        )
    )
    gaps = [k for k in rule if k not in tested]
    if not any(n.trial.passed for n in held):
        gaps.append("全部条件具备的成功例")
    if bad:
        return result("failed_check", conditions=rule, errors=bad, gaps=gaps)
    if gaps:
        return result("need_check", conditions=rule, gaps=gaps)
    # 迁移组独立报告，不能用来选择或扩充已确定的同任务规则。
    sources = Counter(n.source for n in extra)
    unverified = tuple(
        n.id
        for n in extra
        if n.id not in ready
        or n.paths
        or sources[n.source] != 1
        or len(roots[n.source]) != 1
        or set(inputs[n.id]) != set(fields)
    )
    unusable = set(unverified)
    usable = tuple(n for n in extra if n.id not in unusable)
    mismatch = errors(usable, rule)
    return result(
        "candidate",
        conditions=rule,
        errors=mismatch,
        hits=len(usable) - len(mismatch),
        unverified=unverified,
    )
