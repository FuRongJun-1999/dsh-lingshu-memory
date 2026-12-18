"""单轮、只读的想起建议。宿主绑定范围、选择通道并在真正采用后记下回执。"""

import re
from dataclasses import dataclass

from ..kernel import Horizon, Scope
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, instant, keys, text
from . import inquiry, planning_rules, reconstruction, verification
from .planner import Board
from .search import clean
from .work_view import Tree

_SILENT = re.compile(
    r"取消|撤回|改期|改到|延期|推迟|作废|已完成|不去了|静默|闭嘴|翻旧账|"
    r"(?:(?<!特)别|勿|不要|不用|不必|不许|禁止|不想|停止|暂停|无需|不准|不再).{0,20}"
    r"(?:提(?!交|前|供|取|高)|说|讲|问|聊|记|打扰|通知|推送|再发|联想|回忆|安排|继续)"
)
_WORK = re.compile(r"继续|接着|进度|下一步|上次做到|做到哪|进展|卡在哪|接下来")
_CALENDAR = re.compile(
    r"早安|早上好|早啊|起床|刚醒|出门|出发|动身|行程|安排|约定|日程|提醒|待办|今天有|今天要"
)
_CHANNELS = {"work", "calendar", "association"}


@dataclass(frozen=True)
class Cue:
    scope: Scope
    event: str
    message: str
    channels: tuple[str, ...] = ()
    topics: tuple[str, ...] = ()
    related: tuple[str, ...] = ()
    seen: tuple[str, ...] = ()
    silent: bool = False
    subject: str | None = None

    def __post_init__(self):
        """功能名：固定单轮宿主策略和触发线索。
        适用条件：事项、许可通道、可跨入的事项和可联想话题由宿主指定。
        子功能：限制文字、范围、话题及已采用标识的数量，默认关闭所有通道。
        不适用条件：不得把模型生成的许可、角色或事项直接当作可信配置。
        """
        check(type(self.scope) is Scope and text(self.event, 96), "scope")
        check(text(self.message, 4000) and type(self.silent) is bool, "cue")
        check(keys(self.channels, 3) and set(self.channels) <= _CHANNELS, "channels")
        check(keys(self.seen, 128), "seen")
        for group in (self.topics, self.related):
            check(
                type(group) is tuple
                and len(group) <= 16
                and all(text(x, 96) for x in group)
                and len(set(group)) == len(group),
                "selection",
            )
        check(
            self.event not in self.related
            and all(len(clean(t)) >= 2 for t in self.topics),
            "selection",
        )


@dataclass(frozen=True)
class Preview:
    status: str
    channel: str | None = None
    payload: str = ""
    marker: str | None = None
    bytes_used: int = 0
    tokens_used: int | None = None


def _work(view, cue, now):
    """功能名：从工作树恢复当前任务。
    适用条件：询问进度或续接，当前事项已固定，图书馆工作部件启用。
    子功能：复算前提、等待、结案和版本，只在既有工作树允许时显示下一步。
    不适用条件：不传其他分支、候选人或回报原文，不授予执行权限。
    """
    if not {("library", k) for k in ("workpoint", "goal", "schedule")} <= view.enabled:
        return "unavailable", None
    tree = Tree(Board(view), cue.event, now)
    if not tree.current:
        return ("blocked" if tree.pin else "unbound"), None
    context = tree.context(tree.current)
    details = {k: context[k] for k in ("status", "gaps", "next", "wait", "version")}
    details["pin"] = tree.pin.ident
    return tree.current, details


def _marker(cue, channel, target, details):
    """功能名：区分同一天不同提醒。
    适用条件：建议已对应具体事项、版本和触发种类。
    子功能：隔离持有人和对象，排除读表时钟，改期后生成新标识。
    不适用条件：不作为授权或已读证明。
    """
    return digest(
        [
            cue.scope.project,
            cue.scope.owner,
            cue.event,
            channel,
            cue.subject,
            target,
            details,
        ]
    )


def _calendar(view, cue, now):
    """功能名：按当天时间和四象限选择已登记的安排。
    适用条件：宿主允许检查日历，消息具有问候、出发或日程线索。
    子功能：分开准备日和承诺期限，只选今天未过时的有效节点，先看紧迫时刻再看象限。
    不适用条件：不把日记发生日当作任务，不发过期、未生效、处理完的准备项或缺证约定。
    """
    board = Board(view)
    today = now.astimezone(planning_rules.ZONE).date()
    choices = []
    for ident, n in board.notes.items():
        if n.event != cue.event or ident not in board.ready:
            continue
        row, _ = board.item(n, now)
        if row["status"] != "pending" or "parent" in row["gaps"]:
            continue
        settings = row["settings"]
        slots = [("due", n.due)]
        if settings["day"] and not settings["handled"]:
            slots.append(
                ("plan", planning_rules.moment(settings["day"], settings["time"]))
            )
        for kind, at in slots:
            if not at or at < now or at.astimezone(planning_rules.ZONE).date() != today:
                continue
            choices.append(
                (at, row["quadrant"], ident, kind, row["version"], settings["time"])
            )
    skipped = "no_match"
    for at, quad, ident, kind, version, clock in sorted(choices):
        note = board.notes[ident]
        if note.kind == "promise" and not reconstruction.current(view, note):
            skipped = "blocked"
            continue
        details = {
            "kind": kind,
            "day": str(today),
            "at": at if kind == "due" or clock else None,
            "quadrant": quad,
            "plan": version if kind == "plan" else None,
        }
        if _marker(cue, "calendar", ident, details) not in cue.seen:
            return ident, details
        if skipped != "blocked":
            skipped = "duplicate"
    return skipped, None


