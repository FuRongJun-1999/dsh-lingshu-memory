"""离线接收旧单人库的原件。默认只打印计划，确认摘要后写入工作台。"""

from __future__ import annotations

import argparse
import os
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.durability import (
    ExclusiveFileLock,
    check_directory,
    check_local_file,
)
from lingshu.adapters.journal import FileStore, MAX_BYTES, check_layout
from lingshu.kernel import Change, Note, Scope
from lingshu.kernel.ledger import Ledger, canonical, loads
from lingshu.kernel.model import Rejected, check, parse_time
from shadow_runtime import surface
from shadow_runtime.store import node_directory, validated_manifest


def copy_offline(source, target):
    """功能名：复制旧库快照。适用条件：可信本地目录，旧服务已停止。
    子功能：只取旧库组成文件，拒绝链接和超额输入。不适用条件：不修复原库。
    """
    remaining = 128 * 1024 * 1024
    count = 0
    for name in (
        "store.json",
        "manifest.json",
        "nodes",
        "tokens",
        "intents",
        "index",
        "audit",
        "verifications",
    ):
        stack = [(source / name, target / name, 0)]
        while stack:
            src, dst, depth = stack.pop()
            count += 1
            check(count <= 40000 and depth <= 4, "source_limit")
            if src.is_dir():
                check_directory(src)
                dst.mkdir(mode=0o700)
                for child in src.iterdir():
                    check(count + len(stack) < 40000, "source_limit")
                    stack.append((child, dst / child.name, depth + 1))
            else:
                check_local_file(src)
                remaining -= src.stat().st_size
                check(remaining >= 0, "source_limit")
                dst.write_bytes(src.read_bytes())


def original(store, ident, at, now, namespace):
    """功能名：按旧契约回读单条。适用条件：本地单人、无依赖、首版仍有效。
    子功能：复核双时间、读者、来源和原文，记录旧库收录原文这一观察。不适用条件：不转授权限或推断新事实。
    """
    check(re.fullmatch(r"node-[1-9][0-9]{0,15}", ident), "unsupported_id")
    meta = store._read_meta_verified(store._meta_path(ident, 1))
    condition = dict(surface.condition_space(), attributes={})
    check(
        meta["creation_readers"] == meta["current_readers"] == ["local-user"]
        and meta["session_id"] in ("lingshu-cli", "mcp")
        and meta["tenant"] == "local"
        and meta["declared_sensitivity"] == 1
        and meta["source_attribution"]
        == {"source_kind": "human", "source_id": "local-user"}
        and meta["node_id"] == ident
        and meta["revision"] == 1
        and meta["state"] == "active"
        and meta["condition_space"] == condition
        and meta["source_edges"] == [],
        "unsupported_policy",
    )
    span = meta["bitemporal"]["effective"]
    check(
        span == meta["bitemporal"]["observed"]
        and span["start"]["state"] == span["end"]["state"] == "instant",
        "unsupported_time",
    )
    start, end = (parse_time(span[k]["value"]) for k in ("start", "end"))
    check(start.timestamp() == meta["created_at"] and start <= now < end, "inactive")
    response = store.execute(
        surface.get_request(ident, at),
        surface.context("local-user", "local", 1),
        int(now.timestamp()),
        trusted_session_id=meta["session_id"],
    )
    check(
        response.get("outcome") == "ok" and len(response["records"]) == 1, "unavailable"
    )
    row = response["records"][0]
    check(
        row["locator"]
        == {"id": ident, "revision": 1, "content_sha": meta["content_sha"]}
        and sha256(row["body"].encode()).hexdigest() == meta["content_sha"],
        "integrity",
    )
    return Change(
        "add",
        note=Note(
            f"legacy-{namespace}-{ident}",
            "diary",
            "event",
            f"旧库原件 · {ident} · v1",
            row["body"],
            "旧库导入",
            start,
            f"legacy-{meta['content_sha']}",
            origin="observed",
            tags=("影子库试验", ident, "local-user"),
            until=end,
        ),
    )


