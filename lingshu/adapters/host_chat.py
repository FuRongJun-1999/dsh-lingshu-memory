"""只处理受信本机客户端的调用上下文。禁止从模型工具参数、目录或最近活动猜聊天。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import hmac
import secrets
from hashlib import sha256
import re
from uuid import UUID

from ..kernel.ledger import digest
from ..kernel.model import check
from .identities import Context, chat_code, resolve
from .instance_data import catalog


@dataclass(frozen=True, slots=True)
class HostChat:
    """同一宿主聊天的固定编号和独立复核摘要。上层另按实例隔离。"""

    host: str
    key: str
    anchor: str


def session(meta, expected: str | None = None) -> HostChat | None:
    """功能名：识别本次请求的会话来源。适用条件：本机标准流收到客户端写入的请求元数据。
    子功能：区分 DSH、Codex 和自带线程信息的通用客户端，排除冲突和残缺的标识。
    不适用条件：不把模型参数当成宿主信息，不鉴别本机账户，不保留会话正文或易变窗口编号。
    """
    if meta is None:
        meta = {}
    if not isinstance(meta, dict):
        meta = meta.model_dump(mode="json", by_alias=True, exclude_none=True)
    check(isinstance(meta, dict), "host_chat")
    keys = {"lingshu/session", "threadId", "lingshu/thread"} & meta.keys()
    if not keys and expected is None:
        return None
    check(len(keys) == 1, "host_chat")
    field = next(iter(keys))
    value = meta[field]
    if field == "lingshu/session":
        check(
            expected in (None, "dsh")
            and isinstance(value, dict)
            and set(value) == {"key", "anchor"}
            and all(
                type(item) is str and re.fullmatch("[a-f0-9]{64}", item)
                for item in value.values()
            ),
            "host_chat",
        )
        return HostChat("dsh", value["key"], value["anchor"])
    host = "codex" if field == "threadId" else "mcp"
    check(
        expected in (None, host)
        and type(value) is str
        and re.fullmatch("[A-Za-z0-9][A-Za-z0-9._-]{0,127}", value),
        "host_chat",
    )
    if host == "codex":
        try:
            thread = UUID(value)
        except ValueError:
            check(False, "host_chat")
        check(str(thread) == value and thread.int != 0, "host_chat")
    # Codex 跨窗口恢复以 threadId 为准。windowId、sessionId 可能因重启而变化。
    identifier = sha256(f"{host}/{value}".encode()).hexdigest()
    return HostChat(host, identifier, identifier)


def bound(store, source: HostChat, *, create: bool = True) -> tuple[Context, str, bool] | None:
    """功能名：核对或绑定宿主聊天。适用条件：服务已验证本次调用来源，实例允许使用。
    子功能：将宿主编号摘要、复核摘要和本地随机量与工作身份同一事务提交，只在请求期间导出内部值。
    不适用条件：联想探查不建身份，不能从缺失凭据推定已有工作，不复活已停用身份。
    """
    owner = store.scope.owner
    origin = digest([owner, source.host, source.key])
    anchor = digest([origin, source.anchor])
    with catalog(store, write=create) as db:
        if create:
            db.execute(
                "CREATE TABLE IF NOT EXISTS host_chats (origin TEXT PRIMARY KEY, "
                "anchor TEXT NOT NULL, salt BLOB NOT NULL, sid TEXT UNIQUE NOT NULL, host TEXT NOT NULL)"
            )
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_chats'").fetchone():
            return None
        row = db.execute(
            "SELECT anchor,salt,sid,host FROM host_chats WHERE origin=?", (origin,)
        ).fetchone()
        if row:
            salt = row[1]
            check(salt != b"", "chat_disabled")
            check(row[0] == anchor and row[3] == source.host, "host_chat")
        elif not create:
            return None
        else:
            salt = secrets.token_bytes(32)
        check(type(salt) is bytes and len(salt) == 32, "integrity")
        handle = hmac.digest(
            salt, (owner + source.key + source.anchor).encode(), "sha256"
        ).hex()
        sid = sha256(handle.encode()).hexdigest()
        if row:
            check(row[2] == sid, "integrity")
            check(
                not db.execute(
                    "SELECT 1 FROM conversations WHERE id=?", ("revoked." + sid,)
                ).fetchone(),
                "chat_disabled",
            )
        else:
            job = secrets.token_hex(16)
            label = (
                {"codex": "Codex", "dsh": "DSH", "mcp": "MCP"}[source.host]
                + " · "
                + chat_code(sid)
            )
            db.execute("INSERT INTO jobs VALUES(?,?,?)", (job, label, "host\n" + sid))
            db.execute(
                "INSERT INTO conversations VALUES(?,?,?,?)",
                (sid, job, "host", datetime.now(UTC).isoformat()),
            )
            db.execute(
                "INSERT INTO host_chats VALUES(?,?,?,?,?)",
                (origin, anchor, salt, sid, source.host),
            )
        who = resolve(db, handle)
        check(who.reason == "host", "host_chat")
        return who, handle, not row


def unbound(store, handle):
    """功能名：隔离兼容入口。适用条件：通用客户端仅持有旧式显式值。
    子功能：拒绝拿自动绑定的值切到缺少宿主信息的连接。不适用条件：不为旧值补认聊天。
    """
    if isinstance(handle, str) and re.fullmatch("[0-9a-f]{64}", handle):
        with catalog(store) as db:
            sid = sha256(handle.encode()).hexdigest()
            check(
                not db.execute(
                    "SELECT 1 FROM conversations WHERE id=? AND reason='host'", (sid,)
                ).fetchone(),
                "host_chat",
            )
