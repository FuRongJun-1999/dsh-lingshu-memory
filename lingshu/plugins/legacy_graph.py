"""保守还原旧节点的条件、出处和有向关系。保留旧证据，不自动产出新事实。"""

from __future__ import annotations

import re
from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from math import isfinite

from ..kernel.ledger import digest
from ..kernel.model import check, short
from .graph_format import RELATIONS, SLOTS
from .legacy_fields import ACTIVE, FIELDS, GROUPS

LINEAGE = frozenset(
    (
        "derived_from",
        "split_from",
        "extracted_from",
        "merged_from",
        "refined_from",
        "source",
    )
)
DEPENDENCIES = LINEAGE | {"depends_on"}
TYPES = (
    RELATIONS
    | LINEAGE
    | frozenset(
        (
            "causal",
            "similar",
            "hierarchical",
            "part_of",
            "parent_of",
            "applies_to",
            "sequential",
            "spatial_contains",
            "spatial_adjacent",
            "spatial_connected",
            "correlational",
            "cyclic",
            "opposite",
        )
    )
)
REL_KEYS = ("relation_type", "relation", "type")
TARGET_KEYS = ("target", "target_id")
MAX_ARCS = 1_000_000


def _valid(value):
    """功能名：限制关系标识。适用条件：旧号和关系名。子功能：拒绝空白或非文本。
    不适用条件：自动清理来源标识。
    """
    return short(value, 256)


def _numeric(value):
    """功能名：验证条件中的数值。适用条件：未转换的时间上界和下界。
    子功能：保留有限整数与浮点。不适用条件：猜测时间单位或时区。
    """
    return type(value) is int or type(value) is float and isfinite(value)


@dataclass(frozen=True, repr=False)
class Edge:
    """方向恒为记录指向其声明目标。原字段和序号可回定位。"""

    family: str
    kind: str
    target: str
    position: int


@dataclass(frozen=True, repr=False)
class Shape:
    """无正文的核对信息，不能直接交给模型。"""

    layer: str
    digest: str
    fields: tuple[tuple[str, str], ...]
    edges: tuple[Edge, ...]
    flags: frozenset[str]


def _one(values, keys):
    """功能名：协调旧键名。适用条件：同义字段。
    子功能：字段同时存在必须表达同一内容。不适用条件：优先挑一个掩盖冲突。
    """
    variants = [values[k] for k in keys if k in values]
    if variants and all(_valid(v) and v == variants[0] for v in variants):
        return variants[0]
    return None


def _arcs(fm, flags):
    """功能名：还原有向声明。适用条件：原头仍在。
    子功能：保留方向、目标和来源序号，分别解析一般关系、依赖和派生来源。
    不适用条件：把相似、引用、反义或依赖直接提升成证明或反证。
    """
    items = fm.get("edges")
    if type(items) is not list:
        flags.add("edges_unavailable")
    else:
        for i, item in enumerate(items):
            if type(item) is not dict:
                flags.add("edge_unknown")
                continue
            target = _one(item, TARGET_KEYS)
            kind = _one(item, REL_KEYS)
            if not target:
                flags.add("target_ambiguous")
                continue
            if not kind or kind.lower() not in TYPES:
                flags.add("relation_unknown")
                kind = "unknown"
            yield Edge("edges", kind.lower(), target, i)
    for key in ("depends_on", "derived_from"):
        if key not in fm:
            continue
        kind = key
        if key == "derived_from":
            kind = fm.get("derived_relation", "derived_from")
            if not _valid(kind) or kind.lower() not in LINEAGE:
                flags.add("lineage_unknown")
                kind = "unknown"
        items = fm[key]
        if isinstance(items, str):
            items = (
                [v.strip() for v in re.split("[,，]", items)]
                if key == "depends_on"
                else [items]
            )
        if type(items) is not list:
            flags.add("reference_invalid")
            continue
        for index, v in enumerate(items):
            if not _valid(v):
                flags.add("reference_invalid")
                continue
            yield Edge(key, kind.lower(), v, index)


def shape(layer, fm):
    """功能名：登记旧字段和适用边界。适用条件：完整解析的一份头部。
    子功能：保留每组摘要、四项条件、排除项、反证、别名和原始核验状态。
    不适用条件：把旧版已验证、正负计数、路径或相同摘要视为事实证明。
    """
    check(type(fm) is dict and layer in ACTIVE, "layer")
    flags = set()
    if fm.get("layer") != layer:
        flags.add("layer_mismatch")
    if not _valid(fm.get("id")):
        flags.add("missing_id")
    groups = defaultdict(dict)
    for key, value in fm.items():
        group = FIELDS.get(key, "unknown")
        groups[group][key] = value
        if group == "unknown":
            flags.add("unknown_fields")
    cs = fm.get("condition_space")
    if type(cs) is not dict:
        cs = {}
    if cs.keys() - set(SLOTS):
        flags.add("unknown_conditions")
    for key in SLOTS:
        v = cs.get(key)
        if key == "time_window":
            if not (
                type(v) is list
                and len(v) == 2
                and all(map(_numeric, v))
                and v[0] <= v[1]
            ):
                flags.add("time_window_unknown")
        elif type(v) is not str or not v.strip():
            flags.add(key + "_unknown")
    excluded = fm.get("non_applicable_conditions")
    if (
        type(excluded) is not list
        or not excluded
        or any(type(v) is not str or not v.strip() for v in excluded)
    ):
        flags.add("exclusions_unknown")
    for name in ("positive_evidence", "negative_evidence"):
        if name in fm:
            value = fm[name]
            if type(value) is not int or value < 0:
                flags.add("evidence_shape")
            elif name == "negative_evidence" and value:
                flags.add("counterevidence_review")
    if fm.get("aliases") is not None and not (
        type(fm["aliases"]) is list and all(short(s, 48) for s in fm["aliases"])
    ):
        flags.add("alias_shape")
    for name in ("code_ref", "doc_ref"):
        if name in fm and type(fm[name]) is not dict:
            flags.add("source_shape")
    if "evidence_log" in fm and not (
        type(fm["evidence_log"]) is list
        and all(type(r) is dict for r in fm["evidence_log"])
    ):
        flags.add("evidence_shape")
    edges = tuple(_arcs(fm, flags))
    marks = tuple(
        (name, digest(groups[name])) for name in (*GROUPS, "unknown") if name in groups
    )
    return Shape(layer, digest(fm), marks, edges, frozenset(flags))


