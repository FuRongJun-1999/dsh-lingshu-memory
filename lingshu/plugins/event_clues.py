"""单条日记里的约定线索。文本里的称呼不等于联系人身份。"""

import re
from dataclasses import dataclass
from datetime import date, time

from ..kernel import Note
from . import appointment
from .changes import _MENTION, _OPT_OUT, _TENTATIVE
from .matching import clean

_START = r"(?:^|[ ,。!、]|参加|去|那个|这次|下次|还有|关于|周[一二三四五六日天]|今天|明天|后天|取消)"
_ACTIVITY = re.compile(
    _START
    + r"((?!(?:今天|明天|后天|这周|本周|下周|周[一二三四五六日天]|我|去|参加|那个|关于|取消))"
    r"(?:(?!那个|约好|点|碰头|见面是|时间|上午|下午|今晚|周|明天|后天|早上|晚上|去|跟|与|和|在)[\u4e00-\u9fff]){1,8}?"
    r"(?:发布会|运动会|分享会|见面会|研讨会|音乐会|读书会|培训|会议|聚餐|展览|展|会))"
    r"(?=$|[ ,。!、]|明|今|后天|下|这|本|周|集合|见面|碰头|在|时间|地点|改|延期|推迟|取消|活动|作废|约|和|跟|与|安排|早|上|中午|下午|晚|的|没|不|未|已|门票|票价|车费|拼车|带上|[0-9])"
)
_PERSON = re.compile(
    r"(?:跟|和|与)([\u4e00-\u9fff]{2,4}?)(?=约|一起|去|参加|在|见面|碰头|集合|拼车|今天|明天|后天|[ ,。!]|$)"
)
_PLACE = re.compile(
    r"(?:地点(?:定在|改到|是|在)|在|点半?|分|:\d{2}|今天|明天|后天|^|[ ,])"
    r"(楼下|楼上|门口|大厅|[东南西北正后]门|(?:(?!天|日|周|点|分|在|地点|集合|是|见面|碰头)[\u4e00-\u9fffA-Za-z0-9]){1,8}?"
    r"(?:门口|车站|地铁站|广场|大厅|入口|出口|中心|校门|会议室|咖啡馆|图书馆|公园|楼下|[东南西北正后]门))"
    r"(?=$|[ ,。!]|见面|集合|碰头|会合|等|出发|上车|汇合)"
)
_WEEKDAY = re.compile(r"(?<![这本下个上])(?:周|星期|礼拜)([一二三四五六日天])")
_MEET = re.compile(r"集合|碰头|见面|会合|汇合|上车|出发")
_CANCEL = re.compile(r"取消|作废|不去了|不用去了|不参加了")
_SHIFT = re.compile(r"改到|改为|改成|改在|改期|延期|推迟|提前到")
_SECONDARY = re.compile(r"提醒|闹钟|拼车|顺风车|通知|门票|预订|预约|住宿|酒店|车票")
_TRIP = re.compile(
    r"拼车|顺风车|门票|票价|购票|买票|退票|退了票|车费|路费|票款|车票|住宿|酒店|不带|带上"
)
_CONDITIONAL = re.compile(
    r"""如果|若是|假设|假如|假若|万一|倘若|要是|一旦|可能|说不定|也许|或许|比如|举例|听说|据说|转述|希望|以为|开玩笑|[?？“”‘’「」『』"']|(?:吗|呢)[。!\s]*$"""
)
_NEGATIVE = re.compile(
    r"(?:不|没|未|别|勿|禁止|拒绝|无需|并非)[^,。!]{0,5}(?:取消|作废|改到|改为|改期|改成|提前|推迟|延期)"
)
_UNCLEAR = re.compile(
    r"既然|似乎|暂定|未定|待定|打个比方|举个例|算了|没定|左右|大约|大概|再说|以后再|可能|"
    r"不要|不用记|别记|还没|不是|并非|尚未|没有|没取消|不取消|不改|别改|勿改|别取消|"
    r"不再取消|取消失败|取消不了|改不了|[或至~～]|(?<![0-9]):|大后天|[0-9年月][月日号]"
)


@dataclass(frozen=True)
class Clue:
    note: Note
    names: tuple[str, ...]
    person: str | None
    place: str | None
    day: date | None
    clock: time | None
    weekday: int | None
    meeting: bool
    commit: bool
    change: str | None
    uncertain: bool


def _names(body, topics):
    """功能名：查找边界明确的活动名。
    适用条件：原句来自同一可读事项，可选词表仅作字面识别。
    子功能：保留完整长题名，拒绝把其他活动中的同名片段当成目标。
    不适用条件：不做近义词替换或隐含指代推断。
    """
    found = set(_ACTIVITY.findall(body))
    for term in topics:
        if re.search(_START + re.escape(term), body):
            found.add(term)
    return {
        name
        for name in found
        if not any(name != other and name in other for other in found)
    }


