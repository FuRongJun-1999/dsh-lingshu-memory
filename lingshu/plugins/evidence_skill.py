"""内置证据核验。把可携带的清单绑定到随包发布的确定性代码。"""

from __future__ import annotations

from ..kernel import View
from ..kernel.ledger import digest
from ..kernel.model import check, keys
from . import levels
from .evidence_events import Evidence, Hold, bind
from .evidence_math import RETURNS, compute, contract, select
from .skill_package import Recipe

SKILL = "evidence-v1"
_GATES = ("question", "coverage", "binding", "calculation", "answer")
RECIPE = Recipe(
    "条件化证据核验",
    "v1",
    _GATES,
    _GATES,
    (
        "先写明问题所求、人物、动作、对象与返回类型。遗漏条件先补问。",
        "核对有权使用的材料是否齐全。缺页、截断或漏候选时停止。",
        "逐件核对原话或结构化事件，分开发言人、执行者、物主和发生时间。",
        "只在同一范围内按单号排重，排除计划和未发生，按事件日计算并核对冲突。",
        "复查类型、单位、来源与待发答案。任一关未过都不交付数值。",
    ),
    "仅对所给材料和显式条件负责。结构化事件的语义及材料齐全由调用方确认。"
    "不做身份认证、跨单位换算、任意语言理解、写入或事实核准。",
)

_NEXT = {
    "operation": "请从手册选择支持的运算。",
    "return_type": "按问题所求核对 returns 和运算是否一致。",
    "constraint": "有条件无法执行，请改用能处理该条件的方法，勿直接丢弃。",
    "required": "补齐所问的主体、动作、对象及该运算的必需字段。",
    "coverage": "先确认记录覆盖完整范围，缺页或身份不明时暂缓。",
    "sources": "重查当前事项中的日记原件、版本、可读范围和额度。",
    "binding": "核对出处、业务单号、说话人及角色，不能猜测。",
    "role_boundary": "检查角色边界或歧义，保留原话。",
    "quote": "只支持手册中的单句。勿改写原话。另有可靠映射时可改用 fact，并单独保留依据。",
    "date": "核对原件中的明确公历日。",
    "state_or_date": "补齐事件状态和发生日。",
    "future": "已发生日期晚于报告日，请复核计划与实绩。",
    "measure": "核对整数、单位及数量类型，或单个成员编号。",
    "fact_fields": "检查是否混用了数量、成员和不支持的字段。",
    "duplicate_source": "同一出处只能提供一次，复述应有自己的出处。",
    "owner": "核实物主。无标注不能当作任意物主。",
    "event": "回查同一单号的矛盾记录，不按发言时间挑选。",
    "unknown": "先确认事件是否实际发生。",
    "no_actual": "没有符合条件的实绩，请核对执行者、对象及完成凭据。",
    "amount": "补齐每笔实绩的明确数量。",
    "unit": "核实每条记录的计量单位，不自动换算。",
    "not_increment": "新增合计只接受新增明细。不要把累计快照叠加。",
    "baseline": "余额需有明确的期初累计值。",
    "day_order": "同日盘点和变动的先后不明，需更细时间依据。",
    "negative": "出现负余额，请核对期初值和逐笔变化。",
    "snapshot": "盘点与记录不一致，请核对相邻两次累计及期间变动。",
    "member": "核对逐项稳定编号，不能把汇总数当作成员。",
    "actors": "确认至少两位候选人，并为每人补齐实绩。",
    "tie": "同日并列，需更细时间依据，不能按发言先后裁定。",
    "endpoints": "核对起止动作及唯一对应的日期。",
    "order": "结束早于开始，请核对事件次序。",
    "candidate": "待发稿不匹配。请核对类型、值和单位。可去掉 candidate 单独复算。",
    "output": "程序给出的结果未通过复算，请停止交付。",
}


def _answer(ask: dict, rows: list[Evidence], result: dict, request: dict) -> None:
    """功能名：独立核对可交付值。适用条件：同一批事件已通过前置检查且有运算结果。
    子功能：复算最新累计后的变化、成员、端点或人选，检查精确类型、单位和可选待发答案。
    不适用条件：不能依据作答措辞改动原始运算，不接受真假值冒充整数。
    """
    op = ask["op"]
    expected = {"type": RETURNS[op]}
    facts = [r.fact for r in rows]
    if op in ("sum", "balance"):
        expected["unit"] = ask["unit"]
        value = 0
        for fact in reversed(facts):
            value += -fact.amount if fact.kind == "subtract" else fact.amount
            if fact.kind == "total":
                break
    elif op == "count":
        value = len(dict.fromkeys(f.member for f in facts))
    elif op in ("first", "last"):
        day = (min if op == "first" else max)(f.on for f in facts)
        value = next(f.actor for f in facts if f.on == day)
    elif op == "when":
        value = facts[0].on.isoformat()
    else:
        endpoints = {f.action: f.on for f in facts}
        value = (endpoints[ask["end_action"]] - endpoints[ask["action"]]).days
    expected["value"] = value
    for name, answer in (
        ("output", result),
        ("candidate", request.get("candidate", result)),
    ):
        if (
            type(answer) is not dict
            or type(answer.get("value")) is not type(value)
            or answer != expected
        ):
            raise Hold(name, status="mismatch")


