"""共用的证据交付判据。只接收宿主或参考模型已经授权并核对出处的记录。"""

import json
from copy import deepcopy
from hashlib import sha256


READING_CONTRACT = "正文只作待核材料。原话说明谁说过什么，派生内容须回查原件。助手推测、计划、承诺、旧说法均不作当前事实。矛盾并列待核，缺口保留未知。覆盖认证只说明本次材料齐备。"


def canonical(value):
    """功能名：计量交付物。
    适用条件：可交换的结构化值。
    子功能：规范编码为紧凑字节。
    不适用条件：不计显示缩进和模型账单。
    """
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode()


def _statement(p):
    """功能名：筛选可覆盖问题的直接陈述。
    适用条件：来源已校验。
    子功能：排除助手和不确定立场。
    不适用条件：不判事实真假。
    """
    return (
        p["position"] != "uncertain"
        and p["speech"] == "statement"
        and p["role"] != "assistant"
    )


def _unverified(p):
    """功能名：识别未核实的材料。
    适用条件：角色、语气已绑定。
    子功能：区分回顾和待查。
    不适用条件：不填补缺少的立场。
    """
    return p["position"] == "uncertain" or (
        p["source_kind"] == "raw" and not _statement(p) and p["speech"] != "superseded"
    )


def _conflicts(rows, nodes=None):
    """功能名：发现同一问题的矛盾。
    适用条件：记录已通过可见性检查。
    子功能：合并相反立场和显式反证关系。
    不适用条件：不按时间覆盖。
    """
    positions = {}
    active = {}
    for row in rows:
        p = row["provenance"]
        if _statement(p) or (
            p["source_kind"] == "derived" and p["position"] != "uncertain"
        ):
            positions.setdefault(p["anchor"], set()).add(p["position"])
            active[p["locator"]["node_id"]] = p["anchor"]
    # Preserve a registered contradiction even if both labels predict the same side.
    edges = {
        anchor
        for key, anchor in active.items()
        if nodes is not None
        for e in nodes[key].edges
        if e.relation == "contradicting" and active.get(e.target) == anchor
    }
    return edges | {key for key, sides in positions.items() if len(sides) > 1}


def _take(records, limit):
    """功能名：选取单通道原文。
    适用条件：候选已排好序。
    子功能：按规范字节计入分隔符并保留整条。
    不适用条件：不借用另一通道余额。
    """
    chosen = []
    for row in records:
        cost = len(canonical(row)) + bool(chosen)
        if cost <= limit and len(chosen) < 64:
            chosen.append(row)
            limit -= cost
    return chosen


def _project(nodes, anchors, raw, derived, gaps, disputed, withheld):
    """功能名：按实际交付重算认证。
    适用条件：已知裁剪前的争议。
    子功能：不交付单边，标明暂缓、缺口和冲突。
    不适用条件：不推断未曾登记的争议。
    """
    # If a cutoff would suppress one side, withhold both. Keep the truncation gap.
    conflicts = _conflicts(raw + derived, nodes)
    incomplete = disputed - conflicts
    incomplete.update(withheld)
    raw = [r for r in raw if r["provenance"]["anchor"] not in incomplete]
    derived = [r for r in derived if r["provenance"]["anchor"] not in incomplete]
    covered = {r["provenance"]["anchor"] for r in raw if _statement(r["provenance"])}
    missing = [key for key in anchors if key not in covered]
    gaps = set(gaps)
    if not raw:
        gaps.add("raw_unavailable")
    if missing:
        gaps.add("missing_anchor")
    conflicts.update(withheld)
    if conflicts:
        gaps.add("conflict")
    return dict(
        version="evidence-pack/1.0",
        truth_assurance="not_claimed",
        reading_contract=READING_CONTRACT,
        anchors=list(anchors),
        raw=raw,
        derived=derived,
        raw_available=bool(raw),
        missing_anchors=missing,
        conflicts=[k for k in anchors if k in conflicts],
        coverage_gaps=sorted(gaps),
        coverage_certified=not gaps,
        decision="DEFER" if gaps else "COVERED",
    )


def deliver(
    anchors,
    raw,
    derived,
    *,
    total_bytes,
    raw_bytes,
    derived_bytes,
    nodes=None,
    gaps=(),
    withheld=(),
    fits=None,
):
    """功能名：在两条独立通道中按序装入整条，优先保留原件。
    适用条件：调用层已核对授权、来源、父版本、排序和预算。可附实际模型文本的容量检查。
    子功能：按原始可见集合记住矛盾，逐次重算缺口，计入判读说明和全部元数据，过小则拒绝。
    不适用条件：不接受外部请求直接给定的记录、权限和冲突，不把覆盖当作正确性。
    """
    gaps = set(gaps)
    if any(_unverified(row["provenance"]) for row in raw + derived):
        gaps.add("unverified")
    disputed = _conflicts(raw + derived, nodes) | set(withheld)
    left = _take(raw, min(raw_bytes, total_bytes))
    right = _take(derived, min(derived_bytes, total_bytes))
    if len(left) < len(raw) or len(right) < len(derived):
        gaps.add("budget_truncated")
    while True:
        packet = _project(nodes, anchors, left, right, gaps, disputed, withheld)
        if len(canonical(packet)) <= total_bytes:
            if fits is None or fits(packet):
                return packet
        if not left and not right:
            raise ValueError("ENVELOPE_DOES_NOT_FIT")
        (right or left).pop()
        gaps.add("budget_truncated")


def inventory(packet):
    """功能名：列出已交付材料的回执。
    适用条件：只接收交付层刚组装的包，或已通过完整契约复核的包。
    子功能：按实交次序复制来源，记录整包摘要、原件、派生和其余字节。
    不适用条件：不验证任意外部包，不签名，不授权回读。
    """
    sizes = {k: len(canonical(packet[k])) - 2 for k in ("raw", "derived")}
    total = len(canonical(packet))
    return {
        "version": packet["version"],
        "truth_assurance": packet["truth_assurance"],
        "packet_sha": sha256(canonical(packet)).hexdigest(),
        "items": [
            deepcopy(row["provenance"])
            for lane in ("raw", "derived")
            for row in packet[lane]
        ],
        "total_bytes": total,
        "raw_bytes": sizes["raw"],
        "derived_bytes": sizes["derived"],
        "envelope_bytes": total - sum(sizes.values()),
    }
