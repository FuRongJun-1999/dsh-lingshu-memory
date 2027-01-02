"""工作台热层的操作规则。查询和反馈只产生使用记录，不签发事实回执。"""

from datetime import timedelta

from ..kernel.model import check, key, parse_time
from . import heat
from .matching import clean

FIELDS = {
    "enable": (),
    "pause": (),
    "clear": (),
    "drop": ("id",),
    "reset": ("target",),
    "touch": ("token", "target", "kind"),
    "feedback": ("ticket", "target", "kind"),
    "unresolved": ("ticket",),
    "search": ("token", "query", "warm"),
}
MANAGE = frozenset({"enable", "pause", "drop", "reset", "clear"})
LIFETIME = timedelta(minutes=30)


def validate(state):
    """功能名：检查可选记录的开关和明细。
    适用条件：宿主已核对本机资料库和文件摘要。
    子功能：限定字段与类型，逐条复核搜索条件和信号。
    不适用条件：不授权查看任何一条历史。
    """
    check(
        type(state) is dict
        and set(state) == {"enabled", "epoch", "rows"}
        and type(state["enabled"]) is bool
        and key(state["epoch"]),
        "heat_data",
    )
    heat.validate(state["rows"])


def request(state, args):
    """功能名：限定操作及其前提。
    适用条件：调用者已提交当前开关版本，查看状态除外。
    子功能：拒绝多余参数、旧页面、暂停期间的新增使用和非法标识。
    不适用条件：不替代工作台的身份、账本及日期检查。
    """
    check(type(args) is dict, "heat_request")
    action = args.get("action")
    if args == {"action": "inspect"}:
        return "inspect"
    check(
        type(action) is str
        and action in FIELDS
        and set(args) == {"action", "epoch", *FIELDS[action]},
        "heat_request",
    )
    check(args["epoch"] == state["epoch"], "heat_changed")
    if action not in ("enable", "clear", "drop", "reset"):
        check(state["enabled"], "heat_off")
    for field in ("ticket", "target", "id", "token"):
        if field in args and not (
            field == "token" and action == "search" and args[field] is None
        ):
            check(key(args[field]), "heat_request")
    if action == "search":
        check(type(args["warm"]) is bool, "heat_request")
    return action


def manage(state, args, visible, new_epoch):
    """功能名：切换、暂停或清理使用记录。
    适用条件：已核对工作台提供的开关版本。
    子功能：逐条清理只限当前可见项，整库清空同时关闭记录，变更后让旧回执失效。
    不适用条件：不改动原件、正式笔记或用户手工保存的检索。
    """
    action = args["action"]
    if action == "drop":
        check(any(r["id"] == args["id"] for r in visible), "heat_missing")
        state["rows"] = [r for r in state["rows"] if r["id"] != args["id"]]
    elif action == "reset":
        target = args["target"]
        check(any(target in r["marks"] for r in visible), "heat_missing")
        for r in visible:
            r["marks"].pop(target, None)
        state["rows"] = [r for r in state["rows"] if r["query"] or r["marks"]]
    elif action == "clear":
        state.update(enabled=False, rows=[])
    else:
        check(
            action in ("enable", "pause") and state["enabled"] != (action == "enable"),
            "heat_changed",
        )
        state["enabled"] = action == "enable"
    state["epoch"] = new_epoch


def recent(rows, now):
    """功能名：在下一次明确写入时淘汰过期使用。
    适用条件：已有独立记录和当前时间。
    子功能：按记录建立时间保留九十天以内的各部件记录。
    不适用条件：不在只读查询中写文件，也不因暂时没有查看权限删除内容。
    """
    return [r for r in rows if now - parse_time(r["at"]) < heat.KEEP]


def append(state, view, now, token, query, result, marks):
    """功能名：把本次使用加入有限历史。
    适用条件：持有人已经开启记录且提交了全新标识。
    子功能：记录检索条件和结果类型，保留有限的直接使用反馈。
    不适用条件：不存答案、正文或结果列表。
    """
    state["rows"].append(
        {
            "id": token,
            "at": now.isoformat(),
            "parts": heat.audience(view),
            "query": query,
            "result": result,
            "marks": marks,
            "unresolved": False,
        }
    )
    state["rows"] = state["rows"][-heat.CAPACITY :]