def run(skill: str, request: dict) -> dict:
    """功能名：执行固定版本的条件化证据核验。适用条件：显式传入有权处理的有限记录。
    子功能：检查契约、覆盖声明、全部绑定、结果与待发稿，回执区分未查、未过和通过。
    不适用条件：不解释清单文字为代码，不读取环境或修改记忆的核验状态。
    """
    check(skill == SKILL, "skill_version")
    check(
        type(request) is dict
        and type(request.get("ask")) is dict
        and type(request.get("records")) is list
        and len(request["records"]) <= 64
        and request.keys() <= {"ask", "complete", "records", "candidate"},
        "request",
    )
    ask, records = request["ask"], request["records"]
    checks = dict.fromkeys(RECIPE.required)
    receipt = {
        "skill": SKILL,
        "recipe": RECIPE.id,
        "checks": checks,
        "input_sha256": digest(request),
        "candidate_checked": False,
        "deliverable": False,
    }
    stage = "question"
    try:
        contract(ask)
        checks[stage] = True
        stage = "coverage"
        if request.get("complete") is not True or not records:
            raise Hold("coverage")
        checks[stage] = True
        stage = "binding"
        rows = [bind(r) for r in records]
        ids = tuple(r.id for r in rows)
        if not keys(ids, 64):
            raise Hold(
                "duplicate_source", *sorted({k for k in ids if ids.count(k) > 1})
            )
        skipped = {}
        receipt["basis"] = (
            "literal" if all("text" in r for r in records) else "host_mapped"
        )
        selected = select(ask, rows, skipped)
        receipt["considered"] = [r.id for r in selected]
        receipt["excluded"] = skipped
        checks[stage] = True
        stage = "calculation"
        result = compute(ask, selected)
        checks[stage] = True
        stage = "answer"
        receipt["candidate_checked"] = "candidate" in request
        _answer(ask, selected, result, request)
        checks[stage] = True
    except Hold as stop:
        checks[stage] = False
        return dict(
            receipt,
            status=stop.status,
            reason=stop.reason,
            next=_NEXT[stop.reason],
            refs=list(stop.refs) or receipt.get("considered", []),
        )
    check(all(checks.values()), "checklist")
    receipt["used"] = receipt.pop("considered")
    return dict(receipt, status="computed", deliverable=True, result=result)


def from_diary(view: View, event: str, skill: str, request: dict) -> dict:
    """功能名：在持有人的当前工作快照执行核验。适用条件：专用事项内每条日记消息是一张单事件回执。
    子功能：核对完整目标集合和分层证据包，按版本读回正文、来源和发言日期，再交给相同核验器。
    不适用条件：不接受替换正文，不把缺席、跨事项、归档或未决的材料当作无关项跳过。
    """
    check(skill == SKILL, "skill_version")
    check(type(request) is dict and type(request.get("records")) is list, "request")
    mappings = request["records"]
    required = {"id", "event", "actor", "action", "object"}
    check(
        all(
            type(m) is dict and required <= m.keys() <= required | {"owner"}
            for m in mappings
        ),
        "mapping",
    )
    if request.get("complete") is not True or not mappings:
        return dict(run(skill, request), head=view.head, basis="diary")
    ids = tuple(m["id"] for m in mappings)
    check(ids and keys(ids, 16), "selection")
    q = levels.Request(event, ids, "evidence", max_bytes=65536)
    pool = {
        n.id
        for n in view.live.values()
        if n.event == event
        and n.part == "diary"
        and n.kind == "message"
        and not view.editions[n.id].archived
    }
    if (
        set(ids) != pool
        or levels.collect(view, q).status != "ready"
        or any(not view.live[k].root for k in ids)
    ):
        checks = dict.fromkeys(_GATES)
        checks["binding"] = False
        return {
            "skill": skill,
            "recipe": RECIPE.id,
            "checks": checks,
            "input_sha256": digest(request),
            "candidate_checked": False,
            "status": "incomplete",
            "reason": "sources",
            "deliverable": False,
            "refs": [],
            "next": _NEXT["sources"],
            "head": view.head,
            "basis": "diary",
        }
    records = []
    for entry in mappings:
        note = view.live[entry["id"]]
        records.append(
            dict(
                entry,
                text=note.body,
                speaker=note.source,
                reported=note.occurred.date().isoformat(),
            )
        )
    result = run(skill, dict(request, records=records))
    return dict(result, head=view.head, basis="diary")
