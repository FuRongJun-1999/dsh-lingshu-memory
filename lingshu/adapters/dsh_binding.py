"""本机持有人为固定会话或个人库模板准备连接条件。实际连接还须由宿主确认。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from ..kernel.ledger import canonical, loads
from ..kernel.model import Rejected, check
from .durability import check_local_file
from .records import Records

FORMAT = "lingshu-dsh-binding/1"
LIMIT = 16384


def check_actor(home, account, subject, session, scope, write):
    """功能名：核对本次连接条件。适用条件：持有人已确定可信的本机会话和受管范围。
    子功能：按现行签发版与账本核对身份和读写能力，返回本版摘要。
    不适用条件：代办登录、签发授权、将复核权或导入权交给模型。
    """
    check(
        home.is_absolute() and type(scope) is str and type(write) is bool,
        "binding",
    )
    store = Records(home, account, subject, session)
    check(not write or store.actor.operator_kind != "human", "human_operator")
    scopes = store.scopes()
    check(scope in scopes and (not write or "write" in scopes[scope]), "binding")
    return store.actor.stamp


def prepare(
    path: Path, *, home: Path, account, subject, session, scope, write=False
) -> str:
    """功能名：新建独立的本机绑定文件。适用条件：受信任操作员指定绝对路径和单个已授权范围。
    子功能：固定签发版和写入上限，独占创建并返回预期摘要，不含正文，拒绝写入账户目录。
    不适用条件：覆盖原件、改动 DSH 配置、代表当前智能体同意连接。
    """
    check(
        path.is_absolute() and not path.resolve().is_relative_to(home.resolve()),
        "binding",
    )
    check_local_file(path)
    stamp = check_actor(home, account, subject, session, scope, write)
    raw = canonical(
        dict(
            format=FORMAT,
            home=str(home),
            account=account,
            subject=subject,
            session=session,
            recordScope=scope,
            stamp=stamp,
            write=write,
        )
    ).encode("utf-8")
    return create(path, raw)


def create(path, raw):
    """功能名：独占创建绑定。适用条件：已核对的本机库外位置。
    子功能：保存规范字节并返回摘要。不适用条件：覆盖已有文件或签发会话。"""
    check(len(raw) <= LIMIT, "binding")
    try:
        fd = os.open(
            path,
            os.O_WRONLY | os.O_EXCL | os.O_CREAT | getattr(os, "O_BINARY", 0),
            0o600,
        )
    except FileExistsError:
        raise Rejected("binding_exists") from None
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    return hashlib.sha256(raw).hexdigest()


def descriptor(path: Path, host=None) -> dict:
    """功能名：生成宿主可核对的绑定引用。适用条件：持有人交给安装命令的本机独立文件。
    子功能：严格解析、复查当前签发和账本，配置中只给文件定位、内容摘要与工具写开关。
    不适用条件：按改动时间认定内容相同，或为旧文件自动续签。
    """
    check(path.is_absolute(), "binding")
    check_local_file(path)
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    check(len(raw) <= LIMIT, "binding")
    data = loads(raw.decode("utf-8"))
    from . import dsh_personal

    if type(data) is dict and data.get("format") == dsh_personal.FORMAT:
        return dsh_personal.descriptor(path, host)
    check(
        type(data) is dict
        and data.keys()
        == {
            "format",
            "home",
            "account",
            "subject",
            "session",
            "recordScope",
            "stamp",
            "write",
        }
        and data["format"] == FORMAT
        and type(data["home"]) is str
        and raw == canonical(data).encode("utf-8"),
        "binding",
    )
    stamp = check_actor(
        Path(data["home"]),
        data["account"],
        data["subject"],
        data["session"],
        data["recordScope"],
        data["write"],
    )
    check(stamp == data["stamp"], "stale_access")
    return dict(
        bindingFile=str(path),
        bindingSha256=hashlib.sha256(raw).hexdigest(),
        write=data["write"],
    )
