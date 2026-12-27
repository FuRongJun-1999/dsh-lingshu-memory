"""从宿主已经核实的发言日期选取时间线索，仅供回查。"""

from __future__ import annotations

import re
from calendar import monthrange
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date, timedelta

from framework.date_hint import date_hint

from ._chat_terms import _PERSON
from ._negation import DIRECT_DENIAL

# 由宿主提供纯历法换算。整数参数依次为普通农历年、月、日。
Lunar = Callable[[int, int, int], date | None]


@dataclass(frozen=True)
class Mention:
    """原句中的时标，start 按 Python 字符位置计，从零开始。score 只用于排序。"""

    on: date
    phrase: str
    score: float
    start: int


_NUM = r"(?:[0-9]{1,2}|[十廿卅一二两三四五六七八九〇零]{1,3})"
_DAY = r"[一二三四五六日天末]"
_WHEN = re.compile(
    rf"(?P<iso>(?:\d{{4}}[-/.])\d{{1,2}}[-/.]\d{{1,2}})"
    rf"|(?P<md>(?:(?P<year>\d{{4}}|明|后)年)?(?P<mo>{_NUM}|这个|这|本|下下个?|下个|下)月(?:份)?(?P<dd>{_NUM})(?:日|号)?)"
    rf"|(?P<days>(?:再过|还有|过)?(?P<n>{_NUM})(?:天|日)(?:后|之后|以后|就到|就是|就要))"
    rf"|(?P<dom>(?<![第\d]){_NUM}(?:号|日)(?!线|楼|口|窗口|门|车|桌|房|床|院|机|站|子|期|常|志|前|照))"
    rf"|(?P<end>(?:这个|这|本|下下个?|下个|下)?月(?:底|末|的?最后一天))"
    rf"|(?P<week>(?P<delta>下下个?|下个?|这个?|本|这礼拜)?(?:星期|礼拜|周)(?P<weekday>{_DAY}))"
    r"|(?P<tom>大后天|后天|明天|明早|明晚|明儿个?|明上午|明天下午|明晨|明后天)"
)
_DIGITS = "零一二三四五六七八九"


def _number(text: str) -> int:
    """功能名：读取日期数字。适用条件：公历月日与相对天数。子功能：转换汉字和十位。不适用条件：不推断数量单位。"""
    if text.isdigit():
        return int(text)
    s = (
        text.replace("两", "二")
        .replace("〇", "零")
        .replace("廿", "二十")
        .replace("卅", "三十")
    )
    if "十" in s:
        a, b = s.split("十")
        if len(a) > 1 or len(b) > 1:
            raise ValueError("number")
        return _DIGITS.index(a or "一") * 10 + _DIGITS.index(b or "零")
    return int("".join(str(_DIGITS.index(c)) for c in s))


def _month(origin: date, offset: int) -> tuple[int, int]:
    """功能名：确定日历月。适用条件：本月起三个月。子功能：处理跨年。不适用条件：不替换农历。"""
    years, month = divmod(origin.month - 1 + offset, 12)
    return origin.year + years, month + 1


