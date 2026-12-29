"""本机持有人的统一日程。日历、四象限、工作树和交接只投影同一份版本。"""

from dataclasses import asdict
from datetime import datetime, time, timedelta

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key
from . import planning_rules as rules
from .catalog_records import annotation, decode

_FIELDS = {
    "planner": (set(), set()),
    "new_plan": ({"kind", "event", "title", "settings", "token"}, {"due", "body"}),
    "save_plan": ({"target", "previous", "settings", "token"}, set()),
    "clear_plan": ({"target", "previous", "token"}, set()),
    "assess_plan": ({"target", "version", "previous", "result", "token"}, set()),
}
ACTIONS = frozenset(_FIELDS)
KIND = "schedule"


def _available(view, n):
    """功能名：选择能独立排期的内置条目。
    适用条件：持有人的视图已按部件过滤。
    子功能：核对部件、种类和日程入口，保留日记事件、目标、约定和承诺。
    不适用条件：不以任意同名插件、管理条目或普通对话充当任务。
    """
    return (
        rules.KINDS.get(n.kind) == n.part
        and (n.part, KIND) in view.enabled
        and (n.part, n.kind) in view.enabled
    )


def _entries(view):
    """功能名：还原当前排期和复核回报。
    适用条件：日程记录已经按时间和部件投影。
    子功能：查登记印记、严格解码，按原件版本去重，仅进度或优先级变化可沿用实测。
    不适用条件：不采纳归档、旧版或未登记的控制记录，不按题名补链。
    """
    plans, reports, lineage = {}, {}, {}
    for row in view.controls:
        n = row.note
        if (
            n.kind != KIND
            or n.part not in ("library", "diary", "contacts")
            or row.state not in ("live", "superseded")
            or row.archived
        ):
            continue
        data = decode(view.scope, row)
        check(type(data) is dict, "plan_fields")
        if set(data) == {"target", "settings"}:
            ident = data["target"]
            check(key(ident), "plan_fields")
            p = rules.settings(data["settings"])
            # 只有声明没有改变的连续版本才共用一次实测。改回旧目标也须重验。
            contract = (ident, p["owner"], p["parent"], p["day"], p["time"], p["check"])
            old, basis = lineage.pop(row.predecessor, (None, None))
            if old != contract:
                basis = row
            lineage[n.id] = (contract, basis)
            if row.state == "live":
                check(ident not in plans, "plan_fields")
                plans[ident] = (row, p, basis)
        else:
            if row.state != "live":
                continue
            check(set(data) == {"version", "result"}, "plan_result")
            ident = data["version"]
            check(
                key(ident) and ident not in reports and n.part == "library",
                "plan_result",
            )
            reports[ident] = (row, rules.result(data["result"]))
    return plans, reports


def _ancestry(notes, parents, ready):
    """功能名：检查工作树的上级关系。
    适用条件：当前可用的排期对象与各自直接上级已知。
    子功能：用迭代路径查环，共享已经算过的结果，标出缺失或异事项的上级链。
    不适用条件：树只表示分工，不把子任务通过传给父任务。
    """
    valid = {}
    for start in notes:
        path = set()
        k = start
        while k not in valid:
            check(k not in path, "plan_cycle")
            path.add(k)
            parent = parents.get(k)
            if parent is None:
                ok = True
                break
            n = notes.get(parent)
            if (
                not n
                or parent not in ready
                or n.kind != "goal"
                or n.event != notes[k].event
            ):
                ok = False
                break
            k = parent
        else:
            ok = valid[k]
        valid.update(dict.fromkeys(path, ok))
    return valid


