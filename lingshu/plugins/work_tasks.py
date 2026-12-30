"""只读任务卡。以既有目标、排期与独立验收为准，加上按工作身份追加的进展。"""

from __future__ import annotations

from ..kernel.ledger import digest
from ..kernel.model import check
from . import planner, planning_rules as rules
from .catalog_records import decode
from .work_view import Tree

STATES = rules.TASK_STATES
CONCLUDED = {"done", "cancelled"}
APPROVED = {"passed", "matched"}
REFS = ("evidence", "deliverables", "tests")
TEXT = {"purpose": 320, "next": 240, "wait": 160, "blocker": 240, "note": 1024}


def retain(agenda, action, out):
    """功能名：向原生日历和工作树补充实际进度。适用条件：持有人当前工作台查询。
    子功能：隐藏已归档或取消的活跃候选、保留仍有效的层级，按当前编号显示改名、状态和审批依据。
    不适用条件：不篡改原始事项、任务号或历史快照。
    """
    d = agenda.d
    hidden = {
        agenda.notes[k].id
        for k, v in agenda.cards.items()
        if k not in agenda.active or v["state"] == "cancelled"
    }

    def fill(row):
        """功能名：标注当前可见标题和进展。适用条件：日历或工作树的单条记录。
        子功能：使用稳定编号复查当前任务详情。不适用条件：不导出未批或历史草稿。
        """
        k = d.roots.get(row.get("id"))
        if k in agenda.cards:
            card = agenda.cards[k]
            row.update(
                title=d.summary(k)["title"],
                task_id=k,
                task_version=card["task_version"],
                tracking=STATES[card["state"]],
                next_step=card["next"],
                task_progress=card["progress"],
                matter_path=d.path(d.placement(k)["matter"]),
            )
        return row

    out["items"] = [fill(item) for item in out["items"] if item["id"] not in hidden]
    if action == "planner":
        return out
    counts = {}
    for k in hidden:
        if (
            k in agenda.native.notes
            and k in agenda.native.ready
            and agenda.native.notes[k].kind == "goal"
        ):
            name = agenda.native.notes[k].event
            counts[name] = counts.get(name, 0) + 1
    for event in out["events"]:
        event["count"] -= counts.get(event["event"], 0)
        if event.get("target") in hidden:
            event.update(target=None, title=None, pin=None)
    out["events"] = [e for e in out["events"] if e["count"] or e.get("pin")]
    if out.get("active") in hidden:
        out.update(active=None, pin=None)
    if out.get("detail"):
        task = out["detail"]["task"]
        if task["id"] in hidden:
            out.update(detail=None)
        else:
            fill(task)
    return out


def progress(entry, children):
    """功能名：按实际数据展示进度。适用条件：存在数量、子任务或明确标注的估计。
    子功能：优先采用可核对的数量，保留未验收、无总数和只有估计的区别。不适用条件：不能据此决定验收、完成或事实可靠性。
    """
    count, total = entry.get("done"), entry.get("total")
    if count is not None and total:
        return dict(
            method="quantity",
            done=count,
            total=total,
            unit=entry.get("unit"),
            percent=count * 100 // total,
        )
    if children:
        completed = sum(c == "done" for c in children)
        return dict(
            method="children",
            done=completed,
            total=len(children),
            percent=completed * 100 // len(children),
        )
    if entry.get("estimate") is not None:
        return dict(method="estimate", percent=entry["estimate"])
    return dict(
        method="unknown", done=count, total=total, unit=entry.get("unit"), percent=None
    )


def visible(d, ident):
    """功能名：核对一个原件的准确版。适用条件：成果、依据或实测记录。
    子功能：核对读权、引用、现行状态和归档位置。不适用条件：不以已被修订或撤回的记录充当前提。
    """
    first = d.roots.get(ident)
    return (
        first in d.live
        and d.live[first].note.id == ident
        and d.valid(first)
        and not d.inactive(d.placement(first)["matter"])
    )


def proof(d, ident):
    """功能名：核对可用的结案证据。适用条件：展示当前状态与提交进度。
    子功能：同时排除计划本身、只引用待办的摘要和归档链。不适用条件：不代替独立量化验收。
    """
    return (visible(d, ident) and d.view.live[ident].kind not in ("goal", "promise", "agreement")
            and bool(d.sources(ident, independent=True)))