def _associate(view, cue, topic):
    """功能名：沿显式关系追查话题。
    适用条件：本轮命中一个已获准话题，宿主指定允许走到的事项。
    子功能：复用主动补证，最多两跳，检查连接与条目，排除同名、多解和截断。
    不适用条件：不以关联线索替代原事项前提，不通过原聊天绕过已取消的日程。
    """
    request = inquiry.Request(
        cue.event,
        conditions=(inquiry.Condition(topic),),
        related=cue.related,
        max_depth=2,
        max_steps=16,
        max_hits=8,
    )
    trail = inquiry.trace(view, request, all_routes=True)
    if trail.truncated:
        return "limit", None
    matches = [(k, s) for s in trail.searches for k in s.leads]
    if not matches:
        return "no_match", None
    if len(matches) != 1:
        return "ambiguous", None
    ident, search = matches[0]
    n = view.live[ident]
    if (n.part, n.kind) not in {
        ("library", "claim"),
        ("library", "method"),
        ("contacts", "preference"),
        ("contacts", "profile"),
    }:
        return "blocked", None
    return ident, {"topic": topic, "via": search.via, "lead_only": True}


def _select(view, cue, now, message):
    """功能名：按问题选择一条读取路线。
    适用条件：本轮通过静默与授权检查。
    子功能：先处理明确的工作续接，其次查当天日历，再检查有许可的主题。
    不适用条件：已触发路线缺证时不拿无关材料替补，不对通道以外的内容搜索。
    """
    if "work" in cue.channels and _WORK.search(message):
        return "work", *_work(view, cue, now)
    if "calendar" in cue.channels and _CALENDAR.search(message):
        return "calendar", *_calendar(view, cue, now)
    if "association" in cue.channels:
        topics = [t for t in cue.topics if clean(t) in message]
        if len(topics) > 1:
            return "association", "ambiguous", None
        if topics:
            return "association", *_associate(view, cue, topics[0])
    return None, "no_match", None


def _preview(view, cue, choice, permit, max_bytes, max_tokens, count_tokens):
    """功能名：只给宿主一份有来源的预览。
    适用条件：已有本轮选择，宿主复核该组版本的提及资格。
    子功能：同一视图展开整组依据，核对连接与版本许可，整包计量，按本轮采用记录去重。
    不适用条件：不截断原文，未采用不消耗提醒，已给过建议不等于已经执行。
    """
    channel, target, details = choice
    if details is None:
        return Preview(target, channel)
    n = view.live[target]
    witnesses = {}
    if target not in view.readable(n.event, witnesses=witnesses):
        return Preview("blocked", channel)
    req = verification.Request(
        cue.scope, n.event, n.title.strip(), view.horizon, pin=target
    )
    raw = verification._assemble(view, req, "found", [target], [], witnesses, max_bytes)
    if raw is None:
        return Preview("budget", channel)
    evidence = loads(raw)
    ids = [s["id"] for s in evidence["sources"]]
    ids.extend(details.get("via", ()))
    ids.extend(details[k] for k in ("plan", "pin", "version") if details.get(k))
    refs = tuple(dict.fromkeys(ids))
    if permit(cue, channel, refs) is not True:
        return Preview("denied")
    marker = _marker(cue, channel, target, details)
    if channel != "work" and marker in cue.seen:
        return Preview("duplicate", channel)
    body = canonical(
        {
            "channel": channel,
            "action_authorized": False,
            "detail": details,
            "evidence": evidence,
        }
    )
    size = len(body.encode("utf8"))
    if size > max_bytes:
        return Preview("budget", channel)
    tokens = None
    if count_tokens is not None:
        tokens = count_tokens(body)
        check(type(tokens) is int and tokens >= 0, "meter")
        if max_tokens is not None and tokens > max_tokens:
            return Preview("budget", channel)
    if permit(cue, channel, refs) is not True:
        return Preview("denied")
    return Preview("suggest", channel, body, marker, size, tokens)


def route(
    engine,
    cue,
    *,
    now,
    authorize,
    permit,
    expected=None,
    max_bytes=8192,
    max_tokens=None,
    count_tokens=None,
):
    """功能名：在一次会话轮次中按条件想起材料。
    适用条件：可信宿主提供当前时钟、事项授权与逐组提及许可，两项均需明确允许。
    子功能：静默优先，固定双时间和启用范围，按需调用现有部件，交付前复查授权及账本。
    不适用条件：不监听系统时钟，不自动发消息、登记采用或执行任务。没有跨会话默认许可。
    """
    check(type(cue) is Cue and cue.scope == engine.scope, "scope")
    check(instant(now), "time")
    check(callable(authorize) and callable(permit), "authorization")
    check(type(max_bytes) is int and 0 <= max_bytes <= 262144, "budget")
    check(
        max_tokens is None or type(max_tokens) is int and 0 <= max_tokens <= 262144,
        "budget",
    )
    check(count_tokens is None or callable(count_tokens), "meter")
    message = clean(cue.message)
    if cue.silent or not cue.channels or _SILENT.search(message):
        return Preview("quiet")
    enabled = engine.registry.enabled
    if authorize(cue, enabled) is not True:
        return Preview("denied")
    if max_tokens is not None and count_tokens is None:
        return Preview("meter_unavailable")
    view = engine.snapshot(Horizon(now, now, cue.subject))
    check(view.scope == cue.scope and view.enabled == enabled, "scope")
    check(expected is None or expected == view.head, "stale_snapshot")
    result = _preview(
        view,
        cue,
        _select(view, cue, now, message),
        permit,
        max_bytes,
        max_tokens,
        count_tokens,
    )
    if authorize(cue, enabled) is not True:
        return Preview("denied")
    engine.validate(view)
    return result
