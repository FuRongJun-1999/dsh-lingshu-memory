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
from .instance_data import catalog

_PRIVATE = re.compile(r"(?=([a-f0-9]{64}))")
_SEPARATORS = re.compile(r"[\W_]+")
_REVOKED = "revoked."
_UNSET = object()


def contains_handle(db, *fields: str, current: str | None = None) -> bool:
    """功能名：防止本机私密值混入草稿或交付。适用条件：同一条材料的有序字段。
    子功能：相邻字段一起核对，统一大小写、全角、空白、标点和不可见分隔。提交时还检查本聊天的长片段。
    不适用条件：不收集其他记录拼接，不保留片段，不承诺识别任意编码。
    """
    combined = "".join(fields)
    minimum = 24 if current else 64
    if len(combined) < minimum and combined.isascii():
        return False
    compact = _SEPARATORS.sub("", unicodedata.normalize("NFKC", combined).casefold())
    if len(compact) < minimum:
        return False
    # 提交期间已验证的当前值只在内存中比较，避免两次分开写入各半；审批和旧件只可查整值摘要。
    if current and any(current[i:i+minimum] in compact for i in range(len(current)-minimum+1)):
        return True
    known = None
    for candidate in _PRIVATE.finditer(compact):
        if known is None:
            known = {row[0].removeprefix(_REVOKED) for row in db.execute("SELECT id FROM conversations")}
        if sha256(candidate[1].encode("ascii")).hexdigest() in known:
            return True
    return False


def chat_code(sid: str) -> str:
    """功能名：给同名聊天显示可对照的短标记。适用条件：本实例已登记的会话摘要。
    子功能：使用独立前缀生成只读标记，换工作、重启或停用后仍能核对原申请。
    不适用条件：标记不是凭据，不用于查找、绑定或停用会话。
    """
    code = sha256(("display-chat:" + sid).encode("ascii")).hexdigest().upper()
    return f"{code[:4]}-{code[4:8]}-{code[8:12]}"


