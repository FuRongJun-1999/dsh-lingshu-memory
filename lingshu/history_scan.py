"""只核对获准的冻结副本。汇总事件和保留缺口，逐行依据只交给同进程核验者。"""

from __future__ import annotations

import hashlib
import re
from collections import Counter

from .adapters import frozen
from .kernel.ledger import canonical
from .kernel.model import Rejected, check, short
from .plugins import legacy_events as events
from .plugins.graph_format import decode
from .plugins.legacy_evolution import Evolution
from .plugins.legacy_fields import LOGS, category, parse_header
from .plugins.legacy_sidecars import EVOLUTION

BAD = (ValueError, RecursionError, OverflowError)


def _source(name):
    """功能名：辨认历史输入。适用条件：已枚举完整目录。
    子功能：区分当前、归档、裁剪账、轮转索引和前像。不适用条件：匹配相似文件名。
    """
    if name in LOGS:
        return LOGS[name], "live"
    if category(name) == "_protected_history":
        return "preimage_log", "image"
    for kind in ("audit", "crypto"):
        prefix = f"_{kind}_archive/"
        if name.startswith(prefix):
            base = name[len(prefix) :]
            if base == "_index.json":
                return kind, "index"
            if base == "_prune_ledger.jsonl":
                return kind, "prune"
            return kind, ("shard" if _sequence(kind, base) else "unrecognized")
    return None


def _sequence(group, name):
    """功能名：提取轮转序号。适用条件：旧版固定命名规则。
    子功能：限定数字长度与文件名。不适用条件：以序号推算事件时刻。
    """
    if type(name) is str and (
        m := re.fullmatch(r"_" + group + r"\.([0-9]{6,9})\.jsonl", name)
    ):
        return int(m[1])
    return None


def _pruning(group, row, removed, stats):
    """功能名：核对旧裁剪记录。适用条件：旧轮转对账单中的一条记录。
    子功能：逐片去重核对行数与小计，保留未知行数状态。不适用条件：用计数还原事件。
    """
    check(type(row) is dict, "prune")
    names, lines, total = row.get("pruned"), row.get("lines"), row.get("lines_total")
    check(
        type(names) is list
        and names
        and all(_sequence(group, n) for n in names)
        and type(lines) is dict
        and len(names) == len(lines)
        and set(names) == lines.keys()
        and all(n not in removed for n in names)
        and type(total) is int,
        "prune",
    )
    check(
        all(v is None or type(v) is int and v >= 0 for v in lines.values())
        and total == sum(v or 0 for v in lines.values()),
        "prune",
    )
    removed.update(names)
    stats["pruned_shards"] += len(names)
    stats["pruned_lines_declared"] += total
    stats["pruned_lines_unknown"] += sum(v is None for v in lines.values())


def _reconcile(history, kind, stats, shards, index, pruned):
    """功能名：核对轮转留存。适用条件：两类旧日志全部枚举后。
    子功能：分别记录裁剪、未知断档、未覆盖索引、估算与实际计数差异。
    不适用条件：把裁剪对账单视为被裁剪内容的证明。
    """
    gaps = history.gaps
    if pruned:
        gaps[kind + "_pruned"] += len(pruned)
    elif stats["rotation_pruned"]:
        gaps[kind + "_unaccounted_prune"] += 1
    if shards or index or pruned:
        sequences = {_sequence(kind, k) for k in (*shards, *pruned)}
        if len(sequences) != len(shards.keys() | pruned):
            gaps[kind + "_duplicate_sequence"] += 1
        if sequences and max(sequences) != len(sequences):
            gaps[kind + "_missing_sequences"] += max(sequences) - len(sequences)
        if shards.keys() & pruned:
            gaps[kind + "_prune_conflict"] += len(shards.keys() & pruned)
        missing = index.keys() - shards.keys() - pruned
        if missing:
            gaps[kind + "_unavailable_index_entries"] += len(missing)
        stats["index_pruned_overlap"] += len(index.keys() & pruned)
        for name, (size, count) in shards.items():
            item = index.get(name)
            if type(item) is not dict:
                gaps[kind + "_missing_index"] += 1
                continue
            if type(item.get("bytes")) is not int or item["bytes"] != size:
                gaps[kind + "_size_mismatch"] += 1
            if item.get("exact") is True:
                if type(item.get("events")) is not int or item["events"] != count:
                    gaps[kind + "_event_mismatch"] += 1
            elif (
                item.get("exact") is False
                and type(item.get("events")) is int
                and item["events"] >= 0
            ):
                stats["index_estimates"] += 1
            else:
                gaps[kind + "_index_uncertain"] += 1


def _block(history, group, stats, reason):
    """功能名：按固定类别计失败。适用条件：单件不可判定。
    子功能：局部与全局都保留缺口。不适用条件：把异常原文写入回执。
    """
    history.gaps[group + "_" + reason] += 1
    stats[reason] += 1