class Network:
    """单一冻结域的有向核对索引。只供持有人进程追踪，不向读者暴露图结构。"""

    def __init__(self):
        """功能名：初始化双向索引。适用条件：单一域。子功能：保留同号歧义。
        不适用条件：按名称跨域联接。
        """
        self.nodes = {}
        self.duplicates = set()
        self.incoming = defaultdict(list)
        self.arc_count = 0

    def add(self, old_id, record):
        """功能名：登记有向边。适用条件：声明顺序不受批次限制。
        子功能：同号不覆盖，反向索引指向原边。不适用条件：从反向索引推导互为证据。
        """
        check(_valid(old_id) and type(record) is Shape, "shape")
        check(self.arc_count + len(record.edges) <= MAX_ARCS, "capacity")
        if old_id in self.nodes:
            self.duplicates.add(old_id)
        self.arc_count += len(record.edges)
        self.nodes.setdefault(old_id, []).append(record)
        for arc in record.edges:
            self.incoming[arc.target].append((old_id, arc))

    def edges(self, old_id):
        """功能名：逐份列出原始声明。适用条件：域内已登记编号。
        子功能：同号不同来源的边都保留用于复核。不适用条件：合并同号事实。
        """
        for item in self.nodes[old_id]:
            yield from item.edges

    def issues(self, old_id):
        """功能名：核对单件引用完整性。适用条件：已装入全部参与节点。
        子功能：发现悬空、同号、未知类型和自指。不适用条件：证明所有实际依赖已录入。
        """
        if old_id not in self.nodes:
            return frozenset({"unavailable"})
        flags = {"duplicate_id"} if old_id in self.duplicates else set()
        for item in self.nodes[old_id]:
            flags.update(item.flags)
        for arc in self.edges(old_id):
            if arc.target == old_id:
                flags.add("self_reference")
            if arc.target not in self.nodes:
                flags.add("missing_target")
            if arc.target in self.duplicates:
                flags.add("ambiguous_target")
        return frozenset(flags)

    def affected(self, ids):
        """功能名：沿依赖和血缘回查。适用条件：给定撤回或未决编号。
        子功能：逆向遍历、环上终止，返回需要复核的编号。
        不适用条件：否决结论、传播相似性、将图外视为没有影响。
        """
        seen = set(ids)
        queue = deque(seen)
        while queue:
            for source, edge in self.incoming.get(queue.popleft(), ()):
                if edge.kind in DEPENDENCIES and source not in seen:
                    seen.add(source)
                    queue.append(source)
        return frozenset(seen)

    def depends_on_cycle(self):
        """功能名：定位环形依赖的复核范围。适用条件：已汇合当前域的全部声明。
        子功能：逐层剥离无前提节点，剩下环及依赖环的节点，悬空另计。
        不适用条件：将依赖环判作结论为假，或把相似边纳入循环证明。
        """
        counts = {
            key: sum(
                e.kind in DEPENDENCIES and e.target in self.nodes
                for e in self.edges(key)
            )
            for key in self.nodes
        }
        ready = deque(key for key, count in counts.items() if count == 0)
        while ready:
            for source, arc in self.incoming.get(ready.popleft(), ()):
                if arc.kind in DEPENDENCIES:
                    counts[source] -= 1
                    if not counts[source]:
                        ready.append(source)
        return frozenset(key for key, count in counts.items() if count)

    def report(self):
        """功能名：给出聚合关系读数。适用条件：输入扫描已完成。
        子功能：按真实方向计边，分别报告反查和待复核范围。不适用条件：展示旧编号或正文。
        """
        issues, categories, relations = Counter(), Counter(), Counter()
        incomplete = set()
        for old_id in self.nodes:
            reasons = self.issues(old_id)
            if reasons:
                incomplete.add(old_id)
            issues.update(reasons)
            for edge in self.edges(old_id):
                categories[edge.family] += 1
                relations[edge.kind] += 1
        check(
            self.arc_count
            == sum(map(len, self.incoming.values()))
            == sum(relations.values()),
            "reverse",
        )
        return {
            "nodes": len(self.nodes),
            "duplicate_ids": len(self.duplicates),
            "edges": self.arc_count,
            "families": categories,
            "relations": relations,
            "issues": issues,
            "direct_review": len(incomplete),
            "on_or_dependent_on_cycle": len(self.depends_on_cycle()),
            "additional_review": len(self.affected(incomplete) - incomplete),
            "reverse_targets": len(self.incoming),
        }
