"""常驻工作记忆树的只读投影。一个事项一个固定位置，每次从已启用的原件复算。"""

from collections import defaultdict
from datetime import timedelta
from functools import cached_property

from ..kernel.ledger import canonical, digest
from ..kernel.model import check, key, text
from . import planning_rules as rules
from .episode_records import Register
from .planner import Board
from .work_records import KIND, Records


def _point(row):
    """功能名：保留计划节点的定位、责任与验收摘要。
    适用条件：日程部件已核对原件、上级和报告。
    子功能：分开输出本人进度、日期、优先区、独立读数和可追溯的复核编号。
    不适用条件：不交付原文，不把数量符合解释成样件通过。
    """
    settings = row["settings"]
    return {
        "id": row["id"],
        "title": row["title"],
        "kind": row["kind"],
        "parent": None if "parent" in row["gaps"] else settings["parent"],
        "owner": settings["owner"],
        "day": settings["day"],
        "time": settings["time"],
        "status": row["status"],
        "assessment": row["assessment"],
        "review": row["review_id"],
        "quadrant": row["quadrant"],
        "gaps": row["gaps"],
    }


def _goal(board, note):
    """功能名：限定工作树可固定的目标。
    适用条件：日程清单已排除非现行原件和归档项。
    子功能：检查种类、部件及本事项可读性。
    不适用条件：日记、提醒、承诺可在关联分工出现，不能冒充上级目标。
    """
    return (
        note is not None
        and (note.part, note.kind) == ("library", "goal")
        and note.id in board.ready
    )


def menu(board):
    """功能名：找回每个事项明确固定的目标。
    适用条件：本机持有人进入工作记忆。
    子功能：按事项归组，标出可选任务数，目标不可见时只提示重选。
    不适用条件：不在多个事项中按新近程度擅自切换，也不返回失效目标的旧文本。
    """
    from .catalog_records import decode

    counts = defaultdict(int)
    pins = {}
    for n in board.notes.values():
        if _goal(board, n):
            counts[n.event] += 1
    for row in board.view.controls:
        n = row.note
        if (n.part, n.kind) != KIND or row.state != "live" or row.archived:
            continue
        data = decode(board.view.scope, row)
        check(type(data) is dict, "work_record")
        if data.get("op") == "pin":
            check(n.event not in pins and key(data.get("target")), "work_record")
            note = board.notes.get(data["target"])
            live = _goal(board, note) and note.event == n.event
            pins[n.event] = {
                "pin": n.id,
                "target": note.id if live else None,
                "title": note.title if live else None,
            }
    return [
        {"event": event, "count": counts[event], **pins.get(event, {})}
        for event in sorted(counts.keys() | pins.keys())
    ]


