"""本机持有人的工作记忆与任务交接。只登记决定，实际调度由调用方负责。"""

from dataclasses import asdict

from ..kernel import Change, Horizon, Ledger, View
from ..kernel.model import check, key
from . import planner
from . import planning_rules as rules
from .work_records import KIND, allocation, brief, returned
from .work_view import Tree, order, packet, work_tree

READ = {
    "read_order": ({"event", "job"}, {"max_bytes"}),
    "work_tree": (set(), {"event", "target"}),
    "resume_work": ({"event"}, {"pin", "max_bytes"}),
}
WRITE = {
    "pin_work": ({"target", "previous"}, {"brief"}),
    "unpin_work": ({"pin"}, set()),
    "dispatch_work": ({"pin", "previous", "person", "minutes"}, set()),
    "cancel_work": ({"job", "reason"}, set()),
    "return_work": ({"job", "person", "report"}, set()),
    "review_work": ({"job", "reply", "previous", "result"}, set()),
}
ACTIONS = READ.keys() | WRITE.keys()


def _enable(view):
    """功能名：检查工作记忆所需的入口。
    适用条件：视图已有明确的部件和种类。
    子功能：要求图书馆同时提供目标、日程与工作现场。
    不适用条件：不要求同时开放日记和联系人，缺失材料单独报告。
    """
    check(
        {KIND, ("library", "goal"), ("library", "schedule")} <= view.enabled,
        "unavailable",
    )


def _pin(tree, args):
    """功能名：一次保存任务说明和当前工作位置，或沿用说明切换位置。
    适用条件：持有人选定同事项内的可读目标，确认替换的固定编号。
    子功能：检查材料与上级，记录计划依据，分开管理说明和位置、仅在变化时换版。
    不适用条件：不能用换位置的动作默许已变化的条件，不按题名猜目标。
    """
    target, token = args["target"], args["token"]
    check(key(target) and target in tree.goals, "work_target")
    check(args["previous"] == (tree.pin.ident if tree.pin else None), "work_version")
    records = tree.records
    old = records.briefs.get(target)
    ident = old.ident if old else None
    edits = []
    if "brief" in args:
        info = brief(args["brief"])
        check(tree.board.branches[target], "plan_parent")
        tree.validate_needs(target, info["needs"])
        basis = tree.basis(target, info["needs"])
        if not old or old.data["brief"] != info or old.data["basis"] != basis:
            edit = records.change(
                token, tree.now, "brief", target, prior=old, brief=info, basis=basis
            )
            ident = edit.note.id
            edits.append(edit)
    check(ident is not None, "work_brief")
    check(edits or tree.current != target, "work_unchanged")
    edits.append(
        records.change(token, tree.now, "pin", target, prior=tree.pin, brief=ident)
    )
    return tuple(edits)


def _dispatch(tree, args):
    """功能名：在本机明确登记一次分工或改派。
    适用条件：固定目标相符，负责人、日期、必要材料与接手候选已核对。
    子功能：确认上一单、候选人和分钟预算，记录单调递增的次序与条件版本。
    不适用条件：不启动程序或子代理，不把改派当作自动取消外部操作。
    """
    target = tree.current
    check(target and args["pin"] == tree.pin.ident, "work_version")
    state = tree.inspect(target)
    check(not state["gaps"], "work_blocked")
    allocation(args["person"], args["minutes"], state["brief"]["candidates"])
    old = tree.latest(target)
    check(args["previous"] == (old.ident if old else None), "work_version")
    spec = tree.row(target)["settings"]["check"]
    return (
        tree.records.change(
            args["token"],
            tree.now,
            "job",
            target,
            brief=state["version"],
            person=args["person"],
            minutes=args["minutes"],
            number=old.data["number"] + 1 if old else 1,
            conditions=state["conditions"],
            sample=bool(spec and "sha256" in spec),
        ),
    )


def _receive(tree, args, job, state):
    """功能名：按确切派单收取一次回报。
    适用条件：任务原件仍可见，接手人符合原单。
    子功能：校验来源、交付摘要与样件要求，记录交回时分工是否仍有效。
    不适用条件：不把迟报转给新执行者，不让执行者重复覆盖或自行通过。
    """
    check(
        job.data["person"] == args["person"] and job.ident not in tree.records.returns,
        "work_return",
    )
    report = returned(args["report"])
    check(
        ("sha256" in report) == (job.data["sample"] and report["state"] == "submitted"),
        "work_sample",
    )
    return (
        tree.records.change(
            args["token"],
            tree.now,
            "return",
            job.data["target"],
            job=job.ident,
            report=report,
            current=tree.current_job(job, state),
        ),
    )


