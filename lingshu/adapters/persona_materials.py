"""本机持有人选定的材料。只在指定人格内新建，不带入旧关联、权限或工作身份。"""

from datetime import UTC, datetime
from uuid import uuid4

from ..kernel import Change, Note
from ..kernel.model import check, short, text

RETOLD_COPY = "转述副本"


def notes(owner, rows, label, *, labels=None):
    """功能名：单批保存独立的普通副本。适用条件：已核实当前版本和目标且持有独占写锁。
    子功能：生成本机全新编号和来源，只传题名正文和明确的普通分区。不适用条件：不继承来源标识、依赖或指令权。
    """
    now = datetime.now(UTC)
    changes = []
    if labels is not None:
        check(len(labels) == len(rows), "selection")
    for index, (part, title, body) in enumerate(rows):
        check(
            part in ("library", "diary") and short(title, 96) and text(body, 16000),
            "selection",
        )
        rid = "material." + uuid4().hex
        about, kind = labels[index] if labels is not None else ("", "")
        secondary = kind in ("derived", "plan")
        tags = ("人工分享", about) if about else ()
        note = Note(
            rid,
            part,
            "claim" if part == "library" else "message",
            title,
            body,
            f"{label} · {about} · {rid[-8:]}" if about else label,
            now,
            rid,
            # 任务和提炼的副本仅作转述，不能在另一个人格下变成新的独立证明。
            origin="stated" if about and not secondary else "retold",
            tags=tags + (RETOLD_COPY,) if secondary else tags,
            complete=False,
        )
        changes.append(Change("add", note=note))
    if changes:
        owner.engine.submit(
            tuple(changes),
            expected=owner.store.read().head,
            token="desk." + uuid4().hex,
            known=now,
        )
    return [c.note.id for c in changes]


def arrange(owner, rows):
    """功能名：将人类确认的人物、事项和承诺整理进新库。适用条件：尚未登记的临时独立人格。
    子功能：复用工作台原生写入，人物和事项完整说明另存为证据。不适用条件：不从材料提取身份或自动补全时间。
    """
    normal = []
    for part, title, body in rows:
        if part == "plan":
            owner.local(
                "task", dict(token=uuid4().hex, title=title, content=body, plan={})
            )
        elif part == "person":
            owner.local("contact", dict(token=uuid4().hex, part="person", name=title))
            normal.append(("library", title, body))
        elif part == "matter":
            change = dict(operation="create", name=title, separate=True)
            view = owner.local("organize", dict(change=change))
            owner.local(
                "organize", dict(change=change, review=view["review"], confirmed=True)
            )
            normal.append(("library", title, body))
        else:
            normal.append((part, title, body))
    if normal:
        with owner.store.lock:
            notes(owner, normal, "人格原件整理")
