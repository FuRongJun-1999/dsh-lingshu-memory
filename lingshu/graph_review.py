"""只读核对 md_cg JSONL 导出、可选保留副本与独立发布库回放。"""

import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

from .kernel import Horizon, Ledger, Scope, View
from .kernel.model import check, key, parse_time
from .plugins.search import builtins

LIMIT = 32 * 1024 * 1024
FIELDS = set(
    "id layer path tags importance confidence condition_space non_applicable_conditions verification_basis created_at edges protected sensitivity content".split()
)
SLOTS = (
    "observation_position",
    "time_window",
    "observation_tool",
    "existence_constraint",
)
RELATIONS = {
    "generalizes",
    "instance_of",
    "reference",
    "depends_on",
    "derived_from",
    "collaborator",
    "tension",
}
CONTEXT = {"domain", "reader", "session", "scope", "valid_at", "known_by"}


def _read(path):
    """功能名：限量读取。适用条件：显式本机副本。子功能：拒绝链接与超限。不适用条件：不打开节点路径。"""
    check(path.is_file() and not path.is_symlink(), "file")
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    check(0 < len(data) <= LIMIT, "size")
    return data


def _object(pairs):
    """功能名：检查对象。适用条件：JSON 键值对。子功能：拒绝重名。不适用条件：不判定来源。"""
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate")
    return obj


def _load(raw):
    """功能名：解析副本。适用条件：单个 JSON 值。子功能：拒绝非法数字和孤立代理码。不适用条件：不执行正文。"""
    obj = json.loads(raw, object_pairs_hook=_object)
    json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    return obj


def _digest(data):
    """功能名：定位快照。适用条件：原始字节。子功能：计算摘要。不适用条件：不能认证授权者。"""
    return hashlib.sha256(data).hexdigest()


def _text(s):
    """功能名：检查填写情况。适用条件：文本字段。子功能：排除空白。不适用条件：不判语义。"""
    return type(s) is str and bool(s.strip())


def _rows(data):
    """功能名：按旧编号建立只读索引。适用条件：每行一个节点。子功能：拒绝重复编号。不适用条件：不猜测多版本顺序。"""
    rows = {}
    for line, raw in enumerate(data.decode("utf-8-sig").split("\n"), 1):
        if not raw.strip():
            continue
        row = _load(raw)
        check(
            type(row) is dict and _text(row.get("id")) and row["id"] not in rows, "row"
        )
        rows[row["id"]] = (line, row)
    check(rows, "empty")
    return rows


def _number(x):
    """功能名：检查数值。适用条件：时间或权重。子功能：排除布尔值和非有限数。不适用条件：不判断时区。"""
    return type(x) in (float, int) and math.isfinite(x)


def _structure(row, rows, catalog):
    """功能名：核对节点结构。
    适用条件：旧版导出记录和同一副本索引。
    子功能：分开列出条件四槽、排除条件、保护、来源线索及每条边的目标行。
    不适用条件：缺边不等于不存在，关系名称不自动变成证明或否定。
    """
    flags = []
    if set(row) - FIELDS:
        flags.append("extra_fields")
    for name in ("path", "layer", "content", "verification_basis"):
        if not _text(row.get(name)):
            flags.append("missing_" + name)
    for name in ("tags", "non_applicable_conditions"):
        value = row.get(name)
        if type(value) is not list or not all(map(_text, value)):
            flags.append("invalid_" + name)
        elif not value and name != "tags":
            flags.append("empty_exclusions")
    if not _number(row.get("created_at")):
        flags.append("missing_created_at")
    if row.get("protected") is not False:
        flags.append("protected_or_unknown")
    if row.get("sensitivity") not in (
        "public",
        "internal",
        "restricted",
        "private",
        "secret",
    ):
        flags.append("unknown_sensitivity")
    elif row["sensitivity"] != "public":
        flags.append("review_access")
    cs = row.get("condition_space")
    if type(cs) is not dict:
        cs = {}
    if set(cs) - set(SLOTS):
        flags.append("extra_conditions")
    for slot in SLOTS:
        v = cs.get(slot)
        ok = (
            (type(v) is list and len(v) == 2 and all(map(_number, v)) and v[0] <= v[1])
            if slot == "time_window"
            else _text(v)
        )
        if not ok:
            flags.append("review_" + slot)
    edges = []
    if type(row.get("edges")) is not list:
        flags.append("invalid_edges")
    else:
        for edge in row["edges"]:
            check(type(edge) is dict and _text(edge.get("target")), "edge")
            target = rows.get(edge["target"])
            rel = edge.get("relation_type")
            check(rel is None or type(rel) is str, "relation")
            outer = catalog.get(edge["target"]) if not target else None
            if not target:
                flags.append("external_target" if outer else "unresolved_target")
            if rel not in RELATIONS:
                flags.append("unknown_relation" if rel else "unlabeled_relation")
            edges.append(
                {
                    "to_line": target[0] if target else None,
                    "external_line": outer[0] if outer else None,
                    "relation": rel if rel in RELATIONS else "unclassified",
                }
            )
    return sorted(set(flags)), edges