def _direct(body, names, change):
    """功能名：检查改期或取消的对象。
    适用条件：同一句中有活动及变更用词。
    子功能：要求对象与动作直接相连，区分取消活动和取消提醒。
    不适用条件：不推断无题名变更，也不归并否定或混合话语。
    """
    for clause in re.split(r"[。!]", body):
        if (
            not change.search(clause)
            or _NEGATIVE.search(clause)
            or _SECONDARY.search(clause)
        ):
            continue
        for name in names:
            subject = re.escape(name) + r"(?:的)?(?:活动|集合时间|时间|安排)?"
            tail = r"(?:了|啦|了啊)?(?=[, ]|$)" if change is _CANCEL else ""
            if re.search(
                subject
                + r"(?:[, ]|今天)?(?:已经|已|正式|临时|确定)?(?:"
                + change.pattern
                + r")"
                + tail,
                clause,
            ):
                return True
            if change is _CANCEL and re.search(
                r"取消(?:去)?" + subject + r"(?:了)?$", clause
            ):
                return True
    return False


def _appointment_text(body):
    """功能名：分开会合安排与附属事项。
    适用条件：同一发言可能既有集合时刻又谈到买票、拼车或随行选择。
    子功能：单独的开售与乘车时间不并入主约定，保留与集合相连的活动名和同伴。
    不适用条件：不丢弃针对整句的拒记信号，不用附属事项反推会合时间。
    """
    if not _TRIP.search(body):
        return body
    # 先检查整句话。不能剥掉前半句里的假设，留下看似已确定的取消。
    if _CONDITIONAL.search(body):
        return ""
    body = re.sub(r"但是|不过|然而|可是|但", ",", body)
    kept = []
    for clause in re.split(r"[,。!;]", body):
        if (
            not _TRIP.search(clause)
            or (
                _MEET.search(body)
                and re.search(r"(?:拼车|顺风车)去", clause)
                and not (
                    _SHIFT.search(clause)
                    or _CANCEL.search(clause)
                    or _NEGATIVE.search(clause)
                )
            )
            or _MEET.search(clause)
            and not re.search(r"门票|车票|拼车.{0,8}改|取消|开售", clause)
        ):
            kept.append(clause)
    return ",".join(kept)


def read(note, topics):
    """功能名：从一条本人发言中辨认约定字段。
    适用条件：持有人视图已核对直接来源，题名词表可空。
    子功能：逐条解释发言日、钟点、地点、人物称呼及变更，保留有歧义的线索供阻断。
    不适用条件：不代填被转述、疑问、拒绝记录或疑似多人拼接的信息，不判断身份。
    """
    body = clean(note.body)
    if _OPT_OUT.search(body) or _MENTION.search(body):
        return None
    body = _appointment_text(body)
    if not body.strip(" ,"):
        return None
    names = _names(body, topics)
    cancel = _direct(body, names, _CANCEL)
    shift = _direct(body, names, _SHIFT)
    competing = bool(names and _CANCEL.search(body) and _SHIFT.search(body))
    mixed = bool(competing or _TENTATIVE.search(body) or _UNCLEAR.search(body))
    if mixed and not (competing or (cancel or shift) and re.search(r"[,。!]", body)):
        return None
    if not (cancel or shift or competing) and (
        _SHIFT.search(body) or _CANCEL.search(body)
    ):
        return None
    if not cancel and re.search(r"不去|不约|不在|不见|没约|不碰头|不集合|不参加", body):
        return None
    people = set(_PERSON.findall(body))
    places = set(_PLACE.findall(body))
    days = [
        d
        for clause in re.split(r"[,。!]", body)
        if appointment._TIME.search(clause)
        or _MEET.search(clause)
        or _SHIFT.search(clause)
        or any(name in clause for name in names)
        or appointment._DAY.fullmatch(clause.strip())
        for d in appointment._DAY.finditer(clause)
    ]
    weekdays = _WEEKDAY.findall(body)
    times = list(appointment._TIME.finditer(body))
    label = days[0][0] if len(days) == 1 else ""
    day = appointment.calendar_day(label, note.occurred) if label else None
    clock = appointment.clock_time(times[0], label) if len(times) == 1 else None
    uncertain = (
        mixed
        or any(
            len(group) > 1 for group in (people, places, names, days, times, weekdays)
        )
        or bool(cancel and shift)
        or bool(days and not day or times and not clock)
        or bool(day and weekdays)
    )
    return Clue(
        note,
        tuple(sorted(names)),
        next(iter(people)) if len(people) == 1 else None,
        next(iter(places)) if len(places) == 1 else None,
        day,
        clock,
        min(6, "一二三四五六日天".index(weekdays[0])) if len(weekdays) == 1 else None,
        bool(_MEET.search(body)),
        bool(appointment._COMMIT.search(body)),
        "mixed" if competing else "cancel" if cancel else "shift" if shift else None,
        uncertain,
    )
