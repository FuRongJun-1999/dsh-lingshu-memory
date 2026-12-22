"""独立受管范围内的旧原件导入。真实停写、封存和宿主切换不属于本命令。"""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timezone
from pathlib import Path

from .adapters import frozen, import_receipt as records
from .adapters.issued_access import load_policy, scope_directory
from .history_scan import scan
from .import_run import Batch, handoff, transfer, rollback, status
from .kernel.ledger import canonical, digest, loads
from .kernel.model import check, Rejected
from .network_scan import network
from .plugins.legacy_fields import category, ACTIVE, IDENTITY, LAYERS
from .plugins.legacy_retained import RETAINED, header_of, identifier
from .plugins.legacy_intake import Approval, original
from .plugins.legacy_origin import Origin

MIB = frozen.CHUNK


def _approval(file, expected, manifest):
    """功能名：核对独立审批文件。适用条件：持有人在源库之外预先指定摘要。
    子功能：限制读取量、校验完整文件并拒绝重复键。不适用条件：自动从当前文件信任摘要。
    """
    with frozen.local(file).open("rb") as f:
        raw = f.read(4 * MIB + 1)
    check(
        len(raw) <= 4 * MIB and hashlib.sha256(raw).hexdigest() == expected, "approval"
    )
    return Approval.read(loads(raw), manifest)


def _check_copy(files, selected, issues):
    """功能名：逐件核对已冻结副本。适用条件：源、审批和账户目录独立。
    子功能：选中项按完整摘要定位，未知身份或重复材料停止，全部文件验证字节。
    不适用条件：在副本中写检查点或查找同名替代品。
    """
    chosen = {}
    hashes = set(selected.values())
    for member in files:
        layer = category(member.name)
        if layer in IDENTITY or layer in RETAINED:
            ident = identifier(header_of(frozen.checked(member, MIB)))
            if layer in IDENTITY:
                if ident is None or ident in selected:
                    issues["identity_collision_or_unknown"] += 1
            elif ident is None:
                issues["archive_key_unknown"] += 1
            elif ident in selected:
                issues["archive_collision"] += 1
        else:
            # 改扩展名或 .md.tmp 伴随件不改变来源歧义：表头同号仍整批暂缓。
            first = member.name.partition("/")[0]
            companion = ".md.tmp" in member.name.lower()
            raw = frozen.checked(member, MIB)
            header = (
                None
                if layer in ACTIVE and member.name.lower().endswith(".md")
                else header_of(raw)
            )
            ident = identifier(header)
            if ident is not None and ident in selected and member.sha256 not in hashes:
                issues[
                    "identity_collision_or_unknown"
                    if first in IDENTITY
                    else "archive_collision"
                ] += 1
            elif companion or (first in LAYERS and header is not None):
                if ident is None:
                    issues["archive_key_unknown"] += 1
        if layer == "other_markdown":
            issues["unclassified_node"] += 1
        if member.sha256 in hashes:
            if member.sha256 in chosen:
                issues["duplicate_source"] += 1
            chosen[member.sha256] = member
    return chosen


