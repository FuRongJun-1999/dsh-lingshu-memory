"""与旧副本分开保管的归属核对记录。不得用它重写源表头或掩盖历史断档。"""

from dataclasses import dataclass

from ..kernel.ledger import digest
from ..kernel.model import check, short
from .legacy_fields import ACTIVE, category
from .legacy_authority import OLD, SHA

SOURCES = frozenset(
    (
        "bc324df921cba3ebb72cc0852e3742dc633c81f2",
        "ce0882ce1963717220749c5a26a3d626bc9e79b3",
    )
)
OPTIONAL = frozenset(("deletion", "preimage_log", "backfill", "crypto"))
ABSENT = frozenset(OLD) - {"session"}


@dataclass(frozen=True, repr=False)
class Writer:
    """带身份写入器的外部核对单。保留旧归因的摘要，不复制凭据或继承旧角色。"""

    harness: str
    unit: str | None
    clearance: str
    key_file_sha256: str

    @classmethod
    def read(cls, data):
        """功能名：核对来源见证的写入端。适用条件：持有人确认旧首次建库。
        子功能：固定承载端、可选分工、旧读取级别和独立保管的密钥文件摘要。
        不适用条件：加载密钥、从文字推断身份或按旧读取级别签发新权限。
        """
        check(
            type(data) is dict
            and set(data) == {"harness", "unit", "clearance", "key_file_sha256"}
            and short(data["harness"], 256)
            and (data["unit"] is None or short(data["unit"], 256))
            and data["clearance"] in ("public", "internal", "private")
            and type(data["key_file_sha256"]) is str
            and SHA.fullmatch(data["key_file_sha256"]),
            "writer_witness",
        )
        return cls(**data)

    def confirm(self, fm, binding, recorded):
        """功能名：核对首笔写入归属。适用条件：单次增写且来源行已定位。
        子功能：逐项比对头部、审批、承载端声明及旧审计，空值与缺项分别处理。
        不适用条件：将最后写入人等同于所有人、替换旧会话或给未归属记录补名。
        """
        tenant, actor, _, session, _ = binding.old
        check(
            fm.get("writer") == actor
            and fm.get("harness") == self.harness
            and (self.clearance != "public" or fm.get("sensitivity") == "public")
            and recorded
            == digest(
                [tenant, actor, session, self.harness, self.unit, self.clearance]
            ),
            "writer_mismatch",
        )


@dataclass(frozen=True, repr=False)
class Origin:
    """外部持有人逐件核对的归属，必须与源增写行互相符合。"""

    rows: dict
    absent: frozenset
    writer: Writer | None = None

    @classmethod
    def read(cls, data, approval, approval_digest):
        """功能名：读取另行核准的旧账户对照。适用条件：持有人已核验源和旧签名。
        子功能：按审批、清单、源版本、原件和增写行五份摘要锁定核对范围。
        不适用条件：在本机推断用户身份、验证旧签名或接受不明来源的未创建声明。
        """
        check(type(data) is dict, "origin")
        secured = data.get("format") == "legacy-origin/2"
        check(
            set(data)
            == {
                "format",
                "source",
                "manifest",
                "approval",
                "items",
                "never_created",
                "audit_check",
            }
            | ({"writer"} if secured else set()),
            "origin",
        )
        check(
            data["format"] in ("legacy-origin/1", "legacy-origin/2")
            and type(data["source"]) is str
            and data["source"] in SOURCES
            and data["manifest"] == approval.manifest
            and data["approval"] == approval_digest
            and data["audit_check"] == "holder_verified",
            "origin",
        )
        absent = data["never_created"]
        check(
            type(absent) is list
            and all(type(k) is str and k in OPTIONAL for k in absent)
            and len(set(absent)) == len(absent),
            "origin",
        )
        rows = {}
        check(
            type(data["items"]) is list and len(data["items"]) == len(approval.items),
            "origin",
        )
        for item in data["items"]:
            check(
                type(item) is dict
                and set(item) == {"sha256", "add_line_sha256", "missing"}
                and all(
                    type(item[k]) is str and SHA.fullmatch(item[k])
                    for k in ("sha256", "add_line_sha256")
                ),
                "origin",
            )
            names = item["missing"]
            check(
                type(names) is list
                and all(type(k) is str and k in ABSENT for k in names)
                and len(names) == len(set(names)),
                "origin",
            )
            rows[item["sha256"]] = (item["add_line_sha256"], frozenset(names))
        check(set(rows) == {mark for _, mark in approval.items}, "origin")
        writer = None
        if secured:
            # 仅接收旧原生写入器首次建库的严格子集。不能用空文件补齐历史。
            check(set(absent) == OPTIONAL, "origin")
            writer = Writer.read(data["writer"])
        return cls(rows, frozenset(absent), writer)

    def overlay(self, member, fm, old_id, approval, history):
        """功能名：仅补齐获准的缺键。适用条件：精确定位了同一行和原件。
        子功能：核对掩码，保留所有在场值，后续仍须匹配审计执行者、会话和角色。
        不适用条件：覆盖空值或冲突、替换旧会话、补写保护位、解除密级。
        """
        line, missing = self.rows[member.sha256]
        refs = history.refs[old_id]
        check(
            len(refs) == 1
            and refs[0].action == "add"
            and refs[0].line_sha256 == line
            and old_id in history.linked_adds,
            "origin_line",
        )
        check(set(OLD) - fm.keys() == missing, "origin_fields")
        if self.writer:
            self.writer.confirm(fm, approval.binding, history.writers.get(old_id))
        return fm | {k: v for k, v in zip(OLD, approval.binding.old) if k in missing}

    def covered(self, files, history, audit, selected):
        """功能名：区分从未创建与已有后丢失。适用条件：外部持有人独立见证的首次建库。
        子功能：仅接受全部原件逐件在场、审计只有增写、没有历史副本和其他业务资料的小库。
        不适用条件：推定旧库没有发生删除、跳过坏行、轮转、裁剪或缺失主审计。
        """
        if not self.absent:
            return False
        expected = {kind + "_missing_current": 1 for kind in self.absent}
        if (
            audit["gaps"] != expected
            or audit["effects"] != {"addition": len(selected)}
            or audit["actions"]["audit"] != {"add": len(selected)}
        ):
            return False
        if (
            history.nodes.keys() != selected.keys()
            or history.linked_adds != selected.keys()
        ):
            return False
        # 只比对相邻指针。旧端验签由持有人独立完成，这里的检查不冒充验签。
        if not history.initial_chain:
            return False
        live = 0
        pending = {"_keys.json", "_keys.json.lock"} if self.writer else set()
        for member in files:
            name = member.name
            label = category(name)
            if self.writer and name in pending:
                # 文件已逐字节对照清单。只查外部见证和空锁，始终不解析内容。
                if name == "_keys.json":
                    if not member.size or member.sha256 != self.writer.key_file_sha256:
                        return False
                elif member.size:
                    return False
                pending.remove(name)
                continue
            if label in ACTIVE:
                live += 1
                continue
            if name == "_audit.jsonl":
                continue
            if label in OPTIONAL and member.size == 0:
                continue
            if name in {"_index.json", "_index.json.lock", "_audit.jsonl.lock"}:
                continue
            if (name.startswith("_index_log/") and name.endswith(".log")) or (
                name.startswith("_node_locks/")
                and name.endswith(".lock")
                and member.size == 0
            ):
                continue
            return False
        return not pending and live == len(selected)