def _resolve(match: re.Match, origin: date) -> tuple[date, float] | None:
    """功能名：还原时标。适用条件：发言日已知。子功能：处理指定年月、月底、星期和相对天数。不适用条件：不计算未指定的节气与农历。"""
    s = match[0]
    # 与工作台共用常规的星期、月底、相对天数解释。
    if (
        match["week"]
        or (match["end"] and not s.startswith("下下"))
        or match["days"]
        or match["tom"]
    ):
        hit = date_hint(s, origin)
        if len(hit.options) == 1:
            if match["week"]:
                base = 1.6
            elif match["end"]:
                base = 1.9
            elif match["days"]:
                base = 1.4
            else:
                base = 0.25 if s.startswith("明") else 1.3
            return hit.options[0].on, base
    if match["iso"]:
        y, m, d = map(int, re.split(r"[-/.]", s))
        return date(y, m, d), 3
    if match["md"]:
        m = match["mo"]
        if m in {"这个", "这", "本", "下个", "下", "下下", "下下个"}:
            if match["year"]:
                return None
            yy, mm = _month(origin, m.count("下"))
        else:
            mm = _number(m)
            yy = (
                origin.year + (1 if match["year"] == "明" else 2)
                if match["year"] in ("明", "后")
                else int(match["year"])
                if match["year"]
                else origin.year + int(origin.month - mm > 6)
            )
        return date(yy, mm, _number(match["dd"])), 3
    if match["dom"]:
        return origin.replace(day=_number(s[:-1])), 2.3
    if match["end"]:
        y, m = _month(origin, s.count("下"))
        return date(y, m, monthrange(y, m)[1]), 1.9
    if match["week"]:
        n = "一二三四五六日".index(
            match["weekday"].replace("末", "六").replace("天", "日")
        )
        delta = match["delta"] or ""
        shift = delta.count("下")
        return origin + timedelta(
            days=7 * shift + n - origin.weekday()
        ), 1.6 if delta else 0.7
    if match["days"]:
        return origin + timedelta(days=_number(match["n"])), 1.4
    if match["tom"] and s != "明后天":
        return origin + timedelta(
            days=3 if s == "大后天" else 2 if s == "后天" else 1
        ), 0.25 if s.startswith("明") else 1.3
    return None


_SENTENCE_END = re.compile(r"[。！？!?；;\n]")
_REQUEST = ("提醒我", "请提醒我", "请你提醒我")
# 只匹配完整动作到原话末尾。“到期末”“到站台”不能截成“到期”“到站”。
_DATED_ACTION = re.compile(
    r"到(?:站|期(?:续费|缴费)?|医院复(?:查|诊)|图书馆还书|"
    rf"(?:火?车站|地铁站|机场)接(?:人|机|站|{_PERSON.pattern}))[。！!]?\s*"
)
_NOTIFY = re.compile(
    r"记得提醒|提醒我|到时.{0,4}提|替我记|你记一下|帮我记|给我记|你记着|别忘了|别忘记|记牢|提我一|记个事|叫醒"
)
_BIND = re.compile(
    r"答应|说好|约了|约在|预约|约好|约定|定在|定了|订了|订在|敲定|确定|说定|安排|报名|改到|改成|不能忘|记得|留着|承诺|约的|那天|取|得去|必须|得把|记一下|要去|要带"
)
_IMPORTANT = re.compile(
    r"生日|纪念日|截止|到期|最后一天|最后期限|期限|最迟|复查|复诊|考试|考完|交费|缴费|交钱|回话|答复|给.{0,4}答复|出发|婚礼|结婚|到站|航班|车票|面试|解禁|过期|之前.{0,6}(交|还|给|发|去|回|带)|预存"
)
_DOUBT = re.compile(
    r"不一定|说不准|可能|还没定|还没说好|改天|大概|考虑|要不要|没准|原来以为|之前以为|本来|打个比方|假如"
)
_VOID = re.compile(
    r"取消|不去了|不去啦|作废|算了吧|不用.{0,4}提醒|别再.{0,4}提(?!前到)|不必.{0,3}提(?!前到)|不要.{0,2}提醒|别提醒|不再.{0,3}提醒|先不定|不算数|不约了|不用去了|不去了|不办了|不说了"
)
_ACK = re.compile(
    r"提醒你|替你记|我记下|记在.{0,4}日历|我记住|我会提|给你记|到时.{0,4}提|记着了|记下了"
)


_MOVE = re.compile(
    rf"(?P<unconfirmed>(?:{DIRECT_DENIAL}|不(?:拒绝|禁止)|能否|是否(?:能|可以)?|要不要)(?:再)? *)?"
    r"(?:改到|改成|改在|改为|推到|延到|挪到|换到|提前到|改期到|[预改]?约到|(?P<undated>改期(?!到)))[ \t]*"
)
_MOVED = re.compile(_MOVE.pattern + r"$")
_CORRECTION = re.compile(r"其实|改|记错|不是|以为|才对")
_PERIOD = re.compile(r"下+个?(?:月|周|星期|礼拜)|明年|后年")
_QUESTION = re.compile(
    r"[^。，,；;！!?？\n]{0,14}(?:[?？]|[吗呢么](?=[。，,；;！!?？\s]|$))"
)


