"""迁移身份的独立判据。输入来自已认证的本地主机，不由旧节点自授新权限。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..kernel.ledger import digest
from ..kernel.model import check, key, short
from .legacy_fields import ACTIVE, IDENTITY, protection, PROTECTION_SOURCE

OLD = ("tenant", "actor", "owner", "session", "workspace")
SHA = re.compile("[a-f0-9]{64}")


def session_status(fm):
    """功能名：辨认旧版会话标识。适用条件：三层原件的旧表头。
    子功能：分列旧库和宿主的未归属占位、跨会话选择符、缺键、空值、坏值和显式名称。
    不适用条件：从名称推断实际登录者、恢复原会话或签发新身份。
    """
    if fm is None:
        return "unreadable"
    if "session" not in fm:
        return "missing"
    if fm["session"] is None:
        return "null"
    if fm["session"] == "unattributed":
        return "unattributed"
    if fm["session"] == "unassigned":
        return "unassigned"
    if fm["session"] == "*":
        return "wildcard"
    return "declared" if short(fm["session"], 256) else "invalid"


@dataclass(frozen=True, repr=False)
class Binding:
    """一条经外部核对的身份对照。旧会话和新会话不得互相推导。"""

    old: tuple[str, ...]
    account: str
    subject: str
    session: str
    scope: str
    readers: frozenset[str]
    stamp: str
    protection_source: str | None = None

    def __post_init__(self):
        """功能名：核实映射结构。适用条件：已从宿主取得完整身份对照。
        子功能：校验旧五元组、读者上限和授权版本。不适用条件：从显示名推断身份。
        """
        check(
            type(self.old) is tuple
            and len(self.old) == len(OLD)
            and all(short(v, 256) for v in self.old),
            "old_identity",
        )
        check(
            all(map(key, (self.account, self.subject, self.session)))
            and type(self.stamp) is str
            and SHA.fullmatch(self.stamp),
            "identity",
        )
        check(
            type(self.readers) is frozenset
            and self.session in self.readers
            and all(map(key, self.readers)),
            "readers",
        )
        check(type(self.scope) is str, "scope")
        check(self.protection_source in (None, PROTECTION_SOURCE), "protection_policy")
        kind, _, token = self.scope.partition(":")
        check(
            self.scope == "public"
            or (kind in ("self", "shared", "project") and key(token)),
            "scope",
        )

    @classmethod
    def from_data(cls, data):
        """功能名：读取单项身份对照。适用条件：受控的独立审批材料。
        子功能：不接收未知键、重复读者或隐式值。不适用条件：直接反序列化旧凭据。
        """
        check(
            type(data) is dict
            and data.keys() - {"protection_source"}
            == {"old", "account", "subject", "session", "scope", "readers", "stamp"},
            "binding",
        )
        old, readers = data["old"], data["readers"]
        check(type(old) is dict and old.keys() == set(OLD), "old_identity")
        check(
            type(readers) is list
            and all(map(key, readers))
            and len(set(readers)) == len(readers),
            "readers",
        )
        return cls(
            tuple(old[k] for k in OLD),
            data["account"],
            data["subject"],
            data["session"],
            data["scope"],
            frozenset(readers),
            data["stamp"],
            data.get("protection_source"),
        )


def record_id(tenant, old_id):
    """功能名：分配迁移编号。适用条件：已确认旧域和原编号。
    子功能：按二者稳定定位，不因批次或目标更换而换号。不适用条件：据此获得读取资格。
    """
    check(short(tenant, 256) and short(old_id, 256), "legacy_id")
    return "m-" + digest([tenant, old_id])


def review(layer, fm, binding, policy):
    """功能名：核对单件的身份和读取范围。
    适用条件：拿到旧头、独立映射和宿主本次重新加载的策略。
    子功能：按密级、保护和当前名单逐级收窄，阻止因重新加入群组而放大初始范围。
    不适用条件：替代内容、历史、条件、费用等准入判据或授权解密。
    """
    check(type(fm) is dict, "header")
    if fm.get("sensitivity") == "secret":
        return "secret_hold"
    if layer in IDENTITY or fm.get("layer") in IDENTITY:
        return "manual_identity"
    if layer not in ACTIVE or fm.get("layer") != layer:
        return "layer_defer"
    state = protection(fm)
    if state != "clear" and not (
        state == "undeclared"
        and isinstance(binding, Binding)
        and binding.protection_source == PROTECTION_SOURCE
    ):
        return "protection_defer"
    if fm.get("untrusted", False) is not False or fm.get("untrusted_markers"):
        return "untrusted_defer"
    level = fm.get("sensitivity")
    if level not in ("public", "internal", "private"):
        return "classification_defer"
    if not isinstance(binding, Binding) or policy is None or policy.issued is not True:
        return "binding_defer"
    if session_status(fm) != "declared" or tuple(fm.get(k) for k in OLD) != binding.old:
        return "old_identity_defer"
    if (
        policy.stamp != binding.stamp
        or policy.account != binding.account
        or policy.sessions.get(binding.session) != binding.subject
    ):
        return "access_defer"
    scope = binding.scope
    kind = scope.partition(":")[0]
    if (
        level == "private"
        and kind != "self"
        or level == "internal"
        and kind == "public"
    ):
        return "scope_defer"
    if kind == "self" and scope != "self:" + binding.subject:
        return "scope_defer"
    members = policy.audiences.get(scope)
    if members != binding.readers:
        return "readers_defer"
    if kind in ("project", "shared") and policy.ceilings.get(scope) != members:
        return "readers_defer"
    if kind == "self" and any(
        policy.sessions.get(s) != binding.subject for s in members
    ):
        return "readers_defer"
    old_id = fm.get("id")
    if not short(old_id, 256):
        return "id_defer"
    denied = policy.withdrawn.get(scope, ())
    if old_id in denied or record_id(binding.old[0], old_id) in denied:
        return "withdrawn"
    return "access_checked"
