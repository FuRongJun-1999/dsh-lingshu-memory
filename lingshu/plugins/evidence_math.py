"""只对已绑定的同一问题计算，结果不授予写入、发布或复核权限。"""

from __future__ import annotations

from ..kernel.model import short
from .evidence_events import Evidence, Hold

RETURNS = {
    "balance": "quantity",
    "sum": "quantity",
    "count": "count",
    "when": "date",
    "elapsed": "days",
    "first": "person",
    "last": "person",
}


def contract(ask: dict) -> None:
    """功能名：先约定所求及返回类型。适用条件：调用方把问题拆成一个有限运算。
    子功能：检查主语或候选人、动作、物件、单位、物主和双端点的独立性。
    不适用条件：不能把未知条件当作无条件，不能猜测身份或时间区间。
    """
    op = ask.get("op")
    if type(op) is not str or op not in RETURNS:
        raise Hold("operation", status="unsupported")
    if ask.get("returns") != RETURNS[op]:
        raise Hold("return_type", status="mismatch")
    fields = {"object", "action"}
    allowed = {"op", "returns"}
    if op in ("first", "last"):
        allowed.add("actors")
        actors = ask.get("actors")
        if (
            type(actors) is not list
            or not 2 <= len(actors) <= 16
            or not all(short(x, 96) for x in actors)
            or len(set(actors)) != len(actors)
        ):
            raise Hold("actors")
    else:
        fields.add("actor")
    if op in ("sum", "balance"):
        fields.add("unit")
    if op == "elapsed":
        fields.add("end_action")
        if ask.get("end_action") == ask.get("action"):
            raise Hold("endpoints")
    if "owner" in ask:
        fields.add("owner")
    if not all(short(ask.get(k), 12 if k == "unit" else 96) for k in fields):
        raise Hold("required")
    if set(ask) - fields - allowed:
        raise Hold("constraint", status="unsupported")


def select(ask: dict, rows: list[Evidence], skipped: dict) -> list[Evidence]:
    """功能名：找齐同一目标下的已发生事件。适用条件：所有原件已经绑定，单号由来源给定。
    子功能：对齐对象与物主，核对同号实绩，一致时取较早报告为出处，按实际日期排序。
    不适用条件：不按收到消息的先后消解矛盾，不把两次同量操作合为一笔。
    """
    people = ask["actors"] if "actors" in ask else [ask["actor"]]
    actions = (ask["action"], ask.get("end_action"))
    groups = {}
    for row in rows:
        groups.setdefault(row.event, []).append(row)
    selected = []
    for group in groups.values():
        relevant = [
            r
            for r in group
            if r.fact.actor in people
            and r.fact.action in actions
            and r.fact.object == ask["object"]
        ]
        if not relevant:
            skipped.update((r.id, "scope") for r in group)
            continue
        if any((r.fact.owner is not None) != ("owner" in ask) for r in relevant):
            raise Hold("owner", *(r.id for r in relevant))
        matches = [r for r in relevant if r.fact.owner == ask.get("owner")]
        if not matches:
            skipped.update((r.id, "scope") for r in group)
            continue
        refs = sorted(r.id for r in group)
        roles = {(r.fact.actor, r.fact.action) for r in group}
        if len(matches) != len(group) or len(roles) > 1:
            raise Hold("event", *refs, status="conflict")
        actual = [r for r in group if r.fact.state == "done"]
        if actual and any(
            r.fact.state == "denied"
            or r.fact.state == "done"
            and r.fact != actual[0].fact
            for r in group
        ):
            raise Hold("event", *refs, status="conflict")
        if any(r.fact.state == "unknown" for r in group):
            raise Hold("unknown", *refs)
        # 只有确认属于同一笔且实绩完全相同时才选择代表出处。
        primary = min(actual, key=lambda r: (r.reported, r.id), default=None)
        for r in group:
            if r.fact.state != "done":
                skipped[r.id] = r.fact.state
            elif r is not primary:
                skipped[r.id] = "duplicate"
            else:
                selected.append(r)
    if not selected:
        raise Hold("no_actual", *(r.id for r in rows if skipped[r.id] != "scope"))
    return sorted(selected, key=lambda r: (r.fact.on, r.id))


def _quantity(op: str, rows: list[Evidence], unit: str) -> int:
    """功能名：按日期对账。适用条件：相同单位、相同对象的非负整数记录。
    子功能：求新增合计或从首个累计逐日核对增减和后续累计，拒绝日内顺序不明及负余额。
    不适用条件：不从累计估算流量，不转换单位，不用最后一次盘点掩盖冲突。
    """
    groups = {}
    for row in rows:
        f = row.fact
        if f.amount is None:
            raise Hold("amount", row.id)
        if f.unit != unit:
            raise Hold("unit", row.id)
        if op == "sum" and f.kind != "add":
            raise Hold("not_increment", row.id)
        groups.setdefault(f.on, []).append(row)
    if op == "sum":
        return sum(r.fact.amount for r in rows)
    value = None
    for group in groups.values():
        refs = [r.id for r in group]
        totals = {r.fact.amount for r in group if r.fact.kind == "total"}
        changes = [r.fact for r in group if r.fact.kind != "total"]
        if totals and changes:
            raise Hold("day_order", *refs)
        if totals:
            if len(totals) != 1 or value is not None and value not in totals:
                raise Hold("snapshot", *refs, status="conflict")
            value = totals.pop()
        elif value is None:
            raise Hold("baseline", *refs)
        else:
            value += sum(f.amount if f.kind == "add" else -f.amount for f in changes)
            if value < 0:
                raise Hold("negative", *refs, status="conflict")
    return value


def compute(ask: dict, rows: list[Evidence]) -> dict:
    """功能名：从有序且非空的已核对事件返回一种结果。适用条件：问题契约和绑定已通过。
    子功能：分开整数、集合、日期、时长与人物，检查端点唯一性、成员编号、候选齐备和并列。
    不适用条件：不猜同日先后，不把汇总量当作独立成员，不外推未出现的候选。
    """
    op = ask["op"]
    if op in ("sum", "balance"):
        return {
            "type": "quantity",
            "unit": ask["unit"],
            "value": _quantity(op, rows, ask["unit"]),
        }
    if op == "count":
        if any(r.fact.member is None for r in rows):
            raise Hold("member", *(r.id for r in rows if r.fact.member is None))
        return {"type": "count", "value": len({r.fact.member for r in rows})}
    if op in ("first", "last"):
        if set(ask["actors"]) != {r.fact.actor for r in rows}:
            raise Hold("actors")
        extreme = rows[0 if op == "first" else -1].fact
        if any(r.fact.on == extreme.on and r.fact.actor != extreme.actor for r in rows):
            raise Hold("tie", *(r.id for r in rows if r.fact.on == extreme.on))
        return {"type": "person", "value": extreme.actor}
    starts = {r.fact.on for r in rows if r.fact.action == ask["action"]}
    if len(starts) != 1:
        raise Hold("endpoints")
    start = starts.pop()
    if op == "when":
        return {"type": "date", "value": start.isoformat()}
    ends = {r.fact.on for r in rows if r.fact.action == ask["end_action"]}
    if len(ends) != 1 or len(rows) != 2:
        raise Hold("endpoints")
    days = (ends.pop() - start).days
    if days < 0:
        raise Hold("order", status="conflict")
    return {"type": "days", "value": days}
