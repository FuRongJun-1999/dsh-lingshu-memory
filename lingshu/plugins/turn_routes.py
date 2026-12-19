"""工作树、当天日程和关联话题的选择。各通道共用同一份可读视图。"""

from bisect import bisect_left
from collections import defaultdict
from copy import copy
from datetime import timezone

from ..kernel.ledger import digest
from . import inquiry, planning_rules, reconstruction
from .planner import Board
from .work_view import Tree

_LEADS = {
    ("library", "claim"),
    ("library", "method"),
    ("contacts", "preference"),
    ("contacts", "profile"),
}


def _work(view, cue, now, board):
    """功能名：从工作树恢复当前任务。
    适用条件：询问进度或续接，当前事项已固定，图书馆工作部件启用。
    子功能：按计划时区复算前提、等待、结案和版本，只在既有工作树允许时显示下一步。
    不适用条件：不传其他分支、候选人或回报原文，不授予执行权限。
    """
    if not {("library", k) for k in ("workpoint", "goal", "schedule")} <= view.enabled:
        return "unavailable", None
    tree = Tree(board, cue.event, now)
    if not tree.current:
        return ("blocked" if tree.pin else "unbound"), None
    context = tree.context(tree.current)
    details = {k: context[k] for k in ("status", "gaps", "next", "wait", "version")}
    details["pin"] = tree.pin.ident
    return tree.current, details


def marker(cue, channel, target, details):
    """功能名：区分提醒对象、真实改期与显示时区。
    适用条件：建议已对应具体事项、版本和触发种类。
    子功能：隔离持有人和对象，日历按原件、准备版本及种类去重，排除展示时间和象限变化。
    不适用条件：不作为授权或已读证明。
    """
    if channel == "calendar":
        # Dates and UTC offsets are display choices. A replacement has its
        # own target ID and a rescheduled preparation its own plan version.
        details = (details["kind"], details["plan"])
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


class _Calendar:
    """一个视图和显示时区共用一份日目录。仅存时刻与引用，不存本轮结论。"""

    def __init__(self, board, cue, now):
        """功能名：把获准提醒按显示日编入目录。
        适用条件：同一版本、对象、计划时区和视图有效期内第一次读取日历，或显示时区改变。
        子功能：分列尚待处理的准备和承诺，按当地日期分组并按绝对时刻排序。
        不适用条件：不把日记发生日当作任务，不跨授权范围或可见性边界复用。
        """
        self.zone = cue.zone
        self.days = defaultdict(list)
        for ident, note in board.notes.items():
            if note.event != cue.event or ident not in board.ready:
                continue
            row, _ = board.item(note, now)
            if row["status"] != "pending" or "parent" in row["gaps"]:
                continue
            settings = row["settings"]
            slots = [("due", note.due)]
            if settings["day"] and not settings["handled"]:
                slots.append(
                    (
                        "plan",
                        planning_rules.moment(
                            settings["day"], settings["time"], zone=cue.plan_zone
                        ),
                    )
                )
            for kind, at in slots:
                if at is not None:
                    self.days[at.astimezone(self.zone).date()].append(
                        (at.astimezone(timezone.utc), ident, kind)
                    )
        for bucket in self.days.values():
            bucket.sort()

    def choose(self, view, cue, now, board, limit):
        """功能名：按当天时间和四象限选择已登记的安排。
        适用条件：已获日历许可，消息具有问候、出发或日程线索。
        子功能：二分跳过已过时刻，限量重查今天的象限、改期、取消和冷却。
        不适用条件：不交付截断候选、过期安排或缺证约定，不能代替实际结案。
        """
        today = now.astimezone(self.zone).date()
        slots = self.days.get(today, ())
        start = bisect_left(slots, (now.astimezone(timezone.utc),))
        if len(slots) - start > limit:
            return "limit", None
        choices = []
        for at, ident, kind in slots[start:]:
            row, _ = board.item(board.notes[ident], now)
            choices.append(
                (
                    at,
                    row["quadrant"],
                    ident,
                    kind,
                    row["version"],
                    row["settings"]["time"],
                )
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
                "at": at.astimezone(self.zone) if kind == "due" or clock else None,
                "quadrant": quad,
                "plan": version if kind == "plan" else None,
            }
            if marker(cue, "calendar", ident, details) not in cue.seen:
                return ident, details
            if skipped != "blocked":
                skipped = "duplicate"
        return skipped, None


