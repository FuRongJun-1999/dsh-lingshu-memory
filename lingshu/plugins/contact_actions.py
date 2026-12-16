"""Strict owner requests shared by the studio and CLI. No automatic association."""

from __future__ import annotations

from dataclasses import asdict

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import sequence
from ..kernel.model import check, key, parse_time, text
from .biography import Biography, sources
from .contact_records import Item, Person, Relation, annotate, identifier
from .life_events import record_experience, save_experience
from .network import Network, category, source_ok

READ = {
    "person_life": (
        ("person",),
        (
            "group",
            "order",
            "since",
            "through",
            "topic",
            "matter",
            "offset",
            "limit",
            "locate",
            "include_inferences",
        ),
    ),
    "life_people": (("source",), ("offset", "limit")),
    "life_sources": ((), ("query", "matter", "offset", "limit")),
    "life_review": (("person",), ("offset", "limit")),
    "contact_directory": ((), ("query",)),
    "contact_sources": ((), ("person",)),
    "contact_review": (("person", "matter", "edition"), ()),
    "contact_references": (("source",), ("offset", "limit")),
    "contact_view": (("person", "matter"), ("include_relations",)),
    "contact_network": (
        ("matter", "start"),
        (
            "target",
            "direction",
            "max_nodes",
            "max_edges",
            "max_depth",
            "max_steps",
        ),
    ),
}
_required, _limits = READ["contact_network"]
READ["contact_scene"] = (_required, (*_limits, "selected"))
WRITE = {
    "save_experience": (("person", "source", "role", "topic"), ("previous",)),
    "record_experience": (
        ("title", "body", "matter", "occurred", "origin", "topic", "participants"),
        (),
    ),
    "save_person": (("name",), ("caption", "aliases", "previous")),
    "save_relation": (
        ("left", "right", "label", "matter", "symmetric", "evidence"),
        ("previous", "until", "observation"),
    ),
    "pin_contact": (("person", "source"), ("previous",)),
    "end_relation": (("edition",), ()),
    "remove_contact": (("edition",), ()),
}


def _fields(args, required, optional):
    check(set(required) <= args.keys() <= set(required) | set(optional), "fields")


def read(view, request, *, index=None):
    check(type(request) is dict, "request")
    args = dict(request)
    action = args.pop("action", None)
    check(type(action) is str and action in READ, "action")
    _fields(args, *READ[action])
    if action == "life_sources":
        return sources(view, **args)
    net = Network(view, index=index)
    if action == "person_life":
        return Biography(net).life(**args)
    if action == "life_people":
        return Biography(net).people(**args)
    if action == "life_review":
        return Biography(net).review(**args)
    if action == "contact_review":
        return net.inspect(**args)
    if action == "contact_references":
        return net.references(**args)
    if action == "contact_sources":
        return net.sources(**args)
    if action == "contact_directory":
        return net.directory(**args)
    if action == "contact_scene":
        return net.scene(**args)
    if action == "contact_network":
        return net.graph(**args)
    return net.detail(**args)


def _current(net, edition, kind=None):
    check(key(edition) and edition in net.editions, "stale_target")
    old, data, chain = net.editions[edition]
    check(kind is None or isinstance(data, kind), "stale_target")
    return old, data, chain


def _relation(
    net,
    token,
    *,
    left,
    right,
    label,
    matter,
    symmetric,
    evidence,
    previous=None,
    until=None,
    observation=None,
):
    view = net.view
    now = view.horizon.valid_at
    check(all(key(k) and k in net.people for k in (left, right)), "missing_target")
    prior = None
    if previous is not None:
        prior, before, _ = _current(net, previous, Relation)
        check(
            (before.left, before.right, before.matter) == (left, right, matter),
            "wrong_lineage",
        )
    refs = sequence(evidence)
    addition = ()
    if observation is not None:
        # One witnessed event and its pointer commit together or neither does.
        check(not refs and text(observation, 4000), "observation")
        check(("diary", "event") in view.enabled, "unavailable")
        id = identifier(view, token, "observation")
        refs = (id,)
        addition = (
            Change(
                "add",
                note=Note(
                    id,
                    "diary",
                    "event",
                    label,
                    observation,
                    matter,
                    now,
                    id,
                    origin="observed",
                ),
            ),
        )
    data = Relation(left, right, label, matter, symmetric, refs)
    check(
        addition or all(source_ok(view, k, matter) for k in refs), "missing_reference"
    )
    check(net.taken.get(data.identity) in (previous, None), "duplicate_relation")
    end = None if until is None else parse_time(until)
    return (annotate(view, token, data, previous=prior, until=end), *addition)


def _changes(net, action, args, token):
    view = net.view
    if action == "save_experience":
        return save_experience(net, token, **args)
    if action == "record_experience":
        return record_experience(net, token, **args)
    if action == "save_person":
        previous = args.get("previous")
        before = _current(net, previous, Person)[0] if previous is not None else None
        person = Person(
            args["name"], args.get("caption", ""), sequence(args.get("aliases", []))
        )
        return (annotate(view, token, person, previous=before),)
    if action == "save_relation":
        return _relation(net, token, **args)
    if action == "pin_contact":
        k, p = args["source"], args["person"]
        check(key(p) and p in net.people, "missing_target")
        check(key(k) and k in view.live, "missing_reference")
        matter = view.live[k].event
        check(category(view, k, matter) is not None, "missing_reference")
        check((p, k) not in net.pins, "duplicate_item")
        old = None
        if args.get("previous") is not None:
            old, before, _ = _current(net, args["previous"], Item)
            check((p, matter) == (before.person, before.matter), "wrong_lineage")
        return (annotate(view, token, Item(p, k, matter), previous=old),)
    if action == "end_relation":
        old, data, _ = _current(net, args["edition"], Relation)
        return (
            annotate(
                view,
                token,
                data,
                previous=old,
                correct=True,
                until=view.horizon.valid_at,
            ),
        )
    # Withdrawal suppresses all versions of this annotation, never the
    # underlying memory, another person, or an open commitment.
    edition = args["edition"]
    check(key(edition) and edition in net.removable, "stale_target")
    chain = net.removable[edition]
    return tuple(Change("withdraw", k) for k in chain)


def run(engine, action, args, *, expected, now):
    if action in READ:
        valid = parse_time(args.pop("valid_at")) if "valid_at" in args else now
        known = parse_time(args.pop("known_by")) if "known_by" in args else now
        check(valid <= now and known <= now, "time")
        view = engine.snapshot(Horizon(valid, known))
        check(view.head == expected, "stale_snapshot")
        result = read(view, {"action": action, **args})
        engine.validate(view)
        return result
    token = args.pop("token", None)
    check(key(token), "stamp")
    _fields(args, *WRITE[action])
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    batch = _changes(Network(view), action, args, token)
    return asdict(engine.submit(batch, expected=expected, token=token, known=now))
