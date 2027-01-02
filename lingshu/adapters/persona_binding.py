"""已切换的本机助手按原始聊天创建时间核对归属。只保存切换时刻和人格摘要。"""

from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import re
from time import time_ns
from uuid import UUID

from ..kernel.ledger import digest, loads
from ..kernel.model import check
from . import transition
from .durability import check_local_file
from .journal import MAX_BYTES, _marker


def millis():
    """功能名：取主机时间。适用条件：与同台 DSH 和 Codex 创建的聊天比对。
    子功能：采用毫秒精度，边界时间不猜归属。不适用条件：不信任用户在工具参数中填写的时间。
    """
    return time_ns() // 1_000_000


def owner_key(host, owner):
    """功能名：标识同一人格。适用条件：本机受管助手的有效实例。
    子功能：只存宿主和独立所有者的摘要，升级移动后可辨认。不适用条件：不保存凭据、路径、聊天标识或记忆。
    """
    return digest(["persona", host, owner])


def read(path, host):
    """功能名：读取助手切换时刻。适用条件：已逐级排除重定向和非受管位置。
    子功能：检查完整性和时间单调性，缺失时交由实例内记号复核。不适用条件：不解析用户的任何聊天日志。
    """
    marker = path.with_name(f".lingshu-{host}-binding.json")
    if not os.path.lexists(marker):
        return marker, []
    state = transition._read(marker)
    rows = state.get("changes")
    check(state.get("host") == host and type(rows) is list and rows, "integrity")
    last = -1
    for pair in rows:
        check(
            type(pair) is list
            and len(pair) == 2
            and type(pair[0]) is int
            and pair[0] > last
            and type(pair[1]) is str
            and re.fullmatch("[0-9a-f]{64}", pair[1]),
            "integrity",
        )
        last = pair[0]
    return marker, rows


def matches(path: Path, host: str, root: Path) -> bool:
    """功能名：核对已有入口指向的人格。适用条件：已确认为本机受管的实例与补丁。
    子功能：只读校验标记、最后一段绑定及实例所有者。不适用条件：不为缺少绑定的旧连接补签。
    """
    _, rows = read(path, host)
    marker = root / "journal.json"
    check_local_file(marker)
    owner = loads(_marker(marker, None, MAX_BYTES))["scope"]["owner"]
    return not rows or rows[-1][1] == owner_key(host, owner)


def update(path, host, rows):
    """功能名：写入配置对应的归属时段。适用条件：已取得该助手配置的写锁。
    子功能：原子替换非正文记录，撤销本次首次登记时仅移除刚创建的文件。不适用条件：不改动助手配置。
    """
    marker = path.with_name(f".lingshu-{host}-binding.json")
    if rows:
        transition._write(marker, dict(host=host, changes=rows))
    else:
        check_local_file(marker)
        marker.unlink()


@contextmanager
def retiring(path: Path, host: str):
    """功能名：保留已回退的断开标记。适用条件：整组锁内已核实受管入口指向冻结实例。
    子功能：只在助手目录记录停用边界，失败时还原原有时段。不适用条件：不读取已冻结资料，不授权任何人格。
    """
    _, old = read(path, host)
    stopped = digest(["retired", host])
    if old and old[-1][1] == stopped:
        yield
        return
    now = millis() if old else 0
    check(not old or now > old[-1][0], "clock_changed")
    rows = [*old, [now, stopped]]
    update(path, host, rows)
    try:
        yield
    except Exception:
        if read(path, host)[1] == rows:
            update(path, host, old)
        raise


