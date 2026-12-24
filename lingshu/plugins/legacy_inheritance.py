"""本机持有人对旧保护和旧会话缺项的两项独立决定。只在明确的本人范围内生效。"""

from __future__ import annotations

from ..kernel.model import short
from .legacy_authority import OLD, session_status
from .legacy_fields import protection

EXTENDED = "managed-consent/4"
PLACEHOLDERS = ("*", "unattributed", "unassigned", "unknown", "null")
MISSING = {"missing", "null", "unassigned", "unattributed"}
PROTECTED = {"retained", "immutable", "score"}


def declared(value):
    """功能名：识别具体身份。适用条件：旧头部和持有人决定。
    子功能：排除空值、占位、通配符和首尾空白。不适用条件：从别名猜测持有人。
    """
    return (
        short(value, 256)
        and value.strip() == value
        and value.casefold() not in PLACEHOLDERS
    )


def retention(fm: dict) -> str | None:
    """功能名：区分旧保护的实际含义。适用条件：已按已知旧规则核对原件或审计行。
    子功能：保留显式、按分和不可覆盖三类区别，拒绝身份层及互相掩盖的异常声明。
    不适用条件：凭分数解除保护、补造来源或将模型自评分当独立确认。
    """
    state = protection(fm)
    if state in ("clear", "undeclared"):
        return "ordinary"
    if state not in ("explicit", "score") or any(
        type(fm.get(k, False)) is not bool
        for k in ("protected", "immutable", "self_state")
    ):
        return None
    importance = fm.get("importance", 0)
    if (
        type(importance) not in (float, int)
        or not 0 <= importance <= 1
        or fm.get("importance_source")
        not in (None, "heuristic", "hint", "recalc", "recalc_rollback")
        or (
            state == "score"
            and fm.get("importance_source") == "hint"
            and not declared(fm.get("importance_confirmed_by"))
        )
    ):
        return None
    if fm.get("immutable"):
        return "immutable"
    return "retained" if fm.get("protected") else "score"


def names_match(fm: dict, *, allow_missing: bool) -> bool:
    """功能名：限定批量裁决的原身份形状。适用条件：旧域、执行人、所有人和工作区均未声明。
    子功能：可单列无会话和两类历史占位，排除项目、另一会话、通配及坏值。
    不适用条件：替代旧记录已有的主体或断定本次使用者就是旧作者。
    """
    state = session_status(fm)
    session = fm.get("session") if state == "declared" else None
    return (
        (
            (state == "declared" and declared(session))
            or (allow_missing and state in MISSING)
        )
        and all(fm.get(k) is None for k in OLD if k != "session")
        and fm.get("project") is None
        and fm.get("dsh_session_uuid") in (None, session)
    )


def safeguards(
    fm: dict,
    audit_placeholder: bool,
    *,
    protection_ref: str | None,
    missing_session_ref: str | None,
) -> dict | None:
    """功能名：按一件旧件计算实际需要的决定。适用条件：持有人另行提供保护承接或缺失归属依据。
    子功能：分别绑定旧会话状态、增写占位与原保护口径，组合项需两项依据，普通组不借用任何例外。
    不适用条件：用一项批准代替另一项，或处理敏感、撤回、归属冲突等其他限制。
    """
    mode = retention(fm)
    state = session_status(fm)
    missing = state in MISSING or audit_placeholder
    if not mode or not names_match(fm, allow_missing=bool(missing_session_ref)):
        return None
    if (missing and not missing_session_ref) or (
        mode in PROTECTED and not protection_ref
    ):
        return None
    return dict(
        retention=mode,
        session=state,
        audit_placeholder=audit_placeholder,
        protection_ref=protection_ref if mode in PROTECTED else None,
        missing_session_ref=missing_session_ref if missing else None,
    )
