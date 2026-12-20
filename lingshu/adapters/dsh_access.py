"""DSH 试接的当前授权表。只从受信账户目录读取，不能用旧档案代替。"""

import hashlib
from dataclasses import dataclass

from ..kernel.ledger import loads
from ..kernel.model import check, key
from .durability import check_directory, check_local_file


@dataclass(frozen=True)
class Access:
    revision: int
    stamp: str
    scopes: tuple[str, ...]
    withdrawn: dict[str, frozenset[str]]


def _keys(items):
    """功能名：核对名单。适用条件：宿主明确列出成员。子功能：拒绝重复和空标识。不适用条件：不根据同名推断关联。"""
    check(
        type(items) is list and all(map(key, items)) and len(set(items)) == len(items),
        "access",
    )
    return frozenset(items)


def current(home, account, subject, session):
    """功能名：按当前身份解析一次读取资格。
    适用条件：每账户独立根目录，宿主已核实主体与本次会话。
    子功能：逐项检查映射、名单与撤回表，固定本次授权版本。
    不适用条件：不接收模型提供的身份，不认证凭据，不从试迁仓推断授权。
    """
    check(all(map(key, (account, subject, session))), "binding")
    check_directory(home)
    path = home / "read-access.json"
    check_local_file(path)
    with path.open("rb") as f:
        raw = f.read(65537)
    check(len(raw) <= 65536, "access")
    table = loads(raw)
    check(
        type(table) is dict
        and set(table)
        == {
            "account",
            "revision",
            "status",
            "sessions",
            "public",
            "identities",
            "projects",
            "shares",
            "withdrawn",
        },
        "access",
    )
    sessions = table["sessions"]
    check(
        table["account"] == account
        and table["status"] == "current"
        and type(table["revision"]) is int
        and table["revision"] > 0
        and type(table["public"]) is bool
        and type(sessions) is dict
        and all(key(k) and key(v) for k, v in sessions.items())
        and sessions.get(session) == subject,
        "access",
    )
    scopes = ["public"] if table["public"] else []
    if subject in _keys(table["identities"]):
        scopes.append("self:" + subject)
    for group, kind in (("projects", "project"), ("shares", "shared")):
        check(type(table[group]) is dict, "access")
        for name, members in table[group].items():
            ids = _keys(members)
            check(key(name) and ids <= sessions.keys(), "access")
            if session in ids:
                scopes.append(kind + ":" + name)
    check(len(scopes) <= 8 and type(table["withdrawn"]) is dict, "access")
    denied = {}
    for scope, ids in table["withdrawn"].items():
        kind, _, name = scope.partition(":")
        check(
            scope == "public"
            or (kind in ("session", "shared", "project", "self") and key(name)),
            "access",
        )
        denied[scope] = _keys(ids)
    return Access(
        table["revision"], hashlib.sha256(raw).hexdigest(), tuple(scopes), denied
    )
