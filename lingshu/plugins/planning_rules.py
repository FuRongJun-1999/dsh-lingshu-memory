"""计划、来源条件与量化验收的确定性判据。没有读写副作用。"""

import re
import unicodedata
from datetime import date, datetime, time, timedelta, timezone

from ..kernel.model import Rejected, check, key, text

ZONE = timezone(timedelta(hours=8))
DAY = timedelta(days=1)
KINDS = {
    "event": "diary",
    "goal": "library",
    "promise": "contacts",
    "agreement": "contacts",
}
TASK_STATES = {
    "todo": "待办",
    "active": "进行中",
    "waiting": "等待中",
    "blocked": "受阻",
    "paused": "暂停",
    "review": "待验收",
    "done": "已完成",
    "cancelled": "已取消",
}
UNITS = (
    "件",
    "份",
    "人",
    "次",
    "项",
    "场",
    "条",
    "天",
    "页",
    "分钟",
    "秒",
    "千克",
    "克",
    "米",
    "元",
    "分",
    "字节",
)
DEFAULTS = {
    "day": None,
    "time": None,
    "important": None,
    "urgent": False,
    "owner": None,
    "parent": None,
    "handled": False,
    "check": None,
}


def label(value, size):
    """功能名：限制短名称。
    适用条件：日程、负责人或复核人的单行文本。
    子功能：检查长度、首尾空白、换行和不可见控制字符。
    不适用条件：不凭姓名识别真实身份。
    """
    return (
        text(value, size)
        and value.strip() == value
        and not any(unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in value)
    )


def offset(value: str) -> timezone:
    """功能名：解析显式时区偏移。
    适用条件：本地命令指定 UTC、Z 或带符号的小时与分钟。
    子功能：限制到正负十四小时，校验分钟，不依赖系统默认时区。
    不适用条件：固定偏移不提供夏令时规则，命名时区由可信宿主另行解析。
    """
    if value in ("Z", "UTC"):
        return timezone.utc
    check(
        type(value) is str and re.fullmatch(r"[+-][0-9]{2}:[0-5][0-9]", value),
        "timezone",
    )
    minutes = int(value[1:3]) * 60 + int(value[4:])
    check(minutes <= 14 * 60, "timezone")
    return timezone(timedelta(minutes=minutes if value[0] == "+" else -minutes))


def moment(day, clock, *, zone=ZONE):
    """功能名：按照计划归属时区解释日期与可选分钟。
    适用条件：标准公历日期，可附二十四小时制时分，未指定时保留旧版东八区口径。
    子功能：校验日期，拒绝跳时或重叠时刻，全天安排用当天最后一刻判断逾期。
    不适用条件：不猜测时区、相对日期或缺日的钟点。
    """
    if day is None:
        check(clock is None, "plan_date")
        return None
    check(
        type(day) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day),
        "plan_date",
    )
    check(
        clock is None
        or type(clock) is str
        and re.fullmatch(r"[0-9]{2}:[0-9]{2}", clock),
        "plan_date",
    )
    try:
        d = date.fromisoformat(day)
        at = time.max if clock is None else time.fromisoformat(clock)
    except ValueError:
        raise Rejected("plan_date") from None
    check(1900 <= d.year <= 2199, "plan_date")
    value = datetime.combine(d, at, tzinfo=zone)
    check(
        value.utcoffset() is not None
        and value.utcoffset() == value.replace(fold=1).utcoffset()
        and value.astimezone(timezone.utc).astimezone(zone) == value,
        "plan_time_zone",
    )
    return value


def measurement(data):
    """功能名：核对定量读数。
    适用条件：目标或实测已明确单位和非负整数。
    子功能：校验单位、整数范围及可选的完整文件摘要。
    不适用条件：布尔值、分数、字符串及隐式单位换算均不接受。
    """
    return (
        data["unit"] in UNITS
        and type(data["value"]) is int
        and 0 <= data["value"] <= 1_000_000_000
        and (
            "sha256" not in data
            or type(data["sha256"]) is str
            and re.fullmatch("[0-9a-f]{64}", data["sha256"]) is not None
        )
    )


def settings(raw):
    """功能名：校验一份完整排期设置。
    适用条件：持有人新建或完整替换设置，省略项按默认值。
    子功能：核对日期、优先位、责任人、上级及定量验收的两个必要角色。
    不适用条件：不接收自填象限、验收状态或半张验收单。
    """
    check(type(raw) is dict and raw.keys() <= DEFAULTS.keys(), "plan_fields")
    p = DEFAULTS | raw
    moment(p["day"], p["time"])
    check(
        (p["owner"] is None or label(p["owner"], 48))
        and (p["important"] is None or type(p["important"]) is bool)
        and type(p["urgent"]) is bool
        and type(p["handled"]) is bool
        and (p["parent"] is None or key(p["parent"])),
        "plan_fields",
    )
    spec = p["check"]
    if spec is not None:
        check(
            type(spec) is dict
            and set(spec) - {"sha256"} == {"fact", "rule", "unit", "value"}
            and key(spec["fact"])
            and key(spec["rule"])
            and measurement(spec)
            and p["owner"] is not None
            and p["day"] is not None,
            "plan_check",
        )
    return p


