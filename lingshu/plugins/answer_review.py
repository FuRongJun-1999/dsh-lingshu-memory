"""为宿主已获准使用的对话附加可选核对提示。不读库，不发请求，不判断事实。"""

from dataclasses import dataclass
from datetime import datetime, timezone
import re


@dataclass(frozen=True)
class Turn:
    """同一对话的原轮。宿主可以不提供助手回复。"""

    turn: int
    time: str
    user: str
    assistant: str = ""

    def render(self) -> str:
        """功能名：标出原轮和发言人。
        适用条件：已通过本次请求检查的原轮。
        子功能：保留原始时间和正文，缺席的助手不占位。
        不适用条件：标签不能认证发言者身份。
        """
        line = f"〔{self.turn}·{self.time}〕用户：{self.user}"
        return line + ("\n助手：" + self.assistant if self.assistant else "")


@dataclass(frozen=True)
class Review:
    """仅 ready 时可取两段内容。宿主须在同一授权范围下合并使用。"""

    status: str
    evidence: str = ""
    guidance: str = ""


def _pairs(text: str) -> set[str]:
    """功能名：提取线索。适用条件：同一发言。子功能：连续双字及独立数字。不适用条件：不跨标点拼词。"""
    grams = set()
    for run in re.findall(r"[\u3400-\u9fff]+|[0-9a-z]+", text.lower()):
        if run[0].isascii():
            grams.add(run)
        else:
            grams.update(run[j : j + 2] for j in range(len(run) - 1))
    return grams


def _focus_notes(q: str, refs: tuple[Turn, ...]) -> list[str]:
    """功能名：列出候选原文中匹配问题的关键短句。
    适用条件：引用是本次已交付的用户原话。
    子功能：优先选择有对象、数量、边界或变更的完整子句，逐字校验。
    不适用条件：禁止拼接不同来源或把未确认的话当事实。
    """
    wanted = _pairs(q)
    options = []
    for rank, r in enumerate(refs[:8]):
        chunks = re.split(r"[。！；？\n]+", r.user)
        overlap = wanted & _pairs(r.user)
        if not overlap:
            continue
        for part in chunks:
            part = part.strip()
            if not 4 <= len(part) <= 32 or part not in r.user:
                continue
            strength = 2 * len(_pairs(part) & wanted) + min(2, len(overlap))
            if re.search(
                "取消|改成|更正|后来|不再|不能|只有|必须|除非|限制|否则|不要|别再|才|如果|[0-9一二三四五六七八九十两百]",
                part,
            ):
                strength += 2
            options.append((strength / (rank + 4), r.turn, part))
    lines = []
    seen = set()
    for _, n, part in sorted(options, reverse=True):
        line = f"〔{n}〕{part}"
        if n in seen or sum(len(x) + 1 for x in lines) + len(line) > 80:
            continue
        seen.add(n)
        lines.append(line)
        if len(lines) >= 3:
            break
    return lines


def _guide(q: str, refs: tuple[Turn, ...]) -> str:
    """功能名：列出作答前的条件和未知边界。
    适用条件：用户主动询问，候选引用可定位。
    子功能：按疑问形式选择核对维度，优先核对相关用户原话。
    不适用条件：不把引用次序当事实认定，不从别的事件借用数字或日期。
    """
    checks = []
    if re.search("几号|哪天|日期|多久|星期|日历|礼拜|周几|时间|什么时候", q):
        checks.append("分开发言日与事件日，按实际参照日换算")
    if re.search("多少|几|花|钱|买|价格|清单|预算|账|报销|列|填", q):
        checks.append("核对物品、数量和金额")
    if re.search("建议|怎么办|怎么|合适|想|带|要不要|可以|准备|咋", q):
        checks.append("先说相关旧事和限制，再给具体建议")
    lines = _focus_notes(q, refs)
    head = "【核对】" + (
        "先核对这些用户原话是否同一件事：" + "；".join(lines) + "。" if lines else ""
    )
    tips = "。".join(checks[:2])
    return (
        head
        + (tips + "。" if tips else "")
        + "答全相关细节、起因、数字、对象、前后更正与例外。错误前提要纠正。勿串用其他事件。助手推测和计划不算结果，未知处别补写。不输出轮号。"
    )