def revoke(store, sid: str, expected: str) -> None:
    """功能名：本机停用所选窗口。适用条件：持有人点选并确认当前工作。
    子功能：由 catalog 持有与提交相同的实例锁，停用后保留历史归属与摘要，待批仍可拒绝。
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


def job_choices(db):
    """功能名：列出可续接工作。适用条件：在管理事务内匹配、展示或确认目标。
    子功能：保留有会话或申请的归属，排除点选后留下的空占位。不适用条件：不删除历史工作。
    """
    return db.execute("SELECT j.id,j.normalized,j.name,MIN(c.created) FROM jobs j "
                      "LEFT JOIN conversations c ON j.id=c.job "
                      "WHERE (c.id IS NOT NULL OR j.id IN (SELECT job FROM requests)) "
                      "AND NOT EXISTS (SELECT 1 FROM conversations h WHERE h.job=j.id AND h.reason='host') "
                      "GROUP BY j.id ORDER BY MIN(c.created) DESC")


def _match(db, task: str, *, resume=_UNSET, correcting: bool = False) -> tuple[str, str]:
    """功能名：只按明确续接复用工作。适用条件：已持有实例管理事务。
    子功能：同名另开，不同工作名分配可辨识的显示名，唯一明确匹配才自动续接。
    不适用条件：不把日期、近似名称、模糊前缀或模型自报的编号当作续接依据。
    """
    name = _normalize(task)
    check(not contains_handle(db, task), "private_value")
    title = task.strip()
    # 分隔符不能出现在合法输入中。旧库的 normalized 列只有一段，无需迁移或重写原件。
    jobs = [(job, label.partition("\n")[0], _normalize(display)) for job, label, display, _ in job_choices(db)]
    exact = [job for job, family, display in jobs if name in (family, display)]
    key = name
    # 显式布尔值始终使用完整工作名。兼容旧客户端的续接语也不能改写新工作或覆盖完整同名。
    if not correcting and resume is _UNSET and not exact:
        cue = re.match(r"^(?:(?:请|帮我)\s*)*(?:继续|接着|续接|接续)\s*(?:(?:昨天|上次|之前)的?)?\s*", title)
        if cue and (rest := title[cue.end():].strip()):
            resume, key = True, _normalize(rest)
            matches = [job for job, family, display in jobs if key in (family, display)]
            if matches:
                title, name, exact = rest, key, matches
    if (resume is True or correcting) and len(exact) == 1:
        return exact[0], "resume"
    if correcting:
        check(not exact, "choose_job")
    partial = resume is True and not exact and any(
        len(family) >= 2 and any(key.startswith(family + sep) for sep in (" ", "的", "，", ":"))
        for _, family, _ in jobs)
    reason = "ambiguous" if partial or (resume is True and exact) else "separate" if exact else "new"
    job = uuid4().hex
    if exact:
        taken = {display for _, _, display in jobs}
        number = 2
        while True:
            suffix = f"（另开 {number}）"
            display = title[:80-len(suffix)].rstrip() + suffix
            if _normalize(display) not in taken:
                break
            number += 1
        title = display
    if exact or db.execute("SELECT 1 FROM jobs WHERE normalized=?", (name,)).fetchone():
        name += "\n" + job
    db.execute("INSERT INTO jobs VALUES(?,?,?)", (job, title, name))
    return job, reason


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


def identity(store, *, task: str | None = None, conversation: str | None = None,
             resume=_UNSET) -> dict:
    """功能名：开始或恢复一个工作会话。适用条件：首次给出任务，续接交回此前返回值。
    子功能：新窗口只存随机值的摘要，回传匹配依据和可公开对照的聊天标记，恢复不允许偷换任务。
    不适用条件：不识别现实用户或从对话正文恢复他人的窗口。
    """
    check((task is None) != (conversation is None), "conversation")
    check(resume is _UNSET or (type(resume) is bool and task is not None), "arguments")
    with catalog(store, write=task is not None) as db:
        if task is not None:
            job, reason = _match(db, task, resume=resume)
            conversation = secrets.token_hex(32)
            db.execute("INSERT INTO conversations VALUES(?,?,?,?)",
                       (sha256(conversation.encode("ascii")).hexdigest(), job, reason,
                        datetime.now(UTC).isoformat()))
        context = resolve(db, conversation)
        result = dict(conversation=conversation, task=context.name, reason=context.reason,
                      chat_code=chat_code(context.sid))
        if context.reason in ("ambiguous", "separate"):
            result["hint"] = (f"已单独记录。要继续原工作，请在工作台「工作身份」找到聊天标记 {result['chat_code']}，"
                              "点「选择已有工作」。选择后用当前会话重新查，不要扩大到跨工作查询。")
        return result


def correct_job(store, sid: str, task: str | None = None, expected: str | None = None,
                *, target: str | None = None) -> None:
    """功能名：本机纠正会话后续工作归属。适用条件：用户确认所见旧工作编号。
    子功能：由 catalog 持有与提交相同的实例锁，重验旧归属，按点选的工作或新任务名调整。
    不适用条件：不追改历史或继承待审写入。
    """
    check(type(sid) is str and re.fullmatch("[0-9a-f]{64}", sid) and type(expected) is str, "arguments")
    with catalog(store, write=True) as db:
        check((task is None) != (target is None), "arguments")
        check(not db.execute("SELECT 1 FROM conversations WHERE id=? AND reason='host'", (sid,)).fetchone(),
              "host_chat")
        if target is not None:
            check(type(target) is str and target != expected, "arguments")
            selected = next((name for key, _, name, _ in job_choices(db) if key == target), None)
            check(selected and not contains_handle(db, selected), "selection")
            job = target
        else:
            job, _ = _match(db, task, correcting=True)
        count = db.execute("UPDATE conversations SET job=?,reason='corrected' WHERE id=? AND job=?",
                           (job, sid, expected)).rowcount
        check(count == 1, "stale_snapshot")
        db.execute("INSERT INTO decisions(action,ref,at) VALUES('correct_job',?,?)",
                   (sid, datetime.now(UTC).isoformat()))