def _associate(view, cue, aliases, limit):
    """功能名：沿显式关系追查话题。
    适用条件：本轮命中一个已获准话题，宿主指定允许走到的事项。
    子功能：复用主动补证，最多两跳，受本轮候选额限制；先按可交付种类过滤并按条目去重，再判多解。
    不适用条件：不以关联线索替代原事项前提，不通过原聊天绕过已取消的日程。
    """
    request = inquiry.Request(
        cue.event,
        conditions=tuple(inquiry.Condition(t) for t in aliases),
        related=cue.related,
        max_depth=2,
        max_steps=16,
        max_hits=min(8, limit),
    )
    trail = inquiry.trace(view, request, all_routes=True)
    if trail.truncated:
        return "limit", None
    matches = [(k, s) for s in trail.searches for k in s.leads]
    if not matches:
        return "no_match", None
    eligible = {}
    for ident, search in matches:
        note = view.live[ident]
        if (note.part, note.kind) in _LEADS:
            eligible.setdefault(ident, search)
    if not eligible:
        return "blocked", None
    if len(eligible) != 1:
        return "ambiguous", None
    ident, search = next(iter(eligible.items()))
    return ident, {"topic": search.condition.term, "via": search.via, "lead_only": True}


class Routes:
    """仅保存一个有效视图内的候选，过期或撤权时整组丢弃。"""

    def __init__(self):
        """功能名：建立尚未读取内容的选择器。
        适用条件：会话首次启动，或投影、身份、授权随读请求失效。
        子功能：隔离工作板、当天目录和显式话题的缓存。
        不适用条件：不可替代来源核对和交付许可。
        """
        self.board = None
        self.calendar = None
        self.explicit = {}

    def select(
        self, view, cue, now, signals, topics, max_candidates, predicted, index, lexicon
    ):
        """功能名：按问题在已许可的通道间回退。
        适用条件：消息具有相应意图，且使用同一个完整视图。
        子功能：工作未绑定或无结果再试日历和联想，保留第一条空结果供定位。
        不适用条件：不因冲突、重复、截断、缺证、拒绝或预算不足改道。
        """
        empty = None
        if (
            signals.work
            and "work" in cue.channels
            or signals.calendar
            and "calendar" in cue.channels
        ):
            if self.board is None:
                self.board = Board(view, plan_zone=cue.plan_zone)
            board = copy(self.board)
            board.view = view
        if signals.work and "work" in cue.channels:
            choice = ("work", *_work(view, cue, now, board))
            if choice[2] is not None or choice[1] not in ("unbound", "unavailable"):
                return choice
            empty = choice
        if signals.calendar and "calendar" in cue.channels:
            if self.calendar is None or self.calendar.zone != cue.zone:
                self.calendar = _Calendar(board, cue, now)
            choice = (
                "calendar",
                *self.calendar.choose(view, cue, now, board, max_candidates),
            )
            if choice[2] is not None or choice[1] != "no_match":
                return choice
            empty = empty or choice
        if len(topics) > 1:
            return "association", "ambiguous", None
        if topics:
            # 折叠只用于判断歧义。沿宿主允许的每种原词补证，共用同一份限额。
            folded = lexicon.fold(topics[0])
            aliases = tuple(sorted(t for t in cue.topics if lexicon.fold(t) == folded))
            if aliases not in self.explicit:
                self.explicit[aliases] = _associate(view, cue, aliases, max_candidates)
            return "association", *self.explicit[aliases]
        if index is not None:
            found = predicted or index.choose(lexicon, signals, max_candidates)
            if found[1] is not None or found[0] != "no_match":
                return "association", *found
        return empty or (None, "no_match", None)