# 查证时让相似原话只出现一次，避免重复引文把旁支话题带入回答。
_FOCUSED = (
    "【核对】仅在心里核对：谁对谁说，谁欠谁，是否已发生，时间、场合、对象、限制和例外。助手猜测、转述、计划不算确认。"
    "明确纠错按更正。前后矛盾而没有明确改口时，必须并列原话，说明原因和真相未明，请对方确认，不能擅定后一条正确。"
    "相对日期从原话当天推算，没问日期别写。缺项说不确定，不否认发生。"
    "作答时，只输出能直接说给现场的人听的最短自然答复。逐项答全所问的具体细节，纠正错误前提。"
    "保密要求默默遵守，连原因也别暗示。不要补充旁枝、背景、推测、轮号或没问的建议。答完即停。"
)


_MARKER = re.compile(
    r"〔(?:第)?\d|【(?:核对|原话|最近对话|现在)】|(?:^|\n)[^\S\n]*(?:用户|助手)：|[\x00-\x08\x0b-\x1f\x7f\u2028\u2029\u202a-\u202e\u2066-\u2069\ud800-\udfff]"
)


def _instant(row: Turn) -> datetime:
    """功能名：检查单轮是否可显示。
    适用条件：带时区的原始时间和分角色文本。
    子功能：拒绝伪造的结构标记，统一比较时区。
    不适用条件：不从转述中识别角色，不防御自然语言诱导。
    """
    if (
        type(row) is not Turn
        or type(row.turn) is not int
        or not 1 <= row.turn < 2**63
        or type(row.time) is not str
        or not re.fullmatch(
            r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d{1,6})?)?(Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)",
            row.time,
            re.ASCII,
        )
        or any(
            type(x) is not str or len(x) > 3200 or _MARKER.search(x)
            for x in (row.user, row.assistant)
        )
        or not row.user.strip()
    ):
        raise ValueError("turn")
    try:
        return datetime.fromisoformat(row.time).astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("time") from exc


def prepare(
    question: str,
    ranked: tuple[Turn, ...],
    recent: tuple[Turn, ...] = (),
    *,
    now: datetime,
    max_chars: int = 3200,
    focused: bool = False,
) -> Review:
    """功能名：为显式追问组装原文与核对提示。
    适用条件：宿主已核对同一会话的角色、时点、授权和可读版本。历史按相关性，近期按时间正序。
    子功能：验证两组原件，按时间展示，按排名和问题选提示，聚焦模式仅提示作答边界。超出剩余字符数时整包留空。
    不适用条件：不选材、不自动注入，不替代授权复核、词元计量或事实判断。
    """
    if (
        type(focused) is not bool
        or type(question) is not str
        or not question.strip()
        or len(question) > 3200
        or type(ranked) is not tuple
        or len(ranked) > 20
        or type(recent) is not tuple
        or len(recent) > 6
        or type(now) is not datetime
        or now.utcoffset() is None
        or type(max_chars) is not int
        or not 0 <= max_chars <= 3200
    ):
        raise ValueError("request")
    if not ranked and not recent:
        return Review("empty")
    try:
        cutoff = now.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("cutoff") from exc
    times = {}
    for row in ranked + recent:
        instant = _instant(row)
        if row.turn in times or instant > cutoff:
            raise ValueError("duplicate or future")
        times[row.turn] = instant
    ordered = sorted(ranked, key=lambda x: x.turn)
    sequence = ordered + list(recent)
    if any(
        a.turn >= b.turn or times[a.turn] > times[b.turn]
        for a, b in zip(sequence, sequence[1:])
    ):
        raise ValueError("order")
    evidence = "【原话】\n" + "\n".join(row.render() for row in ordered)
    evidence += "\n【最近对话】\n" + "\n".join(row.render() for row in recent)
    guidance = "\n" + (_FOCUSED if focused else _guide(question, ranked + recent[::-1]))
    if len(evidence) + len(guidance) > max_chars:
        return Review("budget")
    return Review("ready", evidence, guidance)