@contextmanager
def changing(path: Path, host: str, root: Path, *, replaced=False):
    """功能名：将本机换接与聊天归属一起更新。适用条件：仅在设置真正变化时执行。
    子功能：只读取当前已核库的所有者，先设保护再替换配置，未完成的操作回退。不适用条件：不读取外部配置指向的其他记忆文件。
    """
    from .persona_status import LinkState

    marker = root / "journal.json"
    check_local_file(marker)
    owner = loads(_marker(marker, None, MAX_BYTES))["scope"]["owner"]
    key = owner_key(host, owner)
    _, old = read(path, host)
    if old and old[-1][1] == key:
        yield
        return
    rows = old or ([[0, digest(["unknown", host])]] if replaced else [])
    at = millis() if rows else 0
    check(not rows or at > rows[-1][0], "clock_changed")
    new = [*rows, [at, key]]
    link = LinkState(root, host, path)
    previous = link.read()
    update(path, host, new)
    try:
        if at:
            link.observed(binding=at, tools=False, called=False, version=None)
        yield
    except Exception:
        if read(path, host)[1] == new:
            update(path, host, old)
        if at:
            with link.edit() as current:
                if current.get("binding") == at:
                    current.update(
                        {
                            k: previous.get(k)
                            for k in ("binding", "tools", "called", "version")
                        }
                    )
        raise


def created(host, meta):
    """功能名：提取助手原生时间。适用条件：DSH 受管元数据或 Codex 的 UUIDv7 线程号。
    子功能：验证类型和时间范围，缺失或不可核对则拒绝复用。不适用条件：不从时间猜测工作身份。
    """
    if not isinstance(meta, dict):
        meta = (
            meta.model_dump(mode="json", by_alias=True, exclude_none=True)
            if meta
            else {}
        )
    if host == "dsh":
        at = meta.get("lingshu/created")
        return at if type(at) is int and at >= 1_000_000_000_000 else None
    tid = meta.get("threadId")
    if host == "codex" and isinstance(tid, str):
        try:
            ident = UUID(tid)
        except ValueError:
            return None
        if ident.version == 7:
            return ident.int >> 80
    return None


def recorded(store, host, meta):
    """功能名：核对早期版本已建立的聊天。适用条件：首次换接前尚无归属回执。
    子功能：仅查当前库有效的原生工作身份，不使用对话名、时间或相似内容推测。不适用条件：未知聊天下不建立身份。
    """
    from .host_chat import session
    from .instance import catalog

    if not isinstance(meta, dict):
        meta = (
            meta.model_dump(mode="json", by_alias=True, exclude_none=True)
            if meta
            else {}
        )
    key = meta.get("lingshu/chat") if host == "dsh" else None
    if not key:
        key = session(meta, host).key
    if not (type(key) is str and re.fullmatch("[0-9a-f]{64}", key)):
        return False
    origin = digest([store.scope.owner, host, key])
    with catalog(store) as db:
        if not db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='host_chats'"
        ).fetchone():
            return False
        return bool(
            db.execute(
                "SELECT 1 FROM host_chats h JOIN conversations c ON h.sid=c.id WHERE h.origin=? AND h.host=?",
                (origin, host),
            ).fetchone()
        )


def allowed(link, store, meta):
    """功能名：在提示和工具调用前核对原聊天归属。适用条件：仍指向当前实例的受管入口。
    子功能：按宿主创建时段隔开新旧会话，覆盖只问过问题却未建身份的聊天。不适用条件：无标识的握手不能交付已换接人格。
    """
    if not link:
        return True
    _, rows = read(link.path, link.host)
    state = link.read()
    current = owner_key(link.host, store.scope.owner)
    if rows and rows[-1][1] != current:
        return False
    if state.get("binding") and (not rows or rows[-1][0] != state["binding"]):
        return False
    selected = (
        state.get("selected") if state.get("grant") and link.host == "dsh" else None
    )
    if len(rows) <= 1 and not selected:
        return True
    at = created(link.host, meta)
    if not at or at > millis() + 3000 or (selected and at <= selected):
        return False
    for start, target in reversed(rows):
        if at == start:
            return False
        if start < at:
            if target == digest(["unknown", link.host]):
                return recorded(store, link.host, meta)
            return target == current
    return False
