"""从显式授权的脱敏副本试迁到隔离的只读档案。默认只做计划。"""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from .adapters.graph_copy import LIMIT, read_copy
from .adapters.graph_stage import member, publish
from .kernel import Change, Ledger, Note, Scope
from .kernel.ledger import canonical
from .kernel.model import check, key, parse_time, text
from .plugins import graph_format

WITHDRAWAL = {"forget", "withdraw", "delete", "revoke", "restore"}


def _sha(raw):
    """功能名：定位输入。适用条件：给定字节。子功能：固定摘要。不适用条件：不能认证来源。"""
    return hashlib.sha256(raw).hexdigest()


def _ref(domain, id):
    """功能名：建立跨批引用。适用条件：同一旧域。子功能：绑定旧编号。不适用条件：不授予访问权。"""
    return "cg-" + _sha(canonical([domain, id]).encode())


def _node(raw, id):
    """功能名：读旧版节点。适用条件：JSON 值的 Markdown 文件头。子功能：按首个闭合边界分离正文。不适用条件：不猜测损坏字段或解密。"""
    data = raw.decode("utf-8-sig").replace("\r\n", "\n")
    head, sep, body = data[4:].partition("\n---\n")
    check(data.startswith("---\n") and sep, "header")
    fm = {}
    for line in head.split("\n"):
        name, colon, value = line.partition(":")
        check(colon and key(name) and name not in fm, "field")
        fm[name] = graph_format.decode(value)
    check(fm.get("id") == id, "node")
    return fm, body


def _events(plan, read):
    """功能名：汇合历史旁证。
    适用条件：已列出所有可用分片和删除清单。
    子功能：按编号整理操作、前像和删除事件，不取日志中的文件。
    不适用条件：不验证旧签名，不能证明日志完整，不把恢复视作重新授权。
    """
    events = defaultdict(list)
    for group in ("audits", "deletions", "snapshots"):
        check(type(plan[group]) is list, "logs")
        for ref in plan[group]:
            for number, line in enumerate(read(ref).decode("utf-8-sig").split("\n"), 1):
                if not line.strip():
                    continue
                e = graph_format.decode(line)
                check(
                    type(e) is dict and graph_format.finite_number(e.get("t")), "time"
                )
                id = e.get("node_id" if group == "snapshots" else "id")
                op = {
                    "deletions": "forget",
                    "snapshots": e.get("action"),
                    "audits": e.get("op"),
                }[group]
                check(graph_format.nonblank(id) and graph_format.nonblank(op), "event")
                if group == "snapshots":
                    path = e.get("snapshot")
                    if path:
                        check(
                            graph_format.nonblank(path)
                            and path.startswith(f"_protected_history/{id}/"),
                            "snapshot",
                        )
                    e = {
                        "t": e["t"],
                        "snapshot": path,
                        "event_sha256": _sha(canonical(e).encode()),
                        "source": {**ref, "line": number},
                    }
                events[id].append((e["t"], op, group, e))
    for history in events.values():
        history.sort(key=lambda r: r[0])
    return events


def _eligible(row, events):
    """功能名：决定是否暂存。适用条件：已逐项获准。子功能：拦截删除、受保护和无法解释的密级。不适用条件：不批准生产发布。"""
    if any(op in WITHDRAWAL for _, op, _, _ in events):
        return "withdrawal"
    if row.get("layer") not in ("contextual", "knowledge", "structural"):
        return "reserved_layer"
    if row.get("protected") is not False or row.get("sensitivity") not in (
        "public",
        "internal",
    ):
        return "restricted"
    if not text(row.get("content"), 16000):
        return "body"
    if not any(group == "audits" and op == "add" for _, op, group, _ in events):
        return "no_add"
    return None