class Tree:
    """以一个已选定事项为界。任务之间只传递明确指定的原件或验收条件。"""

    def __init__(self, board, event, now):
        """功能名：在一个版本内对齐日历、工作树和交接记录。
        适用条件：事项按完整名称指定，时间由本机提供。
        子功能：按工作清单归属时区确定当天，核对固定位置、可见原件和同一事项的有效分工。
        不适用条件：不沿同名任务或题名向另一事项取材。
        """
        check(text(event, 96), "work_event")
        self.board, self.event, self.now = board, event, now
        self.today = now.astimezone(board.plan_zone).date()
        self.records = Records(board.view, event)
        self.pin = self.records.pin
        self.notes = {
            k: n
            for k, n in board.notes.items()
            if n.event == event and k in board.ready
        }
        self.goals = {k for k, n in self.notes.items() if _goal(board, n)}
        self.sources = {
            k: n
            for k, n in board.sources.items()
            if n.event == event and k in board.ready
        }
        self._rows, self._states = {}, {}
        self.current = None
        if self.pin:
            target = self.pin.data["target"]
            chosen = self.records.briefs.get(target)
            check(chosen and chosen.ident == self.pin.data["brief"], "work_record")
            if target in self.goals:
                self.current = target

    def row(self, k):
        """功能名：复用一份本次请求的日程判定。
        适用条件：编号在本事项的可见清单内。
        子功能：按需取一次节点并保留经过屏蔽的设置及当前测量结果。
        不适用条件：不跨请求使用旧结果。
        """
        if k not in self._rows:
            self._rows[k] = self.board.item(self.notes[k], self.now)[0]
        return self._rows[k]

    def path(self, target):
        """功能名：从当前任务定位长期目标。
        适用条件：工作树上级已查环，原件在同一事项内。
        子功能：按确切编号向上查找，返回从根到当前任务的有序路径。
        不适用条件：不跳过断点把更远的祖先接回来，不使用语言调用栈递归。
        """
        ids = []
        while target in self.goals:
            ids.append(target)
            target = self.board.parents.get(target)
        return ids[::-1]

    def _anchor(self, k):
        """功能名：标识一份计划的实质条件。
        适用条件：日程已经还原连续排期版本。
        子功能：保留负责人、父项、日期与验收条件最后一次变化的版本。
        不适用条件：不因单独调整优先级或勾选处理而替换依据。
        """
        plan = self.board.plans.get(k)
        return plan[2].note.id if plan else None

    @cached_property
    def episodes(self):
        """功能名：按需打开当前事项的经历登记。
        适用条件：任务指定了经历前提，或持有人正在选择前提。
        子功能：每个工作树快照只核对一次登记和依赖。
        不适用条件：普通续接不需要读取无关经历，不跨请求缓存。
        """
        return Register(self.board.view, self.event)

    def requirement(self, need):
        """功能名：重查一个必需的事实、方法或其他任务的独立读数。
        适用条件：持有人明确指定原件和要求的角色。
        子功能：核对同事项、可见性、确切类型、经历读数与当前验收结果，无法定位时隐去编号和名称。
        不适用条件：本人勾选、子任务归属和回报文字均不能替代验收，缺少的引用不按同名补齐。
        """
        k, role = need["id"], need["role"]
        if role in ("trial", "repeat"):
            return self.episodes.requirement(k, role)
        source = self.sources.get(k)
        visible = valid = False
        review = None
        if role in ("fact", "rule"):
            visible = valid = source is not None and rules.role(source) == role
        elif k in self.goals:
            row = self.row(k)
            spec = row["settings"]["check"]
            visible = bool(spec and (role == "measure" or "sha256" in spec))
            if visible:
                source = self.notes[k]
                valid = row["assessment"] == "passed" or (
                    role == "measure" and row["assessment"] == "matched"
                )
                review = row["review_id"]
        return {
            "role": role,
            "id": k if visible else None,
            "title": source.title if visible else None,
            "review": review,
            "state": "met" if valid else "pending" if visible else "missing",
        }

    def validate_needs(self, target, needs):
        """功能名：在固定任务前核对必要材料。
        适用条件：引用已给出角色和确切版本，待测任务也可以登记。
        子功能：拒绝隐含替换、跨事项、错角色和显式循环等待。
        不适用条件：不能发现未声明的依赖，待验收的前项暂不放行。
        """
        todo = []
        for need in needs:
            check(self.requirement(need)["state"] != "missing", "work_need")
            if need["role"] in ("measure", "sample"):
                todo.append(need["id"])
        seen = set()
        while todo:
            k = todo.pop()
            check(k != target, "work_cycle")
            other = self.records.briefs.get(k)
            if other and k not in seen:
                seen.add(k)
                todo.extend(
                    ref["id"]
                    for ref in other.data["brief"]["needs"]
                    if ref["role"] in ("measure", "sample")
                )

    def basis(self, target, needs):
        """功能名：保留保存说明时所依据的计划版本。
        适用条件：已有选中的目标和有类型的前提列表。
        子功能：绑定整条上级链及所选前置验收的日程依据，识别改派再改回的情况。
        不适用条件：不锁死尚未取得的实测结果，也不因无关账本更新使全树失效。
        """
        linked = [n["id"] for n in needs if n["role"] in ("measure", "sample")]
        return digest([(k, self._anchor(k)) for k in self.path(target) + linked])

    def inspect(self, target):
        """功能名：判断一份说明在这一刻还能用到哪一步。
        适用条件：目标可读，当前事项的排期与工作记录已对齐。
        子功能：用显式栈先查前项，共用前提只算一次，区分循环、缺口、等待和进度。
        不适用条件：说明本身没有授权效果，不自动重派或验收。
        """
        check(key(target) and target in self.goals, "work_target")
        pending = [(target, False)]
        visiting = set()
        while pending:
            k, closing = pending.pop()
            if k in self._states:
                continue
            if closing:
                visiting.remove(k)
                self._states[k] = self._evaluate(k)
                continue
            check(k not in visiting, "work_cycle")
            visiting.add(k)
            pending.append((k, True))
            card = self.records.briefs.get(k)
            if card:
                pending.extend(
                    (need["id"], False)
                    for need in card.data["brief"]["needs"]
                    if need["role"] in ("measure", "sample")
                    and need["id"] in self.goals
                )
        return self._states[target]

    def _evaluate(self, target):
        """功能名：从已核对的前项复算本任务的交接条件。
        适用条件：明确引用的前项已按依赖顺序处理。
        子功能：单独核对原件、当前分工与复核的关联，沿显式前提传递缺口与变动。
        不适用条件：不从上级或同级推断依赖，未设置工作说明的普通计划只核对日历读数。
        """
        task = self.row(target)
        card = self.records.briefs.get(target)
        data = card.data["brief"] if card else None
        gaps = list(task["gaps"])
        refs, upstream = [], []
        if data:
            refs = [self.requirement(need) for need in data["needs"]]
            for ref in refs:
                k = ref["id"]
                if k is None or ref["role"] not in ("measure", "sample"):
                    continue
                prior = self._states[k]
                job = self.latest(k)
                upstream.append([prior["conditions"], job.ident if job else None])
                if ref["state"] == "met":
                    if set(prior["gaps"]) - {"handled", "brief"}:
                        ref.update(state="pending", reason="upstream")
                    elif job and self.job_info(job, prior)["status"] != "reviewed":
                        ref.update(state="pending", reason="unlinked")
            if card.data["basis"] != self.basis(target, data["needs"]):
                gaps.append("changed")
            if any(ref["state"] != "met" for ref in refs):
                gaps.append("need")
            if data["wait"]:
                gaps.append("wait")
        else:
            gaps.append("brief")
        if task["status"] == "handled":
            gaps.append("handled")
        return {
            "version": card.ident if card else None,
            "brief": {
                **data,
                "needs": [{"role": r["role"], "id": r["id"]} for r in refs],
            }
            if data
            else None,
            "needs": refs,
            "gaps": gaps,
            "conditions": digest([card.ident if card else None, refs, upstream]),
        }

    def latest(self, target):
        """功能名：定位当前任务最后一次分工。
        适用条件：按确切任务编号回放。
        子功能：返回原单或明确空值。
        不适用条件：旧回报晚到也不能改变派单次序。
        """
        jobs = self.records.history.get(target)
        return jobs[-1] if jobs else None

    def current_job(self, job, state):
        """功能名：检查执行者是否仍持有同一份有效分工。
        适用条件：已取得任务现状和一张原单。
        子功能：复核最后一次派单、说明、实测前提及当下缺口。
        不适用条件：切换查看的任务不撤回并行工作，旧单不因姓名相同恢复。
        """
        return (
            self.latest(job.data["target"]) == job
            and job.ident not in self.records.cancelled
            and state["version"] == job.data["brief"]
            and state["conditions"] == job.data["conditions"]
            and not state["gaps"]
        )

    def job_info(self, job, state):
        """功能名：描述一张分工单和它自己的回报、验收。
        适用条件：持有人查看同事项、可读任务的分工历史。
        子功能：分开显示被替代、迟交、交回、受阻和明确关联的独立验收。
        不适用条件：同一任务上另一次测量不会自动认证本单。
        """
        active = self.current_job(job, state)
        reply = self.records.returns.get(job.ident)
        review = self.records.reviews.get(job.ident)
        task = self.row(job.data["target"])
        late = bool(reply and not reply.data["current"])
        linked = bool(
            review
            and review.data["report"] == task["review_id"]
            and (
                active
                or state["gaps"] == ["handled"]
                and self.latest(job.data["target"]) == job
                and state["conditions"] == job.data["conditions"]
            )
        )
        cancelled = self.records.cancelled.get(job.ident)
        status = "assigned" if active else "cancelled" if cancelled else "replaced"
        if late:
            status = "late"
        elif linked:
            status = "reviewed"
        elif reply and active:
            status = reply.data["report"]["state"]
        return {
            "id": job.ident,
            "number": job.data["number"],
            "person": job.data["person"],
            "minutes": job.data["minutes"],
            "sample": job.data["sample"],
            "status": status,
            "issued": job.row.known.astimezone(rules.ZONE).isoformat(),
            "cancelled": cancelled.data["reason"] if cancelled else None,
            "reply": reply.ident if reply else None,
            "report": reply.data["report"] if reply else None,
            "returned": reply.row.known.astimezone(rules.ZONE).isoformat()
            if reply
            else None,
            "review": review.data["report"] if review else None,
            "assessment": task["assessment"] if linked else None,
        }

    def context(self, target, *, history=False):
        """功能名：形成一个可继续的当前分支。
        适用条件：选定任务仍可读，调用端明确是否需要本人的分工历史。
        子功能：按先补缺口再看回报的顺序确定续接状态，区分长期目的、旧说明和未声明的前提。
        不适用条件：结果只供阅读，不能替代工作流执行权限或原件证据。
        """
        state = self.inspect(target)
        path = self.path(target)
        gaps = state["gaps"]
        latest = self.latest(target)
        job = self.job_info(latest, state) if latest else None
        if "changed" in gaps or "parent" in gaps:
            status = "recheck"
        elif "brief" in gaps:
            status = "draft"
        elif "handled" in gaps:
            status = "handled"
        elif "need" in gaps:
            status = "blocked"
        elif "wait" in gaps:
            status = "waiting"
        elif gaps:
            status = "blocked"
        elif job and job["status"] not in ("late", "replaced", "cancelled"):
            status = job["status"]
        else:
            status = "ready"
        ancestors = path[:-1]
        shown = (
            ancestors
            if history or len(ancestors) <= 2
            else [ancestors[0], ancestors[-1]]
        )
        card = {
            "status": status,
            "gaps": gaps,
            "version": state["version"],
            "needs": state["needs"],
            "task": _point(self.row(target)),
            "path": [_point(self.row(k)) for k in shown],
        }
        if len(ancestors) > len(shown):
            card["omitted_ancestors"] = len(ancestors) - len(shown)
        brief = state["brief"]
        uncertain = bool({"need", "changed", "parent"}.intersection(gaps))
        card["needs_declared"] = bool(state["needs"])
        card["purpose_state"] = (
            "absent"
            if not brief
            else "declared"
            if "purpose" in brief
            else "withheld"
            if uncertain or not card["needs_declared"]
            else "legacy"
        )
        if history:
            card["brief"] = brief
            card["jobs"] = [
                self.job_info(j, state)
                for j in reversed(self.records.history.get(target, ()))
            ]
        else:
            card["why"] = (
                None
                if card["purpose_state"] == "withheld"
                else brief.get("purpose", brief.get("why"))
            )
            card["wait"] = None if uncertain else brief["wait"]
            card["next"] = brief["next"] if status == "ready" else None
            card["candidates"] = brief["candidates"] if status == "ready" else []
            card["job"] = (
                {
                    k: job[k]
                    for k in (
                        "id",
                        "number",
                        "person",
                        "minutes",
                        "status",
                        "assessment",
                    )
                }
                if job and job["status"] not in ("late", "replaced", "cancelled")
                else None
            )
        return card

    def milestones(self, *, parent=None):
        """功能名：按七天和长期目标整理工作树。
        适用条件：本机查看当前事项的日历投影。
        子功能：按进度、无日期、七日内及较远日期分组，仅给本机清单附上每项最后一单。
        不适用条件：不把过去发生的每条日记都列成任务，隐藏上级不作定位线索。
        """
        last = str(self.today + timedelta(days=6))
        rows = []
        for k in self.notes:
            if parent is not None and self.board.parents.get(k) != parent:
                continue
            item = self.row(k)
            if item["status"] == "record":
                continue
            point = _point(item)
            if point["parent"] not in self.goals:
                point["parent"] = None
            dates = [s["day"] for s in item["slots"] if s["kind"] in ("plan", "due")]
            soonest = min(dates, default=None)
            if item["status"] == "handled":
                group = "done"
            elif soonest is None:
                group = "undated"
            else:
                group = "near" if soonest <= last else "later"
            point.update(
                group=group,
                date=soonest,
                saved=k in self.records.briefs,
                sample=bool(
                    item["settings"]["check"] and "sha256" in item["settings"]["check"]
                ),
                due=next((s["day"] for s in item["slots"] if s["kind"] == "due"), None),
            )
            if parent is None and (job := self.latest(k)):
                current = self.job_info(job, self.inspect(k))
                point["assignment"] = {
                    name: current[name]
                    for name in ("number", "person", "status", "assessment")
                }
            rows.append(point)
        rows.sort(key=lambda p: (p["quadrant"], p["date"] or "9999", p["id"]))
        return rows


