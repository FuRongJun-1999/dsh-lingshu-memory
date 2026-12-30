"""按原版权限回看已登记事实与整理线索。"""

from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from ..kernel import Horizon
from ..kernel.ledger import digest
from ..kernel.model import check, key, parse_time, text
from .matching import clean

TYPES = {
    "diary": ("diary", "message"),
    "library": ("library", "claim"),
    "plan": ("library", "goal"),
    "contacts": ("contacts", "profile"),
}
NAMES = {"diary": "日记", "library": "知识", "plan": "任务", "contacts": "联系人记录"}


def filtered(book):
    """功能名：判断原件是否有额外的交付限制。适用条件：现行召回和近期摘要。
    子功能：查封存事项、明确争议和仅留作依据的旧分类。不适用条件：不改变可见范围。
    """
    return any(r.get("archived") for _, r in book.items("matter")) or any(
        r.get("conflict") or r.get("reference_for") for _, r in book.items("record")
    )


def part(note):
    """功能名：识别原生区与类型。适用条件：已登记非控制资料。
    子功能：单列工作任务。不适用条件：不将人物卡当联系人正文。
    """
    return "plan" if (note.part, note.kind) == TYPES["plan"] else note.part


def category(data):
    """功能名：描述待整理用途。适用条件：只读、可见文本。
    子功能：识别显式待办、经验或知识标题。不适用条件：不分析语义，不自动改写原件。
    """
    phrase = data.title.strip()
    if phrase.startswith(("待办", "任务", "计划", "提醒", "TODO", "明天要", "下周要")):
        return "plan"
    if phrase.startswith(("知识", "经验", "规范", "操作方法", "手册")):
        return "library"
    if phrase.startswith(("日记", "今天见到", "今日记录")):
        return "diary"
    return None


def ready(d, i, *, archived=False):
    """功能名：核验现行可见性。适用条件：按原件追溯、争议核对与整理建议。
    子功能：兼顾现行版本、可见授权、封存与依赖。不适用条件：不交付受限或已撤回正文。
    """
    if i not in d.versions or not d.allows(i, d.cross):
        return False
    rows = d.versions[i]
    row = rows[-1]
    if (
        row.note.role == "control"
        or row.note.archive_only
        or row.archived
        and not archived
    ):
        return False
    if not all(d.allows(k, d.cross) for k in row.note.references):
        return False
    if i in d.live and d.inactive(d.placement(i)["matter"]) and not archived:
        return False
    return True


def historical_basis(d, view, note):
    """功能名：复核历史时点的引用链。适用条件：调用者明确选择生效或知情时刻。
    子功能：每个原版在当时都有效，今天仍有读权且原始条目未撤回、归档或标为争议。
    不适用条件：不允许凭历史版本恢复当前已经收回的访问，也不把旧资料包装成现行依据。
    """
    pending, seen = list(note.references), set()
    while pending:
        rid = pending.pop()
        if rid in seen:
            continue
        seen.add(rid)
        original = view.live.get(rid)
        first = d.roots.get(rid)
        if (not original or not d.allows(rid, d.cross) or first not in d.live
                or first in d.blocked or first in d.disputed or rid in view.disputes
                or original.against or original.archive_only or view.editions[rid].archived
                or d.view.editions[rid].archived or d.inactive(d.placement(first)["matter"])
                or d.live[first].note.id in d.view.disputes):
            return False
        pending.extend(original.references)
    return True


