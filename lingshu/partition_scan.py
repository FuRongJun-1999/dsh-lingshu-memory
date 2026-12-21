"""两种分区的逐行核对。只读原始字节，永不把预览当作会话或认证材料。"""

from collections import Counter, defaultdict
from hashlib import sha256

from .adapters import frozen
from .kernel.model import short
from .plugins import legacy_fields as fields
from .plugins.graph_format import decode, finite_number

SIDES = ("sessions", "days")
KEYS = frozenset("aliases day id layer preview session t tags".split())
MAX_DIFFERENCES = 1_250_000
MAX_IDS = 500_000
MAX_PAIRS = 500_000
BAD = (ValueError, OverflowError, RecursionError)


def _key(value):
    """功能名：取得进程内比对键。适用条件：已检查的旧编号或预览文字。
    子功能：限制存储大小，保留精确字面。不适用条件：授权、认定同一主体或公开摘要。
    """
    return sha256(value.encode("utf-8")).digest()


def _record(data, totals, references, pairs):
    """功能名：区分预览与未知行。适用条件：独立的旧分区行。
    子功能：核对八字段，分别计量可定位引用和非空文字组合。不适用条件：从预览、别名或标签补写记忆。
    """
    try:
        row = decode(data.decode("utf-8"))
        valid = (
            type(row) is dict
            and row.keys() == KEYS
            and all(type(row[k]) is str for k in ("day", "layer", "preview", "session"))
            and all(type(row[k]) is list for k in ("aliases", "tags"))
            and finite_number(row["t"])
        )
    except BAD:
        totals["invalid"] += 1
        return
    if not valid:
        totals["other_shape"] += 1
        return
    totals["preview_rows"] += 1
    blank = not row["preview"].strip()
    if blank:
        totals["blank_preview"] += 1
    if not short(row["id"], 256):
        totals["missing_id"] += 1
        return
    k = _key(row["id"])
    if k not in references and len(references) >= MAX_IDS:
        totals["reference_limit"] += 1
        return
    references[k] += 1
    if blank or totals["pair_limit"]:
        return
    pair = (k, _key(row["preview"]))
    if len(pairs) >= MAX_PAIRS and pair not in pairs:
        totals["pair_limit"] = 1
        pairs.clear()
    else:
        pairs[pair] += 1


def _compare(group, sides, references, pairs):
    """功能名：同一父目录内比对两份分区。适用条件：清单中的直接子文件。
    子功能：原始行摘要按出现次数抵消，保留换行、末行和超限状态，逐文件复核总摘要。
    不适用条件：推导时间顺序、跨目录抵消差异或用字节一致证明来源可信。
    """
    delta = {}
    complete = True
    lines = Counter()

    def consume(number, raw):
        """功能名：接收单行。适用条件：当前分区。子功能：双向计差并计量形态。
        不适用条件：输出载荷或以截断行代替原件。
        """
        nonlocal complete
        lines[side] += 1
        counts["lines"] += 1
        if raw is None:
            counts["oversize"] += 1
            complete = False
            return
        _record(
            raw.removeprefix(b"\xef\xbb\xbf") if number == 1 else raw,
            counts,
            references[side],
            pairs[side],
        )
        if complete:
            key = sha256(raw).digest()
            balance = delta.get(key, 0) + step
            if not balance:
                del delta[key]
            elif key not in delta and len(delta) >= MAX_DIFFERENCES:
                counts["difference_limit"] += 1
                complete = False
                delta.clear()
            else:
                delta[key] = balance

    for side, step in zip(SIDES, (1, -1), strict=True):
        counts = sides[side]
        for member in group[side]:
            counts.update(files=1, bytes=member.size)
            frozen.checked_lines(member, consume)
    if not complete:
        return "indeterminate"
    for amount in delta.values():
        sides["sessions" if amount > 0 else "days"]["unmatched_lines"] += abs(amount)
    if not all(group[s] for s in SIDES):
        return "one_sided"
    if not sum(lines.values()):
        return "empty"
    return "different" if delta else "same_line_multiset"