def cancelled(user: str, start: int) -> bool:
    """功能名：核对原约取消。适用条件：日期已定位。
    子功能：排除被拒或仍在询问的新日期，明确改期后只核对新约是否取消。不适用条件：不猜测省略日期。
    """
    moved = _MOVED.search(user, 0, start)
    if moved and not _has_target(user, moved):
        return True
    return bool(_VOID.search(user, moved.start() if moved else 0))


def _has_target(user: str, move: re.Match) -> bool:
    """功能名：识别明确改期。适用条件：已定位改动动词。
    子功能：核对前置否定及日期所在短句的疑问语气，同轮、跨轮共用结果。
    不适用条件：“改到下周”可停用旧日，不能据此编出具体日期。
    """
    if move["unconfirmed"]:
        return False
    for pattern in (_WHEN, _TIMES, _PERIOD):
        target = pattern.match(user, move.end())
        if target:
            return not _QUESTION.match(user, target.end())
    # “已改期”足以停用旧约。“改期了吗”既不产生新日期也不停用旧约。
    return bool(move["undated"]) and not _QUESTION.match(user, move.end())


def date_changes(user: str) -> Iterator[re.Match]:
    """功能名：定位后续轮的改期。适用条件：已获准回看的用户发言。
    子功能：过滤否定和问句，保留位置供调用者复查关联。不适用条件：不能据此直接撤销其他事项。
    """
    for move in _MOVE.finditer(user):
        if _has_target(user, move):
            yield move


def _replaced(user: str, end: int) -> bool:
    """功能名：核对旧日期是否被改期。适用条件：已定位日期，近处出现改动动词。
    子功能：仅在同句、没有其他时标隔开且动词直接引出新日期或周期时排除旧日。
    不适用条件：提前到货、换到其他地点、未能约到等说法不表示日期被替换。
    """
    move = _MOVE.search(user, end, end + 12)
    if not move or not _has_target(user, move):
        return False
    gap = user[end : move.start()]
    return not (
        _SENTENCE_END.search(gap)
        or re.search(r"另(?:外)? *$", gap)
        or _WHEN.search(gap)
        or _TIMES.search(gap)
    )


def _mentions(user: str, origin: date, assistant: str = "") -> tuple[Mention, ...]:
    """功能名：为原话建立日历候选。
    适用条件：可读且仍符合用途的单轮对话。
    子功能：核对跨句相对提醒与改期，区分完整到期、到站和到场动作与区间起点。
    不适用条件：不确认约定，不登记提醒，不处理外部操作或自动通知。
    """
    best = {}
    # “原定”搭配“不改到”不能触发泛化的“改口”规则。
    corrected = _CORRECTION.search(user) and _CORRECTION.search(
        _MOVE.sub(lambda m: m[0] if _has_target(user, m) else "", user)
    )
    for m in _WHEN.finditer(user):
        # 不从“下下下周/月”中途截取成“下下周/月”。
        a, b = m.span()
        if a and user[a - 1] == "下" and m[0].startswith("下"):
            continue
        try:
            parsed = _resolve(m, origin)
        except (ValueError, OverflowError):
            continue
        if not parsed:
            continue
        day, base = parsed
        gap = (day - origin).days
        if not 0 < gap <= (1096 if m["year"] in ("明", "后") else 367):
            continue
        before = user[max(0, a - 14) : a]
        after = user[b : b + 12]
        # “上星期五出差。提醒我明天面试”中，历史限定只管前一句。
        # 仅放开明确提醒的相对时标，保留月日的历法歧义和整轮取消检查。
        date_prefix = before
        relative = m["tom"] or m["days"] or m["week"]
        if relative and _SENTENCE_END.search(before):
            left = _SENTENCE_END.split(before)[-1].strip()
            # 新句须直接请求提醒。有引号时仍按原来范围检查，避免将引文当作新约。
            direct = left in _REQUEST or (
                not left and re.match(r" *(?:上午|下午|中午|晚上)?请?提醒我去", after)
            )
            if (
                direct
                and not _QUESTION.match(user, b)
                and not re.search(r"""[“”‘’「」『』"'`]""", user)
            ):
                date_prefix = left
        if re.search(
            r"农历|阴历|腊月|正月|去年|前年|上个?月(?:份)?$|上个?$|上上个?$|每个?$|周前$|上星期|第$",
            date_prefix,
        ):
            continue
        if re.match("前[一二两三四五六七八九十0-9]|(之后|以后)才|至", after):
            continue
        # “明天到后天”仍是区间。核对完整前缀，避免把引文或上句的权重带入新候选。
        if after.startswith("到") and not (
            relative
            and _DATED_ACTION.fullmatch(user, b)
            and user[:a].strip() in _REQUEST
        ):
            continue
        if (
            not _MOVED.search(before)
            and re.search(r"原本|本来|以为|原定|原先|记错|原来|从$", before)
            and corrected
        ):
            continue
        chunk = user[max(0, a - 39) : b + 47]
        if cancelled(user, a) or _replaced(user, b):
            continue
        score = base + min(1.5, gap / 4)
        score += (
            2.3 * bool(_NOTIFY.search(chunk))
            + 1.5 * bool(_BIND.search(chunk))
            + 2.5 * bool(_IMPORTANT.search(chunk))
        )
        score += 0.6 * bool(_ACK.search(assistant)) + 0.5 * bool(
            re.search("上午|下午|晚上|[一二两三四五六七八九十0-9]点|[0-9]:[0-9]", chunk)
        )
        score -= 1.4 * bool(_DOUBT.search(chunk))
        if gap == 1 and m["tom"]:
            score -= 1.2
        if score <= 0 or day in best and best[day].score >= score:
            continue
        best[day] = Mention(day, m[0], round(score, 2), a)
    return tuple(best.values())