def touch(state, view, now, args):
    """功能名：在原件上主动登记提及或联想。
    适用条件：持有人查看的是当前可读原件。
    子功能：按独立标识去重，联想只计弱信号。
    不适用条件：页面自动打开、列表曝光和后台召回都不能直接算用上。
    """
    k, kind, token = args["target"], args["kind"], args["token"]
    check(kind in ("mention", "associate"), "heat_kind")
    mark = heat.signal(view, k, kind, now)
    prior = next((r for r in state["rows"] if r["id"] == token), None)
    if prior:
        check(
            prior["parts"] == heat.audience(view)
            and prior["result"] == "direct"
            and prior["marks"].get(k, {}).get("kind") == kind,
            "token_conflict",
        )
        return False
    append(state, view, now, token, None, "direct", {k: mark})
    return True


def search(state, view, now, token, query, result):
    """功能名：为主动搜索建立反馈范围。
    适用条件：本次结果来自当前账本的实际检索。
    子功能：只在完整且唯一的题名命中时记录微弱提及，限定可反馈的原件。
    不适用条件：不把结果曝光计为使用，不接受猜测的其他编号。
    """
    outcome = result["outcome"]
    eligible = frozenset(
        k
        for k, f in result["flags"].items()
        if f["readable"] and not f["dispute"] and k in view.readable()
    )
    marks = {}
    if outcome == "found" and not result["disputed"]:
        q = clean(query["phrase"])
        matches = [k for k in view.readable() if clean(view.live[k].title) == q]
        if len(matches) == 1 and matches[0] in eligible:
            k = matches[0]
            marks[k] = heat.signal(view, k, "exact", now)
    append(state, view, now, token, query, outcome, marks)
    return eligible


def feedback(view, now, args, visible, eligible):
    """功能名：对真实搜索回执追加反馈。
    适用条件：持有人仍处于发起搜索的工作台、版本与半小时内。
    子功能：每个版本只留一个最强信号，人工纠正优先，明确未解决可重新标记。
    不适用条件：结果受限或需要消歧时不能以未解决推断知识缺口。
    """
    r = next((r for r in visible if r["id"] == args["ticket"] and r["query"]), None)
    check(r is not None and now - parse_time(r["at"]) < LIFETIME, "heat_ticket")
    if args["action"] == "unresolved":
        check(r["result"] not in ("limited", "ambiguous"), "heat_limited")
        r["unresolved"] = True
        return
    k, kind = args["target"], args["kind"]
    check(k in eligible, "heat_target")
    check(kind in ("open", "mention", "associate", "used", "wrong"), "heat_kind")
    marks = r["marks"]
    check(k in marks or len(marks) < 16, "heat_limit")
    old = marks.get(k, {}).get("kind")
    if kind == "used":
        r["unresolved"] = False
    if (
        kind == old
        or (kind not in ("used", "wrong") and old in ("used", "wrong", "mention"))
        or (kind == "open" and old == "associate")
    ):
        return
    marks[k] = heat.signal(view, k, kind, now)


def backup_signals(state, view, now, *, exporting, epoch):
    """功能名：核对和提取可保留的使用摘要。适用条件：持有人已允许的本机核验或备份准备。
    子功能：按现行版本、有效期及来源筛选，拒绝携带原始查询的来件。不适用条件：不读写文件，不推测授权。
    """
    from ..kernel.ledger import digest
    validate(state)
    if not exporting:
        seen = set()
        check(state["enabled"] or not state["rows"], "backup_invalid")
        for row in state["rows"]:
            check(row["query"] is None and row["result"] == "direct" and not row["unresolved"],
                  "backup_invalid")
            (target, mark), = row["marks"].items()
            check(target not in seen and row["at"] == mark["at"] and mark["kind"] != "exact"
                  and row["id"] == digest(["summary", target, mark]), "backup_invalid")
            seen.add(target)
        return state
    latest = {}
    if state["enabled"]:
        for row in heat.visible(view, state["rows"], now):
            for target, mark in row["marks"].items():
                if mark["kind"] not in {"used", "mention", "wrong", "associate", "open"}:
                    continue
                if target not in latest or latest[target]["at"] < mark["at"]:
                    latest[target] = dict(id=digest(["summary", target, mark]), at=mark["at"],
                                          parts=row["parts"], query=None, result="direct",
                                          marks={target: mark}, unresolved=False)
    state = dict(enabled=state["enabled"], epoch=epoch,
                 rows=sorted(latest.values(), key=lambda row: row["at"])[-heat.CAPACITY:])
    validate(state)

    return state
