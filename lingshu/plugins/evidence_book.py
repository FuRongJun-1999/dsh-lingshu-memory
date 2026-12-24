"""随安装包发布的只读方法页与练习，不接触个人知识库。"""

from __future__ import annotations

import re
from dataclasses import asdict
from datetime import UTC, datetime

from ..kernel import Change, Engine, Horizon, Ledger, Note, Query, Scope
from ..kernel.ledger import loads
from ..kernel.model import check
from . import knowledge
from .evidence_math import RETURNS
from .evidence_skill import RECIPE, SKILL, run
from .matching import clean
from .skill_package import unpack

BOOK = Scope("builtin", "handbook")
_EDITION = datetime(2026, 12, 24, tzinfo=UTC)
_RULES = {
    "conditions": (
        "计算前先查齐必要条件",
        "总量、增量、差值、集合需要不同的依据。两次转述可能对应同一批次，得先看单号。"
        "漏页时暂缓，缺记录不能算零。发生冲突要保留双方出处。",
    ),
    "roles": (
        "谁在说、谁做了、东西归谁",
        "小桥说小川归还了小山的书。发言者是小桥，执行者是小川，所有者是小山。"
        "主体、动作、对象、物主必须在同一原件中对应。短名和同名都需要消歧。",
    ),
    "time": (
        "最早与最晚、何时发生、相隔几天",
        "昨天说下周计划送达，不能证明今天已签收。时间间隔用实际日期算。按发生日排序，排除计划和未发生。"
        "两人同日完成而没有时刻，无法判定谁先。不要用消息顺序破局。",
    ),
    "quantity": (
        "累计和新增、余量对账、去重计数",
        "一共多少箱？累计十箱后又增加两箱，后来盘点为十二箱。再把十二加一次会重算。"
        "新增合计只接受增量。成员数量按编号去重，汇总和容量不能代替成员明细。",
    ),
    "answer": (
        "回答类型与原话一致性",
        "问人名不能交付日期。问经过天数不能交付结束日。数值正确但单位错误也要暂缓。"
        "验算后仍需按原始问题检查语义，核对通过不等于取得执行权限。",
    ),
}
_ABSTRACT = (
    "按条件核对证据和事件归属，检查遗漏、矛盾、计划与实际，再复算数量、"
    "余额、日期差、先后与不同成员，或复核候选答案。每条依据只在声明范围内生效。"
    " evidence verification, actor, owner, inventory, balance, amount, sum, count, distinct, quantity, dates, days, duration, order, first, last."
)


def handbook(engine: Engine, phrase: str, *, detail: bool) -> dict:
    """功能名：将固定方法页投影到临时图书馆。适用条件：启动器新建专用空内存引擎。
    子功能：按原件和论证路线建立知识页，以当前可读集合检索，关联到包内指定版本的清单。
    不适用条件：不导入个人工作区，不把路径齐备解释成实证成功或用户批准。
    """
    at = Horizon(_EDITION, _EDITION)
    initial = engine.snapshot(at)
    check(initial.scope == BOOK and initial.head == Ledger(BOOK).head, "handbook")
    notes = tuple(
        Note(k, "library", "method", title, body, SKILL, _EDITION, "handbook")
        for k, (title, body) in _RULES.items()
    )
    engine.submit(
        tuple(Change("add", note=n) for n in notes),
        expected=initial.head,
        token="principles",
        known=_EDITION,
    )
    view = engine.snapshot(at)
    draft = knowledge.Draft(SKILL, RECIPE.name, _ABSTRACT, (tuple(_RULES),))
    preview = knowledge.preview(view, draft)
    check(preview.status == "review", "handbook")
    knowledge.publish(
        engine,
        draft,
        expected=view.head,
        token=SKILL,
        now=_EDITION,
        fingerprint=preview.fingerprint,
    )
    view = engine.snapshot(at)
    (entry,) = knowledge.page(view, SKILL)
    check(entry.status == "grounded" and entry.category == "entry", "handbook")
    hits = engine.in_view("library", Query(phrase, 8, 16384), view)
    engine.validate(view)
    item = {
        "id": SKILL,
        "name": RECIPE.name,
        "summary": view.live[entry.id].body,
        "knowledge_id": entry.id,
        "recipe_id": RECIPE.id,
        "show": f"lingshu1 skill show {SKILL}",
        "run": f"lingshu1 skill run {SKILL}",
    }
    if not detail:
        matches = [h.document.id for h in hits.hits]
        # 单纯字母双字重合会让不相关的英文问题误命中手册。
        if phrase and clean(phrase).isascii():
            words = set(re.findall("[a-z0-9]+", clean(phrase)))
            matches = [
                k
                for k in matches
                if words.intersection(
                    re.findall("[a-z0-9]+", clean(view.live[k].body + " " + SKILL))
                )
            ]
        return {"skills": [item] if matches else [], "matches": matches}
    return {
        **item,
        "knowledge": asdict(entry),
        "sources": {n.id: {"title": n.title, "body": n.body} for n in notes},
        "checklist": loads(RECIPE.pack()),
        "usage": instructions(),
        "example": example(),
    }


