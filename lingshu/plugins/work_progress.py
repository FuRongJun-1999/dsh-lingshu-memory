"""一次任务变更。原生计划和工作说明随同一份任务进度提交。"""

from __future__ import annotations

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from . import planner, planning_rules as rules, work_records
from .work_catalog import strings
from .work_tasks import (
    Agenda,
    APPROVED,
    CONCLUDED,
    REFS,
    STATES,
    TEXT,
    condition,
    proof,
    visible,
)

FIELDS = (
    (set(rules.DEFAULTS) - {"handled"})
    | set(TEXT)
    | set(REFS)
    | {"state", "depends", "total", "done", "unit", "estimate", "pin", "candidates"}
)


def dated(data, now):
    """功能名：把今日和明日固定为实际日期。适用条件：首次受理计划或修订日期。
    子功能：沿用原生日历东八区，提交时固定绝对值，不因审批跨日顺延。不适用条件：不从任意正文猜日期。
    """
    plan = data["plan"]
    check(type(plan) is dict, "plan_fields")
    day = plan.get("day")
    if day in ("today", "tomorrow", "今天", "明天"):
        offset = 1 if day in ("tomorrow", "明天") else 0
        plan = dict(
            plan, day=str(now.astimezone(rules.ZONE).date() + offset * rules.DAY)
        )
    return dict(data, plan=plan)


def freeze_days(data, now):
    """功能名：固定申请里的相对日期。适用条件：新建或修改草稿及旧版跨日待批。
    子功能：普通计划与拆分项用同一申请时刻转为本地日期。不适用条件：不把批准日当作提出日。
    """
    if "plan" in data:
        data = dated(data, now)
    if data.get("operation") == "split_record" and type(data.get("pieces")) is list:
        pieces = [dated(p, now) if type(p) is dict and "plan" in p else p for p in data["pieces"]]
        data = dict(data, pieces=pieces)
    return data


def verify_graph(cards, target, parent, depends):
    """功能名：防止父子和前置任务构成循环。适用条件：已有层级或本次明确调整。
    子功能：从父项指向子项、从任务指向先决条件，同时查直接和间接成环。不适用条件：不赋予子任务或来源任何验收结果。
    """
    edges = {k: set(v["depends"]) for k, v in cards.items()}
    edges[target] = set(depends)
    for k in edges:
        upper = parent if k == target else cards[k]["parent"]
        if upper in edges:
            edges[upper].add(k)
    pending = [(target, False)]
    active = set()
    seen = set()
    while pending:
        current, leave = pending.pop()
        if leave:
            active.remove(current)
            seen.add(current)
        elif current not in seen:
            check(current not in active, "plan_cycle")
            active.add(current)
            pending.append((current, True))
            pending.extend((k, False) for k in edges.get(current, ()))


def detail(previous, patch):
    """功能名：检查一次进度更新。适用条件：明确状态、等待或受阻说明、下一步和可选数量。
    子功能：替换已解除的阻碍，检查数值边界和估计标注。不适用条件：不根据文字推测进度或直接填写通过标志。
    """
    check(type(patch) is dict and patch.keys() <= FIELDS, "plan_fields")
    plan = {"state": "todo", **previous}
    for k, v in patch.items():
        if k in rules.DEFAULTS or k in {"pin", "candidates"}:
            continue
        if v is None and k != "state":
            plan.pop(k, None)
        else:
            plan[k] = v
    state = plan["state"]
    check(type(state) is str and state in STATES, "plan_state")
    if "state" in patch:
        for key_, required in (("blocked", "blocker"), ("waiting", "wait")):
            if state != key_ and required not in patch:
                plan.pop(required, None)
    check(state != "blocked" or plan.get("blocker"), "plan_blocker")
    check(state != "waiting" or plan.get("wait"), "plan_wait")
    check(
        state not in ("active", "done")
        or not (plan.get("wait") or plan.get("blocker")),
        "plan_wait",
    )
    for name, limit in TEXT.items():
        if name in plan:
            check(
                text(plan[name], limit)
                if name == "note"
                else rules.label(plan[name], limit),
                "plan_fields",
            )
    for k in ("total", "done", "estimate"):
        if k in plan:
            check(
                type(plan[k]) is int and 0 <= plan[k] <= 1_000_000_000, "plan_quantity"
            )
    check(
        plan.get("total", 1) > 0
        and plan.get("done", 0) <= plan.get("total", 1_000_000_000)
        and plan.get("estimate", 0) <= 100
        and ("unit" not in plan or rules.label(plan["unit"], 16)),
        "plan_quantity",
    )
    for k in ("depends", *REFS):
        strings(plan.get(k, []), 32)
    return plan


