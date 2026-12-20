"""Typed owner-only commands. Pasting, filing and noting share one commit."""

from __future__ import annotations

from dataclasses import asdict, replace

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .catalog_records import Filing, Heading, annotation, check_headings, file_change
from .contact_records import short
from .notebook import Anchor, Comment, Excerpt, Notebook


def _fields(data, required, optional=()):
    """功能名：核对笔记命令字段。
    适用条件：已有动作定义和输入映射。
    子功能：同时检查必需字段已提供、未声明字段没有出现。
    不适用条件：不校验引文位置或值的语义。
    """
    check(set(required) <= data.keys() <= set(required) | set(optional), "fields")


def _file(book, log, token, n, heading):
    """功能名：为原先未归会话的条目补编会话。
    适用条件：持有人指定会话且目标版本尚未绑定其他会话。
    子功能：保留原有标签等信息，核对全账本会话编号的含义，再构造编目变更。
    不适用条件：不替换已有会话，不单独提交。
    """
    old = book.files.items.get(n.id, Filing())
    check(old.session is None, "session_mismatch")
    filing = replace(old, session=heading)
    check_headings(log, filing)
    return file_change(log.scope, token, n, filing, prior=book.files.previous.get(n.id))


def _add(book, log, token, data, now):
    """功能名：按来源新增一份摘录。
    适用条件：持有人选择明确的原文区间或提供手动粘贴文本。
    子功能：原件逐字比对且禁止重复区间，粘贴文本作为转述并要求出处，需要时同批加入会话编目。
    不适用条件：不把转述提升为工具实测，不从内容猜测作者或真实发生时间。
    """
    changes = []
    paste = data["action"] == "paste"
    optional = ("session", "comment")
    if paste:
        _fields(data, ("action", "title", "body"), optional)
        check(short(data["title"], 96), "content")
        code = digest([asdict(log.scope), "paste", token])[:32]
        # A pasted string is a report. No verified tool, role or time is inferred.
        n = Note(
            "paste-" + code,
            "diary",
            "message",
            data["title"],
            data["body"],
            "外部摘录",
            now,
            "manual-" + code,
            origin="retold",
            role="personal",
        )
        anchor = Anchor.select(n, 0, n.body)
        changes.append(Change("add", note=n))
    else:
        _fields(data, ("action", "target", "start", "quote"), optional)
        k = data["target"]
        check(
            key(k) and k in book.view.live and not book.view.editions[k].archived,
            "missing_target",
        )
        n = book.view.live[k]
        anchor = Anchor.select(n, data["start"], data["quote"])
        check((n.id, anchor) not in book.spans, "duplicate_excerpt")
    comment = Comment.parse(data.get("comment", {}))
    check(not paste or comment.locator, "annotation")
    sid = book.session(n.id)
    if "session" in data:
        heading = Heading.from_data(data["session"])
        if sid:
            check(heading == book.files.items[n.id].session, "session_mismatch")
        else:
            changes.append(_file(book, log, token, n, heading))
            sid = heading.id
    entry = Excerpt(anchor, comment, sid)
    changes.append(
        annotation(
            log.scope, token, "library", "excerpt", "excerpt", n.id, now, asdict(entry)
        )
    )
    return tuple(changes)


def _modify(book, log, token, data):
    """功能名：对现有摘录改批注、重绑会话或撤下。
    适用条件：摘录编号存在于本次操作的笔记本。
    子功能：保留原引文位置和首次时刻，重绑须核对来源仍然有效，手动转述不能删掉已填出处。
    不适用条件：不修改来源原文，不把撤下摘录当作撤回来源。
    """
    action = data["action"]
    if action == "edit":
        _fields(data, ("action", "id", "comment"), ("session",))
    else:
        _fields(data, ("action", "id"))
    k = data["id"]
    check(key(k) and k in book.entries, "missing_target")
    item = book.entries[k]
    if action == "forget":
        return (Change("withdraw", k),)
    old = item.excerpt
    changes = []
    target = item.target
    if action == "edit":
        new = replace(old, comment=Comment.parse(data["comment"]))
        if target.note.origin == "retold" and old.comment.locator:
            check(new.comment.locator, "annotation")
        if "session" in data:
            check(
                old.session is None and target.state == "live" and not target.archived,
                "session_mismatch",
            )
            heading = Heading.from_data(data["session"])
            changes.append(_file(book, log, token, target.note, heading))
            new = replace(new, session=heading.id)
    else:
        check(
            item.status == "moved" and target.state == "live" and not target.archived,
            "session_mismatch",
        )
        new = replace(old, session=book.session(target.note.id))
    check(old != new, "no_effect")
    n = item.row.note
    changes.append(
        annotation(
            book.view.scope,
            token,
            "library",
            "excerpt",
            "excerpt",
            n.event,
            n.occurred,
            asdict(new),
            k,
        )
    )
    return tuple(changes)


def _position(book, token, data, now):
    """功能名：更新或取消单一会话的阅读位置。
    适用条件：会话已登记，设置新位置时目标属于该会话且当前未归档。
    子功能：核对目标与现有位置，按需更正旧书签或撤下可定位的书签。
    不适用条件：不移动其他会话的位置，不用书签恢复已不可见的来源。
    """
    mark = data["action"] == "mark"
    _fields(data, ("action", "session", "target") if mark else ("action", "session"))
    sid = data["session"]
    book.name(sid)
    old = book.positions.get(sid)
    if not mark:
        check(book.position(sid) is not None, "missing_target")
        return Change("withdraw", old[0].note.id)
    target = data["target"]
    check(
        key(target)
        and target in book.view.live
        and not book.view.editions[target].archived
        and book.session(target) == sid,
        "session_mismatch",
    )
    check(book.position(sid) != target, "no_effect")
    # Replace the single position even when its old source is no longer visible.
    prior = old[0].note if old else None
    return annotation(
        book.view.scope,
        token,
        "library",
        "bookmark",
        "bookmark",
        sid,
        prior.occurred if prior else now,
        {"target": target},
        prior.id if prior else None,
    )


def edit(engine, *, token, data, expected, now):
    """功能名：提交持有人的笔记操作。
    适用条件：指定受支持的动作、预期版本、登记时刻和唯一令牌。
    子功能：交由内核复原本次变更所依赖的状态，整批提交原文、编目、摘录或书签变更。
    不适用条件：不在浏览时自动记笔记，不跳过同令牌内容核对。
    """
    check(
        type(data) is dict
        and data.get("action")
        in ("clip", "paste", "edit", "forget", "rebind", "mark", "unmark"),
        "action",
    )

    def build_notes(base):
        """功能名：按原提交时点构造笔记变动。
        适用条件：动作与令牌已核对，内核给出提交前的账本与视图。
        子功能：从同一视图生成摘录、书签或批注变更，保留同批编目。
        不适用条件：不把重试时的历史条目返回给当前读者。
        """
        book = Notebook(base.view)
        if data["action"] in ("clip", "paste"):
            return _add(book, base.ledger, token, data, base.known)
        if data["action"] in ("mark", "unmark"):
            return (_position(book, token, data, base.known),)
        return _modify(book, base.ledger, token, data)

    return asdict(
        engine.submit_edit(build_notes, expected=expected, token=token, known=now)
    )
