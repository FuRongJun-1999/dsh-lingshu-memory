"""命令行与本机工作台共用的持有人操作，写入须由持有人明确决定。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict
from datetime import datetime

from .kernel import Engine, Horizon, Rejected, View
from .kernel.ledger import digest, sequence
from .kernel.model import check, parse_time


def _fields(data: dict, required: tuple = (), optional: tuple = ()) -> dict:
    """功能名：核对工作流请求的字段集合。
    适用条件：已知该动作需要的字段和允许省略的字段。
    子功能：同时检查必需项无遗漏且没有额外字段，返回原映射。
    不适用条件：不校验值的类型及动作权限。
    """
    check(set(required) <= data.keys() <= set(required) | set(optional), "fields")
    return data


def _owner_handler(action: str) -> Callable[..., dict] | None:
    """功能名：选择持有人可以直接交给插件的操作。
    适用条件：命令行或工作台已核对动作名是字符串。
    子功能：只加载明确列出的处理器，字段、读写类型及版本核对仍由对应插件负责。
    不适用条件：新增插件方法不会自动开放，不接受调用者提供的模块名或函数。
    """
    if action in ("save_event_link", "remove_event_link"):
        from .plugins.event_links import run as handle
    elif action in ("reconstruct_event", "confirm_event"):
        from .plugins.reconstruction import run as handle
    elif action in ("episodes", "read_episode", "retire_episode", "save_episode"):
        from .plugins.episodes import run as handle
    elif action in (
        "cancel_work",
        "dispatch_work",
        "pin_work",
        "read_order",
        "resume_work",
        "return_work",
        "review_work",
        "unpin_work",
        "work_tree",
    ):
        from .plugins.working import run as handle
    elif action in ("assess_plan", "clear_plan", "new_plan", "planner", "save_plan"):
        from .plugins.planner import run as handle
    elif action in (
        "checklists",
        "preview_checklist",
        "read_checklist",
        "retire_checklist",
        "save_checklist",
    ):
        from .plugins.checklist import run as handle
    elif action in (
        "contact_directory",
        "contact_network",
        "contact_references",
        "contact_review",
        "contact_scene",
        "contact_sources",
        "contact_view",
        "end_relation",
        "life_people",
        "life_review",
        "life_sources",
        "person_life",
        "pin_contact",
        "record_experience",
        "remove_contact",
        "save_experience",
        "save_person",
        "save_relation",
    ):
        from .plugins.contact_actions import run as handle
    else:
        return None
    return handle


def _preview_turn(engine: Engine, args: dict, expected: str, now: datetime) -> dict:
    """功能名：按当前交谈的线索预览候选。
    适用条件：本机持有人给出事项、消息、渠道以及预期账本版本。
    子功能：核对序列、时区和四项限额，按当前范围、启用部件和原件限制预览。
    不适用条件：不批准写入，不代替外部宿主的授权策略。
    """
    from .plugins import activation, planning_rules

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
        args["aliases"] = tuple(sequence(pair) for pair in sequence(args["aliases"]))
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


def _appointment(
    engine: Engine, action: str, args: dict, expected: str, now: datetime
) -> dict:
    """功能名：从一条原话提议或确认约定。
    适用条件：本机请求指明事项、消息、标题和预期账本版本。
    子功能：复核原件与版本，返回候选及确认指纹，明确确认时按指纹和令牌登记。
    不适用条件：没有候选时只允许预览返回未知，不接受过期或变更的提议。
    """
    from .plugins import appointment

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


def _skill(view: View, action: str, args: dict) -> dict:
    """功能名：从指定视图查阅或复核技能。
    适用条件：收到技能目录、提取、迁移复核、重验、导出或试用请求。
    子功能：核对各自参数，区分本地与迁移证据，复核后给出归档建议。
    不适用条件：不登记技能，不把导出包和试用清单当作凭据，交付前仍要核对版本。
    """
    from .plugins import assets

    if action == "catalog":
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
    else:
        raise Rejected("action")
    return result


def _read(engine: Engine, view: View, action: str, args: dict) -> dict:
    """功能名：分派共用快照上的只读请求。
    适用条件：持有人工作流已取得与请求版本相同的视图。
    子功能：按动作核对参数，加载笔记、查证、关注或技能部件，内置核验从日记版本取证。
    不适用条件：不接受未知动作，不直接交付，调用方还要复核快照。
    """
    if action == "notebook":
        from .plugins.notebook import Notebook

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
        from .plugins.notebook import Notebook
        from .plugins.resume import resume

        _fields(
            args, ("session",), ("include_retold", "selected", "limit", "max_bytes")
        )
        result = resume(Notebook(view), **args)
    elif action == "suggest":
        from .plugins import changes

        _fields(args, ("event", "message"), ("focus", "limit"))
        result = asdict(changes.suggest(view, **args))
    elif action == "followups":
        from .plugins import followups

        _fields(args)
        _, result = followups.collect(view)
    elif action == "attention":
        from .plugins import attention

        _fields(args)
        result = {"signals": [asdict(s) for s in attention.active(view)]}
    elif action == "compare_attention":
        from .plugins import attention

        _fields(args, ("phrase",), ("limit", "max_bytes"))
        result = attention.compare(engine, view, **args)
    elif action in (
        "catalog",
        "extract_skill",
        "review_transfer",
        "reevaluate_skill",
        "export_skill",
        "use_skill",
    ):
        return _skill(view, action, args)
    elif action == "run_skill":
        from .plugins import evidence_skill

        _fields(args, ("skill", "event", "request"))
        result = evidence_skill.from_diary(view, **args)
    elif action == "page":
        from .plugins import knowledge

        _fields(args, ("event",))
        result = {"entries": [asdict(row) for row in knowledge.page(view, **args)]}
    elif action == "collect":
        from .plugins import levels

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
        from .plugins import inquiry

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
    return result


def run(engine: Engine, request: dict, *, expected: str, now: datetime) -> dict:
    """功能名：让命令行和本机页面共用持有人工作流。
    适用条件：调用者已经指定引擎、时间及核对过的版本。
    子功能：按固定动作加载部件，区分预览和显式提交，共用视图的读取在交付前复核版本。
    不适用条件：不让模型提交，不把预览、查询或历史视图当作写入许可。
    """
    check(type(request) is dict and type(request.get("action")) is str, "request")
    args = dict(request)
    action = args.pop("action")
    handler = _owner_handler(action)
    if handler is not None:
        return handler(engine, action, args, expected=expected, now=now)
    if action == "event_tree":
        from .plugins import event_tree

        return event_tree.run(engine, args, expected=expected, now=now)
    if action == "preview_turn":
        return _preview_turn(engine, args, expected, now)
    if action in ("propose_appointment", "confirm_appointment"):
        return _appointment(engine, action, args, expected, now)
    if action in ("catalog_edit", "notebook_edit"):
        _fields(args, ("input", "token"))
        if action == "catalog_edit":
            from .plugins.catalog_actions import edit
        else:
            from .plugins.notebook_actions import edit
        return edit(
            engine, token=args["token"], data=args["input"], expected=expected, now=now
        )
    if action in ("set_attention", "clear_attention"):
        from .plugins import attention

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
        from .plugins import assets

        _fields(args, ("package", "mode", "fingerprint", "token", "previous"))
        recipe = assets.unpack(args.pop("package"))
        return asdict(assets.pin(engine, recipe, expected=expected, now=now, **args))
    if action == "confirm_change":
        from .plugins import changes

        _fields(
            args,
            ("event", "message", "target", "fingerprint", "token"),
            ("title", "body", "due"),
        )
        if args.get("due") is not None:
            args["due"] = parse_time(args["due"])
        return asdict(changes.confirm(engine, expected=expected, now=now, **args))
    if action in ("preview_entry", "publish_entry"):
        from .plugins import knowledge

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
    if action == "preview_entry":
        result = asdict(knowledge.preview(view, draft))
    else:
        result = _read(engine, view, action, args)
    engine.validate(view)
    return result
