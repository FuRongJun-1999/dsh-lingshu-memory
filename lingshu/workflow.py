"""命令行与本机工作台共用的持有人操作，写入须由持有人明确决定。"""

from __future__ import annotations

from dataclasses import asdict

from .kernel import Horizon, Rejected
from .kernel.ledger import digest, sequence
from .kernel.model import check, parse_time
from .plugins import (
    activation,
    appointment,
    assets,
    attention,
    catalog_actions,
    changes,
    checklist,
    contact_actions,
    episodes,
    event_links,
    event_tree,
    inquiry,
    knowledge,
    levels,
    notebook_actions,
    planner,
    planning_rules,
    reconstruction,
    working,
)
from .plugins.notebook import Notebook
from .plugins.resume import resume


def _fields(data, required=(), optional=()):
    """功能名：核对工作流请求的字段集合。
    适用条件：已知该动作需要的字段和允许省略的字段。
    子功能：同时检查必需项无遗漏且没有额外字段，返回原映射。
    不适用条件：不校验值的类型及动作权限。
    """
    check(set(required) <= data.keys() <= set(required) | set(optional), "fields")
    return data


def _followups(view, *, learned=None):
    """功能名：列出待复核的知识与技能。
    适用条件：已确定当前视图，可复用相同视图下已计算的试验结果。
    子功能：分别汇总知识待办和技能待办，供持有人继续复核。
    不适用条件：不发布条目、不执行技能、不自动恢复旧决定。
    """
    return {
        "entries": [asdict(item) for item in knowledge.pending(view)],
        "skills": assets.pending(view, learned=learned),
    }


