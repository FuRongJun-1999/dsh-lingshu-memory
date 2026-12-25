"""把对话整理成可回查的情景，所有标签只用于找材料。"""

from types import SimpleNamespace
import re

from .auto_filing import complete_filing
from .catalog_records import Filing
from .changes import _recognize

_CONDITION = re.compile(
    r"如果|只有|仅限|仅当|除非|当.+时|前提|条件|不适用|若|之前|以后|期间|\b(?:if|unless|only when)\b",
    re.I,
)
_CHANGE = re.compile(
    r"更正|改成|改到|改为|取消|撤回|不再|反例|延期|推迟|提前|其实|纠正"
)
_PLAN = re.compile(r"准备|计划|打算|希望|预计|将要|可能|建议|可以考虑")
_TIME = re.compile(
    r"周[一二三四五六日天]|星期|明天|昨天|今天|[0-9]+[年月日点]|[0-9]+:[0-9]+"
)


_MORE_CONDITIONS = re.compile(
    r"(?:^|[，,：:、\s])(?:要是|假如|倘若|只要(?!求)|万一)(?=[^，,。！？!?；;\s])"
    r"|(?:你|我|他|她|我们|大家|明天|今天|天气)要是"
)
_SHORT_CANCEL = re.compile(
    r"(?:临时|暂时|这次|本次|现已|已经|先)?取消(?:了|啦)?"
    r"(?:[，,]\s*(?:日期|时间)?(?:待定|另定|另行通知))?[。！!]*"
)


def describe(role, body, *, version=2):
    """功能名：抽取未核验情景。适用条件：单个有角色归属的原话块。
    子功能：保留变更、条件、计划和时间字面线索，复用编目与变更识别，按原句摘录。
    不适用条件：推定知识成立、执行指令、绑定身份或修改自我。"""
    sample = body[:4096]
    filing = complete_filing(SimpleNamespace(body=sample, title=""), Filing())
    signal = _recognize(sample)[0]
    if version == 2 and signal == "no_cue" and _SHORT_CANCEL.fullmatch(body.strip()):
        signal = "cancel_candidate"
    cues = []
    conditions = []
    fragments = re.findall(r"[^。！!？?；;\n]+[。！!？?；;]?", sample)
    for line in fragments:
        line = " ".join(line.split())
        if not line:
            continue
        conditional = bool(
            _CONDITION.search(line) or (version == 2 and _MORE_CONDITIONS.search(line))
        )
        if conditional and len(conditions) < 3:
            conditions.append(line[:160])
        cues.append(
            (
                int(bool(_CHANGE.search(line))) * 4
                + 2 * conditional
                + int(bool(_TIME.search(line))),
                line,
            )
        )
    line = max(cues, key=lambda pair: pair[0], default=(0, ""))[1]
    labels = [
        tag
        for tag, pattern in (
            ("变更待核", _CHANGE),
            ("计划或意向", _PLAN),
            ("时间线索", _TIME),
            ("条件待核", _CONDITION),
        )
        if pattern.search(sample)
    ]
    if version == 2 and conditions and "条件待核" not in labels:
        labels.append("条件待核")
    if "?" in sample or "？" in sample:
        labels.append("提问")
    summary = ("用户" if role == "user" else "助手") + "原话摘录 · " + line[:180]
    return dict(
        summary=summary,
        conditions=conditions,
        tags=labels,
        change_hint=signal,
        terms=list(filing.purposes + filing.aliases),
        function_name=filing.function_name,
        partial=len(body) > 4096 or len(line) > 180,
        condition_status="unverified" if conditions else "unknown",
    )


def event_cue(summary, body):
    """功能名：限定可回查的前件。适用条件：有明确日程线索的短句。
    子功能：拒绝多项并列、提问及过长摘录。不适用条件：认定取消对象或生效时间。"""
    if summary["partial"] or "提问" in summary["tags"] or len(body) > 180:
        return False
    line = summary["summary"].partition(" · ")[2]
    return bool(
        line == body.strip()
        and ("时间线索" in summary["tags"] or summary["change_hint"] == "reschedule")
        and not re.search(r"取消|撤回|[、；;]|以及|同时|和|另有|还有", line)
        and re.search(
            r"排练|演出|活动|会议|预约|出行|计划|比赛|行程|聚会|课程|安排|约定|改到|改成|改为",
            line,
        )
    )