def _versions(id, refs, history, read):
    """功能名：逐路径复核前像资格。
    适用条件：同一节点的保护审计分片和获准的历史文件。
    子功能：相同事件合并出处，分歧保留各方，不合格动作不授时。
    不适用条件：不证明历史文件在当时的内容，不恢复旧知识资格。
    """
    paths = defaultdict(dict)
    for stamp, op, group, event in history:
        if group != "snapshots" or not event["snapshot"]:
            continue
        digest = event["event_sha256"]
        claim = paths[event["snapshot"]].setdefault(
            digest, {"event_sha256": digest, "action": op, "at": stamp, "sources": []}
        )
        claim["sources"].append(event["source"])
    versions = []
    seen = set()
    for ref in refs:
        prev, old = _node(read(ref), id)
        name = "/".join(ref["file"].split("/")[-3:])
        check(name in paths, "snapshot")
        check(name not in seen, "duplicate_version")
        seen.add(name)
        claims = list(paths[name].values())
        status = (
            "conflict"
            if len(claims) > 1
            else ("preimage" if claims[0]["action"] == "preimage" else "ineligible")
        )
        versions.append(
            {
                "path": name,
                "events": claims,
                "status": status,
                "at": claims[0]["at"] if status == "preimage" else None,
                "file_sha256": ref["sha256"],
                "body_sha256": _sha(old.encode()),
                "sensitivity": prev.get("sensitivity"),
            }
        )
    return versions, len(paths) - sum(v["status"] == "preimage" for v in versions)


def _evidence(row, spec, history, read):
    """功能名：核对原件与前像。适用条件：清单绑定了文件摘要。子功能：保留时间、来源与旧版摘要。不适用条件：不把快照顺序认作版本链。"""
    id = row["id"]
    fm, body = _node(read(spec["node"]), id)
    check(body == row["content"], "content")
    for name in (
        "layer",
        "sensitivity",
        "condition_space",
        "created_at",
        "verification_basis",
        "importance",
        "confidence",
    ):
        check(canonical(fm.get(name)) == canonical(row.get(name)), "metadata")
    for name in ("edges", "tags", "non_applicable_conditions"):
        check(canonical(fm.get(name, [])) == canonical(row.get(name)), "metadata")
    check(fm.get("lifecycle_state") == "active" and not fm.get("protected"), "inactive")
    evidence = []
    for stamp, op, group, event in history:
        if group == "audits" and op == "add":
            evidence.append(
                {
                    "at": stamp,
                    "actor": event.get("actor"),
                    "session": event.get("session"),
                    "payload_hash": event.get("payload_hash"),
                }
            )
    # 复核旧版 _sig 的短指纹，仅供格式对照。授权与文件绑定另行核对。
    fingerprint = hashlib.sha1(
        body.strip().encode(), usedforsecurity=False
    ).hexdigest()[:12]
    check(evidence[-1]["payload_hash"] == fingerprint, "audit_body")
    versions, pending = _versions(id, spec["versions"], history, read)
    return {
        "original_sha256": spec["node"]["sha256"],
        "legacy_evidence": {
            name: fm[name]
            for name in (
                "source",
                "source_id",
                "verification_state",
                "evidence_count",
                "positive_evidence",
                "negative_evidence",
            )
            if name in fm
        },
        "adds": evidence,
        "snapshots": versions,
        "unexamined_snapshots": pending,
    }


