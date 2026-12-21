"""仅允许宿主持有人在专用账户目录发布授权版本。两份文件任一单独退版均停止交付。"""

import hashlib
from dataclasses import dataclass, replace
from pathlib import Path

from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key
from .durability import (
    ExclusiveFileLock,
    atomic_write_text,
    check_directory,
    check_local_file,
)

TABLE = "read-access.json"
HEAD = "read-access.head.json"
LOCK = "read-access.lock"
VERSION = "issued-access/1"
LIMIT = 2**20


@dataclass(frozen=True, repr=False)
class Policy:
    """账户授权快照。只在受信宿主进程内使用。"""

    account: str
    revision: int
    stamp: str
    sessions: dict[str, str]
    audiences: dict[str, frozenset[str]]
    withdrawn: dict[str, frozenset[str]]
    issued: bool
    ceilings: dict[str, frozenset[str]]


def scope_directory(home, domain, scope):
    """功能名：定位独立发布库。
    适用条件：宿主指定域、发布根目录和一个已授权范围。
    子功能：区分域、范围类型及对象，目录与任何私有会话分开。
    不适用条件：编号不能证明成员资格，也不从域名推断公开权限。
    """
    check(
        isinstance(home, Path)
        and home.is_absolute()
        and key(domain)
        and type(scope) is str,
        "binding",
    )
    kind, _, subject = scope.partition(":")
    check(
        scope == "public" or (kind in ("shared", "project", "self") and key(subject)),
        "binding",
    )
    digest = hashlib.sha256(f"{domain}:{scope}".encode()).hexdigest()
    return home / ("scope-" + digest)


def _keys(items):
    """功能名：核对一份授权或撤回名单。
    适用条件：宿主在当前授权表中提供编号列表。
    子功能：逐项核对并去重，空表不产生授权。
    不适用条件：凭人名或旧称谓补齐身份。
    """
    check(
        type(items) is list and all(map(key, items)) and len(set(items)) == len(items),
        "access",
    )
    return frozenset(items)


def policy(table, stamp, issued):
    """功能名：按账户解析读者集合。
    适用条件：宿主提供完整的版本化名单。子功能：核对主体、分区和撤回项。
    不适用条件：替代凭据核实、把可见主体当成当前登录者。
    """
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
        key(table["account"])
        and table["status"] == "current"
        and type(table["revision"]) is int
        and 0 < table["revision"] <= 2**53 - 1
        and type(table["public"]) is bool
        and type(sessions) is dict
        and all(key(k) and key(v) for k, v in sessions.items()),
        "access",
    )
    by_subject = {}
    for session, subject in sessions.items():
        by_subject.setdefault(subject, set()).add(session)
    groups = {"public": frozenset(sessions)} if table["public"] else {}
    for name in sorted(_keys(table["identities"])):
        groups["self:" + name] = frozenset(by_subject.get(name, ()))
    for group, kind in (("projects", "project"), ("shares", "shared")):
        check(type(table[group]) is dict, "access")
        for name, members in table[group].items():
            ids = _keys(members)
            check(key(name) and ids <= sessions.keys(), "access")
            groups[kind + ":" + name] = ids
    check(type(table["withdrawn"]) is dict, "access")
    denied = {}
    for scope, ids in table["withdrawn"].items():
        check(type(scope) is str, "access")
        kind, _, name = scope.partition(":")
        check(
            scope == "public"
            or (kind in ("session", "shared", "project", "self") and key(name)),
            "access",
        )
        denied[scope] = _keys(ids)
    return Policy(
        table["account"],
        table["revision"],
        stamp,
        dict(sessions),
        groups,
        denied,
        issued,
        {},
    )


def _read(path, limit):
    """功能名：读取授权文件。适用条件：受管账户目录。
    子功能：限制大小、区分缺失与损坏。不适用条件：隐式恢复上一个版本。
    """
    check_local_file(path)
    try:
        with path.open("rb") as stream:
            raw = stream.read(limit + 1)
    except FileNotFoundError:
        return None
    check(0 < len(raw) <= limit, "access")
    return raw