def _scan_group(history, group, members, summary, on_event):
    """功能名：按原始坐标汇合事件。适用条件：一个旧域的同类已枚举文件。
    子功能：所有分片逐行核对，错误行仍占原行号，摘要覆盖坏行和空行，可选收集器在核对后接收事件。
    不适用条件：根据索引或日志载荷打开任意目录。
    """
    stats, shards, index, pruned = Counter(), {}, {}, set()
    for member, kind in members:
        base = member.name.rsplit("/", 1)[-1]
        stats["files"] += 1
        stats["bytes"] += member.size
        stats[kind + "_files"] += 1
        summary.update(
            canonical([member.name, member.size, member.sha256]).encode() + b"\n"
        )
        if kind == "unrecognized":
            frozen.checked(member)
            _block(history, group, stats, "unrecognized")
            continue
        if kind == "image":
            raw = frozen.checked(member, frozen.CHUNK)
            try:
                fm = parse_header(raw)
                check(short(fm.get("id"), 256), "image")
                history.images[member.name] = fm["id"]
            except BAD:
                _block(history, group, stats, "image_defer")
            continue
        if kind == "index":
            raw = frozen.checked(member, 4 * frozen.CHUNK)
            try:
                check(len(raw) == member.size, "index")
                obj = decode(raw.decode("utf-8-sig"))
                check(
                    type(obj) is dict and all(_sequence(group, k) for k in obj), "index"
                )
                index = obj
            except BAD:
                _block(history, group, stats, "bad_index")
            continue
        counted = 0

        def visit(line, raw):
            """功能名：处理一行。适用条件：当前文件内。
            子功能：核对裁剪或普通动作并保持精确字节来源。不适用条件：修复半截记录。
            """
            nonlocal counted
            stats["physical_lines"] += 1
            if raw is None:
                _block(history, group, stats, "oversize_line")
                return
            if not raw.strip():
                stats["blank_lines"] += 1
                return
            counted += 1
            row = None
            try:
                row = decode(raw.decode("utf-8-sig" if line == 1 else "utf-8"))
                if kind == "prune":
                    _pruning(group, row, pruned, stats)
                else:
                    if type(row) is dict and row.get("pruned"):
                        stats["rotation_pruned"] += 1
                    history.event(
                        group,
                        row,
                        member,
                        line,
                        lambda: hashlib.sha256(raw).hexdigest(),
                    )
            except BAD as exc:
                if isinstance(exc, Rejected) and exc.args == ("capacity",):
                    raise
                _block(history, group, stats, "invalid_line")
                if on_event is not None and kind != "prune" and type(row) is dict:
                    on_event(group, row, member, line, None)
                return
            if on_event is not None and kind != "prune":
                on_event(group, row, member, line, hashlib.sha256(raw).hexdigest())

        frozen.checked_lines(member, visit)
        if kind == "shard":
            shards[base] = (member.size, counted)
    if not stats["live_files"]:
        _block(history, group, stats, "missing_current")
    if group in ("audit", "crypto"):
        _reconcile(history, group, stats, shards, index, pruned)
    return stats


def scan(files, selected=(), *, on_event=None):
    """功能名：核对一个冻结清单内的操作历史。适用条件：单域，全部日志批次在场。
    子功能：先读前像再关联事件，跨批撤回不被恢复抵消。可向本地收集器传递事件，能解码但校验失败的原行以空摘要标识。
    不适用条件：证明源库从未丢过记录、确认真实身份或批准写入。
    """
    inputs = {k: [] for k in events.GROUPS}
    ledger = None
    extra = Counter()
    for member in files:
        source = _source(member.name)
        if source:
            group, kind = source
            inputs[group].append((member, kind))
        elif member.name == EVOLUTION:
            check(ledger is None, "duplicate")
            ledger = member
        elif member.name.endswith(".jsonl"):
            extra.update(files=1, bytes=member.size)
    history = events.History(selected)
    summary = hashlib.sha256()
    coverage = {}
    for group, members in inputs.items():
        members.sort(key=lambda x: (x[1] != "image", x[0].name))
        coverage[group] = _scan_group(history, group, members, summary, on_event)
    report = history.finish()
    if ledger is not None:
        history.evolution = Evolution(ledger.sha256, history.selected)
        frozen.checked_lines(ledger, history.evolution.line)
        report["evolution"] = history.evolution.finish(history.nodes)
        report["gaps"]["evolution_review"] += 1
        summary.update(canonical([EVOLUTION, ledger.size, ledger.sha256]).encode())
    report.update(
        format="legacy-history/2",
        files=coverage,
        other_logs=extra,
        sha256=summary.hexdigest(),
        activation="BLOCK",
        written=0,
    )
    if extra:
        report["gaps"]["unclassified_logs"] += extra["files"]
    report["history"] = "DEFER" if report["gaps"] else "NO_DETECTED_GAPS"
    return history, report
