"""本机持有人的交接核对单。单子声明所需原件，永远不充当原件。"""

from dataclasses import asdict, replace

from ..kernel import Change, Horizon, Ledger, View
from ..kernel.ledger import canonical
from ..kernel.model import check, key, text
from ..kernel.proof import closure
from .catalog_records import annotation, decode
from .project_recall import MAX_KEYS, _evidence
from .matching import clean

ACTIONS = frozenset(
    {
        "checklists",
        "save_checklist",
        "retire_checklist",
        "preview_checklist",
        "read_checklist",
    }
)
KIND = ("library", "checklist")
# 与保存后的编号等长，使预览的预算边界一致。星号不是合法编号。
DRAFT = "*" * (len("checklist-") + 32)


def _needs(rows):
    """功能名：核对持有人声明的必查条件。
    适用条件：按顺序声明一至六个不同的完整标题。
    子功能：校验整名、事实和规则，只有规则可以附确认过的原件编号。
    不适用条件：不接受空白标题、重复要求、任意筛选器或自带答案。
    """
    check(type(rows) is list and 1 <= len(rows) <= MAX_KEYS, "checklist_fields")
    seen = set()
    for row in rows:
        check(
            type(row) is dict
            and set(row) in ({"title", "kind"}, {"title", "kind", "pin"})
            and text(row["title"], 96)
            and row["title"].strip() == row["title"]
            and row["kind"] in ("fact", "rule")
            and ("pin" not in row or (row["kind"] == "rule" and key(row["pin"]))),
            "checklist_fields",
        )
        name = clean(row["title"])
        check(name and name not in seen, "checklist_duplicate")
        seen.add(name)
    return rows


def _bindings(view):
    """功能名：保持旧核对单的部件与证据类型绑定。
    适用条件：保存或回读本人交接核对单。
    子功能：仅排除内置部件新增的日程、经历核对与工作现场管理类型，沿用旧版排序。
    不适用条件：不放宽其他插件种类绑定，不允许日程和工作现场充当证据。
    """
    return [
        list(pair)
        for pair in sorted(view.enabled)
        if pair not in (("library", "workpoint"), ("diary", "episode"))
        and (pair[1] != "schedule" or pair[0] not in ("library", "diary", "contacts"))
    ]


def _sheets(view, event):
    """功能名：列出同一事项下可打开的当前核对单。
    适用条件：本机持有人启用了图书馆，已指定完整事项名。
    子功能：检查登记来源和格式，核对部件及其记录种类，排除旧版与归档。
    不适用条件：不返回其他范围的清单，不把控制记录加入证据池。
    """
    check(KIND in view.enabled, "unavailable")
    parts = _bindings(view)
    for row in view.controls:
        n = row.note
        if (
            (n.part, n.kind) != KIND
            or n.event != event
            or row.state != "live"
            or row.archived
        ):
            continue
        data = decode(view.scope, row)
        check(
            type(data) is dict and set(data) == {"parts", "needs"}, "checklist_fields"
        )
        if data["parts"] == parts:
            yield row, _needs(data["needs"])


def _sheet(view, event, ident):
    """功能名：按固定编号打开一份核对单。
    适用条件：事项、部件和版本必须与保存时一致。
    子功能：按当前可见控制记录定位，失配统一要求检查绑定。
    不适用条件：不自动切换到新单或其他同名单。
    """
    check(key(ident), "checklist_unavailable")
    selected = next((s for s in _sheets(view, event) if s[0].note.id == ident), None)
    check(selected is not None, "checklist_unavailable")
    return selected


def _decide(need, matches, view, ready):
    """功能名：判定一项要求是否有可用原件。
    适用条件：只检查本事项未归档的同名当前记录。
    子功能：先判冲突、重名与依据，区分缺原件和缺规则，规则须明确选定当前陈述原件。
    不适用条件：不把正文提及当成同名决定，不把观察、转述和推测升级为执行约定。
    """
    rule = need["kind"] == "rule"
    if not matches:
        return ("missing_rule" if rule else "missing_fact"), None
    if any(k in view.disputes for k in matches):
        return "disputed", None
    if len(matches) != 1:
        return "ambiguous", None
    target = matches[0]
    if target not in ready:
        return "needs_evidence", None
    if rule:
        n = view.live[target]
        if not n.root or n.origin != "stated":
            return "needs_rule_source", None
        if target != need.get("pin"):
            return "confirm_rule", target
    return "found", target