def timeline(d, engine, params):
    """功能名：按发生与登记两个时间点回看。适用条件：已授权的稳定编号或版号。
    子功能：保留旧版来源与修订理由，只按指定时点给出当时内容。不适用条件：不重新授予撤回或封存内容读权。
    """
    target = params.get("target")
    check(
        key(target)
        and params.keys()
        <= {"kind", "target", "cross", "at", "known", "edition", "include_archived"},
        "arguments",
    )
    ident = d.roots.get(target, target)
    if ident in d.matters or ident in d.facets:
        check(not {"at", "known", "edition"} & params.keys(), "arguments")
        return d.versions_of(ident)
    before = "at" in params or "known" in params
    stamp = params.get("edition")
    check(stamp is None or key(stamp) and not before, "arguments")
    check(type(params.get("include_archived", False)) is bool, "arguments")
    check(
        ready(
            d,
            ident,
            archived=params.get("include_archived", False) or not before and not stamp,
        ),
        "stale_target",
    )
    rows = d.versions[ident]
    now = d.view.horizon.known_by
    known = parse_time(params["known"]) if "known" in params else now
    at = parse_time(params["at"]) if "at" in params else now
    check(at <= now and known <= now, "time")
    view = engine.snapshot(Horizon(at, known)) if before else d.view
    entries = {r.note.id: r for r in rows if r.known <= known}
    if stamp:
        check(stamp in entries, "stale_target")
    out = dict(status="found", id=ident, editions=[], revisions=[])
    for rid, row in entries.items():
        n = row.note
        if not all(d.allows(k, d.cross) for k in n.references):
            continue
        state = view.editions[rid].state if rid in view.editions else "future"
        out["editions"].append(
            dict(
                edition=rid,
                occurred=n.occurred.isoformat(),
                known=row.known.isoformat(),
                state=state,
                corrected=row.corrected,
                source=n.source,
                author=d.assigned[rid].marker(),
                archived=row.archived,
                kind=n.kind,
                part=part(n),
            )
        )
        if n.references and not d.visible(rid):
            out["editions"][-1]["basis_current"] = False
        if rid == stamp or before and state == "live":
            check(
                not row.archived or params.get("include_archived") is True,
                "stale_target",
            )
            check(
                not n.archive_only
                and (historical_basis(d, view, n) if before else
                     all(d.visible(k) and d.roots[k] in d.live and
                         not d.inactive(d.placement(d.roots[k])["matter"]) for k in n.references)),
                "stale_basis",
            )
            out["snapshot"] = dict(
                edition=rid,
                title=n.title,
                content=n.body,
                part=part(n),
                source=n.source,
                occurred=n.occurred.isoformat(),
                known=row.known.isoformat(),
                state=state,
                historical_only=True,
                corrected=row.corrected,
            )
    for entry in d.book.history.get(("record", ident), []):
        if parse_time(entry["at"]) > known:
            continue
        values = entry["values"]
        if values.get("matter") not in d.matters:
            continue
        revision = {k: v for k, v in entry.items() if k != "values"}
        revision.update(
            matter=values["matter"],
            related=[r for r in values.get("related", []) if r in d.matters],
        )
        if "correction" in values:
            revision["correction"] = values["correction"]
        out["revisions"].append(revision)
    if before and "snapshot" not in out:
        out["status"] = "unknown"
    if "snapshot" in out:
        out["hint"] = "这是指定历史时点或版号的原文。仅用来核对变化，请勿当作当前事实。"
    changes = []
    for token, case in d.book.items("corrections"):
        if ident not in case["items"] or not all(
            ready(d, k, archived=True) for k in case["items"]
        ):
            continue
        for change in d.book.history["corrections", token]:
            if parse_time(change["at"]) <= known:
                old = change["values"]
                changes.append(
                    dict(
                        id=token,
                        operation=old["operation"],
                        at=change["at"],
                        items=old["items"],
                        reversed=old.get("reversed", False),
                        reason=change["reason"],
                    )
                )
    if changes:
        out["changes"] = changes
    return out