def transfer(source, workspace, *, confirm=None):
    """功能名：预检并一次提交。适用条件：既有本机工作台和已经停写的默认单人旧库。
    子功能：绑定来源、目的、版本和计划，重试返回原回执。不适用条件：不合并多租户或复杂治理历史。
    """
    check_directory(source)
    check_directory(workspace)
    source, workspace = source.resolve(), workspace.resolve()
    check(
        not source.is_relative_to(workspace) and not workspace.is_relative_to(source),
        "overlap",
    )
    check_layout(workspace)
    check(
        not any(os.path.lexists(source / n) for n in ("journal.json", "journal.lock")),
        "mixed",
    )
    lock = source / "locks/write.lock"
    check_local_file(lock)
    check(
        lock.is_file() and (sys.platform != "win32" or lock.stat().st_size),
        "offline_lock",
    )
    scope = Scope("local", "owner")
    journal = workspace / "journal.json"
    check_local_file(journal)
    check(journal.stat().st_size <= MAX_BYTES, "journal_limit")
    log = Ledger.load(journal.read_text(encoding="utf8"), scope)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    at = now.isoformat().replace("+00:00", "Z")
    namespace = sha256(str(source).encode()).hexdigest()[:24]
    with ExclusiveFileLock(lock), TemporaryDirectory() as tmp:
        copy = Path(tmp)
        copy_offline(source, copy)
        check(
            loads((copy / "store.json").read_text(encoding="utf8"))
            == {"format": 1, "tenant": "local"},
            "unsupported_store",
        )
        status = surface.store_status(copy, "local")
        check(
            status["integrity_state"] == "healthy"
            and not status["pending_transactions"]
            and not status["orphan_revisions"]
            and status["store_wide"]["orphan_unattributed"] == 0
            and status["store_wide"]["unreadable_revisions"] == 0
            and status["audit_state"] == "ok",
            "integrity",
        )
        manifest = validated_manifest(copy)
        check(
            manifest is not None and 0 < len(manifest["nodes"]) <= 4096, "source_limit"
        )
        check(
            all(
                v == {"active_revision": 1, "tenant": "local", "state": "active"}
                for v in manifest["nodes"].values()
            ),
            "unsupported_history",
        )
        expected = {
            node_directory(copy, ident) / name
            for ident in manifest["nodes"]
            for name in ("rev_000001.md", "rev_000001.meta.json")
        }
        actual = {p for p in (copy / "nodes").rglob("*") if p.is_file()}
        check(actual == expected, "unexpected_revision")
        store = surface.open_store(copy)
        changes = tuple(
            original(store, k, at, now, namespace) for k in sorted(manifest["nodes"])
        )
        binding = [
            str(source),
            str(workspace),
            sha256((copy / "manifest.json").read_bytes()).hexdigest(),
            [
                (
                    c.note.id,
                    c.note.source,
                    c.note.occurred.isoformat(),
                    c.note.until.isoformat(),
                )
                for c in changes
            ],
        ]
        token = "legacy-" + sha256(canonical(binding).encode()).hexdigest()
        candidate, receipt = log.append(
            changes, expected=log.head, token=token, known=now
        )
        check(len(candidate.dump().encode()) <= MAX_BYTES, "journal_limit")
        # 重试必须匹配首次写入前的预检摘要，即使目标账本后来已有新提交。
        anchor = log.head
        if receipt.duplicate:
            anchor = Ledger(scope, log.commits[: receipt.revision - 1]).head
        plan = sha256(canonical([token, anchor]).encode()).hexdigest()
        if confirm is not None:
            check(confirm == plan, "plan_changed")
        result = {
            "count": len(changes),
            "head": log.head,
            "plan": plan,
            "status": "preview",
        }
        if receipt.duplicate:
            return dict(result, status="already_imported", receipt=receipt.digest)
        if confirm is None:
            return result
        target = FileStore(workspace, scope, checkpoint=log.head)
        written = target.write(changes, expected=log.head, token=token, known=now)
        check(
            written.digest == receipt.digest and target.read().includes(written.digest),
            "verify",
        )
        return dict(result, status="imported", receipt=written.digest)


def main():
    """功能名：本机迁移入口。适用条件：指定两端目录。子功能：输出计数与摘要。不适用条件：不回显正文。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    try:
        print(canonical(transfer(args.source, args.workspace, confirm=args.confirm)))
    except Rejected as exc:
        print(
            canonical({"error": "import_rejected", "reason": str(exc)}), file=sys.stderr
        )
        return 2
    except (
        ValueError,
        OSError,
        RuntimeError,
        TypeError,
        KeyError,
        OverflowError,
        IndexError,
    ):
        print('{"error":"import_rejected"}', file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
