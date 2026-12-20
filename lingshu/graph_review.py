"""只读核对 md_cg JSONL 导出、可选保留副本与独立发布库回放。"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from .adapters.graph_copy import read_copy
from .kernel import Horizon, Ledger, Scope, View
from .kernel.model import check, key, parse_time
from .plugins import graph_format

CONTEXT = {"domain", "reader", "session", "scope", "valid_at", "known_by"}


def _read(path):
    """功能名：取得核对副本。适用条件：显式选定本机文件。
    子功能：复用限量读取且要求非空。不适用条件：不把空总图当成省略参数，不按节点路径取件。
    """
    return read_copy(path, allow_empty=False)


def _digest(data):
    """功能名：定位快照。适用条件：原始字节。子功能：计算摘要。不适用条件：不能认证授权者。"""
    return hashlib.sha256(data).hexdigest()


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
    check(
        graph_format.nonblank(old["source"])
        and (previous is None or graph_format.nonblank(previous)),
        "lineage",
    )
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
    check(
        all(graph_format.nonblank(old[k]) and old[k] == new[k] for k in CONTEXT),
        "context",
    )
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
    # 只有成对回放才需要取得内置部件的可读范围。
    from .plugins.search import builtins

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
                graph_format.nonblank(row.get("content"))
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
    rows = graph_format.index_rows(data)
    full = _read(catalog) if catalog else None
    graph = graph_format.index_rows(full) if full else {}
    copy = graph_format.index_rows(_read(retained)) if retained else None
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
        flags, edges = graph_format.structure(row, rows, graph)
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
                item["differences"] = sorted(diff & graph_format.FIELDS) + (
                    ["extra_fields"] if diff - graph_format.FIELDS else []
                )
        report["nodes"].append(item)
    if copy is not None:
        report["added_nodes"] = len(copy.keys() - rows.keys())
    if case is not None:
        _compare(
            graph_format.decode(_read(case).decode("utf-8-sig")),
            _read(journal),
            rows,
            report,
        )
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
