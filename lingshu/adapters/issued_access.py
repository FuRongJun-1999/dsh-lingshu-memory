"""仅允许宿主持有人在专用账户目录发布授权版本。两份文件任一单独退版均停止交付。"""

import hashlib
import secrets
from dataclasses import dataclass, field, replace
from pathlib import Path

from ..kernel.ledger import canonical, digest, loads
from ..kernel.mandate import continuity, mandate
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
SIDE = "issued-access-side/1"
TOTAL = 32 * LIMIT
RESERVE = 65536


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
    issued_bytes: int = 0
    rights: dict[str, dict[str, frozenset[str]]] = field(default_factory=dict)
    maintainers: frozenset[str] = frozenset()
    governance: dict | None = None
    retired: frozenset[str] = frozenset()

    @property
    def capacity(self):
        """功能名：受管授权容量预警。适用条件：读取或发布后的有效受管版本。
        子功能：按实际字节报告旁文件、预警和紧急停用余量。不适用条件：磁盘剩余空间或发布许可。
        """
        check(self.issued and self.issued_bytes > 0, "issued_access_required")
        return {
            "bytes": self.issued_bytes,
            "maximum": TOTAL,
            "ordinary_remaining": max(0, TOTAL - RESERVE - self.issued_bytes),
            "side_file": self.issued_bytes > LIMIT,
            "notice": (
                "handover"
                if self.issued_bytes * 4 >= 3 * TOTAL
                else "upgrade_readers"
                if 3 * LIMIT <= self.issued_bytes * 4 <= 4 * LIMIT
                else "normal"
            ),
        }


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


def _rights(raw: dict, sessions: dict, groups: dict) -> dict:
    """功能名：约束受管账本的操作权限。适用条件：已核对的读者名单。
    子功能：逐范围校验写入、审阅和迁入者是当前读者的子集，私有会话只能授予本人。
    不适用条件：授予公开写入，或从读取权自动推断其他权限。
    """
    check(type(raw) is dict, "rights")
    out = {}
    for scope, roles in raw.items():
        check(type(scope) is str and scope != "public", "rights")
        readers = groups.get(scope)
        if scope.startswith("session:"):
            session = scope[8:]
            check(session in sessions, "rights")
            readers = {session}
        check(
            readers is not None
            and type(roles) is dict
            and set(roles) <= {"write", "review", "import"},
            "rights",
        )
        grants = {k: _keys(v) for k, v in roles.items()}
        check(all(ids <= readers for ids in grants.values()), "rights")
        out[scope] = grants
    return out


