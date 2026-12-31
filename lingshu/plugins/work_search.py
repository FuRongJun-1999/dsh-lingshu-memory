"""用现行目录限定普通关键词查询。显示字段只存在于本次持锁查询。"""

from __future__ import annotations

from ..kernel.ledger import canonical
from ..kernel.model import check, text
from .work_catalog import Directory
from .work_tasks import Agenda, CONCLUDED


FILTERS = {"matter", "descendants", "include_archived", "author"}


def project(view, assigned, who, cross, book, ids, filters, *, automatic=False):
    """功能名：为可读候选建立当前名称和事项。适用条件：普通检索及自动联想，原版已做范围与凭据检查。
    子功能：先按当前事项、作者、状态缩小范围。只给排名器临时标题和别名，原始题文保留供查证。
    不适用条件：不能恢复已失效的依据，不能从历史归属推断当前归属或不同聊天的读权。
    """
    d = Directory(view, assigned, who, book, cross=cross)
    return _current(d, ids, filters, automatic)


def studio(view, assigned, book):
    """功能名：核对持有人看到的当前归属。适用条件：工作台查当前版本或打开首页。
    子功能：沿用聊天的标题、状态和归属。整理过的旧来源、归档事项和失效依据不进入当前检索。
    不适用条件：不替代内核的原件、争议与历史核验，不改变旧库专用入口。
    """
    from .work_protection import show
    directory = Directory(view, assigned, None, book)
    display, labels = _current(directory, view.live, {}, False)
    excluded = set()
    for item, row in directory.live.items():
        note = row.note
        if note.id in display:
            display[note.id].update(show(directory, item))
            continue
        place = directory.placement(item)
        if (
            place.get("reference_for") in directory.live
            or item in directory.disputed
            or directory.inactive(place["matter"])
            or note.references
            and not directory.visible(note.id)
        ):
            excluded.add(note.id)
    return display, labels, excluded


def _current(d, ids, filters, automatic):
    """功能名：生成本轮的展示字段与索引别名。适用条件：已取得同一版本的可读目录。
    子功能：按当前事项限定检索，在需要展示任务时计算状态。不适用条件：不改写原件。
    """
    view = d.view
    archived = filters.get("include_archived", False)
    children = filters.get("descendants", False)
    author = filters.get("author")
    check(type(archived) is bool and type(children) is bool, "arguments")
    check(author is None or text(author, 32), "arguments")
    check(not children or filters.get("matter"), "arguments")
    main = d.find_matter(filters.get("matter"), archived=archived)
    agenda = None
    display, labels = {}, {}
    for rid in ids:
        item = d.roots.get(rid)
        if item not in d.live or d.live[item].note.id != rid or not d.valid(item):
            continue
        note = view.live[rid]
        doc = d.summary(item)
        if doc.get("reference_for") or doc["matter"] not in d.matters:
            continue
        if author and author not in (doc["creator"], doc.get("editor")):
            continue
        if not d.in_range(doc, main, children):
            continue
        inactive = d.inactive(doc["matter"])
        if inactive and not archived:
            continue
        matter = d.matters[doc["matter"]]
        row = dict(
            record_id=item,
            edition=rid,
            matter=doc["matter"],
            matter_name=matter["name"],
        )
        if inactive:
            row["archived"] = True
        if doc.get("shared_from"):
            row.update(shared_from=doc["shared_from"], share_label=doc["share_label"])
            if "shared_state" in doc:
                row.update(shared_state=doc["shared_state"], state=doc["shared_state"])
            if automatic and doc["shared_from"] in ("plan", "derived"):
                continue
        if note.kind in ("goal", "agreement", "promise", "event"):
            if agenda is None:
                agenda = Agenda(d, view.horizon.valid_at)
            if item in agenda.cards:
                row["state"] = agenda.cards[item]["state"]
                if automatic and (row["state"] in CONCLUDED or item in agenda.held):
                    continue
            elif automatic and note.kind == "goal":
                continue
        title = doc["title"]
        aliases = tuple(matter["aliases"])
        if title != note.title:
            row.update(title=title, original_title=note.title)
            aliases += (note.title,)
        if aliases or matter["name"] != note.event:
            labels[rid] = (title, matter["name"], aliases)
        display[rid] = row
    return display, labels


def mark_tasks(directory, rows):
    """功能名：为目录项补上当前任务状态。适用条件：本轮已经筛选出的事项内材料。
    子功能：使用同一时点的任务卡，区分现行安排与收到的独立副本。不适用条件：不返回其他任务细节。
    """
    agenda = None
    for row in rows:
        item = row["id"]
        if item not in directory.live:
            continue
        note = directory.live[item].note
        if "shared_state" in row:
            row["state"] = row["shared_state"]
        if note.kind not in ("goal", "agreement", "promise", "event"):
            continue
        if agenda is None:
            agenda = Agenda(directory, directory.view.horizon.valid_at)
        if item in agenda.cards:
            row["state"] = agenda.cards[item]["state"]
            if row["title"] != note.title:
                row["original_title"] = note.title


def fit(result, budget):
    """功能名：按字节限制目录返回量。适用条件：显式指定目录大小。
    子功能：只返回完整条目，保留歧义、范围和截断说明。不适用条件：不截取历史或证据的一部分作为完整结论。
    """
    check(type(budget) is int and 256 <= budget <= 65536, "budget")
    if len(canonical(result).encode("utf8")) <= budget:
        return result
    check("items" in result, "budget")
    small = dict(result, items=[], truncated=True)
    size = len(canonical(small).encode("utf8"))
    for item in result["items"]:
        extra = len(canonical(item).encode("utf8")) + bool(small["items"])
        if size + extra > budget:
            break
        small["items"].append(item)
        size += extra
    return (
        small
        if small["items"]
        else dict(status="budget", items=[], truncated=True, scope=result["scope"])
    )
