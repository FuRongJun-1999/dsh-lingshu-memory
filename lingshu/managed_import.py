"""从静止清单重建逐件受管计划。仅输出计数、摘要和固定状态，交付与审阅分开。"""

from __future__ import annotations

import argparse
import hashlib
from collections import Counter, defaultdict
from pathlib import Path

from .adapters import frozen, managed_batches
from .adapters.issued_access import load_policy
from .adapters.records import Records
from .history_scan import scan
from .kernel.ledger import digest, loads
from .kernel.model import Rejected, check, short
from .plugins.legacy_authority import OLD, record_id
from .plugins.legacy_events import GROUPS
from .plugins.legacy_fields import ACTIVE, IDENTITY, category, protection
from .plugins.legacy_graph import Network, shape
from .plugins.legacy_retained import RETAINED, header_of, identifier, sidecar
from .plugins.managed_source import (
    Consent,
    barrier,
    content,
    declared,
    readable_title,
    restriction,
)

HOLD_FLAGS = {
    "withdrawal",
    "withdrawal_review",
    "restore_review",
    "sealed",
    "locked",
    "open_review",
    "unknown",
}
LIMIT = 4 * frozen.CHUNK


class Events:
    """只留选中原件的历史坐标。批外归属仅在本次核对时使用摘要。"""

    def __init__(self, selected):
        """功能名：建立选件坐标表。适用条件：清单内唯一旧号。
        子功能：分开跟踪增写会话缺失、批内外冲突和选件事件。不适用条件：交付日志正文。
        """
        self.selected = selected
        self.refs = defaultdict(list)
        self.audit_only = defaultdict(dict)
        self.conflicts = set()
        self.session_missing = set()
        self.incomplete = set()
        self.restricted = set()
        self.count = 0

    def _attribution(self, ref: str, row: dict, *, addition: bool) -> None:
        """功能名：逐项核对历史归属。适用条件：能定位旧号的非轮换记录。
        子功能：旧增写的专用会话占位单列，保管缺项仅存摘要，两个相异声明必须暂缓。
        不适用条件：从占位推定会话、据单条审计授予归属或读取权。
        """
        selected = self.selected.get(ref)
        for key in OLD:
            value = row.get(key)
            if value is None:
                continue
            if (
                addition
                and key == "session"
                and value in ("unattributed", "unassigned")
            ):
                self.session_missing.add(ref)
                continue
            if selected is not None:
                old = selected["old"][key]
                if value == old:
                    continue
                if old is not None or "custody" not in selected:
                    self.conflicts.add(ref)
                    continue
            if not declared(value):
                self.conflicts.add(ref)
                continue
            mark = digest(value)
            if self.audit_only[ref].setdefault(key, mark) != mark:
                self.conflicts.add(ref)

    def compare_unselected(self, ref: str, header: dict) -> None:
        """功能名：复核未选入的上游原件。适用条件：可解析的旧头部。
        子功能：只比较有明确声明的字段，保留冲突编号供依赖检查，随即丢弃批外声明摘要。
        不适用条件：缺失的旧身份不能用操作员补齐。
        """
        if ref not in self.selected:
            for key, mark in self.audit_only.pop(ref, {}).items():
                if declared(header.get(key)) and digest(header[key]) != mark:
                    self.conflicts.add(ref)

    def record(self, group, row, member, line, sha):
        """功能名：定位历史原行。适用条件：扫描器已检查一行。
        子功能：逐行核对限制与归属，区分旧增写和其他动作，忽略无原件的轮换记录。
        不适用条件：采信旧验证标签或自动读取前像。
        """
        op, id_key, time, actions = GROUPS[group]
        if sha is None:
            if short(row.get(id_key), 256):
                self.incomplete.add(row[id_key])
            return
        action = row[op] if op else "deletion"
        if actions.get(action) == "rotation":
            return
        ref = row[id_key]
        if restriction(row, audit=True):
            self.restricted.add(ref)
        self._attribution(ref, row, addition=group == "audit" and action == "add")
        if ref not in self.selected:
            return
        self.count += 1
        check(self.count <= 500_000 and len(self.refs[ref]) < 4096, "capacity")
        self.refs[ref].append(
            dict(
                file=member.sha256,
                location=digest(member.name),
                line=line,
                sha256=sha,
                group=group,
                action=action,
                at=row[time],
                image=digest(row["snapshot"])
                if group == "preimage_log" and row.get("snapshot")
                else None,
            )
        )