def _build(plan, rows, events, read):
    """功能名：建立隔离档案和关系索引。
    适用条件：已核定授权副本、批次时点和分库编号。
    子功能：保留条件原值、边和逆向定位，标记跨库及未决目标。
    不适用条件：旧关系不能自动证明事实，不得据此跨库取正文。
    """
    approved = plan["approved"]
    check(type(approved) is dict and approved.keys() <= rows.keys(), "selection")
    now = parse_time(plan["captured"])
    entries = {}
    groups = defaultdict(list)
    held = Counter()
    skipped = {}
    for id, (line, row) in rows.items():
        if id not in approved:
            held["unapproved"] += 1
            skipped[str(line)] = "unapproved"
            continue
        spec = approved[id]
        check(
            type(spec) is dict
            and set(spec) == {"scope", "node", "versions"}
            and type(spec["versions"]) is list,
            "approval",
        )
        scope = spec["scope"]
        check(type(scope) is str, "scope")
        kind, _, subject = scope.partition(":")
        check(
            scope == "public"
            or (kind in ("shared", "session", "project", "self") and key(subject)),
            "scope",
        )
        reason = _eligible(row, events.get(id, []))
        if (
            reason
            or kind == "self"
            or (scope == "public" and row["sensitivity"] != "public")
        ):
            held[reason or "scope"] += 1
            skipped[str(line)] = reason or "scope"
            continue
        evidence = _evidence(row, spec, events[id], read)
        flags, _ = graph_format.structure(row, rows, {})
        if evidence["unexamined_snapshots"]:
            flags.append("snapshot_review")
        ref = _ref(plan["domain"], id)
        body = row["content"]
        note = Note(
            ref,
            "library",
            "claim",
            f"旧图档案 · 第 {line} 行",
            body,
            "旧图试迁",
            now,
            "legacy-" + _sha(body.encode()),
            origin="retold",
            complete=False,
        )
        check(note.archive_only, "archive")
        groups[scope].append(Change("add", note=note))
        entries[ref] = {
            "scope": scope,
            "line": line,
            "metadata": {
                k: v for k, v in row.items() if k not in ("content", "edges", "path")
            },
            "evidence": evidence,
            "review": flags,
        }
    edges = []
    incoming = defaultdict(list)
    for ref, item in entries.items():
        for edge in rows[item["metadata"]["id"]][1]["edges"]:
            target = _ref(plan["domain"], edge["target"])
            other = entries.get(target)
            state = (
                "unresolved"
                if not other
                else "local"
                if item["scope"] == other["scope"]
                else "external"
            )
            incoming[target].append(len(edges))
            edges.append(
                {
                    "from": ref,
                    "to": target,
                    "state": state,
                    "attributes": {k: v for k, v in edge.items() if k != "target"},
                }
            )
    files = {}
    for scope, changes in groups.items():
        folder = "s-" + _sha(scope.encode())
        empty = Ledger(Scope("local", "owner"))
        log, _ = empty.append(
            tuple(changes),
            expected=empty.head,
            token=plan["batch"],
            known=now,
        )
        blob = log.dump()
        check(Ledger.load(blob, log.scope).head == log.head, "journal")
        files[folder + "/journal.json"] = blob
        for change in changes:
            entries[change.note.id]["folder"] = folder
    files["index.json"] = canonical(
        {"entries": entries, "edges": edges, "incoming": incoming, "skipped": skipped}
    )
    summary = {
        "archived": len(entries),
        "held": dict(held),
        "scopes": len(groups),
        "edges": dict(Counter(e["state"] for e in edges)),
    }
    pending = sum(item["evidence"]["unexamined_snapshots"] for item in entries.values())
    if pending:
        summary["snapshot_review"] = pending
    return files, summary


