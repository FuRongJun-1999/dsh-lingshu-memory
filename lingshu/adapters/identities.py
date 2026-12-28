"""工作与会话分离。只接受服务发出的随机会话凭据，不用进程号猜聊天窗口。"""
from __future__ import annotations

import re
import secrets
import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from ..kernel.model import check, text
from .instance import catalog

_PRIVATE = re.compile(r"(?=([a-f0-9]{64}))")
_REVOKED = "revoked."


def contains_handle(db, *fields: str) -> bool:
    """功能名：识别混入文字的本实例会话凭据。适用条件：持有管理事务。
    子功能：对可能的值核对在用及已停用摘要，含全角、大小写和相邻字符，保留普通文件摘要。
    不适用条件：不猜其他实例的密钥，不把原值写入查询或日志。
    """
    known = None
    for field in fields:
        if len(field) < 64 and field.isascii():
            continue
        for candidate in _PRIVATE.finditer(unicodedata.normalize("NFKC", field).casefold()):
            if known is None:
                known = {row[0].removeprefix(_REVOKED) for row in db.execute("SELECT id FROM conversations")}
            if sha256(candidate[1].encode("ascii")).hexdigest() in known:
                return True
    return False


def revoke(store, sid: str, expected: str) -> None:
    """功能名：本机停用所选窗口。适用条件：持有人点选并确认当前工作。
    子功能：原子移出有效凭据集合，保留识别旧值的摘要、历史归属及审计，待批仍可拒绝。
    不适用条件：不复活旧值，也不把原窗口的私有记忆交给新聊天。
    """
    check(type(sid) is str and re.fullmatch("[0-9a-f]{64}", sid) and type(expected) is str, "arguments")
    with catalog(store, write=True) as db:
        count = db.execute("UPDATE conversations SET id=? WHERE id=? AND job=?",
                           (_REVOKED + sid, sid, expected)).rowcount
        check(count == 1, "stale_snapshot")
        db.execute("INSERT INTO decisions(action,ref,at) VALUES('revoke',?,?)",
                   (sid, datetime.now(UTC).isoformat()))


@dataclass(frozen=True)
class Context:
    sid: str
    job: str
    name: str
    reason: str


def _normalize(task: str) -> str:
    """功能名：生成任务匹配键。适用条件：AI 提炼出短项目或事项名。
    子功能：统一全角、大小写和空白，保留数字与标点差异。不适用条件：不猜测语义相近的项目。
    """
    check(text(task, 80) and not any(c in task for c in "\r\n\t"), "task")
    name = " ".join(unicodedata.normalize("NFKC", task).casefold().split())
    check(text(name, 96), "task")
    return name


def _match(db, task: str) -> tuple[str, str]:
    """功能名：寻找可复用工作。适用条件：已持有实例管理事务。
    子功能：同名优先，其次匹配唯一明确的续接语，多个候选或无匹配时新建并标注原因。
    不适用条件：不按近似拼写合并不同编号项目。
    """
    name = _normalize(task)
    check(not contains_handle(db, task), "private_value")
    jobs = db.execute("SELECT id,normalized FROM jobs ORDER BY id").fetchall()
    exact = [job for job, label in jobs if label == name]
    if exact:
        return exact[0], "exact"
    cue = re.sub(r"^(?:请|帮我|继续|接着|昨天|上次|之前|的|\s)+", "", name)
    matches = [job for job, label in jobs if cue != name and len(label) >= 2 and
               (cue == label or any(cue.startswith(label + sep) for sep in (" ", "的", "，", "：", ":")))]
    if len(matches) == 1:
        return matches[0], "resume"
    job = uuid4().hex
    db.execute("INSERT INTO jobs VALUES(?,?,?)", (job, task.strip(), name))
    return job, "ambiguous" if matches else "new"


def resolve(db, handle: str) -> Context:
    """功能名：按凭据解析本实例内的工作。适用条件：调用方持有当前窗口的私有返回值。
    子功能：校验格式并查摘要和当前关联。不适用条件：拒绝自报工作编号、未知凭据和其他实例。
    """
    check(type(handle) is str and re.fullmatch("[0-9a-f]{64}", handle), "conversation")
    sid = sha256(handle.encode("ascii")).hexdigest()
    row = db.execute("SELECT c.id,j.id,j.name,c.reason FROM conversations c "
                     "JOIN jobs j ON c.job=j.id WHERE c.id=?", (sid,)).fetchone()
    check(row is not None, "conversation")
    check(not contains_handle(db, row[2]), "private_value")
    return Context(*row)


def identity(store, *, task: str | None = None, conversation: str | None = None) -> dict:
    """功能名：开始或恢复一个工作会话。适用条件：首次给出任务，续接交回此前返回值。
    子功能：新窗口独立取随机值，仅存摘要，记录匹配依据，恢复不允许偷换任务。
    不适用条件：不识别现实用户或从对话正文恢复他人的窗口。
    """
    check((task is None) != (conversation is None), "conversation")
    with catalog(store, write=task is not None) as db:
        if task is not None:
            job, reason = _match(db, task)
            conversation = secrets.token_hex(32)
            db.execute("INSERT INTO conversations VALUES(?,?,?,?)",
                       (sha256(conversation.encode("ascii")).hexdigest(), job, reason,
                        datetime.now(UTC).isoformat()))
        context = resolve(db, conversation)
        return dict(conversation=conversation, task=context.name, reason=context.reason)


def correct_job(store, sid: str, task: str, expected: str) -> None:
    """功能名：本机纠正会话后续工作归属。适用条件：用户确认所见旧工作编号。
    子功能：重验旧归属、重新匹配并记回执，既存版本保留历史来源。
    不适用条件：不追改历史或继承待审写入。
    """
    check(type(sid) is str and re.fullmatch("[0-9a-f]{64}", sid), "arguments")
    with catalog(store, write=True) as db:
        job, _ = _match(db, task)
        count = db.execute("UPDATE conversations SET job=?,reason='corrected' WHERE id=? AND job=?",
                           (job, sid, expected)).rowcount
        check(count == 1, "stale_snapshot")
        db.execute("INSERT INTO decisions(action,ref,at) VALUES('correct_job',?,?)",
                   (sid, datetime.now(UTC).isoformat()))