def _resolve(engine, view, event, needs):
    """功能名：在同一个事项和适用对象内逐项核对。
    适用条件：声明已校验，查询使用同一快照和时点。
    子功能：精确匹配题名，排除未通过的原件，再从剩余记录重建有根的替代依据。
    不适用条件：不跨对象合并临时例外，不从未声明的任务推断缺少什么。
    """
    # 题名会折叠大小写，对象名却按原名生效。仅折叠后才相符时，不能退回默认值。
    titles = [clean(need["title"]) for need in needs]
    subjects = {
        row.subject
        for row in view.history
        if row.note.event == event and row.state == "conditional" and row.subject
    }
    selected = set()
    for subject in subjects:
        normalized = clean(subject)
        for title, need in zip(titles, needs, strict=True):
            if normalized in title:
                if subject not in need["title"]:
                    return view, [("ambiguous", None)] * len(needs), {}
                selected.add(subject)
    if len(selected) > 1:
        return view, [("ambiguous", None)] * len(needs), {}
    focused = view
    if selected:
        focused = engine.snapshot(replace(view.horizon, subject=selected.pop()))
        check(focused.head == view.head, "stale_snapshot")
    by_title = {}
    for k, n in focused.live.items():
        if n.event == event and not focused.editions[k].archived:
            by_title.setdefault(clean(n.title), []).append(k)
    ready = focused.readable(event)
    blocked, decisions = set(), []
    for need in needs:
        matches = by_title.get(clean(need["title"]), [])
        status, target = _decide(need, matches, focused, ready)
        decisions.append((status, target))
        if status != "found":
            blocked.update(matches)
    # 未确认的条件也不能作为另一项的间接依据。按原投影顺序重算，保持路径可重放。
    pool = {k: n for k, n in focused.live.items() if k in ready}
    witnesses = {}
    still_ready = closure(pool, blocked, witnesses=witnesses)
    return (
        focused,
        [
            ("needs_evidence", None)
            if state == "found" and k not in still_ready
            else (state, k)
            for state, k in decisions
        ],
        witnesses,
    )


def _pack(view, event, ident, needs, decisions, witnesses, budget):
    """功能名：按整包字节选取尽可能多的完整条件。
    适用条件：至多六个要求，每个可读原件已有一条有根路径。
    子功能：枚举至多六十四个子集，优先覆盖更多要求，其次少用字节，再按声明顺序打破平局。
    不适用条件：不拆正文，不寻求所有替代论证的最省组合，不把漏读当作否定。
    """
    check(type(budget) is int and 256 <= budget <= 65536, "budget")
    results, options, sizes = [], [], {}
    for i, ((status, target), need) in enumerate(zip(decisions, needs, strict=True)):
        row = {"title": need["title"], "kind": need["kind"], "status": status}
        results.append(row)
        if status != "found":
            continue
        row["status"] = "budget"
        group = _evidence(view, target, witnesses, budget)
        if group is not None:
            options.append((i, target, group))
            for k, source in group.items():
                if k not in sizes:
                    sizes[k] = len(canonical(source).encode("utf8"))

    best = None
    answer = {"status": "budget"}
    for mask in range(1 << len(options)):
        slots = list(results)
        sources, chosen = {}, []
        for bit, (i, target, group) in enumerate(options):
            if mask & (1 << bit):
                chosen.append(i)
                slots[i] = dict(slots[i], status="found", id=target)
                sources.update(group)
        packet = {
            "head": view.head,
            "event": event,
            "checklist": ident,
            "status": "complete" if len(chosen) == len(needs) else "incomplete",
            "results": slots,
            "sources": [],
        }
        # 空数组的方括号已计费，只补去重原件及原件之间的逗号。
        size = len(canonical(packet).encode("utf8"))
        size += sum(sizes[k] for k in sources) + max(0, len(sources) - 1)
        score = (-len(chosen), size, chosen)
        if size <= budget and (best is None or score < best):
            packet["sources"] = list(sources.values())
            best, answer = score, packet
    check(len(canonical(answer).encode("utf8")) <= budget, "budget")
    return answer