def _prepare(manifest):
    """功能名：按授权清单生成确定性试迁计划。
    适用条件：本机独立副本，授权清单已逐项复核。
    子功能：核对输入、分库重放、生成回执和删除记录集合。
    不适用条件：不接真实在线库，不代替身份、权限或旧审计验签。
    """
    manifest = manifest.absolute()
    data = read_copy(manifest)
    plan = graph_format.decode(data.decode("utf-8-sig"))
    check(
        type(plan) is dict
        and set(plan)
        == {
            "format",
            "batch",
            "domain",
            "captured",
            "reviewed",
            "catalog",
            "audits",
            "deletions",
            "snapshots",
            "approved",
        },
        "manifest",
    )
    check(
        plan["format"] == "graph-trial/1"
        and plan["reviewed"] is True
        and key(plan["batch"])
        and key(plan["domain"]),
        "approval",
    )
    total = len(data)

    def read(ref):
        """功能名：读清单成员。适用条件：相对路径。子功能：校验摘要和总量。不适用条件：不接受任意外部文件。"""
        nonlocal total
        check(type(ref) is dict and set(ref) == {"file", "sha256"}, "file")
        blob = read_copy(member(manifest.parent, ref["file"]))
        total += len(blob)
        check(total <= LIMIT and _sha(blob) == ref["sha256"], "snapshot")
        return blob

    rows = (
        graph_format.index_rows(read(plan["catalog"]))
        if plan["catalog"] is not None
        else {}
    )
    check(len(rows) <= 4096, "count")
    events = _events(plan, read)
    files, summary = _build(plan, rows, events, read)
    withdrawn = {
        _ref(plan["domain"], id)
        for id, h in events.items()
        if any(op in WITHDRAWAL for _, op, _, _ in h)
    }
    check(rows or withdrawn, "empty")
    summary["withdrawal_ids"] = len(withdrawn)
    if withdrawn:
        files["withdrawals.json"] = canonical(sorted(withdrawn))
    batch = _sha(canonical([plan["domain"], plan["batch"]]).encode())
    receipt = {
        "batch": batch,
        "manifest_sha256": _sha(data),
        "summary": summary,
        "files": {name: _sha(blob.encode()) for name, blob in files.items()},
    }
    output = {
        "intent.json": canonical({"manifest_sha256": _sha(data)}),
        **files,
        "receipt.json": canonical(receipt),
    }
    check(all(len(v.encode()) <= LIMIT for v in output.values()), "size")
    return batch, output, summary


def run(manifest, action="plan", vault=None, join=()):
    """功能名：处理一批并可对照关联批次。
    适用条件：仅复验时允许指定其他批次，全部输入须经授权。
    子功能：同域编号匹配，复核回执，识别重复、删除冲突及未定位的边。
    不适用条件：不把结构可达性当作访问许可，不修改其他批次。
    """
    check(not join or (action == "verify" and len(join) <= 15), "join")
    batch, output, summary = _prepare(manifest)
    state = "plan"
    if action != "plan":
        check(
            vault is not None and (summary["archived"] or summary["withdrawal_ids"]),
            "destination",
        )
        vault = vault.absolute()
        origin = manifest.parent.resolve()
        check(
            not vault.resolve().is_relative_to(origin)
            and not origin.is_relative_to(vault.resolve()),
            "overlap",
        )

        def related():
            """功能名：逐批联合核对。适用条件：同仓锁内复验。子功能：只累计编号并统计跨批边。不适用条件：不传递读取权。"""
            if not join:
                return
            index = graph_format.decode(output["index.json"])
            targets = set(index["entries"])
            for other in join:
                name, files, _ = _prepare(other)
                yield name, files
                found = graph_format.decode(files["index.json"])["entries"]
                check(not targets.intersection(found), "duplicate_node")
                targets.update(found)
            summary["linked_elsewhere"] = sum(
                edge["state"] == "unresolved" and edge["to"] in targets
                for edge in index["edges"]
            )

        state = publish(vault, batch, output, action, related())
    return {
        "state": state,
        "batch": batch,
        "receipt_sha256": _sha(output["receipt.json"].encode()),
        **summary,
    }


def main():
    """功能名：试迁命令行。适用条件：持有人显式选定清单。子功能：默认不落盘。不适用条件：不切换宿主。"""
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest", type=Path)
    p.add_argument(
        "--action", choices=("plan", "stage", "verify", "rollback"), default="plan"
    )
    p.add_argument("--vault", type=Path)
    p.add_argument("--join", type=Path, action="append", default=[])
    args = p.parse_args()
    try:
        print(json.dumps(run(args.manifest, args.action, args.vault, args.join)))
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RecursionError,
        RuntimeError,
    ) as exc:
        if str(exc) == "withdrawal_conflict":
            p.error("同一试迁仓已有撤回凭据，旧批次含失效记录。请暂缓使用并复核。")
        if str(exc) == "withdrawal_evidence_missing":
            p.error("撤回凭据缺失。请核对原始材料和程序版本，勿跳过撤回批次。")
        p.error("无法核对输入或批次状态，请保留原件和暂存目录。未切换工作台。")


if __name__ == "__main__":
    main()