_MO = r"(?:正|腊|冬|十一|十二|[一二三四五六七八九十]|1[0-2]|[1-9])"
_TIMES = re.compile(
    rf"(?P<lunar>(?:(?:农历|阴历)(?:的)?(?P<m>{_MO})|(?P<special>正|腊|冬))月(?P<d>初?(?:[一二三四五六七八九十廿]{{1,3}}|\d{{1,2}})))"
    rf"|(?P<holiday>春节|大年初[一二三四五六七八九十]|大年三十|除夕|元宵节?|端午节?|中秋节?|年三十|正月初[一二三四五六七八九十]|初[一二三四五六七八九十](?![0-9一二三四五六七八九十])|元旦|国庆节?|圣诞节?|五一节?|劳动节|情人节|儿童节|七夕节?)(?:(?P<sign>前|后)(?:的)?(?P<n>{_NUM})天)?"
)
_OTHER = re.compile(
    r"快递|送达|寄出|去拿|去取|去接|寄到|拿到|要送|约|上门|有个|预付|尾款|余款|开业|开门|改期|交付|班车|验收|手术|搬家|缴|到货|收到|要交|去看|还书|要请|请.+吃|到店|(?:号|周[一二三四五六日])请"
)
_SKIP = re.compile("去年|上回|小时候|以前|上一年|上个|过了|已经|当时|头一年|前年|那会")
_CAL = {
    "元旦": (1, 1),
    "国庆": (10, 1),
    "圣诞": (12, 25),
    "五一": (5, 1),
    "劳动": (5, 1),
    "情人": (2, 14),
    "儿童": (6, 1),
}
_LCAL = {
    "春节": (1, 1),
    "除夕": (1, 1),
    "年三十": (1, 1),
    "大年三十": (1, 1),
    "元宵": (1, 15),
    "端午": (5, 5),
    "中秋": (8, 15),
    "七夕": (7, 7),
}