def _candidate(layer, member, fm, raw, graph):
    """功能名：核对一件旧资料。适用条件：目录被列为当前层。
    子功能：先登记依赖再判可读上限，未识别字段留在原件。不适用条件：因读不到审计即声称历史清白。
    """
    if not fm or not identifier(fm):
        return "unidentified"
    try:
        item = shape(layer, fm)
        if "missing_id" in item.flags:
            return "unidentified"
        graph.add(fm["id"], item)
        if member.size > LIMIT:
            return "capacity"
        return barrier(layer, fm, content(raw))
    except Rejected as e:
        if e.args == ("capacity",):
            raise
        return "unparsable"
    except (ValueError, OverflowError, RecursionError):
        return "unparsable"


def examine(files, consent=None):
    """功能名：复核全清单并计算候选上限。适用条件：冻结副本和已核清单。
    子功能：逐文件核字节，汇合批内外同号、撤回、身份、依赖及审计异常，单列会话占位计数。
    不适用条件：从汇总数字推断已经获得任何人的读取权限。
    """
    selected = consent.items if consent else {}
    events = Events(selected)
    history, audit = scan(files, on_event=events.record)
    graph = Network()
    blocked = {k for k, t in history.nodes.items() if t.flags & HOLD_FLAGS}
    retained = set()
    uncertain_copies = 0
    units = []
    statuses = Counter()
    layers = Counter()
    for member in files:
        layer = category(member.name)
        layers[layer] += 1
        relevant = layer in (*ACTIVE, *IDENTITY, *RETAINED)
        raw = frozen.checked(member, LIMIT if relevant else frozen.CHUNK)
        if not relevant:
            ref, unknown = sidecar(member.name, raw)
            if ref is not None:
                retained.add(ref)
            elif unknown:
                uncertain_copies += 1
            continue
        fm = header_of(raw)
        ref = identifier(fm)
        if layer not in ACTIVE:
            if ref and layer in (
                *IDENTITY,
                "self_backup",
                "trash",
                "_protected_history",
                "rejected",
                "unresolved",
            ):
                retained.add(ref)
            continue
        issue = _candidate(layer, member, fm, raw, graph)
        if not ref:
            statuses[issue] += 1
            continue
        events.compare_unselected(ref, fm)
        if issue:
            blocked.add(ref)
        missing = tuple(k for k in OLD if not declared(fm.get(k)))
        units.append((ref, member, issue, missing, protection(fm) == "undeclared"))
    # 清掉没有对应当前原件的批外历史摘要，后续只需保存选件的单方声明。
    events.audit_only = {k: v for k, v in events.audit_only.items() if k in selected}
    # 只有本单中另有当前资格依据、且仅准本会话保管的原件可解除这一项暂缓。
    awaiting_custody = events.session_missing - {
        ref for ref, item in selected.items() if "custody" in item
    }
    blocked.update(
        retained
        | awaiting_custody
        | graph.duplicates
        | events.conflicts
        | events.incomplete
        | events.restricted
    )
    affected = graph.affected(blocked)
    unreadable = any(
        k.endswith(("_invalid_line", "_oversize_line", "_unrecognized"))
        for k in audit["gaps"]
    )
    approved = {}
    conditions = Counter()
    if uncertain_copies:
        conditions["archive_key_unknown"] = uncertain_copies
    rejected = Counter()
    found = set()
    for ref, member, issue, missing, undeclared in units:
        if ref in events.session_missing:
            conditions["audit_session_missing"] += 1
        if ref in graph.duplicates:
            issue = "duplicate"
        elif ref in retained:
            issue = "retained"
        elif ref in events.restricted:
            issue = "audit_restriction"
        elif ref in events.conflicts:
            issue = "audit_identity"
        elif ref in events.incomplete:
            issue = "history_hold"
        elif ref in history.nodes and history.nodes[ref].flags & HOLD_FLAGS:
            issue = "history_hold"
        elif ref in awaiting_custody and not issue:
            issue = "audit_session_missing"
        elif ref in affected and ref not in blocked:
            issue = "dependent_hold"
        if not issue and (unreadable or uncertain_copies):
            conditions["current_eligibility_required"] += 1
        statuses[issue or "requires_consent"] += 1
        if not issue:
            conditions[
                "missing_attribution" if missing else "declared_attribution"
            ] += 1
            conditions.update("missing_" + k for k in missing)
            if undeclared:
                conditions["protection_policy_required"] += 1
            if ref not in history.nodes:
                conditions["no_event"] += 1
            if graph.issues(ref):
                conditions["field_or_relation_review"] += 1
        if ref not in selected or ref in found:
            continue
        found.add(ref)
        if issue:
            rejected[issue] += 1
        elif uncertain_copies and "eligibility" not in selected[ref]:
            rejected["archive_key_unknown"] += 1
        elif unreadable and "eligibility" not in selected[ref]:
            rejected["ambiguous_events"] += 1
        elif selected[ref]["sha256"] != member.sha256:
            rejected["different_file"] += 1
        else:
            approved[ref] = member
    if selected.keys() - found:
        rejected["not_current"] += len(selected.keys() - found)
    check(
        sum(statuses.values()) == sum(layers[k] for k in ACTIVE)
        and sum(rejected.values()) + len(approved) == len(selected),
        "balance",
    )
    report = dict(
        files=len(files),
        bytes=sum(f.size for f in files),
        layers=layers,
        candidates=statuses,
        conditions=conditions,
        selected=len(selected),
        holds=rejected,
        history_gaps=audit["gaps"],
        history=audit["sha256"],
        written=0,
        activation="BLOCK",
        status="INSPECTED",
    )
    return report, approved, events, graph, history