def policy(table, stamp, issued):
    """功能名：按账户解析读者和可选操作权。
    适用条件：宿主提供完整的版本化名单。子功能：核对主体、分区、撤回项、索引维护者和独立授权。
    不适用条件：替代凭据核实、把可见主体当成当前登录者或接受未签发的操作权。
    """
    check(
        type(table) is dict
        and (not set(table) & {"rights", "maintainers", "governance"} or issued is True)
        and set(table) - {"rights", "maintainers", "governance"}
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
    maintainers = _keys(table.get("maintainers", []))
    check(maintainers <= sessions.keys(), "maintenance")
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
    rights = _rights(table.get("rights", {}), sessions, groups)
    return Policy(
        table["account"],
        table["revision"],
        stamp,
        dict(sessions),
        groups,
        denied,
        issued,
        {},
        rights=rights,
        maintainers=maintainers,
        governance=mandate(table, rights),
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
    resolved = replace(resolved, retired=retired, ceilings={k: _keys(v) for k, v in ceilings.items()})
    return resolved, {"format": VERSION, "stamp": stamp, "revision": resolved.revision}


def _side(home, revision):
    """功能名：选择受管旁文件。适用条件：已核为正整数的版号。
    子功能：按奇偶轮换两个固定位置，写入不覆盖在用版本。不适用条件：从外部数据获取路径。
    """
    return home / f"read-access.state.{revision % 2}.json"


def _pointer(revision, stamp, size):
    """功能名：生成紧凑头。适用条件：大于旧内联容量的规范信封。
    子功能：绑定版号、完整字节摘要和长度。不适用条件：单独代替原授权。
    """
    return canonical(
        {"format": SIDE, "revision": revision, "stamp": stamp, "bytes": size}
    )


def _unpack(home, head):
    """功能名：按原摘要还原授权。适用条件：头部已存在。
    子功能：兼容内联原版，旁文件核对长度、规范编码和内容，回执仍绑定完整状态。
    不适用条件：当前版损坏时尝试使用非当前槽。
    """
    source = loads(head)
    check(type(source) is dict, "access")
    raw = head
    if source.get("format") == SIDE:
        revision = source.get("revision")
        check(type(revision) is int and 1 <= revision < 2**53, "access")
        raw = _read(_side(home, revision), TOTAL)
        check(raw is not None and len(raw) > LIMIT, "stale_access")
        source = loads(raw)
    active, seal = _seal(source)
    check(hashlib.sha256(raw).hexdigest() == active.stamp, "stale_access")
    if len(raw) > LIMIT:
        check(
            _pointer(active.revision, active.stamp, len(raw)).encode() == head,
            "stale_access",
        )
    return source, replace(active, issued_bytes=len(raw)), seal


def _publish(home, content, requested, seal, *, preview=False):
    """功能名：保留紧急停用空间并发布新版本。适用条件：已持锁核验前版且单步递增。
    子功能：过大时先写非当前槽，再替换头和回执。旁文件只在预留专用位置轮换。
    不适用条件：越过硬容量、清理撤回、写入共享目录或避免介质故障。
    """
    size = len(content.encode())
    closed = not requested.sessions and not requested.audiences
    check(size <= (TOTAL if closed else TOTAL - RESERVE), "access_capacity")
    if size > LIMIT:
        target = _side(home, requested.revision)
        prior = _read(target, TOTAL)
        if prior is not None:
            stored, _ = _seal(loads(prior))
            check(
                stored.account == requested.account
                and stored.revision <= requested.revision
                and _side(home, stored.revision) == target
                and hashlib.sha256(prior).hexdigest() == stored.stamp,
                "occupied",
            )
        if not preview:
            atomic_write_text(target, content, durable=False)
            content = _pointer(requested.revision, seal["stamp"], size)
    if preview:
        return
    atomic_write_text(home / HEAD, content, durable=False)
    atomic_write_text(home / TABLE, canonical(seal), durable=False)


def capacity(home):
    """功能名：持有人查询容量。适用条件：已发布的受管账户。
    子功能：只返回计数与提示，不交付人员或范围。不适用条件：未签发的隔离试验表。
    """
    return load_policy(home, require_issued=True).capacity


def load_policy(home, *, require_issued=False):
    """功能名：核对持久授权版本。
    适用条件：同一账户的本地专用目录。子功能：读表前后比对版本记录，兼容隔离旧试验。
    不适用条件：两份文件均被外部强制回滚时提供防回退保证。
    """
    check_directory(home)
    head = _read(home / HEAD, LIMIT)
    raw = _read(home / TABLE, 65536)
    check(raw is not None, "access")
    if head is None:
        check(not require_issued, "issued_access_required")
        check(_read(home / HEAD, LIMIT) is None, "stale_access")
        return policy(loads(raw), hashlib.sha256(raw).hexdigest(), False)
    _, resolved, seal = _unpack(home, head)
    check(
        canonical(seal).encode() == raw and head == _read(home / HEAD, LIMIT),
        "stale_access",
    )
    return resolved


def authority(home):
    """功能名：读取持有人编辑底稿。适用条件：本机受信进程需要原表及首批成员上限。
    子功能：核对完整头、旁文件和对应回执，保留撤回清单。不适用条件：直接返回浏览器或发给模型。
    """
    check_directory(home)
    head = _read(home / HEAD, LIMIT)
    check(head is not None, "issued_access_required")
    source, active, seal = _unpack(home, head)
    check(
        _read(home / TABLE, 65536) == canonical(seal).encode()
        and head == _read(home / HEAD, LIMIT),
        "stale_access",
    )
    return source["table"], active


def prove_holder(info, owner_key):
    """功能名：核对登记密钥。适用条件：受信宿主已取得本机持有人文件。
    子功能：只与已登记摘要比较，旧宿主继续遵循原认证契约。不适用条件：认证聊天对象或抵抗整库替换。
    """
    if info is not None:
        check(
            type(owner_key) is bytes
            and len(owner_key) == 32
            and secrets.compare_digest(
                hashlib.sha256(owner_key).hexdigest(), info["fingerprint"]
            ),
            "holder_key",
        )


def _complete(home, raw, seal, expected):
    """功能名：补齐已写头的唯一回执。适用条件：已持锁且重放内容与现有授权完全相同。
    子功能：只接受紧邻前版回执或首次空位。不适用条件：跳版、替换损坏的回执或恢复旧头。
    """
    prior = None
    if seal["revision"] > 1:
        prior = canonical(
            {"format": VERSION, "stamp": expected, "revision": seal["revision"] - 1}
        ).encode()
    check(raw == prior, "stale_access")
    atomic_write_text(home / TABLE, canonical(seal), durable=False)


def finish_receipt(home, account, holder, stamp, owner_key, guard):
    """功能名：按终端保留的完整摘要补发回执。适用条件：授权头发布后到写回执前中断。
    子功能：持锁核对原版、持有人密钥与账本，只完成同一份批准。不适用条件：生成新授权或从残件猜测原案。
    """
    check_directory(home)
    with ExclusiveFileLock(home / LOCK):
        head = _read(home / HEAD, LIMIT)
        check(head is not None, "issued_access_required")
        source, policy, seal = _unpack(home, head)
        check(
            policy.stamp == stamp
            and policy.account == account
            and policy.governance is not None
            and policy.governance["holder"] == holder,
            "confirmation",
        )
        prove_holder(policy.governance, owner_key)
        guard()
        _complete(home, _read(home / TABLE, 65536), seal, source["previous"])
        return load_policy(home, require_issued=True)


def issue(
    home, table, *, expected, owner_key=None, preview=False, guard=None, allow_replay=True
):
    """功能名：发布下一版受管授权。
    适用条件：宿主已认证持有人，目录独占，首次 expected 为 None，更新传前版摘要。
    子功能：持锁复验范围、持有人与版次。授权台只允许新版本，其他宿主可按原请求重放。
    不适用条件：导入旧授权、向模型开放写操作、修改既有非受管配置或保证掉电安全。
    """
    check_directory(home)
    check(
        type(table) is dict and type(preview) is bool and type(allow_replay) is bool,
        "access",
    )
    encoded = canonical(table)
    check(len(encoded.encode()) <= TOTAL, "access_capacity")
    table = loads(encoded)
    check(len(canonical(dict(table, withdrawn={})).encode()) <= 65536, "access")
    requested = policy(table, "", True)
    prove_holder(requested.governance, owner_key)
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
            old, active, seal = _unpack(home, previous)
            check(active.account == requested.account, "account")
            if active.governance is not None:
                continuity(active.governance, requested.governance)
                prove_holder(active.governance, owner_key)
            if allow_replay and requested.revision == active.revision:
                check(
                    not preview
                    and old["previous"] == expected
                    and canonical(old["table"]) == canonical(table),
                    "replay",
                )
                if raw != canonical(seal).encode():
                    _complete(home, raw, seal, expected)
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
        resolved, seal = _seal(new)
        if guard is not None:
            guard()
        content = canonical(new)
        _publish(home, content, requested, seal, preview=preview)
        if preview:
            return replace(resolved, issued_bytes=len(content.encode()))
        return load_policy(home, require_issued=True)