def run(engine, request, *, expected, now):
    """功能名：让命令行和本机页面共用持有人工作流。
    适用条件：调用者已经指定引擎、时间及核对过的版本。
    子功能：区分只读预览和需显式提交的操作，校验预览的输入限额与时区，将各动作交给对应部件复核。
    不适用条件：不让模型提交，不把预览、查询或历史视图当作写入许可。
    """
    check(type(request) is dict and type(request.get("action")) is str, "request")
    args = dict(request)
    action = args.pop("action")
    if action in event_links.ACTIONS:
        return event_links.run(engine, action, args, expected=expected, now=now)
    if action == "event_tree":
        return event_tree.run(engine, args, expected=expected, now=now)
    if action in reconstruction.ACTIONS:
        return reconstruction.run(engine, action, args, expected=expected, now=now)
    if action == "preview_turn":
        _fields(
            args,
            ("event", "message", "channels"),
            (
                "topics",
                "related",
                "seen",
                "silent",
                "subject",
                "discover",
                "aliases",
                "zone",
                "plan_zone",
                "max_bytes",
                "max_input_bytes",
                "max_changes",
                "max_candidates",
            ),
        )
        for name in ("channels", "topics", "related", "seen"):
            if name in args:
                args[name] = sequence(args[name])
        if "aliases" in args:
            args["aliases"] = tuple(
                sequence(pair) for pair in sequence(args["aliases"])
            )
        for name in ("zone", "plan_zone"):
            if name in args:
                args[name] = planning_rules.offset(args[name])
        limits = {
            name: args.pop(name)
            for name in (
                "max_bytes",
                "max_input_bytes",
                "max_changes",
                "max_candidates",
            )
            if name in args
        }
        cue = activation.Cue(engine.scope, **args)
        check(type(expected) is str, "stale_snapshot")
        # 此处只供本机持有人预览，外部宿主另行提供自己的授权策略。
        return asdict(
            activation.route(
                engine,
                cue,
                now=now,
                expected=expected,
                **limits,
                authorize=lambda c, parts: (
                    c.scope == engine.scope and parts == engine.registry.enabled
                ),
                permit=lambda c, channel, refs: channel in c.channels and bool(refs),
            )
        )
    if action in ("propose_appointment", "confirm_appointment"):
        writing = action == "confirm_appointment"
        extra = ("fingerprint", "token") if writing else ()
        _fields(args, ("event", "message_id", "title", *extra), ("replace_id",))
        view = engine.snapshot(Horizon(now, now))
        check(view.head == expected, "stale_snapshot")
        candidate = appointment.propose(
            view, event=args["event"], message_id=args["message_id"]
        )
        engine.validate(view)
        if candidate is None:
            check(not writing, "proposal")
            return {"status": "unknown"}
        title = args["title"]
        prior = args.get("replace_id")
        fingerprint = digest([asdict(candidate), title, prior])
        if not writing:
            return {
                "status": "candidate",
                "title": title,
                "replace_id": prior,
                "phrase": candidate.phrase,
                "due": candidate.due.isoformat(),
                "message_id": candidate.message_id,
                "fingerprint": fingerprint,
            }
        check(args["fingerprint"] == fingerprint, "proposal")
        return asdict(
            appointment.confirm(
                engine,
                candidate,
                title=title,
                token=args["token"],
                now=now,
                replace_id=prior,
            )
        )
    if action in episodes.ACTIONS:
        return episodes.run(engine, action, args, expected=expected, now=now)
    if action in working.ACTIONS:
        return working.run(engine, action, args, expected=expected, now=now)
    if action in planner.ACTIONS:
        return planner.run(engine, action, args, expected=expected, now=now)
    if action in checklist.ACTIONS:
        return checklist.run(engine, action, args, expected=expected, now=now)
    if action in ("catalog_edit", "notebook_edit"):
        _fields(args, ("input", "token"))
        owner = catalog_actions if action == "catalog_edit" else notebook_actions
        return owner.edit(
            engine, token=args["token"], data=args["input"], expected=expected, now=now
        )
    if action in contact_actions.READ or action in contact_actions.WRITE:
        return contact_actions.run(engine, action, args, expected=expected, now=now)
    if action in ("set_attention", "clear_attention"):
        if action == "set_attention":
            _fields(
                args,
                ("target", "preference", "deviation", "days", "token"),
                ("previous",),
            )
            return asdict(attention.record(engine, expected=expected, now=now, **args))
        _fields(args, ("id", "token"))
        return asdict(attention.clear(engine, expected=expected, now=now, **args))
    if action == "pin_skill":
        _fields(args, ("package", "mode", "fingerprint", "token", "previous"))
        recipe = assets.unpack(args.pop("package"))
        return asdict(assets.pin(engine, recipe, expected=expected, now=now, **args))
    if action == "confirm_change":
        _fields(
            args,
            ("event", "message", "target", "fingerprint", "token"),
            ("title", "body", "due"),
        )
        if args.get("due") is not None:
            args["due"] = parse_time(args["due"])
        return asdict(changes.confirm(engine, expected=expected, now=now, **args))
    if action in ("preview_entry", "publish_entry"):
        extra = ("token", "fingerprint") if action == "publish_entry" else ()
        _fields(
            args, ("event", "title", "body", "paths", *extra), ("previous", "max_bytes")
        )
        options = {k: args.pop(k) for k in extra}
        args["paths"] = tuple(sequence(p) for p in sequence(args["paths"]))
        draft = knowledge.Draft(**args)
        if action == "publish_entry":
            return asdict(
                knowledge.publish(engine, draft, expected=expected, now=now, **options)
            )
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    if action == "notebook":
        _fields(
            args,
            (),
            (
                "session",
                "target",
                "phrase",
                "category",
                "state",
                "offset",
                "start",
                "limit",
            ),
        )
        result = Notebook(view).browse(**args)
    elif action == "resume_session":
        _fields(
            args, ("session",), ("include_retold", "selected", "limit", "max_bytes")
        )
        result = resume(Notebook(view), **args)
    elif action == "suggest":
        _fields(args, ("event", "message"), ("focus", "limit"))
        result = asdict(changes.suggest(view, **args))
    elif action == "followups":
        _fields(args)
        result = _followups(view)
    elif action == "attention":
        _fields(args)
        result = {"signals": [asdict(s) for s in attention.active(view)]}
    elif action == "compare_attention":
        _fields(args, ("phrase",), ("limit", "max_bytes"))
        result = attention.compare(engine, view, **args)
    elif action == "catalog":
        _fields(args)
        result = {"assets": [asdict(row) for row in assets.catalog(view)]}
    elif action in ("extract_skill", "review_transfer", "reevaluate_skill"):
        report = None
        if action == "extract_skill":
            _fields(args, ("name", "version", "steps", "boundary"))
            args["steps"] = sequence(args["steps"])
            recipe = assets.extract(view, **args)
            mode = "local"
        elif action == "review_transfer":
            _fields(args, ("package",))
            recipe = assets.unpack(args["package"])
            mode = "transfer"
        else:
            _fields(args, ("id",))
            selected = assets.edition(view, args["id"])
            check(selected.status == "recheck", "recheck")
            recipe, mode, report = selected.recipe, selected.mode, selected.audit
        if report is None:
            report = assets.audit(view, recipe, mode=mode)
        placement = assets.placement(view, recipe, report, mode=mode)
        result = {
            "package": recipe.pack(),
            "mode": mode,
            "audit": asdict(report),
            "placement": asdict(placement) if placement else None,
        }
    elif action == "export_skill":
        _fields(args, ("id",))
        result = {"package": assets.active(view, args["id"]).recipe.pack()}
    elif action == "use_skill":
        _fields(args, ("id", "version", "values"))
        result = assets.inspect(view, **args)
    elif action == "page":
        _fields(args, ("event",))
        result = {"entries": [asdict(row) for row in knowledge.page(view, **args)]}
    elif action == "preview_entry":
        result = asdict(knowledge.preview(view, draft))
    elif action == "collect":
        _fields(
            args,
            ("event", "targets", "level"),
            (
                "max_bytes",
                "max_items",
                "max_states",
                "max_tokens",
                "optional",
                "packing",
            ),
        )
        args["targets"] = sequence(args["targets"])
        args["optional"] = sequence(args.get("optional", []))
        result = asdict(levels.collect(view, levels.Request(**args)))
    elif action == "trace":
        _fields(
            args,
            ("event",),
            ("targets", "conditions", "related", "max_steps", "max_depth", "max_hits"),
        )
        for name in ("targets", "related"):
            if name in args:
                args[name] = sequence(args[name])
        conditions = sequence(args.get("conditions", []))
        check(
            len(conditions) <= 16 and all(type(c) is dict for c in conditions),
            "condition",
        )
        args["conditions"] = tuple(
            inquiry.Condition(**_fields(c, ("term",), ("part", "kind", "origin")))
            for c in conditions
        )
        result = asdict(inquiry.trace(view, inquiry.Request(**args)))
    else:
        raise Rejected("action")
    engine.validate(view)
    return result