def work_tree(view, args, now):
    """功能名：为本机界面选择当前事项与正在查看的任务。
    适用条件：持有人可以查看本机任务，可以指定事项和临时浏览目标。
    子功能：多固定项等待选择，区分预览和已固定，提供同事项的原件、经历候选与计划摘要。
    不适用条件：不因点击、未选择或查阅其他任务而移动位置。
    """
    board = Board(view)
    events = menu(board)
    event = args.get("event")
    if "event" in args:
        check(text(event, 96), "work_event")
    else:
        check("target" not in args, "work_event")
        selected = [e for e in events if e.get("pin")] or events
        if len(selected) == 1:
            event = selected[0]["event"]
    answer = {
        "head": view.head,
        "today": str(now.astimezone(rules.ZONE).date()),
        "events": events,
        "event": event,
        "pin": None,
        "active": None,
        "detail": None,
        "items": [],
        "sources": [],
        "episodes": [],
    }
    if event is not None:
        tree = Tree(board, event, now)
        target = args.get("target", tree.current)
        if "target" in args:
            check(key(target) and target in tree.goals, "work_target")
        answer.update(
            pin=tree.pin.ident if tree.pin else None,
            active=tree.current,
            items=tree.milestones(),
            episodes=[
                {
                    "id": k,
                    "title": (
                        tree.episodes.sources[links["result"]["id"]].title
                        if "result" in links
                        else "尚未登记初测"
                    ),
                }
                for k, links in tree.episodes.cards.items()
            ],
            detail=tree.context(target, history=True) if target else None,
            sources=[
                {"id": k, "title": n.title, "role": rules.role(n)}
                for k, n in tree.sources.items()
            ],
        )
    return answer