class Board:
    """只持续到本次请求结束，不缓存跨版本结论。"""

    def __init__(self, view, *, plan_zone=rules.ZONE):
        """功能名：按当前事项组成工作清单和可选依据。
        适用条件：本次请求已固定账本、启用部件以及无偏移排期的归属时区。
        子功能：保留须复查的任务，原件另按事项重算可读性，校验排期归属与上级关系。
        不适用条件：不能把其他事项、归档、反证冲突或停用部件当作可用条件。
        """
        self.view = view
        self.plan_zone = plan_zone
        self.plans, self.reports = _entries(view)
        self.notes, self.sources, self.parents = {}, {}, {}
        self.ready = set()
        for k, n in view.live.items():
            if view.editions[k].archived:
                continue
            if _available(view, n):
                self.notes[k] = n
            if k in view.ready and rules.role(n):
                self.sources[k] = n
        for event in {n.event for n in self.notes.values()}:
            self.ready.update(view.readable(event))
        # 助手的待办表示要做的事。允许排期和继续工作，但不改变原件完整性或事实可用性。
        self.ready.update(k for k,n in self.notes.items() if
            n.kind=="goal" and n.role=="normal" and not n.complete and
            ((k.startswith("ai.") and n.source==k and n.root) or
              (k.startswith("piece.") and (n.root or n.paths and all(
                ref in view.live and ref not in view.disputes and not view.editions[ref].archived
                for ref in n.references)))) and not n.against
            and not n.archive_only and k not in view.disputes)
        for k, (row, p, _) in self.plans.items():
            if k not in self.notes:
                continue
            n = self.notes[k]
            check((row.note.part, row.note.event) == (n.part, n.event), "plan_target")
            self.parents[k] = p["parent"]
        self.branches = _ancestry(self.notes, self.parents, self.ready)

    def item(self, note, now, *, future=False):
        """功能名：生成各视图共用的单条日程与缺口。
        适用条件：原件在当前工作清单内或已标成未来预告。
        子功能：按计划归属时区核对日期与象限，输出进度、责任、依据和验收读数，屏蔽失效引用。
        不适用条件：不泄露隐藏上级和原件编号，不把复核结果当作结案。
        """
        k = note.id
        stored, p, basis = (
            self.plans.get(k, (None, rules.DEFAULTS, None))
            if not future
            else (None, rules.DEFAULTS, None)
        )
        version = stored.note.id if stored else None
        evidence, report = self.reports.get(
            basis.note.id if basis else None, (None, None)
        )
        if evidence:
            check(
                p["check"] is not None
                and ("sha256" in report) == ("sha256" in p["check"])
                and evidence.note.event == note.event
                and evidence.revision > basis.revision,
                "plan_result",
            )
        announced = future or self.view.editions[k].known < note.occurred
        times, boundaries = rules.priority(
            note, p, now, announced=announced, zone=self.plan_zone
        )
        gaps = []
        safe = dict(p)
        if future:
            status = "upcoming"
        elif note.kind == "event" and not any(
            p[k] for k in ("day", "owner", "parent", "handled")
        ):
            status = "record"
        elif p["handled"] and note.kind != "promise":
            status = "handled"
        else:
            status = "pending"
        if not future and k not in self.ready:
            gaps.append("target")
        if status in ("pending", "handled"):
            if not p["day"]:
                gaps.append("day")
            if not p["owner"]:
                gaps.append("owner")
        if note.due and p["day"] and not p["handled"]:
            due_day = str(note.due.astimezone(self.plan_zone).date())
            if p["day"] == due_day and not p["time"]:
                gaps.append("clock")
            elif rules.moment(p["day"], p["time"], zone=self.plan_zone) > note.due:
                gaps.append("order")
        if not self.branches.get(k, True):
            gaps.append("parent")
            if p["parent"] not in self.notes:
                safe["parent"] = None
        spec = p["check"]
        if spec:
            gaps.extend(rules.conditions(note, spec, self.sources))
            safe["check"] = {
                **spec,
                **{name: None for name in ("fact", "rule") if name in gaps},
            }
        outcome = (
            "blocked" if spec and gaps else rules.judge(note, p, self.sources, report)
        )
        return {
            "id": k,
            "kind": note.kind,
            "title": note.title,
            "event": note.event,
            "settings": safe,
            "status": status,
            "version": version,
            "gaps": gaps,
            "assessment": outcome,
            "result": report,
            "review_id": evidence.note.id if evidence else None,
            "review_at": evidence.known.astimezone(self.plan_zone).isoformat()
            if evidence
            else None,
            **times,
        }, boundaries

    def read(self, *, upcoming, now):
        """功能名：取得完整日程目录与下次换挡时刻。
        适用条件：当前视图和无正文预告来自同一次日程读取。
        子功能：按计划时区计算跨日与紧急边界，每个版本只发一行，按日期、优先级、编号排序。
        不适用条件：不发正文，不依靠浏览器时区，也不发布日程给模型。
        """
        today = now.astimezone(self.plan_zone).date()
        refresh = datetime.combine(today + rules.DAY, time.min, tzinfo=self.plan_zone)
        items = []
        for note in (*self.notes.values(), *upcoming):
            row, dates = self.item(note, now, future=note.id not in self.notes)
            for at in dates:
                if at - rules.DAY > now:
                    refresh = min(refresh, at - rules.DAY)
                if at >= now:
                    refresh = min(refresh, at + timedelta(milliseconds=1))
            if note.until and note.until > now:
                refresh = min(refresh, note.until)
            items.append(row)
        items.sort(
            key=lambda r: (
                r["status"] in ("handled", "record"),
                min(
                    (
                        (s["day"], s["time"] or "")
                        for s in r["slots"]
                        if s["kind"] != "occurred" or r["status"] == "record"
                    ),
                    default=("9999", ""),
                ),
                r["quadrant"],
                r["id"],
            )
        )
        return {
            "head": self.view.head,
            "today": str(today),
            "now": now.astimezone(self.plan_zone).isoformat(),
            "refresh": refresh.isoformat(),
            "items": items,
            "create": [
                k
                for k, part in rules.KINDS.items()
                if k != "event"
                and (part, k) in self.view.enabled
                and (part, KIND) in self.view.enabled
            ],
            "units": list(rules.UNITS),
            "sources": [
                {"id": n.id, "title": n.title, "event": n.event, "role": rules.role(n)}
                for n in self.sources.values()
            ],
        }