def review(d, params):
    """功能名：列出可核对的整理线索。适用条件：当前身份要找误分类、重复、过期、争议和可提炼经历。
    子功能：只返回依据标题、原因和编号，明确争议按需查看双方。不适用条件：不猜测过期事实或替人执行整理。
    """
    check(params.keys() <= {"kind", "target", "cross", "query", "limit"}, "arguments")
    target = params.get("target")
    check(target is None or key(target), "arguments")
    limit = params.get("limit", 30)
    local = d.who is None and limit == "local"
    check(local or type(limit) is int and 1 <= limit <= 100, "arguments")
    phrase = params.get("query", "")
    check(phrase == "" or text(phrase, 256), "arguments")
    results = []
    titles = defaultdict(list)
    bodies = defaultdict(list)
    seen = set()

    def add(kind, ids, reason, **extra):
        """功能名：登记一次核对提示。适用条件：所有编号均属于当前身份可核对集合。
        子功能：去重、过滤、仅在指定对象时显示原文。不适用条件：不合成新的事实。
        """
        ids = sorted(set(ids))
        if (
            not ids
            or target
            and d.roots.get(target, target) not in ids
            or not all(ready(d, i) for i in ids)
        ):
            return
        identity = digest([kind, ids])
        if identity in seen:
            return
        rows = []
        for i in ids:
            r = d.versions[i][-1]
            n = r.note
            if n.role != "normal":
                return
            if kind == "stale_basis":
                if not d.changed_basis(i, active=True):
                    return
            elif not all(d.visible(k) for k in n.references if k not in n.against):
                return
            info = dict(
                id=i,
                edition=n.id,
                part=part(n),
                title=n.title,
                source=n.source,
                author=d.assigned[n.id].marker(),
                occurred=n.occurred.isoformat(),
            )
            if kind == "stale_basis":
                info.update(known=r.known.isoformat(), historical_only=True)
            elif target:
                info.update(content=n.body, reference_only=True)
            rows.append(info)
        if phrase and not any(
            phrase.casefold() in row["title"].casefold() for row in rows
        ):
            return
        seen.add(identity)
        results.append(
            dict(id=identity, kind=kind, records=rows, reason=reason, **extra)
        )

    now = d.view.horizon.known_by
    for i, chain in d.versions.items():
        if not ready(d, i):
            continue
        row = chain[-1]
        n = row.note
        if row.state == "expired":
            add("expired", [i], "原件标明的有效期已经结束。")
            continue
        if i not in d.live:
            continue
        slot = d.placement(i)
        if slot.get("conflict"):
            add(
                "conflict",
                [i, *slot["conflict"]["others"]],
                "已登记反证，双方均须核对。",
                change_id=slot["conflict"]["case"],
            )
            continue
        if n.id in d.view.disputes:
            group = [d.roots[k] for k in d.view.disputes[n.id] if k in d.roots]
            if len(group) == len(d.view.disputes[n.id]):
                add("conflict", group, "原件有明确反证。核对前不可作为事实。")
            continue
        if n.against:
            continue
        if n.references and not d.valid(i):
            add("stale_basis", [i], "依据已更新。这条记录只供回看，请核对当时原文和最新资料。")
            continue
        if slot.get("reference_for") or not d.valid(i) or n.role != "normal":
            continue
        if part(n) in NAMES and n.root and not n.complete and not n.against:
            titles[clean(n.title)].append(i)
            bodies[(part(n), slot["matter"], n.body.strip())].append(i)
            suggested = category(n)
            if suggested and suggested != part(n):
                add(
                    "category",
                    [i],
                    "标题提示可能应该归入" + NAMES[suggested] + "，请核对。",
                    suggested=suggested,
                )
            if n.until and now < n.until <= now + timedelta(days=7):
                add("expiring", [i], "一周内将到有效期，请核对是否仍适用。")
            if n.part == "diary" and any(
                term in n.title + n.body for term in ("复盘", "经验", "教训", "下次")
            ):
                add("lesson", [i], "经历中有复盘线索，核对后可提炼并注明适用条件。")
    for ids in titles.values():
        if len({d.live[k].note.body for k in ids}) > 1:
            add("check", ids, "同题内容不同，可能只是不同情况，请核对原件。")
    for ids in bodies.values():
        if len(ids) > 1:
            add(
                "duplicate",
                ids,
                "同一事项有内容相同的记录，请先核对是否来自同一次经历。",
            )
    return dict(
        status="found" if results else "unknown",
        items=results if local else results[:limit],
        truncated=not local and len(results) > limit,
    )