def instructions() -> dict:
    """功能名：说明固定版本的调用协议。适用条件：接收者已找到手册页。
    子功能：列出所求、原件、可选核稿、回执和退出规则。不适用条件：不能作为授权或任意脚本入口。
    """
    return {
        "stdin": "发送一份 UTF-8 JSON。每次只问一件事。complete 为 true 表示调用方确认范围内无漏项，否则暂缓。",
        "ask": "op、returns、actor、action、object 必填。有物主加 owner。其余字段按下表。",
        "returns": RETURNS,
        "operations": {
            "balance": "累计起点加之后的新增、减少。需 unit。遇后续累计查账，同日累计和增量先查顺序。",
            "sum": "纯新增合计，需 unit。累计、减少不能混入。",
            "count": "按不同成员编号计数，每笔已发生事件须有编号。",
            "when": "唯一的实际发生日期。",
            "elapsed": "由 action 到 end_action 的自然日差，首日不计。两端须各有一件。",
            "first / last": "问执行者。用 actors 人名数组代替 actor，至少两人，每人须有实绩，同日并列暂缓。",
        },
        "records": (
            "最多 64 条。每条给 id（唯一出处）、event（业务单号，复述用同号）、speaker（发言人）、"
            "reported（发言日）、actor（执行者）、action（动词）、object（对象）、可选 owner（物主）。"
            "编号限 1–96 位英数字及 ._-，以英数字开头。保留不同主体、未发生和矛盾记录，不先筛答案。"
        ),
        "text": (
            "原句照录。格式为 YYYY-MM-DD，执行者已动作物主的对象，新增3件。"
            "状态只用 已、计划、未、待确认。无物主省去“物主的”。末段可省，或为累计N件、"
            "新增N件、减少N件、编号X。N 是非负整数。只接受单义短句，不得为通过核验改写原文。"
        ),
        "fact": (
            "已有结构化记录可用 fact 代替 text。含 on（发生日）、state（done/plan/denied/unknown）。"
            "可另给 member，或同时给 kind（total/add/subtract）、amount 和 unit。"
            "此时 basis 为 host_mapped，字段归属由宿主负责，不能据此声称原句已核对。"
        ),
        "candidate": "可在最外层传待发答案 {type,value}，quantity 另带 unit。只做精确复核。",
        "response": (
            "只在 deliverable=true 且 status=computed 时读 result。按 used 和 excluded 复查。"
            "其余看 reason、next 和 refs，证据尚未调阅时不填出处。checks 为 null 表示未执行。"
            "自动化请在 run 加 --require-result，暂缓或不匹配时保留回执并以 3 退出。"
        ),
        "diary": (
            "先用 lingshu1 catalog --workspace 目录 查看 head 和事项数量，"
            "再用 lingshu1 find --workspace 目录 --part diary --limit 16 事项名 核对命中、遗漏和版本。"
            "个人工作台可用 lingshu1 work --workspace 目录 --expected 当前head。"
            '输入 {"action":"run_skill","event":"事项名","skill":"evidence-v1","request":核验请求}。'
            "外层 event 是事项名。须提供其全部当前日记消息，每条仅给 id（原件版本）、event（业务单号）、"
            "actor、action、object 和可选 owner。正文、发言日期和来源由工作台读取，最多 16 条。"
        ),
    }


def example() -> dict:
    """功能名：生成一份可直接试跑的输入。适用条件：接收方想检查本机调用。
    子功能：构造两张日期不同的入库回执。不适用条件：不引用个人数据或测评答案。
    """
    role = {"actor": "阿沐", "action": "入库", "object": "雨衣"}
    return {
        "complete": True,
        "ask": {**role, "op": "balance", "returns": "quantity", "unit": "件"},
        "records": [
            dict(
                role,
                id="r1",
                event="a",
                speaker="仓管",
                reported="2026-06-05",
                text="2026-06-01，阿沐已入库雨衣，累计8件。",
            ),
            dict(
                role,
                id="r2",
                event="b",
                speaker="仓管",
                reported="2026-06-04",
                text="2026-06-03，阿沐已入库雨衣，新增2件。",
            ),
        ],
    }


def selfcheck() -> dict:
    """功能名：在接收端实跑程序和边界样例。适用条件：安装包已能导入。
    子功能：回读清单并逐关检查成功、类型不符、缺件、错人、错单位和错误候选。
    不适用条件：不能替代新场景独立验收，不产生任何持有人批准记录。
    """
    check(unpack(RECIPE.pack()) == RECIPE, "checklist")
    base = example()
    a, b = base["records"]
    trials = [
        ("ready", base, "computed", None),
        (
            "question",
            dict(base, ask=dict(base["ask"], returns="date")),
            "mismatch",
            "return_type",
        ),
        ("coverage", dict(base, complete=False), "incomplete", "coverage"),
        (
            "binding",
            dict(base, records=[a, dict(b, actor="小桥")]),
            "incomplete",
            "quote",
        ),
        (
            "calculation",
            dict(base, ask=dict(base["ask"], unit="箱")),
            "incomplete",
            "unit",
        ),
        (
            "answer",
            dict(base, candidate={"type": "quantity", "unit": "件", "value": 9}),
            "mismatch",
            "candidate",
        ),
    ]
    passed = []
    for name, request, status, reason in trials:
        result = run(SKILL, request)
        check(
            result["status"] == status and result.get("reason") == reason, "selfcheck"
        )
        if name == "ready":
            check(
                result["result"] == {"type": "quantity", "unit": "件", "value": 10},
                "selfcheck",
            )
        else:
            check(
                result["checks"][name] is False and "result" not in result, "selfcheck"
            )
        passed.append(name)
    return {"skill": SKILL, "status": "passed", "cases": passed}