def prepare(
    root,
    manifest,
    checksum,
    home,
    approval,
    approval_digest,
    *,
    origin=None,
    origin_digest=None,
):
    """功能名：从头重算小批。适用条件：独立冻结清单、逐件审批和已签发账户。
    子功能：汇总缺口，重查同号、全域撤回和条件，模拟整笔提交与撤回。
    不适用条件：跳过一部分不合格原件写入其他原件，或把预演当成已发生。
    """
    root = frozen.local(root, True)
    home = frozen.local(home, True)
    manifest = frozen.local(manifest)
    approval = frozen.local(approval)
    check(
        not home.resolve().is_relative_to(root.resolve())
        and not root.resolve().is_relative_to(home.resolve())
        and not any(
            p.resolve().is_relative_to(d.resolve())
            for p in (manifest, approval)
            for d in (root, home)
        ),
        "paths",
    )
    try:
        authorization = _approval(approval, approval_digest, checksum)
    except Rejected as err:
        if err.args != ("approval_capacity",):
            raise
        return None, dict(
            status="DEFER",
            checked=0,
            issues={"approval_capacity": 1},
            written=0,
            activation="BLOCK",
        )
    check((origin is None) == (origin_digest is None), "origin")
    witness = None
    if origin is not None:
        origin = frozen.local(origin)
        check(
            not any(origin.resolve().is_relative_to(d.resolve()) for d in (root, home)),
            "paths",
        )
        with origin.open("rb") as f:
            evidence = f.read(4 * MIB + 1)
        check(
            len(evidence) <= 4 * MIB
            and hashlib.sha256(evidence).hexdigest() == origin_digest,
            "origin",
        )
        witness = Origin.read(loads(evidence), authorization, approval_digest)
    policy = load_policy(home, require_issued=True)
    binding = authorization.binding
    folder = scope_directory(home, binding.account, binding.scope)
    scope = folder.name.removeprefix("scope-")
    files = frozen.inventory(root, manifest, checksum)
    selected = dict(authorization.items)
    issues = Counter()
    chosen = _check_copy(files, selected, issues)
    history, audit = scan(files, selected)
    covered = witness is not None and witness.covered(files, history, audit, selected)
    if witness and witness.absent and not covered:
        issues["absence_unconfirmed"] += 1
    if audit["gaps"] and not covered:
        issues["history_gaps"] += 1
    graph, info = network(files, history)
    if info["counts"]["missing_id"] or info["counts"]["header_defer"]:
        issues["unidentified_sources"] += 1
    now = datetime.now(timezone.utc)
    size = 0
    changes = []
    for old_id, sha in authorization.items:
        member = chosen.get(sha)
        if member is None or category(member.name) not in ACTIVE:
            issues["not_candidate"] += 1
            continue
        if old_id in graph.duplicates:
            issues["duplicate_id"] += 1
            continue
        if any(
            edge.kind in {"unknown", "opposite", "tension"}
            for _, edge in graph.incoming.get(old_id, ())
        ):
            issues["incoming_challenge"] += 1
            continue
        size += member.size
        if member.size > MIB or size > 32 * MIB:
            issues["capacity"] += 1
            continue
        raw = frozen.checked(member, MIB)
        try:
            changes.append(
                original(
                    member, raw, old_id, authorization, policy, history, now, witness
                )
            )
        except Rejected as err:
            issues[str(err)] += 1
        except (ValueError, RecursionError, OverflowError, OSError):
            issues["unrepresentable"] += 1
    report = dict(
        status="DEFER",
        selected=len(selected),
        checked=len(changes),
        issues=issues,
        history_gaps=audit["gaps"],
        witnessed_absences=len(witness.absent) if covered else 0,
        activation="BLOCK",
        written=0,
    )
    if issues:
        return None, report
    check(len(changes) == len(selected) and policy.stamp == binding.stamp, "selection")
    plan = digest(
        [
            records.VERSION,
            str(home.resolve()),
            checksum,
            approval_digest,
            *([origin_digest] if witness else []),
            audit["sha256"],
            [digest(asdict(c)) for c in changes],
        ]
    )
    batch = Batch(home, scope, plan, policy.stamp, tuple(changes))
    prior = records.read(home, scope)
    if (
        prior
        and (prior.ticket != batch.ticket or prior.state not in ("pending", "ready"))
        or (not prior and (folder.exists() or folder.is_symlink()))
    ):
        issues["occupied"] += 1
        return None, report
    try:
        row, size = batch.predict(prior.known if prior else now)
    except Rejected as err:
        if err.args not in (("journal_capacity",), ("rollback_capacity",)):
            raise
        issues[err.args[0]] += 1
        return None, report
    if prior:
        check(row == replace(prior, state="pending"), "receipt")
        phase = status(home, scope, batch.ticket)["phase"]
        if phase not in ("ready", "pending_write", "pending_import_receipt"):
            issues[phase] += 1
            return None, report
    check(load_policy(home, require_issued=True).stamp == batch.stamp, "access")
    return batch, dict(
        report, status="PLANNED", ticket=row.ticket, scope=scope, bytes_estimate=size
    )


def run(args):
    """功能名：分派迁移动作。适用条件：持有人本机命令行。
    子功能：写入、恢复和复验都要求重算预演，核对现状、交接和回退不要求旧库在线。
    不适用条件：接收模型生成的目录、身份或授权。
    """
    if args.mode == "status":
        return status(args.home, args.scope, args.ticket)
    if args.mode == "handoff":
        return handoff(
            args.home,
            args.scope,
            args.ticket,
            args.head,
            start=args.start,
            limit=args.limit,
        )
    if args.mode == "rollback":
        return rollback(args.home, args.scope, args.ticket)
    batch, report = prepare(
        args.root,
        args.manifest,
        args.digest,
        args.home,
        args.approval,
        args.approval_digest,
        origin=args.origin,
        origin_digest=args.origin_digest,
    )
    if args.mode in ("plan", "dry-run") or batch is None:
        return report
    return transfer(batch, args.mode, args.ticket)


def main(argv=None):
    """功能名：输出迁移状态。适用条件：单人本机独立目录。
    子功能：只返回固定类别、数量和摘要，暂缓或异常以非零退出。
    不适用条件：向外披露资料、改宿主配置或启动真实生产切换。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="mode", required=True)
    for mode in (
        "plan",
        "dry-run",
        "apply",
        "resume",
        "verify",
        "status",
        "handoff",
        "rollback",
    ):
        part = actions.add_parser(mode)
        part.add_argument("--home", required=True, type=Path)
        if mode not in ("plan", "dry-run"):
            part.add_argument("--ticket", required=True)
        if mode in ("status", "handoff", "rollback"):
            part.add_argument("--scope", required=True)
            if mode == "handoff":
                part.add_argument("--head", required=True)
                part.add_argument("--start", type=int, default=1)
                part.add_argument("--limit", type=int, default=64)
        else:
            for name in ("root", "manifest", "approval"):
                part.add_argument("--" + name, type=Path, required=True)
            part.add_argument("--digest", required=True)
            part.add_argument("--approval-digest", required=True)
            part.add_argument("--origin", type=Path)
            part.add_argument("--origin-digest")
    args = parser.parse_args(argv)
    try:
        result = run(args)
        print(canonical(result))
        return 2 if result["status"] == "DEFER" else 0
    except (
        ValueError,
        OSError,
        RuntimeError,
        TypeError,
        OverflowError,
        RecursionError,
        MemoryError,
    ):
        # 只读命令报告本次写入数，不替过去未决的写入作结论。
        attempted_write = args.mode in ("apply", "resume", "rollback")
        print(
            canonical(
                dict(
                    status="BLOCK",
                    activation="BLOCK",
                    written="UNKNOWN" if attempted_write else 0,
                )
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