def _lineage(receipt, edition, withdrawal, mapping):
    """功能名：复核原件血缘。适用条件：独立旧档旁证。子功能：比较来源、前版和三项时间。不适用条件：不由创建时间补写缺口。"""
    if "lineage" not in receipt:
        return ["unknown"]
    old = receipt["lineage"]
    check(
        type(old) is dict
        and set(old) == {"source", "previous", "occurred", "known", "withdrawn_at"},
        "lineage",
    )
    previous = old["previous"]
    check(_text(old["source"]) and (previous is None or _text(previous)), "lineage")
    occurred = parse_time(old["occurred"])
    known = parse_time(old["known"])
    withdrawn = (
        parse_time(old["withdrawn_at"]) if old["withdrawn_at"] is not None else None
    )
    if not edition:
        return ["missing_target"]
    change, stamp = edition
    differences = []
    if old["source"] != change.note.source:
        differences.append("source")
    if (previous is not None and previous not in mapping) or mapping.get(
        previous
    ) != change.target:
        differences.append("previous")
    if occurred != change.note.occurred:
        differences.append("occurred")
    if known != stamp:
        differences.append("known")
    if withdrawn != withdrawal:
        differences.append("withdrawn_at")
    return differences


def _compare(case, blob, rows, report):
    """功能名：对照旧侧观察与新版发布库实际可读集合。
    适用条件：可信宿主提供相同读者、域、双时间的观察及独立映射。
    子功能：核对两份快照，重放账本，区分放宽、漏读、正文变化和证据不足。
    不适用条件：不从密级自造授权，不把访问相同当作知识语义等价。
    """
    check(
        type(case) is dict
        and set(case)
        == {"export_sha256", "skipped_unreadable", "written", "legacy", "target"},
        "case",
    )
    check(
        case["export_sha256"] == report["export_sha256"]
        and type(case["written"]) is int
        and case["written"] == len(rows),
        "export",
    )
    skipped = case["skipped_unreadable"]
    check(type(skipped) is int and skipped >= 0, "skipped")
    old, new = case["legacy"], case["target"]
    check(
        type(old) is dict
        and type(new) is dict
        and set(old) == CONTEXT | {"results"}
        and set(new) == CONTEXT | {"mapping", "granted", "journal_sha256"},
        "case",
    )
    check(all(_text(old[k]) and old[k] == new[k] for k in CONTEXT), "context")
    horizon = Horizon(parse_time(old["valid_at"]), parse_time(old["known_by"]))
    check(
        new["journal_sha256"] == _digest(blob) and type(new["granted"]) is bool,
        "target",
    )
    log = Ledger.load(blob.decode("utf8"), Scope("local", "owner"))
    editions, withdrawals = {}, {}
    for commit in log.commits:
        for change in commit.changes:
            if change.note:
                editions[change.note.id] = (change, commit.known)
            if change.op == "withdraw":
                withdrawals[change.target] = commit.known
    view = View(log, horizon, builtins().enabled)
    visible = view.readable() if new["granted"] else set()
    mapping = new["mapping"]
    results = old["results"]
    check(
        type(mapping) is dict
        and type(results) is dict
        and mapping.keys() <= rows.keys()
        and results.keys() <= rows.keys(),
        "ids",
    )
    check(
        all(map(key, mapping.values())) and len(set(mapping.values())) == len(mapping),
        "mapping",
    )
    counts = Counter()
    for (id, (_, row)), item in zip(rows.items(), report["nodes"]):
        receipt = results.get(id, {"state": "unknown"})
        check(type(receipt) is dict, "result")
        state = receipt.get("state")
        check(
            state in ("readable", "denied", "withdrawn", "absent", "unknown"),
            "decision",
        )
        check(
            set(receipt) - {"lineage"}
            == ({"state", "body_sha256"} if state == "readable" else {"state"}),
            "result",
        )
        if state == "readable":
            check(
                _text(row.get("content"))
                and receipt["body_sha256"] == _digest(row["content"].encode()),
                "body",
            )
        target = mapping.get(id)
        observed = target in visible
        if target not in editions:
            outcome = "unmapped"
        elif state == "unknown":
            outcome = "unverified_exposure" if observed else "unknown"
        elif state != "readable":
            outcome = "widened" if observed else "both_hidden"
        elif not observed:
            outcome = "lost"
        elif view.editions[target].note.body != row["content"]:
            outcome = "changed"
        else:
            outcome = "same_text"
        item.update(
            legacy=state,
            lineage_review=_lineage(
                receipt, editions.get(target), withdrawals.get(target), mapping
            ),
            target_readable=observed if target else None,
            comparison=outcome,
        )
        counts[outcome] += 1
    report.update(
        comparison=dict(counts),
        skipped_unreadable=skipped,
        unmapped_visible=len(set(visible) - set(mapping.values())),
    )