def packet(view, event, now, *, pin=None, max_bytes=8192):
    """功能名：交付一份有限字节的只读续接资料。
    适用条件：已绑定事项，宿主另指定确切固定版本，字节上限为二百五十六至六万五千五百三十六。
    子功能：先核对位置，再交付完整必要条件，按余量补上直接子项并计数遗漏。
    不适用条件：不发其他分支、回报正文和材料正文，不截断必要条件或在预算不足时猜下一步。
    """
    check(type(max_bytes) is int and 256 <= max_bytes <= 65536, "budget")
    tree = Tree(Board(view), event, now)
    if pin is not None:
        check(key(pin) and tree.pin and pin == tree.pin.ident, "work_unavailable")
    base = {"head": view.head, "action_authorized": False}
    if not tree.current:
        return {**base, "status": "unavailable" if tree.pin else "unbound"}
    result = {
        **base,
        "event": event,
        "pin": tree.pin.ident,
        **tree.context(tree.current),
        "children": [],
    }
    children = tree.milestones(parent=tree.current)
    result["omitted"] = len(children)
    used = len(canonical(result).encode("utf-8"))
    if used > max_bytes:
        return {**base, "status": "budget", "required_bytes": used}
    for child in children:
        size = len(canonical(child).encode("utf-8")) + int(bool(result["children"]))
        count = result["omitted"]
        size += len(str(count - 1)) - len(str(count))
        if used + size > max_bytes:
            continue
        result["children"].append(child)
        result["omitted"] -= 1
        used += size
    return result