def _future(m: re.Match, origin: date, calendar: Lunar | None) -> date | None:
    """功能名：生成确定日历锚点。适用条件：节日或农历标记和可信换算。子功能：给出最近匹配日期。不适用条件：年不明时不确认个人约定。"""
    delta = 0
    if m["lunar"]:
        mon = m["m"] or m["special"]
        month = {"正": 1, "腊": 12, "冬": 11}.get(mon) or _number(mon)
        day = _number(m["d"].lstrip("初"))
        solar = False
    else:
        name = m["holiday"]
        name = name[:-1] if name.endswith("节") and name != "春节" else name
        if name in _CAL:
            solar = True
            month, day = _CAL[name]
        else:
            solar = False
            if name in _LCAL:
                month, day = _LCAL[name]
            else:
                month, day = 1, _number(name.split("初")[-1])
        if name in ("除夕", "大年三十", "年三十"):
            delta -= 1
        if m["sign"]:
            delta += (-1 if m["sign"] == "前" else 1) * _number(m["n"])
    for y in range(origin.year - 1, origin.year + 2):
        try:
            base = (
                date(y, month, day)
                if solar
                else calendar(y, month, day)
                if calendar is not None
                else None
            )
            if base is not None:
                if type(base) is not date or (
                    not solar and base.year not in (y, y + 1)
                ):
                    continue
                when = base + timedelta(days=delta)
                if origin < when <= origin + timedelta(days=160):
                    return when
        except (ValueError, OverflowError):
            continue
    return None


def cues(
    user: str, spoken: date, assistant: str = "", calendar: Lunar | None = None
) -> tuple[Mention, ...]:
    """功能名：增补带日历依据的候选。适用条件：有当地发言日。
    子功能：分开读原话和助手回应，公历和节日均排除被明确替换的日期，保留原时标。
    不适用条件：不直接替用户作确认。
    """
    if type(spoken) is not date or not 1900 <= spoken.year <= 2199:
        raise ValueError("day")
    if any(type(x) is not str or len(x) > 3200 for x in (user, assistant)):
        raise ValueError("text")
    if calendar is not None and not callable(calendar):
        raise ValueError("calendar")
    keep = {}
    for m in _mentions(user, spoken, assistant):
        gap = (m.on - spoken).days
        local = user[max(m.start - 35, 0) : m.start + 45]
        score = m.score
        if m.phrase.startswith("明") and gap == 1 and not _NOTIFY.search(local):
            score -= 1.7
        if gap >= 2:
            score += 1.1
        if re.search("^[这本下]?(?:个)?(?:月|周|星期)", m.phrase) and gap > 1:
            score += 0.7
        if _OTHER.search(local):
            score += 1.35
        if re.search("^([0-9一二两三四五六七八九十]+)(号|日)$", m.phrase):
            if re.match(
                "线|楼|口|窗口|门|车|桌|房|床|院|机|站|子|期|常|志|前|照|台|店|架",
                user[m.start + len(m.phrase) :],
            ):
                continue
        if score > 0:
            keep[m.on] = Mention(m.on, m.phrase, round(score, 2), m.start)
    for m in _TIMES.finditer(user):
        a = m.start()
        # “周五一起”中的“五一”不是劳动节，连写的数字也不单拆节日。
        if m["holiday"] == "五一" and (
            re.search(
                r"周$|星期$|礼拜$|[一二三四五六七八九十0-9]$", user[max(a - 2, 0) : a]
            )
            or re.match("[一二三四五六七八九十0-9]", user[m.end() :])
        ):
            continue
        if _SKIP.search(user[max(0, a - 10) : a]) or re.match(
            r"前后|那年|一般|那会|以后|假期", user[m.end() :]
        ):
            continue
        local = user[max(0, a - 48) : m.end() + 48]
        if cancelled(user, a) or _replaced(user, m.end()) or _DOUBT.search(local):
            continue
        if m[0].startswith("初") and not (
            spoken.month in (1, 2)
            and re.search("年|假|过节|正月|开门|营业|订|约|拜", user)
        ):
            continue
        try:
            when = _future(m, spoken, calendar)
        except (ValueError, OverflowError):
            continue
        if not when:
            continue
        if (
            not m["lunar"]
            and not m["sign"]
            and not (
                _IMPORTANT.search(local)
                or _NOTIFY.search(local)
                or _BIND.search(local)
                or _OTHER.search(local)
            )
        ):
            continue
        score = (
            2.3
            + 2 * bool(_IMPORTANT.search(local))
            + 1.5 * bool(_BIND.search(local))
            + 2 * bool(_NOTIFY.search(local))
            + 1.5 * bool(m["lunar"] or m["sign"])
            + 0.5 * bool(_ACK.search(assistant))
        )
        if when not in keep or score > keep[when].score:
            keep[when] = Mention(when, m[0], score, a)
    return tuple(keep.values())