def _seal(envelope):
    """功能名：核对授权版本结构。适用条件：独立授权记录。
    子功能：将账户、版本、前序和已停会话纳入同一摘要。不适用条件：密码签名或凭据验证。
    """
    check(
        type(envelope) is dict
        and set(envelope) == {"format", "previous", "retired", "table", "ceilings"}
        and envelope["format"] == VERSION,
        "access",
    )
    previous = envelope["previous"]
    retired = _keys(envelope["retired"])
    stamp = digest(envelope)
    resolved = policy(envelope["table"], stamp, True)
    ceilings = envelope["ceilings"]
    check(type(ceilings) is dict, "access")
    for scope, readers in ceilings.items():
        check(
            scope.startswith(("project:", "shared:")) and key(scope.partition(":")[2]),
            "scope",
        )
        check(resolved.audiences.get(scope, frozenset()) <= _keys(readers), "audience")
    check(
        all(
            s in ceilings or not s.startswith(("project:", "shared:"))
            for s in resolved.audiences
        ),
        "audience",
    )
    check(
        (previous is None if resolved.revision == 1 else key(previous))
        and retired.isdisjoint(resolved.sessions),
        "access",
    )
    resolved = replace(resolved, ceilings={k: _keys(v) for k, v in ceilings.items()})
    return resolved, {"format": VERSION, "stamp": stamp, "revision": resolved.revision}


def load_policy(home, *, require_issued=False):
    """功能名：核对持久授权版本。
    适用条件：同一账户的本地专用目录。子功能：读表前后比对版本记录，兼容隔离旧试验。
    不适用条件：两份文件均被外部强制回滚时提供防回退保证。
    """
    check_directory(home)
    head = _read(home / HEAD, LIMIT)
    raw = _read(home / TABLE, 65536)
    check(raw is not None and head == _read(home / HEAD, LIMIT), "access")
    if head is None:
        check(not require_issued, "issued_access_required")
        return policy(loads(raw), hashlib.sha256(raw).hexdigest(), False)
    resolved, seal = _seal(loads(head))
    check(
        canonical(seal).encode() == raw
        and hashlib.sha256(head).hexdigest() == resolved.stamp,
        "stale_access",
    )
    return resolved


def issue(home, table, *, expected):
    """功能名：发布下一版受管授权。
    适用条件：宿主已认证持有人，目录独占，首次 expected 为 None，更新传前版摘要。
    子功能：首次登记固定项目与共享的读者上限，限制会话复用和撤回倒退，中断后按原请求收尾。
    不适用条件：导入旧授权、向模型开放写操作、修改既有非受管配置或保证掉电安全。
    """
    check_directory(home)
    check(type(table) is dict and len(canonical(table).encode()) <= 65536, "access")
    table = loads(canonical(table))
    requested = policy(table, "", True)
    memberships = {}
    for group in requested.audiences.values():
        for sid in group:
            memberships[sid] = memberships.get(sid, 0) + 1
            check(memberships[sid] <= 8, "access")
    with ExclusiveFileLock(home / LOCK):
        raw, previous = _read(home / TABLE, 65536), _read(home / HEAD, LIMIT)
        retired, ceilings = set(), {}
        if previous is None:
            check(
                raw is None and expected is None and requested.revision == 1,
                "initialize",
            )
        else:
            old = loads(previous)
            active, seal = _seal(old)
            check(active.account == requested.account, "account")
            if requested.revision == active.revision:
                check(
                    old["previous"] == expected
                    and canonical(old["table"]) == canonical(table),
                    "replay",
                )
                if raw != canonical(seal).encode():
                    prior = (
                        None
                        if requested.revision == 1
                        else canonical(
                            {
                                "format": VERSION,
                                "stamp": expected,
                                "revision": requested.revision - 1,
                            }
                        ).encode()
                    )
                    check(raw == prior, "stale_access")
                    atomic_write_text(home / TABLE, canonical(seal), durable=False)
                return load_policy(home, require_issued=True)
            check(
                raw == canonical(seal).encode()
                and active.stamp == expected
                and requested.revision == active.revision + 1,
                "stale_access",
            )
            retired.update(old["retired"])
            ceilings.update(old["ceilings"])
            retired.update(active.sessions.keys() - requested.sessions.keys())
            check(
                retired.isdisjoint(requested.sessions)
                and all(
                    requested.sessions[s] == active.sessions[s]
                    for s in active.sessions.keys() & requested.sessions.keys()
                ),
                "session_reuse",
            )
            for scope, ids in active.withdrawn.items():
                check(ids <= requested.withdrawn.get(scope, frozenset()), "withdrawal")
        for scope, members in requested.audiences.items():
            if scope.startswith(("project:", "shared:")):
                ceilings.setdefault(scope, sorted(members))
        new = {
            "format": VERSION,
            "ceilings": ceilings,
            "previous": expected,
            "retired": sorted(retired),
            "table": table,
        }
        _, seal = _seal(new)
        content = canonical(new)
        check(len(content.encode()) <= LIMIT, "access")
        atomic_write_text(home / HEAD, content, durable=False)
        atomic_write_text(home / TABLE, canonical(seal), durable=False)
        return load_policy(home, require_issued=True)