def _consent(root, manifest, checksum, account, approval, approval_digest):
    """功能名：核对账户与审批文件。适用条件：外部批准摘要、签发会话。
    子功能：隔离源、目标、审批与清单，核对来源和读者。不适用条件：在源内建库或签发凭据。
    """
    home = frozen.local(account.home, True)
    root = frozen.local(root, True)
    manifest = frozen.local(manifest)
    approval = frozen.local(approval)
    check(
        not home.is_relative_to(root)
        and not root.is_relative_to(home)
        and not any(
            p.is_relative_to(d) for p in (manifest, approval) for d in (root, home)
        ),
        "paths",
    )
    with approval.open("rb") as f:
        raw = f.read(64 * frozen.CHUNK + 1)
    check(
        len(raw) <= 64 * frozen.CHUNK
        and hashlib.sha256(raw).hexdigest() == approval_digest,
        "approval",
    )
    policy = load_policy(home, require_issued=True)
    return Consent.read(loads(raw), checksum, account.actor, policy), policy


def prepare(
    root, manifest, checksum, account, approval, approval_digest, *, batch_size=256
):
    """功能名：准备一批或多批受管原件。适用条件：持有人批准、已初始化独立账户。
    子功能：保留旧号与审计缺口，按批准格式生成标题并锁定原件、版本及计划。
    不适用条件：公开原件、仅凭统计批准导入或把旧验证结果转成事实。
    """
    grant, policy = _consent(
        root, manifest, checksum, account, approval, approval_digest
    )
    files = frozen.inventory(root, manifest, checksum)
    report, approved, events, graph, history = examine(files, grant)
    choices = []
    actor = account.actor
    scope = grant.scope
    for old_id, member in approved.items():
        raw = frozen.checked(member, LIMIT)
        fm = header_of(raw)
        check(fm and fm["id"] == old_id, "header")
        # 未知旧域的占位独立于新会话、批次和当前保管人，禁止将新账户当作旧域。
        tenant = grant.items[old_id]["old"]["tenant"]
        rid = (
            "u-" + digest(["unknown-domain/1", old_id])
            if tenant is None
            else record_id(tenant, old_id)
        )
        denied = policy.withdrawn.get(scope, ())
        if (
            old_id in denied
            or rid in denied
            or (
                "custody" in grant.items[old_id]
                and any(
                    old_id in disallowed or rid in disallowed
                    for disallowed in policy.withdrawn.values()
                )
            )
        ):
            report["holds"]["withdrawn"] += 1
            continue
        try:
            origin = grant.origin(fm)
        except Rejected as exc:
            report["holds"][exc.args[0]] += 1
            continue
        layer = category(member.name)
        trace = history.nodes.get(old_id)
        flags = set(graph.issues(old_id))
        if not trace:
            flags.add("no_event")
        if report["history_gaps"]:
            flags.add("history_gaps")
        if report["conditions"].get("archive_key_unknown"):
            flags.add("archive_key_unknown")
        if any(
            edge.kind in {"unknown", "opposite", "tension"}
            for _, edge in graph.incoming.get(old_id, ())
        ):
            flags.add("incoming_challenge")
        if events.audit_only.get(old_id):
            origin["audit_only"] = sorted(events.audit_only[old_id])
            flags.add("history_attribution")
        if old_id in events.session_missing:
            flags.add("audit_session_missing")
        if origin["missing"]:
            flags.add(
                "attribution_unknown" if "custody" in origin else "attribution_attested"
            )
        body = content(raw)
        if grant.version == "managed-consent/2":
            title, origin["title_source"] = readable_title(fm, body)
        else:
            # 旧版的标题已写入计划号，恢复与复核必须重现原值。
            title = fm.get("title") or fm.get("function_name")
            title = title if short(title, 96) else "旧库记录"
        evidence = dict(
            title=title,
            start=len(raw) - len(body.encode("utf8")),
            manifest=checksum,
            path=member.name,
            bytes=member.size,
            layer=layer,
            origin=origin,
            classification=fm["sensitivity"],
            protection=protection(fm),
            events=events.refs[old_id],
            history=trace.disposition() if trace else "unknown",
            history_gaps=sorted(report["history_gaps"]),
            issues=sorted(flags),
        )
        identity = dict(
            id=rid,
            account=actor.account,
            scope=scope,
            part="diary" if layer == "contextual" else "library",
            origin="legacy",
            old_id=old_id,
            audience=actor.audience(policy, scope),
            source=member.sha256,
            legacy=evidence,
        )
        choices.append(managed_batches.Source(member, identity))
    check(len(choices) + sum(report["holds"].values()) == report["selected"], "balance")
    actor.check(load_policy(account.home, require_issued=True))
    if report["holds"]:
        return None, dict(report, status="DEFER")
    groups = tuple(
        frozen.batches(
            sorted(choices, key=lambda x: x.member.name), batch_size, 16 * frozen.CHUNK
        )
    )
    plan = managed_batches.Plan.create(
        account, scope, checksum, approval_digest, groups, batch_size
    )
    return plan, dict(report, status="PLANNED", ticket=plan.ticket, batches=len(groups))


