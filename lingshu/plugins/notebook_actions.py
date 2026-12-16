"""Typed owner-only commands. Pasting, filing and noting share one commit."""

from __future__ import annotations

from dataclasses import asdict, replace

from ..kernel import Change, Horizon, Ledger, Note, View
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .catalog_records import Filing, Heading, annotation, check_headings, file_change
from .contact_records import short
from .notebook import Anchor, Comment, Excerpt, Notebook


def _fields(data, required, optional=()):
    check(set(required) <= data.keys() <= set(required) | set(optional), "fields")


def _file(book, log, token, n, heading):
    old = book.files.items.get(n.id, Filing())
    check(old.session is None, "session_mismatch")
    filing = replace(old, session=heading)
    check_headings(log, filing)
    return file_change(log.scope, token, n, filing, prior=book.files.previous.get(n.id))


def _add(book, log, token, data, now):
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
    check(
        type(data) is dict
        and data.get("action")
        in ("clip", "paste", "edit", "forget", "rebind", "mark", "unmark"),
        "action",
    )
    log = engine._load()
    status = log.lookup(token)
    if status["status"] == "committed":
        idx = status["revision"] - 1
        now = log.commits[idx].known
        log = Ledger(log.scope, log.commits[:idx])
    check(log.head == expected, "stale_snapshot")
    book = Notebook(View(log, Horizon(now, now), engine.registry.enabled))
    if data["action"] in ("clip", "paste"):
        changes = _add(book, log, token, data, now)
    elif data["action"] in ("mark", "unmark"):
        changes = (_position(book, token, data, now),)
    else:
        changes = _modify(book, log, token, data)
    return asdict(engine.submit(changes, expected=expected, token=token, known=now))
