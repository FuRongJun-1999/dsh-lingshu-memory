"""DSH 受管读取通道。现用资格只从本地持有人控制的账户目录读取。"""

from dataclasses import dataclass

from ..kernel.model import check, key
from .issued_access import load_policy


@dataclass(frozen=True)
class Access:
    revision: int
    stamp: str
    scopes: tuple[str, ...]
    withdrawn: dict[str, frozenset[str]]
    issued: bool = False


def current(home, account, subject, session, *, require_issued=False):
    """功能名：按当前身份解析一次读取资格。
    适用条件：每账户独立根目录，宿主已核实主体与本次会话。
    子功能：无任务标签的独立旧通道拒绝任务会话，按会话收窄范围，迁移绑定须核对持久版本。
    不适用条件：不接收模型提供的身份，不认证凭据，不从试迁仓推断授权。
    """
    check(all(map(key, (account, subject, session))), "binding")
    bound = load_policy(home, require_issued=require_issued)
    check(account == bound.account and bound.sessions.get(session) == subject, "access")
    check(session not in (bound.governance or {}).get("duties", {}), "access")
    scopes = tuple(
        scope for scope, members in bound.audiences.items() if session in members
    )
    check(len(scopes) <= 8, "access")
    return Access(bound.revision, bound.stamp, scopes, bound.withdrawn, bound.issued)
