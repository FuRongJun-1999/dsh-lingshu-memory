"""本机复盘入口。只读页面不产生登记，所有决定走同一份带版本的账本。"""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime

from ..kernel import Change, Engine, Horizon
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from ..kernel.parts import EditBasis
from .capability_gaps import GAP, Gaps
from .experience import Experience
from .experience_report import attach, originals, weekly
from .experience_records import citation, normalized
from .preference_review import CHOICE, PREFERENCE, Preferences
from .rule_usage import Rules
from .skill_nomination import REQUIRED as SKILL_PARTS, Nominations

PAGE = 12


def item(book: Experience, ident: str) -> dict:
    """功能名：返回一条可见教训及分组读数。
    适用条件：来源和复盘均在本事项中。
    子功能：分开记录数、触发阈值的纠错数与可否再次提名。
    不适用条件：用纠错次数提高可信度。
    """
    lesson = book.lessons[ident]
    return {
        **lesson.document(ident, book.view),
        "corrections": len(book.groups.get(lesson.group, ())),
        "can_nominate": lesson.identity not in book.reserved,
        "at": book.rows[ident].known.isoformat(),
    }


def source(book: Experience, ident: str) -> dict:
    """功能名：给登记人核对来源和前一版。
    适用条件：可读的当前根原件。
    子功能：返回原话和纠正前像，不把旧版混在当前材料中。
    不适用条件：跨事项查看历史或导入隐去的旧件。
    """
    check(key(ident) and ident in book.sources, "source")
    row = book.sources[ident]
    before = None
    if row.corrected:
        prior = book.view.editions.get(row.predecessor)
        check(prior and not prior.archived and prior.note.event == book.event, "source")
        before = {**citation(prior), "body": prior.note.body}
    return {**citation(row), "body": row.note.body, "before": before}


def page(items: list, offset: int) -> dict:
    """功能名：分页交付可见结果。
    适用条件：已经过滤本次不可读的项。
    子功能：只交付本页和可见总数。
    不适用条件：跨快照分页或按截断结果统计周报。
    """
    check(type(offset) is int and 0 <= offset <= len(items), "offset")
    return dict(total=len(items), items=items[offset : offset + PAGE], offset=offset)


def board(
    book: Experience, rules: Rules, section: str, query: str, offset: int
) -> dict:
    """功能名：查询当前来源、教训、规则、偏好、缺口与技能提名。
    适用条件：持有人打开本事项的经验工作区。
    子功能：教训只匹配 LESSON，提名保留状态与使用层级，偏好按同题分组，缺口按类别检索。
    不适用条件：把反思用作检索词或向模型注入控制记录。
    """
    check(query == "" or text(query, 128), "query")
    term = normalized(query)
    if section in ("skills", "trials"):
        nominations = Nominations(book)
        return page(
            nominations.find(term)
            if section == "skills"
            else nominations.origins(term),
            offset,
        )
    if section == "gaps":
        return page(Gaps(book).find(term), offset)
    if section == "preferences":
        preferences = Preferences(book)
        check(preferences.enabled, "unavailable")
        return page(preferences.summary(term), offset)
    if section == "sources":
        choices = [
            {**citation(row), "corrected": row.corrected}
            for k, row in sorted(
                book.sources.items(), key=lambda pair: pair[1].revision, reverse=True
            )
            if any(term in normalized(s) for s in (k, row.note.title, row.note.body))
        ]
        return page(choices, offset)
    if section == "lessons":
        choices = [
            k
            for k, lesson in reversed(book.lessons.items())
            if term in normalized(lesson.lesson)
        ]
        out = page(choices, offset)
        out["items"] = [item(book, k) for k in out["items"]]
        return out
    check(section in ("pending", "promoted", "rejected"), "section")
    choices = []
    for k, entry in reversed(book.nominations.items()):
        if entry.state != section:
            continue
        if term not in normalized(book.lessons[entry.selection].lesson):
            continue
        row = book.rows[k]
        choices.append(
            dict(
                id=k,
                predecessor=row.predecessor,
                at=row.known.isoformat(),
                revision=row.revision,
                channel="derived",
                **asdict(entry),
            )
        )
    out = page(choices, offset)
    for choice in out["items"]:
        choice["entries"] = [item(book, k) for k in choice["members"]]
        if section == "promoted":
            choice["usage"] = rules.states[choice["id"]]
    return out