def read(engine, *, event, ident, now, max_bytes=8192, expected=None):
    """功能名：为已绑定的只读入口生成一份交接回执。
    适用条件：本机库、部件和事项由启动者提供，核对单必须仍是当前版本。
    子功能：在同一时点复查规则与原件，完整计费，并在交付前再次核对账本。
    不适用条件：不公开候选编号，不因材料齐备就授权执行或断言答案正确。
    """
    check(text(event, 96), "event")
    view = engine.snapshot(Horizon(now, now))
    check(expected is None or view.head == expected, "stale_snapshot")
    _, needs = _sheet(view, event, ident)
    focused, decisions, witnesses = _resolve(engine, view, event, needs)
    result = _pack(focused, event, ident, needs, decisions, witnesses, max_bytes)
    engine.validate(view)
    return result


def _edit(engine, action, args, expected, now):
    """功能名：由持有人保存、换版或停用本机核对单。
    适用条件：当前启用图书馆，写入带原版本及唯一操作标记。
    子功能：由工作流验证规则编号，保存成控制记录。重试按原批次重建并由账本比较全请求。
    不适用条件：不自动核准候选，不把旧单指向新规则，不把操作标记当成权限。
    """
    event, token = args["event"], args["token"]
    log = engine._load()
    receipt = log.lookup(token)
    replay = receipt["status"] == "committed"
    if replay:
        i = receipt["revision"] - 1
        now = log.commits[i].known
        log = Ledger(log.scope, log.commits[:i])
    check(log.head == expected, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    check(KIND in view.enabled, "unavailable")
    if action == "retire_checklist":
        _sheet(view, event, args["id"])
        edit = Change("withdraw", args["id"])
    else:
        name, needs = args["name"], _needs(args["needs"])
        check(text(name, 48) and name.strip() == name, "checklist_fields")
        previous, at = args.get("previous"), now
        if previous is not None:
            row, _ = _sheet(view, event, previous)
            at = row.note.occurred
        check(
            all(
                row.note.id == previous or clean(row.note.title) != clean(name)
                for row, _ in _sheets(view, event)
            ),
            "checklist_name",
        )
        if not replay:
            _, decisions, _ = _resolve(engine, view, event, needs)
            for need, decision in zip(needs, decisions, strict=True):
                if "pin" in need:
                    check(decision == ("found", need["pin"]), "checklist_pin")
        body = {"parts": _bindings(view), "needs": needs}
        edit = annotation(view.scope, token, *KIND, name, event, at, body, previous)
    return asdict(engine.submit((edit,), expected=expected, token=token, known=now))


def run(engine, action, args, *, expected, now):
    """功能名：核对交接工作流的动作和参数。
    适用条件：持有人通过本机界面或工作台命令传入明确事项和账本摘要。
    子功能：隔离预览与写入，仅在本人预览中附上可打开核准的候选编号。
    不适用条件：外部工具只能走固定编号的只读入口，不接收本机草稿。
    """
    required, optional = {
        "checklists": (set(), set()),
        "preview_checklist": ({"needs"}, {"max_bytes"}),
        "read_checklist": ({"id"}, {"max_bytes"}),
        "save_checklist": ({"name", "needs", "token"}, {"previous"}),
        "retire_checklist": ({"id", "token"}, set()),
    }[action]
    required.add("event")
    check(
        required <= args.keys() <= required | optional and text(args["event"], 96),
        "fields",
    )
    check(type(expected) is str, "stale_snapshot")
    if action in ("save_checklist", "retire_checklist"):
        return _edit(engine, action, args, expected, now)
    event, budget = args["event"], args.get("max_bytes", 8192)
    if action == "read_checklist":
        return read(
            engine,
            event=event,
            ident=args["id"],
            now=now,
            max_bytes=budget,
            expected=expected,
        )
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    check(KIND in view.enabled, "unavailable")
    if action == "checklists":
        result = {
            "sheets": [
                {"name": r.note.title, "id": r.note.id, "needs": needs}
                for r, needs in _sheets(view, event)
            ]
        }
    else:
        needs = _needs(args["needs"])
        active, states, witnesses = _resolve(engine, view, event, needs)
        packet = _pack(active, event, DRAFT, needs, states, witnesses, budget)
        result = {
            "packet": packet,
            "bytes": len(canonical(packet).encode("utf8")),
            "candidates": [
                k if status == "confirm_rule" else None for status, k in states
            ],
        }
    engine.validate(view)
    return result