def _review(tree, args, job, state):
    """功能名：为指定派单登记独立复核并同步日程。
    适用条件：本单仍有效，已交回可核验的成果，任务事前设有定量要求。
    子功能：校对接手人、复核人、来源和交付物指纹，再用日程判据提交实测与关联记录。
    不适用条件：拒绝迟报、自验和偷换样件，不代替主持人勾选进度或验收上级。
    """
    reply = tree.records.returns.get(job.ident)
    check(
        reply
        and args["reply"] == reply.ident
        and reply.data["current"]
        and tree.current_job(job, state)
        and reply.data["report"]["state"] == "submitted",
        "work_late",
    )
    target, token = job.data["target"], args["token"]
    item = tree.row(target)
    check(item["settings"]["check"], "work_check")
    actual, report = rules.result(args["result"]), reply.data["report"]
    check(
        rules.normalize(actual["reviewer"]) != rules.normalize(job.data["person"])
        and rules.normalize(actual["source"]) != rules.normalize(report["source"]),
        "plan_independent",
    )
    check(actual.get("sha256") == report.get("sha256"), "work_sample")
    (measurement,) = planner._write(
        tree.board,
        "assess_plan",
        {
            "target": target,
            "version": item["version"],
            "previous": args["previous"],
            "token": token,
            "result": actual,
        },
        tree.now,
    )
    link = tree.records.change(
        token, tree.now, "review", target, job=job.ident, report=measurement.note.id
    )
    return measurement, link


def _changes(tree, action, args):
    """功能名：把一次明确操作交给对应的写入判据。
    适用条件：字段与账本版本已经核对。
    子功能：区分固定、解除、派单、收回、回报与复核，回报和验收均按确切分工单定位。
    不适用条件：切换前台任务不能改写其他任务的执行归属。
    """
    if action == "pin_work":
        return _pin(tree, args)
    if action == "unpin_work":
        check(tree.pin and tree.pin.ident == args["pin"], "work_version")
        return (Change("withdraw", tree.pin.ident),)
    if action == "dispatch_work":
        return _dispatch(tree, args)
    check(key(args["job"]) and args["job"] in tree.records.jobs, "work_job")
    job = tree.records.jobs[args["job"]]
    state = tree.inspect(job.data["target"])
    if action == "cancel_work":
        check(
            tree.latest(job.data["target"]) == job
            and job.ident not in tree.records.returns
            and job.ident not in tree.records.cancelled
            and rules.label(args["reason"], 160),
            "work_job",
        )
        return (
            tree.records.change(
                args["token"],
                tree.now,
                "cancel",
                job.data["target"],
                job=job.ident,
                reason=args["reason"],
            ),
        )
    if action == "return_work":
        return _receive(tree, args, job, state)
    return _review(tree, args, job, state)


def run(engine, action, args, *, expected, now):
    """功能名：受理共用的工作树、续接、分工和验收请求。
    适用条件：当前持有人提交一份完整请求和账本摘要。
    子功能：严格限定字段，重试时按原提交前版本复算，读取交付前再次检查，写入使用原子批次。
    不适用条件：不自动执行调度，不允许历史视图写入或把保存回执当作执行凭证。
    """
    check(type(action) is str and action in ACTIONS and type(args) is dict, "fields")
    writing = action in WRITE
    required, optional = (WRITE if writing else READ)[action]
    if writing:
        required = required | {"event", "token"}
    check(required <= args.keys() <= required | optional, "fields")
    log = engine._load()
    if writing:
        receipt = log.lookup(args["token"])
        if receipt["status"] == "committed":
            index = receipt["revision"] - 1
            now = log.commits[index].known
            log = Ledger(log.scope, log.commits[:index])
    check(expected == log.head, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    _enable(view)
    if writing:
        tree = Tree(planner.Board(view), args["event"], now)
        edits = _changes(tree, action, args)
        return asdict(
            engine.submit(edits, expected=expected, token=args["token"], known=now)
        )
    if action == "work_tree":
        output = work_tree(view, args, now)
    elif action == "read_order":
        output = order(view, now=now, **args)
    else:
        if "pin" in args:
            check(key(args["pin"]), "work_unavailable")
        output = packet(view, now=now, **args)
    engine.validate(view)
    return output