def _read(book: Experience, rules: Rules, params: dict) -> dict:
    """功能名：分派一次经验查询。
    适用条件：本机当前会话、页码、原文或审批预览。
    子功能：读取引用清单、场合提示、偏好差异、技能依据和后续页前核对首次打开的头版本。
    不适用条件：用浏览器提供的任意时间更改当前判断。
    """
    task = params.get("task")
    if params == {"task": "stamp"}:
        return {}
    if task == "board":
        check(
            set(params) - {"head"} == {"task", "section", "query", "offset"}, "request"
        )
        if "head" in params or params["offset"] != 0:
            check(params.get("head") == book.view.head, "stale_snapshot")
        return board(book, rules, params["section"], params["query"], params["offset"])
    check(params.get("head") == book.view.head, "stale_snapshot")
    if task == "originals" and set(params) == {"task", "head", "ids"}:
        return dict(originals=originals(book, params["ids"]))
    if task == "reply" and set(params) == {"task", "head", "ids", "response"}:
        return attach(book, params["ids"], params["response"])
    if task == "suggest" and set(params) == {"task", "head", "when"}:
        return dict(suggestions=rules.suggest(params["when"]))
    if task == "preference" and set(params) == {"task", "head", "id"}:
        return Preferences(book).detail(params["id"])
    if task in ("skill_seed", "skill_preview") and set(params) == {
        "task",
        "id",
        "head",
    }:
        nominations = Nominations(book)
        if task == "skill_seed":
            return nominations.seed(params["id"])
        return nominations.preview(params["id"])
    if task == "source" and set(params) == {"task", "id", "head"}:
        return source(book, params["id"])
    if task == "preview" and set(params) == {"task", "id", "selection", "head"}:
        return book.preview(params["id"], params["selection"])
    check(False, "request")


def _edit(
    book: Experience, task: str, data: dict, token: str, at: datetime
) -> tuple[Change, ...]:
    """功能名：生成一次经用户选择的管理变更。
    适用条件：持有人提交本机表单。
    子功能：登记复盘、规则引用、能力缺口或技能提名，单独确认偏好、技能与复盘裁定。
    不适用条件：对普通原件、其他提名或权限做通用写入。
    """
    if task == "propose_skill":
        return (Nominations(book).propose(token, at, data),)
    if task == "skill_decision":
        return Nominations(book).decide(token, at, data)
    if task == "gap":
        return (Gaps(book).register(token, at, data),)
    if task == "resolve":
        return (Gaps(book).resolve(token, data),)
    if task == "rule_use":
        return (Rules(book).mark(token, at, data),)
    if task == "prefer":
        return (Preferences(book).decide(token, at, data),)
    if task == "record":
        return book.record(token, at, data)
    if task == "decide":
        return (book.decide(data, token),)
    check(set(data) == {"id"} and key(data["id"]), "request")
    if task == "nominate":
        return (book.nominate(token, at, data["id"]),)
    check(task == "withdraw" and data["id"] in book.lessons, "lesson")
    return (Change("withdraw", data["id"]),)


def run(
    engine: Engine,
    event: str,
    action: str,
    params: dict,
    now: datetime,
    *,
    editable: bool,
) -> dict:
    """功能名：串联复盘的读取和幂等提交。
    适用条件：已绑定本机持有人及启用的部件。
    子功能：周报和引用只读，读取前后校验版本，写入按原头和令牌重放，二次校验后提交。
    不适用条件：受管账户、历史查询、免确认授权或旧格式写入。
    """
    check(
        type(params) is dict and action in ("experience", "experience_edit"), "request"
    )
    if action == "experience_edit":
        check(editable is True, "markdown_upgrade_required")
        check(
            set(params) == {"task", "data", "head", "token"}
            and type(params["data"]) is dict,
            "request",
        )
        token = params["token"]

        def build(base: EditBasis) -> tuple[Change, ...]:
            """功能名：在提交基线重新检查申请。
            适用条件：账本已核对目标头，或按旧令牌复现原提交。
            子功能：以基线时间固定可见来源。不适用条件：用旧视图回答新查询。
            """
            return _edit(
                Experience(base.view, event),
                params["task"],
                params["data"],
                token,
                base.known,
            )

        return asdict(
            engine.submit_edit(build, expected=params["head"], token=token, known=now)
        )
    if params.get("task") == "week":
        check(set(params) == {"task", "head"}, "request")
        book, rules, report = weekly(engine, event, now)
        view = book.view
        check(params["head"] == view.head, "stale_snapshot")
        result = dict(week=report)
    else:
        view = engine.snapshot(Horizon(now, now))
        book = Experience(view, event)
        rules = Rules(book)
        result = _read(book, rules, params)
    engine.validate(view)
    return dict(
        head=view.head,
        editable=editable,
        preferences_enabled={PREFERENCE, CHOICE} <= view.enabled,
        rules_enabled=rules.enabled,
        gaps_enabled=GAP in view.enabled,
        skills_enabled=SKILL_PARTS <= view.enabled,
        availability=digest(
            [
                sorted(book.sources),
                list(book.lessons),
                list(book.nominations),
                rules.states,
            ]
        ),
        pending=sum(d.state == "pending" for d in book.nominations.values()),
        **result,
    )