def _new(view, args, now):
    """功能名：登记一个目标、约定或承诺。
    适用条件：持有人写明事项和标题，承诺另给确切期限。
    子功能：以当前时刻登记原件，单独解析东八区承诺到期日，按操作标记生成编号。
    不适用条件：不把未来安排伪造为已观察的事件，不从标题猜期限。
    """
    kind = args["kind"]
    check(
        kind in ("goal", "promise", "agreement")
        and rules.label(args["title"], 96)
        and rules.label(args["event"], 96),
        "plan_fields",
    )
    due = args.get("due")
    if kind == "promise":
        check(type(due) is str and len(due) == 16 and due[10] == "T", "plan_due")
        due = rules.moment(due[:10], due[11:])
        check(due >= now, "plan_due")
    else:
        check("due" not in args, "plan_due")
    ident = "task-" + digest([asdict(view.scope), args["token"]])[:32]
    note = Note(
        ident,
        rules.KINDS[kind],
        kind,
        args["title"],
        args.get("body", args["title"]),
        args["event"],
        now,
        ident,
        due=due,
        role="duty" if kind == "promise" else "normal",
    )
    check(_available(view, note), "unavailable")
    return note


def _write(board, action, args, now):
    """功能名：按操作生成一个不可拆分的写入批次。
    适用条件：已检查请求字段与快照，原件和计划按确切编号绑定。
    子功能：新建原件、排期换版、解除排期或单独提交实测，逐项核对资格、上级和角色。
    不适用条件：不允许直接改承诺期限、越过缺口放行、用同一版本覆盖更新。
    """
    view, token = board.view, args["token"]
    creating = action == "new_plan"
    if creating:
        n = _new(view, args, now)
    else:
        check(key(args["target"]) and args["target"] in board.notes, "plan_target")
        n = board.notes[args["target"]]
    prior, old, basis = board.plans.get(n.id, (None, None, None))
    previous = prior.note.id if prior else None
    if action == "assess_plan":
        check(previous and previous == args["version"] and old["check"], "plan_version")
        older, _ = board.reports.get(basis.note.id, (None, None))
        check(args["previous"] == (older.note.id if older else None), "plan_version")
        row, _ = board.item(n, now)
        check(not row["gaps"], "plan_blocked")
        actual = rules.result(args["result"])
        check(("sha256" in actual) == ("sha256" in old["check"]), "plan_sample")
        check(
            rules.judge(n, old, board.sources, actual) != "dependent",
            "plan_independent",
        )
        return (
            annotation(
                view.scope,
                token,
                n.part,
                KIND,
                "计划实测",
                n.event,
                older.note.occurred if older else now,
                {"version": basis.note.id, "result": actual},
                args["previous"],
            ),
        )
    check(previous == args.get("previous"), "plan_version")
    if action == "clear_plan":
        check(previous is not None, "plan_version")
        return (Change("withdraw", previous),)
    p = rules.settings(args["settings"])
    if p["parent"] is not None:
        valid = _ancestry(
            {**board.notes, n.id: n}, {**board.parents, n.id: p["parent"]}, board.ready
        )
        check(valid[n.id], "plan_parent")
    if p["check"]:
        check(creating or n.id in board.ready, "plan_blocked")
        issues = rules.conditions(n, p["check"], board.sources)
        if issues:
            check(False, "plan_" + issues[0])
    check(p != old, "plan_unchanged")
    edit = annotation(
        view.scope,
        token,
        n.part,
        KIND,
        "日期规划",
        n.event,
        prior.note.occurred if prior else now,
        {"target": n.id, "settings": p},
        previous,
    )
    return (Change("add", note=n), edit) if creating else (edit,)


def run(engine, action, args, *, expected, now):
    """功能名：受理本机命令行与工作台的日程请求。
    适用条件：当前快照，写入时另需唯一操作标记。
    子功能：按动作核对字段，分开当前与预告并在交付前复查，写入按原批次恢复重试条件。
    不适用条件：不从读取产生记录，不改历史视图，不接受自填结论。
    """
    check(type(action) is str and action in ACTIONS, "action")
    required, optional = _FIELDS[action]
    check(
        type(args) is dict and required <= args.keys() <= required | optional, "fields"
    )
    if action == "planner":
        view, upcoming = engine.schedule_view(expected=expected, now=now)
        result = Board(view).read(upcoming=upcoming, now=now)
        engine.validate(view)
        return result
    return asdict(
        engine.submit_edit(
            lambda base: _write(Board(base.view), action, args, base.known),
            expected=expected,
            token=args["token"],
            known=now,
        )
    )