class Update:
    """一个目标、一个操作来源、一次原生批量提交。"""

    def __init__(self, d, now, rid, ident, *, note=None, route=None):
        """功能名：确定任务目标。适用条件：新增或更新任务，已按作者与会话过滤。
        子功能：取实际计划、旧说明和业务修订版本，区分原件与本次申请号。不适用条件：不在这里执行审批。
        """
        self.d, self.book, self.now, self.rid, self.ident = d, d.book, now, rid, ident
        self.agenda = Agenda(d, now)
        self.board = self.agenda.native
        self.fresh = note is not None
        if self.fresh:
            self.note = note
            self.route = route
            self.card = {}
            self.board.notes[note.id] = note
            self.board.ready.add(note.id)
        else:
            check(key(ident) and ident in self.agenda.active, "plan_target")
            self.note = self.agenda.notes[ident]
            self.route = d.assigned[ident]
            self.card = self.agenda.cards[ident]
            self.book.pin("task_state", ident, self.card["task_version"])
        check(
            self.note.kind == "goal" and (self.note.id in self.board.ready or ident in self.agenda.held), "plan_target"
        )
        self.previous = self.book.get("task", ident, watch=True) or {}
        self.changes = []

    def source(self, k):
        """功能名：绑定可交付的准确依据。适用条件：更新引用、成果、验收或前置。
        子功能：拒绝无权、私有转公开、失效来源，钉住判断所用版本和实际归属。不适用条件：不替代事实的独立核实。
        """
        d = self.d
        check(key(k) and k != self.note.id and visible(d, k), "plan_evidence")
        route = d.assigned[k]
        check(
            route.area != "session"
            or (self.route.area == "session" and self.route.sid == route.sid),
            "plan_evidence",
        )
        root = d.roots[k]
        self.book.pin("task_input", root, k)
        self.book.get("record", root, watch=True)

    def links(self, plan, p):
        """功能名：核对任务依赖。适用条件：前置、一个父任务和结果均已给出明确编号。
        子功能：保护取消的子项、跨事项错放和陈旧的证据，拒绝相互等待。不适用条件：不移动其他任务。
        """
        ident = self.ident
        parent = p["parent"]
        deps = plan.get("depends", [])
        check(ident not in deps and parent != ident, "plan_cycle")
        adjacent = set(deps)
        if parent is not None:
            adjacent.add(parent)
        for k in sorted(adjacent):
            check(
                k in self.agenda.active and self.agenda.notes[k].kind == "goal",
                "plan_parent",
            )
            self.source(self.agenda.notes[k].id)
            candidate = self.agenda.cards[k]
            self.book.pin("task_state", k, candidate["task_version"])
            if k == parent:
                pos = (
                    self.book.get("record", ident)
                    if self.fresh
                    else self.d.placement(ident)
                )
                check(
                    pos and self.d.placement(k)["matter"] == pos["matter"],
                    "plan_parent",
                )
                check(
                    candidate["state"] not in CONCLUDED or plan["state"] == "cancelled",
                    "plan_parent",
                )
        verify_graph(self.agenda.cards, ident, parent, deps)
        refs = {k: plan.get(k, []) for k in REFS}
        for ids in refs.values():
            for k in ids:
                self.source(k)
                check(
                    proof(self.d, k),
                    "plan_evidence",
                )
        return refs

    def conclude(self, plan, refs, p, prior):
        """功能名：核实结案请求。适用条件：明确要完成任务。
        子功能：要求实际依据、已完成的前置、子项及已生效的独立验收，重新核对关键条件。不适用条件：不允许模型自验、免验或从勾选推断。
        """
        card = self.card
        check(not self.fresh and any(refs.values()), "plan_evidence")
        check(self.ident not in self.agenda.unresolved, "plan_dependency")
        check(
            all(
                self.agenda.cards[k]["state"] == "done" for k in plan.get("depends", ())
            ),
            "plan_dependency",
        )
        check(
            all(self.agenda.cards[k]["state"] in CONCLUDED for k in card["children"]),
            "plan_dependency",
        )
        check(
            not set(card["gaps"]).intersection(
                {"need", "assignment", "parent", "brief"}
            ),
            "plan_dependency",
        )
        if "total" in plan:
            check(plan.get("done") == plan["total"], "plan_quantity")
        if p["check"] or self.previous.get("requires_check"):
            check(
                p["check"]
                and card["assessment"] in APPROVED
                and card["review_id"]
                and self.agenda.measured(self.ident, card["review_id"], refs)
                and all(
                    prior[k] == p[k]
                    for k in ("owner", "parent", "day", "time", "check")
                ),
                "plan_assessment",
            )
            check(
                not set(card["gaps"]).intersection({"changed"})
                or self.previous.get("review") != card["review_id"],
                "plan_assessment",
            )
        if (
            self.previous.get("detail", {}).get("state") == "done"
            and card["state"] != "done"
        ):
            check(
                card["assessment"] in APPROVED
                or bool(set(card["gaps"]) & {"evidence", "depends"}),
                "plan_reopen",
            )

    def schedule(self, p):
        """功能名：共用日历的排期变更。适用条件：原件已有或本批新增。
        子功能：原生校验日期、上级和验收角色，精确保持旧验收版本。不适用条件：不代填实测结果。
        """
        n, board = self.note, self.board
        prior, old, basis = board.plans.get(n.id, (None, None, None))
        anchor = basis.note.id if basis else None
        if p != (old or rules.DEFAULTS):
            change = planner._write(
                board,
                "save_plan",
                dict(
                    target=n.id,
                    token=self.rid,
                    previous=prior.note.id if prior else None,
                    settings=p,
                ),
                self.now,
            )[0]
            self.changes.append(change)
            if not old or any(
                old[k] != p[k] for k in ("owner", "parent", "day", "time", "check")
            ):
                anchor = change.note.id
            board.parents[n.id] = p["parent"]
            board.plans[n.id] = (
                change,
                p,
                change if anchor == change.note.id else basis,
            )
        return anchor

    def brief(self, plan, patch):
        """功能名：同步既有工作说明。适用条件：已填写目的、下一步或协作人。
        子功能：保持已登记依据，原位置已固定时一同更新说明版本，取消时解除对应固定。不适用条件：不抢占其他任务的位置，不自行派单、执行或替人复核。
        """
        tree = self.agenda.tree(self.note.event)
        records = tree.records
        target = self.note.id
        old = records.briefs.get(target)
        latest = old.ident if old else None
        pin = tree.pin
        selected = pin and pin.data["target"] == target
        activate = patch.get("pin", False)
        check(type(activate) is bool, "plan_fields")
        if plan["state"] == "cancelled":
            if selected:
                self.changes.append(Change("withdraw", pin.ident))
            return latest
        refresh = (
            bool({"purpose", "next", "wait", "candidates"} & patch.keys()) or activate
        )
        if old and (set(patch) & {"owner", "parent", "day", "time", "check", "state"}):
            refresh = True
        if refresh:
            info = dict(old.data["brief"]) if old else {}
            if "purpose" in plan or not old:
                info.pop("why", None)
                info["purpose"] = plan.get("purpose", self.note.title)
            # 兼容原生工作说明的必填字段。明确清空时保留空意图，不能复活旧指令。
            if "next" in patch and patch["next"] is None:
                info["next"] = "未填写下一步"
            else:
                info["next"] = plan.get("next") or info.get("next") or self.note.title
            info["wait"] = plan.get("wait")
            info.setdefault("needs", [])
            info["candidates"] = patch.get("candidates", info.get("candidates", []))
            work_records.brief(info)
            tree.validate_needs(target, info["needs"])
            basis = tree.basis(target, info["needs"])
            if not old or old.data["brief"] != info or basis != old.data["basis"]:
                edit = records.change(
                    self.rid,
                    self.now,
                    "brief",
                    target,
                    prior=old,
                    brief=info,
                    basis=basis,
                )
                self.changes.append(edit)
                latest = edit.note.id
        if activate or selected and latest != pin.data["brief"]:
            check(not pin or selected or self.d.allows(pin.ident), "plan_target")
            self.book.pin(
                "pin", digest(self.note.event), pin.ident if pin else "unassigned"
            )
            if not selected or latest != pin.data["brief"]:
                self.changes.append(
                    records.change(
                        self.rid, self.now, "pin", target, prior=pin, brief=latest
                    )
                )
        return latest

    def apply(self, params):
        """功能名：按同一版任务生成变更。适用条件：人类工作台或助手经两档权限入口更新。
        子功能：检查状态、条件、分工、归属、前置及排期，追加业务历史并保留原日历读数。不适用条件：不接收自填验收结果或自动核准。
        """
        patch = params.get("plan", {})
        check(type(patch) is dict, "plan_fields")
        if not self.fresh:
            check(patch, "plan_fields")
            if "version" in params:
                check(params["version"] == self.card["task_version"], "stale_snapshot")
        stored = self.previous.get("detail", {})
        base = dict(stored)
        for k in ("purpose", "next", "wait"):
            if self.card.get(k):
                base[k] = self.card[k]
        if self.card:
            base["state"] = self.card["state"]
        plan = detail(base, patch)
        state = plan["state"]
        if self.ident in self.agenda.held:
            check(patch == {"state": "cancelled"}, "plan_source")
        if self.fresh:
            check(state not in CONCLUDED, "plan_state")
        elif self.card["state"] in CONCLUDED:
            check(state in ("todo", "active") and params.get("reason"), "plan_reopen")
        if state == "cancelled":
            check(
                params.get("reason")
                and self.ident not in self.agenda.unresolved
                and not any(
                    self.agenda.cards[k]["state"] not in CONCLUDED
                    for k in self.card["children"]
                ),
                "plan_dependency",
            )
        prior = self.board.plans.get(self.note.id, (None, rules.DEFAULTS, None))[1]
        p = rules.settings(
            {
                **prior,
                **{k: v for k, v in patch.items() if k in rules.DEFAULTS},
                "handled": state in CONCLUDED,
            }
        )
        if prior["check"]:
            check(p["check"], "plan_assessment")
        closing = state == "cancelled" and set(patch) == {"state"}
        if p["check"] and not closing:
            for role in ("fact", "rule"):
                self.source(p["check"][role])
        if closing:
            # 允许停止一条证据已失效的任务，保留原有约束，不以失效引用充当完成依据。
            refs = {k: self.card[k] for k in REFS}
        else:
            refs = self.links(plan, p)
            # 改挂和新建用同一检查，解除父子关系也核对原父任务。
            previous = prior.get("parent")
            if p["parent"] != previous or self.fresh and p["parent"]:
                changed = {k for k in (previous, p["parent"]) if k}
                self.d.collaborate(params, records=changed,
                                   matters={self.d.placement(k)["matter"] for k in changed})
        if state == "done":
            self.conclude(plan, refs, p, prior)
        invalid = closing and (
            self.ident in self.agenda.held or "parent" in self.card["gaps"] or self.card["assessment"] == "blocked"
        )
        anchor = self.schedule(p) if not invalid else self.card["schedule_version"]
        brief = self.brief(plan, patch)
        data = dict(
            detail=plan,
            day=p["day"],
            owner=p["owner"],
            contract=condition(
                anchor, p["parent"], plan.get("depends", []), refs, brief
            ),
            requires_check=bool(p["check"] or self.previous.get("requires_check")),
            review=self.card.get("review_id") if state == "done" else None,
        )
        if "next" in patch:
            if patch["next"] is None:
                data["next_cleared"] = True
        elif self.previous.get("next_cleared"):
            data["next_cleared"] = True
        check(
            self.fresh
            or self.changes
            or any(self.previous.get(k) != v for k, v in data.items()),
            "unchanged",
        )
        self.book.put("task", self.ident, data)
        self.book.receipt.update(task_id=self.ident, state=state)
        hint = (
            "「"
            + self.d.placement(self.ident).get("display_title", self.note.title)
            + "」"
            if not self.fresh
            else "「" + self.note.title + "」"
        )
        self.book.preview.append(
            hint
            + " · "
            + STATES[state]
            + " · "
            + (" ".join(x for x in (p["day"], p["time"]) if x) or "未排日期")
            + " · "
            + (p["owner"] or "未定负责人")
        )
        for k, label in (
            ("purpose", "目标"),
            ("wait", "等待"),
            ("blocker", "阻碍"),
            ("next", "下一步"),
            ("note", "进度"),
        ):
            if plan.get(k):
                self.book.preview.append(label + "　" + plan[k])
        if plan.get("done") is not None or plan.get("total") is not None:
            self.book.preview.append(
                "数量　"
                + str(plan.get("done", "未填"))
                + " / "
                + str(plan.get("total", "未填"))
                + " "
                + plan.get("unit", "")
            )
        if "estimate" in plan:
            self.book.preview.append("估计进度　" + str(plan["estimate"]) + "%")
        if p["parent"] in self.agenda.active:
            self.book.preview.append(
                "上级任务　" + self.agenda.notes[p["parent"]].title
            )
        if plan.get("depends") and not closing:
            self.book.preview.append(
                "前置任务　"
                + "、".join(self.agenda.notes[k].title for k in plan["depends"])
            )
        for k, label in zip(REFS, ("依据", "成果", "实测"), strict=True):
            if refs[k]:
                self.book.preview.append(
                    label + "　" + "、".join(self.d.view.live[x].title for x in refs[k])
                )
        if p["check"]:
            self.book.preview.append(
                "需要独立验收　"
                + str(p["check"]["value"])
                + " "
                + p["check"]["unit"]
                + "。批准记录不会代替验收。"
            )
        if patch.get("pin"):
            self.book.preview.append("将工作位置固定到这项任务。")
        if "important" in patch or "urgent" in patch:
            self.book.preview.append(
                "优先级　"
                + (
                    {None: "自动判断重要性", True: "重要", False: "不重要"}[
                        p["important"]
                    ]
                )
                + ("，标为紧急" if p["urgent"] else "，按日期判断紧急程度")
            )
        return tuple(self.changes)


