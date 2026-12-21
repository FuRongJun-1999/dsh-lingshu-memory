"""冻结副本只读预演。无目标库参数，不修改旧库、宿主或清单。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

from .adapters import frozen
from .kernel.model import check
from .plugins import legacy_fields as fields
from .plugins import legacy_sidecars as sidecars
from .plugins.graph_format import decode

CHUNK = frozen.CHUNK
FORMAT = "frozen-plan-v4"


def encoded(obj) -> bytes:
    """功能名：固定回执字节表示。适用条件：本模块的有限统计量。
    子功能：拒绝非有限数并排序。不适用条件：签发可信授权凭据。
    """
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=True, allow_nan=False, separators=(",", ":")
    ).encode()


def _sample(files, count):
    """功能名：限定小批预演。适用条件：核对完整目录后显式抽样。
    子功能：固定按摘要及相对路径取前三层中的指定个数。不适用条件：证明抽样代表性或全库完整。
    """
    check(type(count) is int and 0 <= count <= 4096, "sample")
    if not count:
        return files
    choices = (m for m in files if fields.category(m.name) in fields.ACTIVE)
    result = sorted(choices, key=lambda m: (m.sha256, m.name))[:count]
    check(len(result) == count, "sample")
    return result


def _scan(group, index, budget, totals, layers):
    """功能名：逐批核对原件。适用条件：仅处理已枚举的本地清单项。
    子功能：全部字节参加校验，只有 Markdown 的有限前缀供字段分类。
    不适用条件：解析外部引用、解密、将旧内容传给宿主。
    """
    sha = hashlib.sha256()
    subtotal = Counter()
    for item in group:
        layer = fields.category(item.name)
        md = item.name.lower().endswith(".md")
        prefix = frozen.checked(item, CHUNK if md else 0)
        sha.update(encoded([item.name, item.size, item.sha256]) + b"\n")
        subtotal.update(files=1, bytes=item.size)
        kind, action = sidecars.classify(layer, item.name, item.size)
        totals["disposition"][action] += 1
        info = layers[kind]
        info["volume"].update(files=1, bytes=item.size)
        if item.size > budget:
            subtotal["stream_only"] += 1
            info["volume"]["stream_only"] += 1
        if md:
            subtotal["markdown"] += 1
            if item.name in (sidecars.EVOLUTION, "SELF_INDEX.md"):
                subtotal["markdown_document"] += 1
                info["headers"]["markdown_document"] += 1
                continue
            stats, matched, access = fields.inspect_header(prefix, layer)
            subtotal.update(stats)
            info["fields"].update(matched)
            info["access"].update(access)
            info["headers"].update(stats)
            totals["fields"].update(matched)
            totals["access"].update(access)
    totals["volume"].update(subtotal)
    return {"batch": index, "sha256": sha.hexdigest(), **subtotal}


def _layer():
    """功能名：为每一类别分配独立计数器。适用条件：首次出现。
    子功能：分离体量、字段、访问和异常。不适用条件：保存正文或标识符。
    """
    return {name: Counter() for name in ("volume", "fields", "access", "headers")}


def _window(groups, start, stop, config):
    """功能名：预演连续批次。适用条件：范围闭区间且未越界。
    子功能：交叉核对逐批、逐层和处置数量，标明部分、样本或全量。
    不适用条件：将全量预演解释为已迁移。
    """
    check(
        type(start) is int and type(stop) is int and 1 <= start <= stop <= len(groups),
        "range",
    )
    layers, totals = defaultdict(_layer), defaultdict(Counter)
    reports = [
        _scan(groups[i - 1], i, config["bytes_per_batch"], totals, layers)
        for i in range(start, stop + 1)
    ]
    counts = totals["volume"]
    check(
        counts["files"]
        == sum(totals["disposition"].values())
        == sum(x["volume"]["files"] for x in layers.values()),
        "count",
    )
    check(
        counts["markdown"]
        == counts["header_ok"] + counts["header_defer"] + counts["markdown_document"],
        "headers",
    )
    check(counts["bytes"] == sum(x["volume"]["bytes"] for x in layers.values()), "size")
    coverage = (
        "segment"
        if start != 1 or stop != len(groups)
        else ("sample" if config["sample"] else "all_files")
    )
    return {
        "format": FORMAT,
        "config": config,
        "range": [start, stop],
        "batches": len(groups),
        "coverage": coverage,
        "checksums": "PASS",
        "activation": "BLOCK",
        "written": 0,
        "counts": dict(totals),
        "layers": dict(layers),
        "reports": reports,
    }


def _receipt(path, root):
    """功能名：限量读外部回执。适用条件：独立于冻结目录的常规文件。
    子功能：限制大小、拒重复字段与旧版本。不适用条件：信任其中的统计和文件名。
    """
    source = frozen.local(path)
    check(not source.is_relative_to(root), "receipt")
    with source.open("rb") as stream:
        raw = stream.read(32 * CHUNK + 1)
    check(len(raw) <= 32 * CHUNK, "receipt")
    data = decode(raw.decode("utf-8-sig"))
    check(type(data) is dict and data.get("format") == FORMAT, "receipt")
    span = data.get("range")
    check(
        type(span) is list and len(span) == 2 and all(type(i) is int for i in span),
        "range",
    )
    return data


def _review(files, verified, disposition, compare_partitions, compare_references):
    """功能名：把全量复验与导入前提逐项对齐。适用条件：整库回执已经逐字节重算。
    子功能：同一清单重建历史和依赖、复核身份去向，输出可对账的阻断原因。
    不适用条件：绕过实际审批、借抽样或文件名放行、代替独立切换验收。
    """
    from .history_scan import scan
    from .network_scan import network
    from .plugins.legacy_readiness import Screening

    history, audit = scan(files)
    inspection = Screening(compare_references=compare_references)
    graph, evidence = network(files, history, screening=inspection)
    report = inspection.finish(graph, history)
    check(
        sum(disposition.values()) == verified["counts"]["files"]
        and sum(d["files"] for d in report["identity"].values())
        == disposition["identity_defer"]
        and sum(d["files"] for d in report["retained"]["layers"].values())
        == disposition["retain_history"]
        and sum(d["ids"] for d in report["additions"].values()) == len(graph.nodes)
        and sum(d["files"] for d in report["candidates"].values())
        == disposition["candidate_defer"]
        == evidence["counts"]["files"],
        "balance",
    )
    result = {
        "format": "frozen-readiness/3",
        "verification": verified,
        "disposition": disposition,
        "screening": report,
        "events": audit,
        "relations": evidence,
        "approvals": "NOT_CHECKED",
        "production_rollback": "NOT_RUN",
        "activation": "BLOCK",
        "written": 0,
    }
    if compare_partitions:
        from .partition_scan import partitions

        result["partitions"] = partitions(files, graph, inspection)
    return result


def run(
    action,
    root,
    manifest,
    digest,
    *,
    batch=512,
    budget=32 * CHUNK,
    sample=0,
    start=1,
    stop=None,
    receipts=(),
    compare_partitions=False,
    compare_references=False,
):
    """功能名：冻结库预演、分段续跑和复验。适用条件：已备份并单独固定摘要。
    子功能：全目录核名，逐批读回，复验时重算且要求完整不重不漏。
    不适用条件：停写、改配置、创建活跃库、判定旧权限可继承。
    """
    check(action in ("dry-run", "resume", "verify", "review"), "action")
    check(action != "review" or sample == 0, "sample")
    check(
        type(compare_partitions) is bool
        and (action == "review" or not compare_partitions),
        "partitions",
    )
    check(
        type(compare_references) is bool
        and (action == "review" or not compare_references),
        "references",
    )
    replay = action in ("verify", "review")
    check(type(start) is int and type(receipts) in (list, tuple), "range")
    check(replay == bool(receipts), "receipt")
    check((start > 1) if action == "resume" else (start == 1), "start")
    check(not replay or stop is None, "verify")
    files = frozen.inventory(root, manifest, digest)
    selected = _sample(files, sample)
    groups = list(frozen.batches(selected, batch, budget))
    config = {
        "manifest_sha256": digest,
        "files_per_batch": batch,
        "bytes_per_batch": budget,
        "sample": sample,
        "listed": len(files),
        "selected": len(selected),
    }
    if not replay:
        return _window(groups, start, len(groups) if stop is None else stop, config)
    disposition = Counter()
    cursor, summary, chain = 1, Counter(), hashlib.sha256()
    for path in receipts:
        prior = _receipt(path, Path(root))
        first, last = prior["range"]
        check(cursor == first and prior.get("config") == config, "coverage")
        actual = _window(groups, first, last, config)
        check(encoded(prior) == encoded(actual), "replay")
        summary.update(actual["counts"]["volume"])
        disposition.update(actual["counts"]["disposition"])
        for row in actual["reports"]:
            chain.update(encoded(row) + b"\n")
        cursor = last + 1
    check(cursor == len(groups) + 1 and summary["files"] == len(selected), "coverage")
    verified = {
        "format": "frozen-verify-v4",
        "config": config,
        "verified": "PASS",
        "coverage": "sample" if sample else "all_files",
        "counts": summary,
        "batches": len(groups),
        "receipts": len(receipts),
        "sha256": chain.hexdigest(),
        "activation": "BLOCK",
        "written": 0,
    }
    return (
        _review(files, verified, disposition, compare_partitions, compare_references)
        if action == "review"
        else verified
    )


def main():
    """功能名：只读盘点入口。适用条件：显式提供副本、清单和摘要。
    子功能：成功只输出汇总，数据或输入文件错误只给固定失败状态。
    不适用条件：把文件名、异常正文、字段原值或局部结果当作公开报告。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("dry-run", "resume", "verify", "review"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--digest", required=True)
    parser.add_argument("--batch", type=int, default=512)
    parser.add_argument("--budget", type=int, default=32 * CHUNK)
    parser.add_argument("--sample", type=int, default=0)
    parser.add_argument("--start", type=int, default=1)
    parser.add_argument("--stop", type=int)
    parser.add_argument(
        "--partitions",
        action="store_true",
        dest="compare_partitions",
        help="仅 review，另核对按会话与按日保存的预览分区，仍不授予激活资格。",
    )
    parser.add_argument(
        "--references",
        action="store_true",
        dest="compare_references",
        help="仅 review，按表头检查文档和代码的引用区间，不打开外部文件。",
    )
    parser.add_argument(
        "--receipt", action="append", type=Path, default=[], dest="receipts"
    )
    args = parser.parse_args()
    try:
        result = run(**vars(args))
        raw = encoded(result)
        check(len(raw) <= 32 * CHUNK - 1, "split")
    except (OSError, ValueError, OverflowError, RecursionError, MemoryError):
        print('{"status":"BLOCK","written":0,"activation":"BLOCK"}')
        return 1
    sys.stdout.buffer.write(raw + b"\n")
    return 3 if args.action == "review" else 0


if __name__ == "__main__":
    raise SystemExit(main())
