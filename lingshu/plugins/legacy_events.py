"""旧历史的只读归类和撤回判定。引用原来的行和字节，永不从日志指示的路径读取文件。"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

from ..kernel.model import check, short
from ..kernel.ledger import digest
from .graph_format import finite_number

GROUPS = {
    "audit": (
        "op",
        "id",
        "t",
        {
            "add": "addition",
            "audit_rotate": "rotation",
            "forget": "withdrawal",
            "withdraw": "withdrawal",
            "delete": "withdrawal",
            "revoke": "withdrawal",
            "restore": "restore_review",
            "branch_fork": "branch",
            "branch_rewrite": "change",
            "branch_merge": "change",
            "branch_discard": "change",
            "propose_dedup": "review",
            "propose": "review",
            "review_decide": "review",
            "review_cascade": "review",
            "review_record_failed": "review",
            "session_note": "annotation",
            "reviewer_evidence_error": "review",
            "reviewer_claims_rejected": "review",
            "task_open": "annotation",
        },
    ),
    "deletion": (None, "id", "t", {"deletion": "withdrawal"}),
    "preimage_log": (
        "action",
        "node_id",
        "t",
        {
            "preimage": "image",
            "snapshot": "image",
            "rollback": "change",
            "override_forget": "withdrawal_review",
            "override_write": "change",
            "override_move": "change",
            "override_forget_denied": "denial",
            "override_write_denied": "denial",
            "override_move_denied": "denial",
        },
    ),
    "crypto": (
        "op",
        "node_id",
        "ts",
        {
            "crypto_rotate": "rotation",
            "seal": "sealed",
            "seal_denied": "denial",
            "read_locked": "locked",
            "read_denied": "denial",
            "read_foreign": "denial",
            "open_failed": "open_review",
        },
    ),
    "backfill": (
        "action",
        "node",
        "ts",
        {
            k: "change"
            for k in (
                "backfill",
                "backfill_rollback",
                "cap",
                "cap_rollback",
                "exempt",
                "exempt_skip",
                "exempt_rollback",
                "condition_fix",
                "condition_pending",
                "fix_conditions_rollback",
            )
        },
    ),
}
MAX_REFS = 65536
MAX_NODES = 500_000


@dataclass(frozen=True, repr=False)
class Location:
    """只在独立核对进程中交付原始位置。行号从一开始。"""

    path: str
    file_sha256: str
    line: int
    line_sha256: str
    action: str
    effect: str
    time: float | int
    image: str | None


@dataclass(repr=False)
class Trace:
    """跨批次汇合的最小状态。多条原件或互相矛盾的动作不强行择一。"""

    flags: set[str] = field(default_factory=set)
    additions: int = 0
    payload: str | None = None
    first: int | float | None = None
    last: int | float | None = None

    def observe(self, effect, row, when):
        """功能名：合并同号操作。适用条件：事件来源已定位。
        子功能：保留撤回、同号多写和载荷差异，时间倒序不覆盖旧状态。
        不适用条件：凭恢复重授权限或认定重复写入一定是错误。
        """
        self.flags.add(effect)
        self.first = when if self.first is None else min(when, self.first)
        self.last = when if self.last is None else max(when, self.last)
        if effect == "addition":
            mark = row.get("payload_hash")
            if not short(mark, 128):
                self.flags.add("missing_payload")
                mark = None
            if self.additions and mark != self.payload:
                self.flags.add("payload_conflict")
            self.additions += 1
            self.payload = mark

    def disposition(self):
        """功能名：决定旧历史处置。适用条件：已覆盖全部获准日志。
        子功能：撤回优先，恢复待验，歧义和无依据单列。不适用条件：裁定当前可以写入。
        """
        if "withdrawal" in self.flags:
            return (
                "withdrawn_with_restore"
                if "restore_review" in self.flags
                else "withdrawn"
            )
        if self.flags & {"restore_review", "withdrawal_review"}:
            return "withdrawal_review"
        if "unknown" in self.flags:
            return "unknown"
        if self.flags & {"sealed", "locked", "open_review"}:
            return "sealed_review"
        if "payload_conflict" in self.flags:
            return "payload_conflict"
        if (
            self.flags & {"image", "change", "branch", "review", "denial"}
            or self.additions > 1
        ):
            return "version_review"
        if self.additions != 1 or "missing_payload" in self.flags:
            return "missing_add"
        return "check_payload"


class History:
    """原始资料留在冻结源。只为指定的小批目标收集逐行位置。"""

    def __init__(self, selected=()):
        """功能名：设置来源跟踪范围。适用条件：单一冻结副本、一个旧域。
        子功能：全部事件参与状态计算，仅圈定目标保留逐行引用。不适用条件：跨域合并同号节点。
        """
        self.selected = frozenset(selected)
        check(
            len(self.selected) <= 4096 and all(short(v, 256) for v in self.selected),
            "selection",
        )
        self.refs = defaultdict(list)
        self.attribution = {}
        self.writers = {}
        self.linked_adds = set()
        self.initial_chain = True
        self.last_sig = "hmac1.genesis"
        self.kept = 0
        self.nodes = {}
        self.evolution = None
        self.images = {}
        self.image_claims = defaultdict(set)
        self.actions = defaultdict(Counter)
        self.gaps = Counter()
        self.flags = Counter()

    def event(self, group, row, member, line, digest_line):
        """功能名：读取一行已定位事件。适用条件：固定旧事件族。
        子功能：核对时间、旧号、动作与前像引用，未知动作保留定位并阻断。
        不适用条件：执行事件或根据文本猜测删除是否已取消。
        """
        check(type(row) is dict, "record")
        op_key, id_key, t_key, types = GROUPS[group]
        op = row.get(op_key) if op_key else "deletion"
        ref, when = row.get(id_key), row.get(t_key)
        check(
            short(op, 128) and finite_number(when) and 0 <= when < 7258118400, "event"
        )
        effect = types.get(op, "unknown")
        self.actions[group][op if op in types else "unknown"] += 1
        if effect == "rotation":
            if row.get("pruned"):
                self.flags[group + "_rotation_pruned"] += 1
            return
        check(short(ref, 256), "event_id")
        if effect == "unknown":
            self.gaps["unknown_action"] += 1
        if ref not in self.nodes:
            check(len(self.nodes) < MAX_NODES, "capacity")
            self.nodes[ref] = Trace()
        self.nodes[ref].observe(effect, row, when)
        image = row.get("snapshot") if group == "preimage_log" else None
        if image is not None:
            check(short(image, 1024), "image")
            check(
                image.startswith("_protected_history/" + ref + "/")
                and len(image.split("/")) == 3
                and "\\" not in image,
                "image",
            )
            if image not in self.images or self.images[image] != ref:
                self.gaps["unmatched_image"] += 1
            elif effect == "image":
                self.image_claims[image].add((op, when))
        elif effect == "image":
            self.gaps["missing_image"] += 1
        if ref in self.selected:
            check(self.kept < MAX_REFS, "capacity")
            if effect == "addition":
                fields = (
                    "layer",
                    "actor",
                    "session",
                    "role",
                    "owner",
                    "tenant",
                    "workspace",
                    "sensitivity",
                )
                # 只为选中的增写保留归属摘要。明确退化的签名或未识别参数不进入可转换集合。
                allowed = {
                    "t",
                    "op",
                    "id",
                    "payload_hash",
                    "prev",
                    "sig",
                    "harness",
                    "unit",
                    "clearance",
                    *fields,
                }
                keys = tuple(k for k in fields if k in row)
                if (
                    not row.keys() - allowed
                    and {"layer", "actor", "session"} <= row.keys()
                ):
                    self.attribution[ref] = (keys, digest([row[k] for k in keys]))
                    # 只为圈定原件核对带身份写入器。旧归因摘要不能授予新权限。
                    writer_keys = (
                        "tenant",
                        "actor",
                        "session",
                        "harness",
                        "unit",
                        "clearance",
                    )
                    if all(k in row for k in writer_keys if k != "unit") and (
                        "unit" not in row or short(row["unit"], 256)
                    ):
                        self.writers[ref] = digest([row.get(k) for k in writer_keys])
                    if short(row.get("sig"), 512) and short(row.get("prev"), 512):
                        self.linked_adds.add(ref)
                        self.initial_chain &= (
                            row["prev"] == self.last_sig and row["sig"] != self.last_sig
                        )
                        self.last_sig = row["sig"]
            self.refs[ref].append(
                Location(
                    member.name,
                    member.sha256,
                    line,
                    digest_line(),
                    op,
                    effect,
                    when,
                    image,
                )
            )
            self.kept += 1

    def finish(self):
        """功能名：汇总跨分片核对。适用条件：所有选定文件成功读完。
        子功能：分列前像欠缺或歧义、动作及旧号处置。不适用条件：证明日志曾完整写入。
        """
        gaps = self.gaps.copy()
        for path in self.images:
            claims = self.image_claims.get(path, ())
            if len(claims) != 1:
                gaps["ambiguous_image" if claims else "orphan_image"] += 1
        return {
            "actions": dict(self.actions),
            "gaps": gaps,
            "observations": self.flags,
            "ids": len(self.nodes),
            "images": len(self.images),
            "states": Counter(node.disposition() for node in self.nodes.values()),
            "effects": Counter(
                label for node in self.nodes.values() for label in node.flags
            ),
        }
