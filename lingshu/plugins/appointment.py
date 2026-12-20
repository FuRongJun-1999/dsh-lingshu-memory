"""从本人明确的单条发言中提出时间候选。写入只允许本机持有人另行确认。"""

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from framework.date_hint import date_hint

from ..kernel import Change, Horizon, Note, Scope
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from .changes import _OPT_OUT, _TENTATIVE
from .planning_rules import ZONE as ZONE  # 供旧样本复算使用，提取时取原话的偏移。
from .matching import clean

_DAY = re.compile(
    r"今天|明天|后天|明早|明晚|(?:这|本|下个?)(?:周|星期|礼拜)[一二三四五六日天]"
)
_TIME = re.compile(
    r"(?P<period>凌晨|早上|上午|中午|下午|晚上)?\s*"
    r"(?<![0-9一二两三四五六七八九十])(?P<hour>[0-9]{1,2}|[一二两三四五六七八九十]{1,3})"
    r"(?:(?:[:：])(?P<digits>[0-9]{2})|点(?P<minute>半|[0-9]{1,2}分)?)"
    r"(?![0-9一二两三四五六七八九十半刻分多左右到:])"
)
_HOURS = {
    v: i
    for i, v in enumerate(
        [
            "零",
            "一",
            "二",
            "三",
            "四",
            "五",
            "六",
            "七",
            "八",
            "九",
            "十",
            "十一",
            "十二",
        ]
    )
}
_HOURS["两"] = 2
_COMMIT = re.compile(r"约好|约了|约定|说好|碰头|见面|集合|答应|承诺|改到|改为|提醒我")
_STOP = re.compile(
    r"取消|作废|未定|待定|暂定|不|(?<!特)别|未约|没|并未|算了|改天|大概|大约|左右|前后|或者|还是|大后天|[~～至]|[0-9]月|[0-9]日|[0-9]号|(?<![0-9]):"
)


@dataclass(frozen=True)
class Proposal:
    scope: Scope
    head: str
    event: str
    message_id: str
    phrase: str
    due: datetime


def calendar_day(label, occurred):
    """功能名：将相对日还原成公历日期。
    适用条件：已定位唯一日期原话并知道发言时刻。
    子功能：以原话记录的当地日期为基准，只采纳唯一候选。
    不适用条件：不借用另一条消息的发言时间。
    """
    origin = occurred.date()
    if label == "今天":
        return origin
    try:
        hint = date_hint(label, origin)
    except (OverflowError, ValueError):
        return None
    if hint.status != "candidate" or len(hint.options) != 1:
        return None
    return hint.options[0].on


def clock_time(clock, label=""):
    """功能名：换算一个钟点。
    适用条件：已按单条发言定位时间表达式。
    子功能：检查半点、时段和二十四小时格式。
    不适用条件：不为单独的八点猜测上午或晚上。
    """
    h = clock["hour"]
    hour = int(h) if h.isascii() else _HOURS.get(h, -1)
    minute = clock["minute"]
    mins = (
        30
        if minute == "半"
        else int(clock["digits"] or (minute[:-1] if minute else "0"))
    )
    period = clock["period"]
    if label in ("明早", "明晚"):
        if period:
            return None
        period = "早上" if label == "明早" else "晚上"
    if period in ("下午", "晚上"):
        if not 1 <= hour <= 11:
            return None
        hour += 12
    elif period == "中午":
        if hour != 12:
            return None
    elif period:
        if not 0 <= hour <= 11:
            return None
    elif not clock["digits"] and hour < 12:
        return None
    if not 0 <= hour <= 23 or mins > 59:
        return None
    return time(hour, mins)


def _time(body, occurred):
    """功能名：把明确的相对日和钟点还原为候选时间。
    适用条件：单条原话中恰有一个日期和一个明确的钟点，采用原话保存的偏移。
    子功能：以发言日调用日期规则，固定发言偏移，区分上午下午，检查跨周和分钟边界。
    不适用条件：不跨消息补全日期，不接受含混时段、多个选择或已过去的钟点。
    """
    days = list(_DAY.finditer(body))
    clocks = list(_TIME.finditer(body))
    if len(days) != 1 or len(clocks) != 1:
        return None
    day, clock = days[0], clocks[0]
    if day.end() > clock.start() or body[day.end() : clock.start()].strip(" ,，"):
        return None
    on = calendar_day(day.group(), occurred)
    at = clock_time(clock, day.group())
    if on is None or at is None:
        return None
    due = datetime.combine(on, at, timezone(occurred.utcoffset()))
    if due <= occurred or due - occurred > timedelta(days=14):
        return None
    return body[day.start() : clock.end()], due


def propose(view, *, event, message_id):
    """功能名：为一份可读原话提出约定候选。
    适用条件：本机持有人已选定事项和本人陈述的日记消息，视图含真实发言时刻。
    子功能：检查来源、疑问、否定和静默意图，保留字面时间、原件编号和快照。
    不适用条件：不接收拼接的双人对话，不根据助手猜测、转述或已失效消息创建日程。
    """
    check(text(event, 96) and key(message_id), "selection")
    if message_id not in view.readable():
        return None
    n = view.live[message_id]
    if (
        n.event != event
        or (n.part, n.kind, n.origin) != ("diary", "message", "stated")
        or not n.root
        or n.against
    ):
        return None
    if len(n.body) > 4000:
        return None
    body = clean(n.body)
    if not _COMMIT.search(body) or any(
        p.search(body) for p in (_TENTATIVE, _OPT_OUT, _STOP)
    ):
        return None
    result = _time(body, n.occurred)
    if (
        result is None
        or result[1] <= max(view.horizon.valid_at, view.horizon.known_by)
        or message_id not in view.readable(event)
    ):
        return None
    return Proposal(view.scope, view.head, event, message_id, *result)


def confirm(engine, proposal, *, title, token, now, replace_id=None):
    """功能名：持有人确认约定或明确指定要改期的承诺。
    适用条件：已对照原件复核题名、时间和对象，宿主另行授予写权限。
    子功能：从同一摘要重算候选，保留到日记的依据边，按消息固定版本编号。
    不适用条件：不自动批准，不按同名选择旧约定，不复用撤回的编号。重试先查令牌回执。
    """
    check(type(proposal) is Proposal and proposal.scope == engine.scope, "scope")
    check(text(title, 96) and title.strip() == title and key(token), "appointment")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == proposal.head, "stale_snapshot")
    check(
        propose(view, event=proposal.event, message_id=proposal.message_id) == proposal,
        "proposal",
    )
    check(("contacts", "schedule") in view.enabled, "unavailable")
    if replace_id is not None:
        check(
            key(replace_id) and replace_id in view.readable(proposal.event),
            "appointment",
        )
        prior = view.live[replace_id]
        check(
            (prior.part, prior.kind) == ("contacts", "promise") and not prior.against,
            "appointment",
        )
    source = view.live[proposal.message_id]
    check(
        replace_id is not None or not re.search("改到|改为|改期", source.body),
        "appointment",
    )
    ident = "appointment-" + digest([proposal.event, source.id])[:32]
    note = Note(
        ident,
        "contacts",
        "promise",
        title,
        title,
        source.event,
        now,
        source.source,
        role="duty",
        due=proposal.due,
        paths=((source.id,),),
    )
    change = Change("change" if replace_id else "add", replace_id, note)
    return engine.submit((change,), expected=view.head, token=token, known=now)