def run(args):
    """功能名：选择只读核对或按票执行。适用条件：独立账户和明确命令。
    子功能：写前全量重算，按需在同一次调用中重新打开账户复核落库原件，回退不依赖旧副本。
    不适用条件：以同次落库复核证明外部副本在提交后仍未发生变化。
    """
    cmd = args.command
    if cmd == "inspect":
        return examine(frozen.inventory(args.root, args.manifest, args.sha256))[0]
    account = Records(args.home, args.account, args.subject, args.session)
    if cmd == "rollback":
        return managed_batches.rollback(account, args.ticket)
    plan, report = prepare(
        args.root,
        args.manifest,
        args.sha256,
        account,
        args.approval,
        args.approval_sha256,
        batch_size=args.batch_size,
    )
    if plan is None or cmd == "dry-run":
        return report
    check(args.ticket == plan.ticket, "ticket")
    result = plan.execute(cmd, stop_after=getattr(args, "stop_after", None))
    if cmd in ("apply", "resume") and getattr(args, "verify_stored", False):
        if result["status"] != "READY":
            return dict(result, stored="PENDING")
        try:
            verified = plan.execute("verify")
            check(
                verified["status"] == "MATCHED"
                and verified["ticket"] == result["ticket"]
                and verified["batches"] == result["batches"],
                "mismatch",
            )
        except (OSError, ValueError, OverflowError, KeyError, RuntimeError, TypeError):
            # 提交已经完成。明确报告该事实，禁止将复查失败误报成零写入。
            return dict(result, status="RECHECK", committed="READY", stored="RECHECK")
        return dict(result, stored="MATCHED", later_writes=verified["later_writes"])
    return result


def main(argv=None):
    """功能名：受管迁入命令。适用条件：本地受信任操作员。
    子功能：一次一份范围和持有人决定，区分同次落库核对和独立全量复验。
    不适用条件：网络服务、签发授权和直接接收模型指令。
    """
    import json

    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "dry-run", "apply", "resume", "verify", "rollback"):
        p = sub.add_parser(name)
        if name != "rollback":
            for field in ("root", "manifest"):
                p.add_argument("--" + field, type=Path, required=True)
            p.add_argument("--sha256", required=True)
        if name != "inspect":
            p.add_argument("--home", type=Path, required=True)
            for field in ("account", "subject", "session"):
                p.add_argument("--" + field, required=True)
            if name != "rollback":
                p.add_argument("--approval", type=Path, required=True)
                p.add_argument("--approval-sha256", required=True)
                p.add_argument("--batch-size", type=int, default=256)
            if name != "dry-run":
                p.add_argument("--ticket", required=True)
            if name in ("apply", "resume"):
                p.add_argument("--stop-after", type=int)
                p.add_argument(
                    "--verify-stored",
                    action="store_true",
                    help="整单提交后重新打开账本核对本次计划，不重扫外部副本",
                )
    try:
        result = run(parser.parse_args(argv))
        print(json.dumps(result, ensure_ascii=True, sort_keys=True))
        return int(result["status"] in ("DEFER", "RECHECK")) * 2
    except (OSError, ValueError, OverflowError, KeyError, RuntimeError, TypeError):
        print('{"activation":"BLOCK","status":"RECHECK"}')
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