def inspect(path, *, retained=None, case=None, journal=None, catalog=None):
    """功能名：生成不含正文的逐行核对表。
    适用条件：持有人选定导出，可提供独立保留副本及成对观察材料。
    子功能：检查结构、逐字段对照、实际账本回放，缺失历史始终阻止自动迁移。
    不适用条件：不写入账本，不证明未导出的节点完整。
    """
    check((case is None) == (journal is None), "pair")
    data = _read(path)
    rows = _rows(data)
    full = _read(catalog) if catalog else None
    graph = _rows(full) if full else {}
    copy = _rows(_read(retained)) if retained else None
    report = {
        "migration": "blocked",
        "export_sha256": _digest(data),
        "nodes": [],
        "not_in_export": [
            "authority",
            "source_history",
            "version_history",
            "withdrawal_history",
            "valid_at",
            "known_by",
        ],
    }
    if full:
        report["catalog_sha256"] = _digest(full)
    for id, (line, row) in rows.items():
        if full:
            check(
                id in graph
                and json.dumps(graph[id][1], sort_keys=True)
                == json.dumps(row, sort_keys=True),
                "catalog",
            )
        flags, edges = _structure(row, rows, graph)
        item = {"line": line, "review": flags, "edges": edges}
        if copy is not None:
            if id not in copy:
                item["differences"] = ["missing_node"]
            else:
                _, other = copy[id]
                diff = {
                    k
                    for k in row.keys() | other.keys()
                    if k not in row
                    or k not in other
                    or json.dumps(row[k], sort_keys=True)
                    != json.dumps(other[k], sort_keys=True)
                }
                item["differences"] = sorted(diff & FIELDS) + (
                    ["extra_fields"] if diff - FIELDS else []
                )
        report["nodes"].append(item)
    if copy is not None:
        report["added_nodes"] = len(copy.keys() - rows.keys())
    if case is not None:
        _compare(_load(_read(case).decode("utf-8-sig")), _read(journal), rows, report)
    return report


def main():
    """功能名：命令行核对。适用条件：已授权的静态副本。子功能：输出行号与缺口。不适用条件：不接受在线库。"""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("export", type=Path)
    for k in ("retained", "case", "journal", "catalog"):
        p.add_argument("--" + k, type=Path)
    a = p.parse_args()
    try:
        report = inspect(
            a.export,
            retained=a.retained,
            case=a.case,
            journal=a.journal,
            catalog=a.catalog,
        )
    except (ValueError, OSError, RecursionError, OverflowError, TypeError, KeyError):
        p.error("副本格式、范围、摘要或对应关系无法核对。未导入。")
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    main()