def _overlap(graph, inspection, refs):
    """功能名：分开统计候选与历史同号。适用条件：预览键收集未超限。
    子功能：复用整库审查的分类，分别计量身份、回收及其他历史。不适用条件：推断被撤回者仍可读。
    """
    retained = inspection.retained
    pools = {
        "candidate": {_key(k) for k in graph.nodes},
        "identity": {_key(k) for k in inspection.identity_ids},
        "trash": {_key(k) for k in retained.by_layer.get("trash", {})},
        "other_history": {
            _key(k)
            for layer, keys in retained.by_layer.items()
            if layer != "trash"
            for k in keys
        },
    }
    deferred = sum(sum(c.values()) for c in retained.issues.values())
    known = set().union(*pools.values())
    hits = {}
    for side, keys in refs.items():
        hits[side] = {kind: len(keys.keys() & pool) for kind, pool in pools.items()}
        hits[side]["also_in_trash"] = len(
            keys.keys() & pools["candidate"] & pools["trash"]
        )
        hits[side]["unresolved"] = len(keys.keys() - known)
    return {"archive_header_defer": deferred, "matched_ids": hits}


def _variants(sides, pairs, graph, inspection):
    """功能名：核对相同旧号下的不同预览文字。适用条件：整份已核清单的分区。
    子功能：分侧合计不同组合和排除行，另查多种文字的编号与候选及历史交集。
    不适用条件：从相同编号推断同一人，用最新时间裁决内容或输出预览摘要。
    """
    if any(c["reference_limit"] or c["pair_limit"] for c in sides.values()):
        return "INDETERMINATE"
    counts = {}
    variants = {}
    for side, observations in pairs.items():
        by_id = Counter(k for k, _ in observations)
        variants[side] = {k: n for k, n in by_id.items() if n > 1}
        rows = sum(observations.values())
        counts[side] = dict(
            counted_rows=rows,
            excluded_rows=sides[side]["lines"] - rows,
            distinct_ids=len(by_id),
            distinct_pairs=len(observations),
            variant_ids=len(variants[side]),
            extra_texts=len(observations) - len(by_id),
        )
    return {
        "format": "preview-variants/1",
        "sides": counts,
        "variant_references": _overlap(graph, inspection, variants),
    }


def partitions(files, graph, inspection):
    """功能名：核对按日与按会话分区。适用条件：持有人选择对完整冻结源作额外检查。
    子功能：按父目录隔离比对，另统计两侧可提取的不同旧编号、预览变化及同号交集。
    不适用条件：补全审计、恢复会话、取消历史缺口、签发任何激活资格。
    """
    groups = defaultdict(lambda: defaultdict(list))
    for m in files:
        if fields.category(m.name) != "other_log":
            continue
        path = m.name.split("/")
        if len(path) >= 2 and path[-2] in SIDES:
            groups[tuple(path[:-2])][path[-2]].append(m)
    sides = {k: Counter() for k in SIDES}
    refs = {k: Counter() for k in SIDES}
    pairs = {k: Counter() for k in SIDES}
    states = Counter(_compare(g, sides, refs, pairs) for g in groups.values())
    result = {
        "groups": len(groups),
        "line_comparison": states,
        "sides": sides,
        "disposition": "DEFER",
    }
    if groups:
        result["preview_variants"] = _variants(sides, pairs, graph, inspection)
    if any(c["reference_limit"] for c in sides.values()):
        result["references"] = "INDETERMINATE"
    elif groups:
        for side in SIDES:
            sides[side]["distinct_ids"] = len(refs[side])
            sides[side]["repeated_ids"] = sum(n > 1 for n in refs[side].values())
        result["references"] = _overlap(graph, inspection, refs)
    return result