def order(view, event, job, now, *, max_bytes=8192):
    """功能名：只向接手方交付一张仍在执行期的任务单。
    适用条件：启动者绑定同一事项和确切单号，必要条件仍满足，尚未回报。
    子功能：核对分工，给出预算、目标、目的来源、步骤、前提定位和交付要求，整单计费。
    不适用条件：不返回其他候选、实测答案、同事回报或无关分支，不签发执行权限。
    """
    check(type(max_bytes) is int and 256 <= max_bytes <= 65536, "budget")
    tree = Tree(Board(view), event, now)
    check(key(job) and job in tree.records.jobs, "work_unavailable")
    entry = tree.records.jobs[job]
    target = entry.data["target"]
    check(target in tree.goals, "work_unavailable")
    state = tree.inspect(target)
    stub = {"head": view.head, "action_authorized": False}
    if not tree.current_job(entry, state) or job in tree.records.returns:
        return {**stub, "status": "inactive"}
    task = tree.row(target)
    settings = task["settings"]
    card = state["brief"]
    spec = settings["check"]
    person = next(c for c in card["candidates"] if c["name"] == entry.data["person"])
    data = {
        **stub,
        "status": "assigned",
        "event": event,
        "job": job,
        "number": entry.data["number"],
        "executor": person,
        "minutes": entry.data["minutes"],
        "task": {
            "id": target,
            "title": task["title"],
            "day": settings["day"],
            "time": settings["time"],
            "owner": settings["owner"],
        },
        "why": card.get("purpose", card.get("why") if state["needs"] else None),
        "purpose_state": (
            "declared"
            if "purpose" in card
            else "legacy"
            if state["needs"]
            else "withheld"
        ),
        "needs_declared": bool(state["needs"]),
        "step": card["next"],
        "needs": state["needs"],
        "check": {
            "unit": spec["unit"],
            "sample": "sha256" in spec,
            "fact": spec["fact"],
            "rule": spec["rule"],
        }
        if spec
        else None,
    }
    size = len(canonical(data).encode("utf-8"))
    if size > max_bytes:
        return {**stub, "status": "budget", "required_bytes": size}
    return data
