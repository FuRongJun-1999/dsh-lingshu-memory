"""Owner requests shared by the CLI and local studio. Only explicit decisions write."""

from __future__ import annotations

from dataclasses import asdict

from .kernel import Horizon, Rejected
from .kernel.ledger import sequence
from .kernel.model import check, parse_time
from .plugins import changes, inquiry, levels


def _fields(data, required=(), optional=()):
    check(set(required) <= data.keys() <= set(required) | set(optional), "fields")
    return data


def run(engine, request, *, expected, now):
    """Use the host's current scope and clock. No history, implicit writes or outside actions."""
    check(type(request) is dict and type(request.get("action")) is str, "request")
    args = dict(request)
    action = args.pop("action")
    if action == "confirm_change":
        _fields(
            args,
            ("event", "message", "target", "fingerprint", "token"),
            ("title", "body", "due"),
        )
        if args.get("due") is not None:
            args["due"] = parse_time(args["due"])
        return asdict(changes.confirm(engine, expected=expected, now=now, **args))
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    if action == "suggest":
        _fields(args, ("event", "message"), ("focus", "limit"))
        result = asdict(changes.suggest(view, **args))
    elif action == "collect":
        _fields(
            args,
            ("event", "targets", "level"),
            ("max_bytes", "max_items", "max_states", "max_tokens", "optional"),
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