def condition(schedule, parent, dependencies, evidence, work=None):
    """功能名：绑定任务验收条件。适用条件：已有排期及业务约束。
    子功能：包括依据、分工、前置任务和排期对照版。不适用条件：调整象限或上报数量不会改写证据。
    """
    return digest([schedule, parent, sorted(dependencies), evidence, work])


class Agenda:
    """同一批可见任务的投影，供七工具和界面共用。"""

    def __init__(self, d, now):
        """功能名：恢复可见工作。适用条件：原件与事项已按当前读者过滤。
        子功能：同时兼容旧目标、已排的日记事件、承诺、约定、工作说明和量化验收。不适用条件：不将普通知识自动升为任务。
        """
        self.d = d
        self.book = d.book
        self.now = now
        self.native = planner.Board(d.view)
        self.trees = {}
        # 拆出的任务有独立进度。来源换版影响可信程度，不能据此删除未解除的义务。
        self.held = {
            i for i, row in d.live.items()
            if row.note.kind == "goal" and row.note.id.startswith("piece.")
            and not d.valid(i) and d.book.get("task", i)
            and d.placement(i).get("basis_edition") in row.note.references
            and d.known_chain(row.note.id)
        }
        self.notes = {
            i: r.note
            for i, r in d.live.items()
            if r.note.id in self.native.notes
            and (r.note.kind != "event" or r.note.id in self.native.plans)
            and (i in self.held or d.valid(i))
            and (
                r.note.id not in self.native.plans
                or self.control(self.native.plans[r.note.id][0].note.id)
            )
        }
        self.active = {
            i for i in self.notes if not d.inactive(d.placement(i)["matter"])
        }
        self.unresolved = self._other_children()
        self.cards = {i: self._card(i, n) for i, n in self.notes.items()}
        self.children = {}
        for i in self.active:
            parent = self.cards[i]["parent"]
            if parent:
                self.children.setdefault(parent, []).append(i)
        self._evaluate()

    def _other_children(self):
        """功能名：核对不在当前列表里的子任务。适用条件：有上下级的同实例任务。
        子功能：只向当前视图返回受阻父项的集合，不交付别的聊天的名称、编号或数量。
        不适用条件：不能借此扩大检索范围或修改子项。
        """
        d = self.d
        missing = [(d.roots.get(child), d.roots.get(parent))
                   for child, parent in self.native.parents.items()
                   if d.roots.get(parent) in self.active and d.roots.get(child) not in self.active]
        if not missing:
            return set()
        if d.who is None:
            # 只有仍存在但缺乏可用依据的子项需要阻断。已撤回、归档的计划不在原生日历里。
            return {parent for child, parent in missing if child in d.live
                    and (self.book.get("task", child) or {}).get("detail", {}).get("state") != "cancelled"}
        from .work_catalog import Directory

        full = Agenda(Directory(d.view, d.assigned, None, self.book), self.now)
        return {parent for child, parent in missing
                if parent in full.unresolved or (child in full.active and full.cards[child]["state"] not in CONCLUDED)}

    def tree(self, event):
        """功能名：取得既有工作现场。适用条件：已定位目标的原始事件。
        子功能：保留旧任务说明和独立分工单，按需恢复一次。不适用条件：不依据事件名决定读权。
        """
        if event not in self.trees:
            self.trees[event] = Tree(self.native, event, self.now)
        return self.trees[event]

    def control(self, ident):
        """功能名：核对计划登记是否可交付。适用条件：原版或当前控制号。
        子功能：同时核对原属与当前版本。不适用条件：不展示受限控制内容。
        """
        return not ident or self.d.roots.get(ident) in self.d.facets

    def measured(self, ident, report, refs):
        """功能名：绑定实测单与实际交付版本。适用条件：任务声明了独立验收。
        子功能：按同一实测单的首次结案记录核对完整依据集合，换件后改回也要重验。兼容没有新字段的老任务。
        不适用条件：优先级变化不使实测失效，不处理普通任务。
        """
        plan = self.native.plans.get(self.notes[ident].id)
        saved = self.native.reports.get(plan[2].note.id) if plan else None
        if not saved or saved[0].note.id != report:
            return False
        if any(self.d.view.editions[k].revision > saved[0].revision for ids in refs.values() for k in ids):
            return False
        expected = {key: set(refs[key]) for key in REFS}
        bound = False
        for row in self.book.history.get(("task", ident), ()):
            values = row["values"]
            if values.get("review") == report:
                bound = True
            if bound and any(set(values["detail"].get(key, [])) != expected[key] for key in REFS):
                return False
        return True

    def _card(self, i, n):
        """功能名：恢复一项计划的当前状态。适用条件：原件和任务均可见。
        子功能：从实际日历读出负责人、上级、日期、要求、独立验收，分开保留目标与进度。不适用条件：不能将登记或处理勾选视作通过。
        """
        d, board = self.d, self.native
        data = self.book.get("task", i) or {}
        version = self.book.current("task", i)
        calendar, _ = board.item(n, self.now)
        check(self.control(calendar["version"]), "dependency_unknown")
        report = calendar["review_id"]
        settings = dict(calendar["settings"])
        parent = d.roots.get(settings["parent"])
        gaps = set(calendar["gaps"])
        if i in self.held:
            gaps.discard("target")
            gaps.add("source")
        if i in self.unresolved:
            gaps.add("depends")
        if parent not in self.active:
            if settings["parent"]:
                gaps.add("parent")
            parent = None
        spec = settings["check"]
        if spec:
            for role in ("fact", "rule"):
                if not visible(d, spec[role]):
                    spec[role] = None
                    gaps.add(role)
        result = calendar["assessment"]
        if spec and (gaps or not self.control(report)):
            result = "blocked"
            report = None
        plan = data.get("detail", {})
        state = plan.get("state", "review" if settings["handled"] else "todo")
        refs = {k: [v for v in plan.get(k, []) if proof(d, v)] for k in REFS}
        missing = any(len(refs[k]) != len(plan.get(k, [])) for k in REFS)
        deps = [x for x in plan.get("depends", []) if x in self.active]
        if len(deps) != len(plan.get("depends", [])):
            gaps.add("depends")
        if missing:
            gaps.add("evidence")
        brief = None
        anchor = board.plans[n.id][2].note.id if n.id in board.plans else None
        text = {k: plan.get(k) for k in TEXT}
        job = None
        needs = []
        if n.kind == "goal" and n.id in board.ready:
            tree = self.tree(n.event)
            entry = tree.records.briefs.get(n.id)
            if entry:
                if self.control(entry.ident):
                    work = tree.inspect(n.id)
                    brief = entry.ident
                    details = work["brief"]
                    text.update(
                        purpose=details.get("purpose", details.get("why")),
                        next=details["next"],
                        wait=details.get("wait"),
                    )
                    needs = [
                        r for r in work["needs"] if not r.get("id") or d.allows(r["id"])
                    ]
                    if len(needs) != len(work["needs"]) or "need" in work["gaps"]:
                        gaps.add("need")
                    if "changed" in work["gaps"]:
                        gaps.add("changed")
                    latest = tree.latest(n.id)
                    if latest and self.control(latest.ident):
                        job = tree.job_info(latest, work)["status"]
                        if job not in ("reviewed", "cancelled"):
                            gaps.add("assignment")
                else:
                    gaps.add("brief")
        if data.get("next_cleared") or ("next" not in plan and any(
                "next" in r["values"]["detail"] for r in self.book.history.get(("task", i), ()))):
            text["next"] = None
        if not data and text.get("wait") and not settings["handled"]:
            state = "waiting"
        assessment_required = bool(spec or data.get("requires_check"))
        if assessment_required and not spec:
            gaps.add("check")
            result = "blocked"
        if assessment_required and report and result in APPROVED and not self.measured(i, report, refs):
            gaps.add("changed")
            result = "awaiting"
        current = condition(anchor, parent, deps, refs, brief)
        if state == "done" and (
            not settings["handled"]
            or data.get("contract") != current
            or (assessment_required and data.get("review") != report)
        ):
            gaps.add("changed")
        tag = digest(
            [
                i,
                n.id,
                version["version"] if version else None,
                calendar["version"],
                report,
                brief,
                job,
                sorted(gaps),
                d.placement(i),
            ]
        )
        return dict(
            task_version=tag,
            state=state,
            reported_state=state,
            kind=n.kind,
            day=settings["day"],
            time=settings["time"],
            owner=settings["owner"],
            parent=parent,
            important=calendar["important"],
            urgent=calendar["urgent"],
            quadrant=calendar["quadrant"],
            schedule_version=calendar["version"],
            assessment=result,
            check=spec,
            review_id=report,
            measurement=calendar["result"] if report and result != "awaiting" else None,
            handled=settings["handled"],
            depends=deps,
            needs=needs,
            job=job,
            gaps=sorted(gaps),
            late=calendar["late"],
            due=n.due.isoformat() if n.due else None,
            assignment=brief,
            **refs,
            **text,
        )

    def _evaluate(self):
        """功能名：重算完成依据和子任务进度。适用条件：同一视图的当前任务。
        子功能：依据撤回、上级变化、子项重开或独立验收失效时暂停结案，逐层传递。不适用条件：不按照日期或勾选自动宣布完成。
        """
        for i, card in self.cards.items():
            card["children"] = sorted(self.children.get(i, []))
            if i in self.held and card["state"] != "cancelled":
                card["state"] = "review"
            if card["state"] != "done":
                continue
            if (
                not any(card[k] for k in REFS)
                or card["assessment"] not in APPROVED | {"unset"}
                or set(card["gaps"]) - {"owner", "day"}
            ):
                card["state"] = "review"
        while True:
            changed = False
            for card in self.cards.values():
                if card["state"] != "done":
                    continue
                if any(
                    self.cards[j]["state"] != "done" for j in card["depends"]
                ) or any(
                    self.cards[j]["state"] not in CONCLUDED for j in card["children"]
                ):
                    card["state"] = "review"
                    card["gaps"].append("depends")
                    changed = True
            if not changed:
                break
        for i, card in self.cards.items():
            remaining = [
                self.cards[j]["state"]
                for j in card["children"]
                if self.cards[j]["state"] != "cancelled"
            ]
            plan = (self.book.get("task", i) or {}).get("detail", {})
            card["progress"] = progress(plan, remaining)
            card["not_ready"] = [
                k for k in card["depends"] if self.cards[k]["state"] != "done"
            ]
            card["task_version"] = digest(
                [
                    card["task_version"],
                    card["state"],
                    card["children"],
                    card["not_ready"],
                ]
            )

    def schedule_history(self, ident):
        """功能名：按原编号还原排期变化。适用条件：打开一项仍有排期的任务。
        子功能：逐版核对可读性，只返回时间、经办人、版本和来源标记。不适用条件：展示已撤回、私有或其他任务的依据。
        """
        d = self.d
        note = self.notes[ident]
        current = self.native.plans.get(note.id)
        if not current or not self.control(current[0].note.id):
            return []
        history = []
        root = d.roots[current[0].note.id]
        for row in d.control_versions.get(root, ()):
            n = row.note
            if (
                n.kind != planner.KIND
                or n.part != note.part
                or row.archived
                or row.state not in ("superseded", "live")
                or not d.allows(n.id, d.cross)
            ):
                continue
            change = decode(d.view.scope, row)
            if change.get("target") != note.id:
                continue
            settings = rules.settings(change["settings"])
            history.append(
                dict(
                    edition=n.id,
                    at=row.known.isoformat(),
                    author=d.assigned[n.id].marker(),
                    day=settings["day"],
                    time=settings["time"],
                    owner=settings["owner"],
                )
            )
        return history

    def timeline(self, ident):
        """功能名：还原单一任务的正式历程。适用条件：已通过当前版本读权检查。
        子功能：按生效顺序展示各次进展、操作者、时间、状态和简要节点。不适用条件：不返回未获确认或改掉的草稿。
        """
        notes = []
        for v in self.book.history.get(("task", ident), []):
            values = v["values"]
            plan = values["detail"]
            notes.append(
                dict(
                    at=v["at"],
                    author=v["author"],
                    reason=v["reason"],
                    state=plan["state"],
                    note=plan.get("note"),
                    next=plan.get("next"),
                    blocker=plan.get("blocker"),
                    wait=plan.get("wait"),
                    progress=progress(plan, []),
                    steps=values.get("steps", []),
                    day=values.get("day"),
                    owner=values.get("owner"),
                )
            )
        return notes

    def query(self, params):
        """功能名：组合可见任务列表。适用条件：日历或会话按需检索。
        子功能：只对单项请求附带详细进度，保留原件编号和事项路径。不适用条件：不根据标题推断状态或披露私有事项。
        """
        result = self.d.query(params, restrict=self.cards, obligations=self.held)
        cards = []
        for item in result["items"]:
            ident = item["id"]
            if ident not in self.cards:
                continue
            data = dict(item, **self.cards[ident], path=self.d.path(item["matter"]))
            data.update(part="plan")
            if params.get("target"):
                data.update(
                    history=self.timeline(ident),
                    schedule_history=self.schedule_history(ident),
                    content=self.notes[ident].body if ident not in self.held else "",
                )
            cards.append(data)
        return dict(
            result,
            items=cards,
            today=self.now.astimezone(rules.ZONE).date().isoformat(),
        )
