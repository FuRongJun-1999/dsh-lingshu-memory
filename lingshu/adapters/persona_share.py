"""工作台跨人格复制。只准持有人预览过的独立原件，不扩展关联，不给 MCP 转移接口。"""

from __future__ import annotations

from contextlib import ExitStack
from datetime import UTC, datetime

from ..kernel import Horizon
from ..kernel.ledger import digest
from ..kernel.model import check, key, short
from .identities import contains_handle
from .instance import catalog
from .persona_materials import notes
from .persona_read import routes, usable
from .persona_catalog import active_profile, suggested
from .revisions import Versions

PAGE = 24
LIMIT = 20
PARTS = ("diary", "library", "contacts", "plan", "self")


def summary(group, owner):
    """功能名：核对当前库的名称和授权状态。适用条件：已持有本实例写锁。
    子功能：预览绑定人格版本、读写范围和账本。不适用条件：不给另一人格查看本库资料。
    """
    owner._sync()
    store = owner.store
    profile = active_profile(store)
    ident = store.scope.owner
    name = (
        suggested(profile["prompt"])
        if ident == group.anchor.scope.owner
        else group.member(ident)["name"]
    )
    with catalog(store) as db:
        mode, revision = db.execute("SELECT mode,revision FROM persona").fetchone()
        check(mode in ("full", "ask"), "integrity")
        changes = (
            db.execute(
                "SELECT version FROM work_revisions ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            if db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='work_revisions'"
            ).fetchone()
            else None
        )
    label = dict(id=ident, name=name, mode=mode)
    return label, digest(
        [
            label,
            profile["version"],
            revision,
            changes,
            owner.settings(),
            store.read().head,
        ]
    )


def candidates(owner, chosen=None):
    """功能名：列出持有人可选的当前普通原件。适用条件：此库当前可读，工作台已请求分享。
    子功能：排除失效、争议、已撤回、归档、关闭分区与内部凭据，选择范围不扩展到依据。不适用条件：不可复制人格、权限或控制记录。
    """
    owner._sync()
    now = datetime.now(UTC)
    view = owner.engine.snapshot(Horizon(now, now))
    log = owner.store.read()
    assigned = routes(owner.store, log)
    with catalog(owner.store) as db:
        book = Versions.read(db)
        hidden = owner._hidden(view, assigned, book)
        labels = owner.share_labels(view, assigned, book, now)
        rows = []
        for item in chosen if chosen is not None else view.live:
            note = view.live.get(item)
            if (
                not note
                or item in hidden or item not in labels
                or note.role != "normal"
                or note.part not in PARTS
                or not short(labels[item]["title"], 96)
                or not usable(view, item, owner.engine.registry.readers)
                or contains_handle(db, note.title, labels[item]["title"], note.body)
            ):
                continue
            route = assigned[item]
            rows.append(
                dict(
                    id=item,
                    **labels[item],
                    content=note.body,
                    part=labels[item]["shared_from"],
                    area=route.area,
                    at=view.editions[item].known.isoformat(),
                    destination="diary" if note.part == "diary" else "library",
                )
            )
    return rows


def choices(directory, store, data):
    """功能名：持有人在当前库中点选原件。适用条件：分享窗口首次打开或翻页。
    子功能：按标题、正文和选定编号筛选，只给出简短片段。不适用条件：不向源库返回其他库正文。
    """

    check(set(data) <= {"action", "query", "offset", "only"}, "arguments")
    query = data.get("query", "")
    offset = data.get("offset", 0)
    only = data.get("only")
    check(
        type(query) is str
        and len(query) <= 128
        and type(offset) is int
        and offset >= 0
        and (only is None or key(only)),
        "arguments",
    )
    people = directory.list(store.scope.owner)["items"]
    targets = [
        dict(id=row["id"], name=row["name"])
        for row in people
        if not row.get("unavailable") and row["id"] != store.scope.owner
    ]
    with store.lock:
        owner = directory.owner_for(store)
        check(not owner.settings()[0], "paused")
        label, _ = summary(directory, owner)
        rows = candidates(owner, [only] if only else None)
    phrase = query.strip().casefold()
    if phrase:
        rows = [
            r
            for r in rows
            if phrase in r["title"].casefold() or phrase in r["content"].casefold()
        ]
    rows.sort(key=lambda r: (r["at"], r["id"]), reverse=True)
    output = rows[offset : offset + PAGE]
    for row in output:
        row["content"] = row["content"][:144]
    return dict(
        source=label,
        targets=targets,
        items=output,
        offset=offset,
        total=len(rows),
        limit=LIMIT,
        page=PAGE,
    )


def request(directory, store, data, *, expected=None):
    """功能名：预览或确认人类的跨人格复制。适用条件：服务器已验证当前工作台配置。
    子功能：按固定顺序锁定两个库，重查每一条可读原件与两端状态，一次生成独立副本。不适用条件：不允许来源替换、自动重试、复制关系或修改人格。
    """

    if data["action"] == "share_list":
        return choices(directory, store, data)
    preview = data["action"] == "share_preview"
    check(
        set(data)
        == {"action", "target", "ids"} | (set() if preview else {"stamp", "confirmed"}),
        "arguments",
    )
    ids = data["ids"]
    check(
        type(ids) is list
        and 0 < len(ids) <= LIMIT
        and all(key(i) for i in ids)
        and len(set(ids)) == len(ids)
        and data["target"] != store.scope.owner,
        "selection",
    )
    other = directory.get(data["target"])
    check(other.scope.owner != store.scope.owner, "selection")
    with ExitStack() as stack:
        for obj in sorted((store, other), key=lambda one: one.scope.owner):
            stack.enter_context(obj.lock)
        source, receiver = directory.owner_for(store), directory.owner_for(other)
        stopped, _, revision = source.settings()
        check(expected is None or revision == expected, "stale_settings")
        check(not stopped and not receiver.settings()[0], "paused")
        origin, a = summary(directory, source)
        dest, b = summary(directory, receiver)
        rows = candidates(source, ids)
        check([r["id"] for r in rows] == ids, "stale_snapshot")
        fields = [s for row in rows for s in (row["title"], row["content"])]
        for obj in (store, other):
            with catalog(obj) as db:
                check(not contains_handle(db, *fields), "private_value")
        copies = [(r["destination"], r["title"], r["content"]) for r in rows]
        check(
            all(part in receiver.engine.registry.readers for part, _, _ in copies),
            "disabled",
        )
        value = [a, b, rows]
        if preview:
            return dict(
                source=origin,
                target=dest,
                items=rows,
                stamp=directory.offer("share", value),
            )
        directory.accept("share", value, data)
        # 留在目标库的仅是普通记录，不含源库指针或自动跟随的更新。
        saved = notes(
            receiver, copies, "持有人分享的独立副本",
            labels=[(r["share_label"], r["shared_from"]) for r in rows],
        )
        return dict(status="copied", count=len(saved), target=dest)