def local(d, now, rid, params, route):
    """功能名：准备人类在任务页点击的操作。适用条件：本机工作台已核对会话和配置。
    子功能：用已有目标建立单行待办，按同一版核对修改或取消。不适用条件：不代批助手的任何申请。
    """
    if "target" in params:
        check(
            {"target", "version", "plan"}
            <= params.keys()
            <= {"target", "version", "plan", "reason"}
            and key(params["target"]),
            "plan_fields",
        )
        return Update(d, now, rid, params["target"]).apply(params)
    check(
        {"title", "plan"}
        <= params.keys()
        <= {"title", "plan", "matter", "content", "reason"},
        "plan_fields",
    )
    check(
        rules.label(params["title"], 96)
        and text(params.get("content", params["title"]), 16000),
        "plan_fields",
    )
    default = "待整理"
    if params["plan"].get("parent"):
        parent = params["plan"]["parent"]
        check(key(parent) and parent in d.live, "plan_parent")
        default = d.placement(parent)["matter"]
    item = "task-" + digest([rid, d.view.scope.owner])[:32]
    event = d.assign(item, params, route, default=default)
    check(not d.book.choices, "matter_ambiguous")
    if params["plan"].get("parent"):
        event = d.live[parent].note.event
    note = Note(
        item,
        "library",
        "goal",
        params["title"],
        params.get("content", params["title"]),
        event,
        now,
        item,
    )
    check(("library", "goal") in d.view.enabled, "disabled")
    extra = Update(d, now, rid, item, note=note, route=route).apply(params)
    return (Change("add", note=note), *extra)