def normalize(name):
    """功能名：比较两份责任标注。
    适用条件：两个已通过格式检查的来源或人名。
    子功能：折叠兼容字符、大小写和空白，挡住明显的同名自验。
    不适用条件：别名与借用标识无法据此查明。
    """
    return "".join(unicodedata.normalize("NFKC", name).casefold().split())


def result(raw):
    """功能名：校验实测回报的格式。
    适用条件：复核人独立提供读数、单位和来源编号。
    子功能：限定字段集合和度量范围，杜绝外部传入通过标记。
    不适用条件：不从目标预填实测数字，不确认报告真伪。
    """
    check(
        type(raw) is dict
        and set(raw) - {"sha256"} == {"value", "unit", "reviewer", "source"}
        and measurement(raw)
        and label(raw["reviewer"], 48)
        and key(raw["source"]),
        "plan_result",
    )
    return raw


def role(note):
    """功能名：区分现场实录与执行规则。
    适用条件：同事项内已通过可读检查的原件。
    子功能：事实限独立观察的日记事件，规则限明确陈述的图书馆方法。
    不适用条件：推测、转述、依赖结论及同名异类材料均不能补位。
    """
    if note.root and not note.against:
        return {
            ("diary", "event", "observed"): "fact",
            ("library", "method", "stated"): "rule",
        }.get((note.part, note.kind, note.origin))
    return None


def conditions(note, spec, sources):
    """功能名：逐项找出量化验收缺失的条件。
    适用条件：已取得目标和按角色筛过的当前原件索引。
    子功能：重查版本、事项和不同的声明来源，分别返回缺少的角色。
    不适用条件：不判断原文中未结构化的定义，不能发现未声明的业务条件。
    """
    if spec is None:
        return []
    if (note.part, note.kind) != ("library", "goal"):
        return ["check"]
    found = {normalize(note.source)}
    gaps = []
    for kind in ("fact", "rule"):
        ref = sources.get(spec[kind])
        if ref is None or ref.event != note.event or role(ref) != kind:
            gaps.append(kind)
        elif normalize(ref.source) in found:
            gaps.append("lineage")
        else:
            found.add(normalize(ref.source))
    return gaps


def judge(note, p, sources, report):
    """功能名：复算同版任务的独立读数。
    适用条件：验收单事先登记，相关角色和任务可用性已核对。
    子功能：分开未设置、待实测、非独立、单位或数值不符、数量符合及样件比对。
    不适用条件：处理勾选和树中其他节点的结果不参与计算。
    """
    spec = p["check"]
    if spec is None:
        return "unset"
    if report is None:
        return "awaiting"
    origins = {
        normalize(n.source)
        for n in (note, sources[spec["fact"]], sources[spec["rule"]])
    }
    if (
        normalize(report["reviewer"]) == normalize(p["owner"])
        or normalize(report["source"]) in origins
    ):
        return "dependent"
    if report["unit"] != spec["unit"]:
        return "unit"
    if report["value"] != spec["value"]:
        return "mismatch"
    if "sha256" not in spec:
        return "matched"
    return "passed" if report.get("sha256") == spec["sha256"] else "content"


def priority(note, p, now, *, announced=False, zone=ZONE):
    """功能名：把同一条记忆映射到日期节点和唯一象限。
    适用条件：已明确当前时间、有效记忆和排期设置。
    子功能：按计划时区定位日期，以实际时差计算二十四小时边界，分开计划、期限和超期。
    不适用条件：不把历史事件自动变成拖欠，不让已处理标记结清承诺。
    """
    slots, times = [], []
    if note.kind == "event" or announced:
        at = note.occurred.astimezone(zone)
        slots.append(
            {
                "kind": "starts" if announced else "occurred",
                "day": str(at.date()),
                "time": at.strftime("%H:%M"),
            }
        )
        if at > now:
            times.append(("starts", at))
    if p["day"]:
        slots.append({"kind": "plan", "day": p["day"], "time": p["time"]})
        if not p["handled"]:
            times.append(("plan", moment(p["day"], p["time"], zone=zone)))
    if note.due is not None:
        due = note.due.astimezone(zone)
        times.append(("due", due))
        slots.append(
            {"kind": "due", "day": str(due.date()), "time": due.strftime("%H:%M")}
        )
    late = [kind for kind, t in times if t < now and kind != "starts"]
    near = [kind for kind, t in times if t <= now + DAY]
    important = p["important"]
    if important is None:
        important = (
            note.kind in ("promise", "goal", "agreement")
            or note.role == "duty"
            or "重要" in note.tags
        )
    urgent = (p["urgent"] and (not p["handled"] or note.kind == "promise")) or bool(
        near
    )
    quad = 1 + 2 * int(not important) + int(not urgent)
    return {
        "slots": slots,
        "quadrant": quad,
        "important": important,
        "urgent": urgent,
        "near": near,
        "late": late,
    }, [t for _, t in times]
