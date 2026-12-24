"""核验前的角色和事件绑定。逐句回查与宿主提供的结构化事实分开标记。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from ..kernel.model import check, key, short


class Hold(Exception):
    """领域内的暂缓，区别于接口层的格式错误。"""

    def __init__(self, reason: str, *refs: str, status: str = "incomplete"):
        """功能名：携带暂缓原因。适用条件：不能在当前证据下确定答案。
        子功能：只带稳定原因、状态和来源编号。不适用条件：不传递候选答案或原文。
        """
        super().__init__(reason)
        self.reason, self.refs, self.status = reason, refs, status


@dataclass(frozen=True)
class Fact:
    actor: str
    action: str
    object: str
    owner: str | None
    on: date
    state: str
    kind: str = "event"
    amount: int | None = None
    unit: str | None = None
    member: str | None = None


@dataclass(frozen=True)
class Evidence:
    id: str
    event: str
    speaker: str
    reported: date
    fact: Fact


ROLES = ("actor", "action", "object")
_STATES = {"已": "done", "计划": "plan", "未": "denied", "待确认": "unknown"}
_KINDS = {"累计": "total", "新增": "add", "减少": "subtract"}
_DATE = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
_AMOUNT = re.compile(
    r"(累计|新增|减少)(0|[1-9][0-9]{0,11})([a-zA-Z\u4e00-\u9fff]{1,12})"
)


def day(value: object, ref: str) -> date:
    """功能名：识别公历日。适用条件：原件声明了确定日期。
    子功能：核对格式、月份、闰年及日界。不适用条件：不根据发言日推测相对日期。
    """
    if type(value) is str and re.fullmatch(_DATE, value):
        try:
            return date.fromisoformat(value)
        except ValueError:
            pass
    raise Hold("date", ref)


def _literal(row: dict) -> dict:
    """功能名：整句核对中文单事件回执。适用条件：提供原句及独立的角色绑定。
    子功能：从原话提取发生日、状态、成员或数量，逐字核对主语、动作、物主和对象。
    不适用条件：不截取子串，不处理省略、别名、复句和任意散文。
    """
    ref, body = row["id"], row["text"]
    if not short(body, 512):
        raise Hold("quote", ref)
    for k in (*ROLES, "owner"):
        if k in row and (
            not re.fullmatch(r"[\w .-]+", row[k])
            or re.search(r"已|计划|待确认|未|不|没|否认|的", row[k])
        ):
            raise Hold("role_boundary", ref)
    target = (row["owner"] + "的" if "owner" in row else "") + row["object"]
    pattern = (
        f"({_DATE})，{re.escape(row['actor'])}(已|计划|未|待确认)"
        + re.escape(row["action"] + target)
        + r"(?:，([^，。]+))?。?"
    )
    match = re.fullmatch(pattern, body)
    if not match:
        raise Hold("quote", ref)
    on, state, extra = match.groups()
    data = {"on": on, "state": _STATES[state]}
    if extra is None:
        return data
    if extra.startswith("编号") and key(extra[2:]):
        return {**data, "member": extra[2:]}
    amount = _AMOUNT.fullmatch(extra)
    if not amount:
        raise Hold("measure", ref)
    kind, value, unit = amount.groups()
    return {**data, "kind": _KINDS[kind], "amount": int(value), "unit": unit}


def _fact(row: dict, data: dict) -> Fact:
    """功能名：把一个事件归入互斥的数据类型。适用条件：角色字段已单独核对。
    子功能：日期与完成状态必填，区分普通事件、单个成员和带单位的整数变化。
    不适用条件：不把容量当增量，不把布尔值或汇总数当作成员编号。
    """
    ref = row["id"]
    check(type(data) is dict, "fact")
    if "on" not in data or data.get("state") not in _STATES.values():
        raise Hold("state_or_date", ref)
    extra = data.keys() - {"on", "state"}
    kind = "event"
    if extra == {"member"} and key(data["member"]):
        kind = "member"
    elif extra == {"amount", "unit", "kind"}:
        kind = data["kind"]
        if (
            kind not in _KINDS.values()
            or type(data["amount"]) is not int
            or not 0 <= data["amount"] < 10**12
            or not short(data["unit"], 12)
        ):
            raise Hold("measure", ref)
    elif extra:
        raise Hold("fact_fields", ref)
    return Fact(
        row["actor"],
        row["action"],
        row["object"],
        row.get("owner"),
        day(data["on"], ref),
        data["state"],
        kind,
        data.get("amount"),
        data.get("unit"),
        data.get("member"),
    )


def bind(row: dict) -> Evidence:
    """功能名：绑定出处、发言和实际事件。适用条件：每个出处只有一条原句或一份结构化事件。
    子功能：限制字段和编号，回查原句，区分发言日期与发生日期，保留单号供跨来源去重。
    不适用条件：无法替调用方鉴别身份、凭空补齐原件或证明单号的现实唯一性。
    """
    check(type(row) is dict and key(row.get("id")), "source")
    ref = row["id"]
    required = {"id", "event", "speaker", "reported", *ROLES}
    if not required <= row.keys() or not key(row["event"]):
        raise Hold("binding", ref)
    check(row.keys() - required - {"owner"} in ({"text"}, {"fact"}), "record_fields")
    if not all(short(row[k], 96) for k in (*ROLES, "speaker", "owner") if k in row):
        raise Hold("binding", ref)
    fact = _fact(row, _literal(row) if "text" in row else row["fact"])
    reported = day(row["reported"], ref)
    if fact.state in ("done", "denied") and fact.on > reported:
        raise Hold("future", ref)
    return Evidence(ref, row["event"], row["speaker"], reported, fact)
