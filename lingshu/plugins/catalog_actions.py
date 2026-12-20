"""The owner's filing and reusable search commands. No browser or disk storage."""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import Change, Horizon, Ledger, Query, View
from ..kernel.ledger import canonical, sequence
from ..kernel.model import check, key, keys
from .catalog import checked
from .catalog_records import (
    Files,
    Filing,
    annotation,
    check_headings,
    decode,
    file_change,
)
from .contact_records import short
from .matching import clean
from .search import MATCH_MODES


def _recipe(raw):
    check(
        type(raw) is dict
        and set(raw) == {"filters", "phrase", "mode", "order", "history"}
        and raw["mode"] in MATCH_MODES
        and raw["order"] in ("all", "verified", "attention"),
        "filters",
    )
    query = Query(raw["phrase"], inspect=raw["order"] == "all", history=raw["history"])
    filters = checked(raw["filters"])
    check(
        query.phrase
        or filters["include"]
        or filters["exclude"]
        or "since" in filters
        or "through" in filters,
        "empty_search",
    )
    result = {**raw, "filters": filters}
    check(len(canonical(result)) <= 14000, "filters")
    return result


def saved(view):
    """Explicitly saved words belong to the owner. Don't revive disabled scopes."""
    current = {p for p, _ in view.enabled}
    result = []
    for row in view.controls:
        n = row.note
        if (
            (n.part, n.kind) != ("library", "saved_search")
            or row.archived
            or row.state != "live"
        ):
            continue
        data = decode(view.scope, row)
        check(type(data) is dict and set(data) == {"parts", "recipe"}, "filters")
        parts = sequence(data["parts"])
        check(keys(parts) and "library" in parts and short(n.title, 48), "filters")
        if set(parts) == current:
            result.append({"id": n.id, "name": n.title, **_recipe(data["recipe"])})
    return result


def _edit(view, token, data, log):
    check(type(data) is dict and "action" in data, "request")
    action = data["action"]
    if action == "refile":
        check(set(data) == {"action", "id", "filing"}, "request")
        k = data["id"]
        check(
            key(k) and k in view.live and not view.editions[k].archived,
            "missing_target",
        )
        files = Files(view, only=k)
        entry = Filing.from_data(data["filing"])
        check_headings(log, entry)
        check(entry != files.items.get(k, Filing()), "filing_unchanged")
        return file_change(
            view.scope, token, view.live[k], entry, prior=files.previous.get(k)
        )
    check(("library", "saved_search") in view.enabled, "unavailable")
    if action == "forget":
        check(
            set(data) == {"action", "id"}
            and key(data["id"])
            and any(s["id"] == data["id"] for s in saved(view)),
            "missing_target",
        )
        return Change("withdraw", data["id"])
    check(
        action == "remember"
        and set(data) == {"action", "name", "recipe"}
        and short(data["name"], 48),
        "request",
    )
    name = data["name"]
    check(all(clean(s["name"]) != clean(name) for s in saved(view)), "search_name")
    recipe = _recipe(data["recipe"])
    parts = sorted({p for p, _ in view.enabled})
    return annotation(
        view.scope,
        token,
        "library",
        "saved_search",
        name,
        "saved_search",
        view.horizon.valid_at,
        {"parts": parts, "recipe": recipe},
    )


def edit(engine, *, token, data, now, expected):
    """Recreate the exact batch on retry. The ledger still compares every field."""
    log = engine._load()
    status = log.lookup(token)
    if status["status"] == "committed":
        i = status["revision"] - 1
        now = log.commits[i].known
        log = Ledger(log.scope, log.commits[:i])
    check(log.head == expected, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    change = _edit(view, token, data, log)
    return asdict(engine.submit((change,), expected=expected, token=token, known=now))
