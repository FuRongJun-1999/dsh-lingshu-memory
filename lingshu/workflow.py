"""Owner requests shared by the CLI and local studio. Only explicit decisions write."""

from __future__ import annotations

from dataclasses import asdict

from .kernel import Horizon, Rejected
from .kernel.model import check, parse_time
from .plugins import changes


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
    else:
        raise Rejected("action")
    engine.validate(view)
    return result
