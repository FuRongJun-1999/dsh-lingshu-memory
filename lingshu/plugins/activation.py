"""按需想起。保留独立预览和绑定一次授权策略的会话入口。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import timezone, tzinfo

from ..kernel import Horizon, Rejected, Scope
from ..kernel.ledger import canonical, loads
from ..kernel.model import check, instant, key, keys, text, valid_subject
from ..kernel.turn_reads import ProjectionWindow, ReadBudget
from . import planning_rules, verification
from .matching import clean
from .turn_signals import Lexicon, TopicIndex, explicit_topics, interpret
from .turn_routes import Routes, marker as _marker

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
    discover: bool = False
    aliases: tuple[tuple[str, str], ...] = ()
    zone: tzinfo | None = None
    plan_zone: tzinfo = planning_rules.ZONE

    def __post_init__(self):
        """功能名：固定单轮宿主策略和触发线索。
        适用条件：宿主指定许可通道、可跨入事项、话题或自动发现许可，时区取宿主时钟或显式设置。
        子功能：核对文字、范围、话题与时区，只取最近一百二十八个有效标识，默认关闭所有通道。
        不适用条件：不得把模型生成的许可、角色或事项直接当作可信配置。
        """
        check(type(self.scope) is Scope and text(self.event, 96), "scope")
        check(text(self.message, 4000) and type(self.silent) is bool, "cue")
        check(keys(self.channels, 3) and set(self.channels) <= _CHANNELS, "channels")
        check(type(self.seen) is tuple, "seen")
        recent = self.seen[-128:]
        check(all(map(key, recent)), "seen")
        object.__setattr__(self, "seen", tuple(dict.fromkeys(recent)))
        check(type(self.discover) is bool, "selection")
        check(self.zone is None or isinstance(self.zone, tzinfo), "timezone")
        check(isinstance(self.plan_zone, tzinfo), "timezone")
        check(self.subject is None or valid_subject(self.subject), "subject")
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


@dataclass(frozen=True)
class _Delivery:
    """本轮宿主提供的许可和预算。不会存入目录、提示词或回执。"""

    authorize: Callable
    permit: Callable
    max_bytes: int
    max_tokens: int | None
    count_tokens: Callable | None
    max_candidates: int


def _preview(
    view,
    cue,
    choice,
    delivery,
    *,
    paths,
    session=False,
):
    """功能名：只给宿主一份有来源的预览。
    适用条件：已按本轮版本和时间窗口核过路径，宿主复核该组版本的提及资格。
    子功能：同一视图展开整组依据，核对连接与版本许可，整包计量，按当前回执去重。
    不适用条件：不截断原文，预览不确认已执行，长期静默由宿主决定。
    """
    permit, max_bytes = delivery.permit, delivery.max_bytes
    count_tokens, max_tokens = delivery.count_tokens, delivery.max_tokens
    channel, target, details = choice
    if details is None:
        return Preview(target, channel)
    n = view.live[target]
    if n.event not in paths:
        witnesses = {}
        paths[n.event] = (view.readable(n.event, witnesses=witnesses), witnesses)
    readable, witnesses = paths[n.event]
    if target not in readable:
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
    identity = details
    if channel == "association":
        # The same record may be reached via several aliases. Legacy stateless
        # markers roll daily, whereas session reminders expire by elapsed time.
        identity = {} if session else {"day": str(view.horizon.valid_at.date())}
    marker = _marker(cue, channel, target, identity)
    if marker in cue.seen:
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


class _Router:
    """仅在绑定参数不变的会话内部复用，逐轮重验通道、时钟和版本。"""

    def __init__(self, cue: Cue, *, session=False):
        """功能名：建立隔离的路由状态。
        适用条件：已固定会话范围、可达事项和词表。
        子功能：准备词表和空白时间窗口，延迟到第一次授权读取才建目录。
        不适用条件：不得将同一个路由器共享给不同会话或持有人。
        """
        self.session = session
        self.lexicon = Lexicon(cue.aliases)
        self.clear()

    def clear(self) -> None:
        """功能名：丢弃上一轮投影和目录。
        适用条件：新建、关闭、撤权、时窗失效或读取失败。
        子功能：同时清除文件变化提示、候选目录和投影引用。
        不适用条件：不修改资料库、宿主许可或用户的持久数据。
        """
        self.window = ProjectionWindow()
        self.paths = {}
        self.routes = Routes()
        self.index = None
        self.hint = None

    def run(
        self,
        engine,
        cue,
        *,
        now,
        authorize,
        permit,
        budget,
        expected=None,
        max_bytes=8192,
        max_tokens=None,
        count_tokens=None,
        max_candidates=128,
    ):
        """功能名：在本轮给出一份预算内的可复查建议。
        适用条件：可信宿主给出当前时钟、事项授权和逐组提及许可，每轮都要复查。
        子功能：先判静默与消息信号，按需读取，明确区分输入超支、输出超支、歧义和拒绝。
        不适用条件：不靠文件时间放行，不监听系统时钟或越过许可，也不自动执行。
        """
        check(type(cue) is Cue and cue.scope == engine.scope, "scope")
        check(instant(now), "time")
        check(callable(authorize) and callable(permit), "authorization")
        check(type(max_bytes) is int and 0 <= max_bytes <= 262144, "budget")
        check(type(max_candidates) is int and 0 <= max_candidates <= 4096, "budget")
        check(
            max_tokens is None or type(max_tokens) is int and 0 <= max_tokens <= 262144,
            "budget",
        )
        check(count_tokens is None or callable(count_tokens), "meter")
        if cue.silent or not cue.channels:
            return Preview("quiet")
        signals = interpret(cue.message)
        if signals.quiet:
            return Preview("quiet")
        if cue.zone is None:
            cue = replace(cue, zone=now.tzinfo)
        enabled = engine.registry.enabled
        if authorize(cue, enabled) is not True:
            self.clear()
            return Preview("denied")
        check(not engine.paused, "paused")
        check(engine.store.scope == cue.scope, "scope")
        if max_tokens is not None and count_tokens is None:
            return Preview("meter_unavailable")
        if max_bytes == 0:
            return Preview("budget")
        if max_candidates == 0:
            return Preview("limit")
        try:
            delivery = _Delivery(
                authorize, permit, max_bytes, max_tokens, count_tokens, max_candidates
            )
            return self._read(
                engine, cue, now, delivery, budget, expected, signals, enabled
            )
        except Rejected as exc:
            self.clear()
            if str(exc) in ("input_budget", "input_unavailable", "plan_time_zone"):
                return Preview(str(exc))
            raise

    def _read(self, engine, cue, now, delivery, budget, expected, signals, enabled):
        """功能名：按线索打开快照并验证交付。
        适用条件：已确认本轮范围，输入预算从零开始。
        子功能：复用负向筛选索引，所有正向命中重新取账本、核时窗、复查授权、版本和原件。
        不适用条件：带指定版本的查询不走免读捷径，元数据不能用来推断正文仍有效。
        """
        max_candidates = delivery.max_candidates
        zone = cue.zone or now.tzinfo
        # Use a fixed offset at this instant even during a repeated local hour.
        now = now.astimezone(timezone.utc).astimezone(zone)
        now = now.replace(tzinfo=timezone(now.utcoffset()))
        horizon = Horizon(now, now, cue.subject)
        association = "association" in cue.channels
        topics = (
            explicit_topics(self.lexicon, cue.topics, signals) if association else ()
        )
        auto = association and cue.discover and not cue.topics
        direct = (
            signals.work
            and "work" in cue.channels
            or signals.calendar
            and "calendar" in cue.channels
            or topics
        )
        hint = None
        predicted = None
        if auto:
            revision_hint = getattr(engine.store, "revision_hint", None)
            hint = revision_hint() if callable(revision_hint) else None
        if expected is None and not direct:
            if not auto or not signals.phrases:
                return Preview("no_match")
            if (
                self.index is not None
                and hint is not None
                and hint == self.hint
                and self.window.covers(horizon, enabled)
            ):
                predicted = self.index.choose(self.lexicon, signals, max_candidates)
                if predicted == ("no_match", None):
                    return Preview("no_match")
        view = engine.snapshot(horizon, budget=budget, window=self.window)
        check(view.scope == cue.scope and view.enabled == enabled, "scope")
        check(expected is None or expected == view.head, "stale_snapshot")
        if not budget.reused:
            self.paths.clear()
            self.routes = Routes()
            predicted = None
        if auto:
            if not budget.reused or self.index is None:
                self.index = TopicIndex(view, cue.event, cue.related, self.lexicon)
            self.hint = hint
        choice = self.routes.select(
            view,
            cue,
            now,
            signals,
            topics,
            max_candidates,
            predicted,
            self.index,
            self.lexicon,
        )
        result = _preview(
            view,
            cue,
            choice,
            delivery,
            session=self.session,
            paths=self.paths,
        )
        if delivery.authorize(cue, enabled) is not True or result.status == "denied":
            self.clear()
            return Preview("denied")
        engine.validate(view, budget=budget)
        return result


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
    max_input_bytes=8 * 1024 * 1024,
    max_changes=8192,
    max_candidates=128,
) -> Preview:
    """功能名：无状态地预览单轮消息。
    适用条件：本机工作流或希望自行保存回执的宿主，显式选择允许的通道。
    子功能：创建独立的限额与路由器，按工作、日历和授权联想复查原件。
    不适用条件：不会保留上轮回执或目录，需要自动去重和热目录时使用 TurnSession。
    """
    check(type(cue) is Cue, "scope")
    return _Router(cue).run(
        engine,
        cue,
        now=now,
        authorize=authorize,
        permit=permit,
        expected=expected,
        budget=ReadBudget(max_input_bytes, max_changes),
        max_candidates=max_candidates,
        max_bytes=max_bytes,
        max_tokens=max_tokens,
        count_tokens=count_tokens,
    )
