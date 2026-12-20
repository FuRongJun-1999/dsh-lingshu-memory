"""Explicit diary attributions. Participation neither adds a social link nor changes a duty."""

from __future__ import annotations

from ..kernel import Change, Note
from ..kernel.ledger import digest, sequence
from ..kernel.model import check, key, parse_time, short, text
from .contact_records import KINDS, Experience, annotate, identifier
from .network import category

TOPICS = {
    "message": "对话",
    "event": "事件",
    "feedback": "反馈",
    "feeling": "感受",
    "trial": "试验",
    "promise": "承诺",
    "preference": "偏好",
    "profile": "个人资料",
    "agreement": "约定",
    "claim": "知识",
}


def life_kind(view, source):
    """Allow diary trials and feelings here without promoting them to link premises."""
    n = view.live.get(source)
    if n is None:
        return None
    if (
        n.part == "diary"
        and n.kind in ("trial", "feeling")
        and n.root
        and source in view.readable()
    ):
        return n.kind
    return category(view, source, n.event)


def require_life(view):
    check(all(("contacts", k) in view.enabled for k in KINDS), "unavailable")


def save_experience(net, token, *, person, source, role, topic, previous=None):
    view = net.view
    require_life(view)
    check(key(person) and person in net.people, "missing_target")
    check(
        key(source) and life_kind(view, source) not in (None, "inference"),
        "missing_reference",
    )
    data = Experience(person, source, view.live[source].event, role, topic)
    prior = None
    if previous is not None:
        check(key(previous) and previous in net.experiences, "stale_target")
        before = net.experiences[previous]
        check((before.person, before.matter) == (person, data.matter), "wrong_lineage")
        prior = net.editions[previous][0]
    check(
        not any(
            (v.person, v.source) == (person, source) and k != previous
            for k, v in net.experiences.items()
        ),
        "duplicate_experience",
    )
    return (annotate(view, token, data, previous=prior),)


def record_experience(
    net, token, *, title, body, matter, occurred, origin, topic, participants
):
    """Commit one original and every participant, or none. Never backdate knowledge."""
    view = net.view
    require_life(view)
    check(("diary", "event") in view.enabled, "unavailable")
    check(origin in ("observed", "stated"), "origin")
    check(short(title, 96) and text(body, 16000) and short(matter, 96), "content")
    when = parse_time(occurred)
    check(when <= view.horizon.valid_at, "future_observation")
    group = sequence(participants)
    check(1 <= len(group) <= 16, "participants")
    source = identifier(view, token, "episode")
    original = Note(
        source, "diary", "event", title, body, matter, when, source, origin=origin
    )
    changes = [Change("add", note=original)]
    seen = set()
    for who in group:
        check(type(who) is dict and set(who) == {"person", "role"}, "participants")
        person = who["person"]
        check(key(person) and person in net.people, "missing_target")
        check(person not in seen, "participants")
        seen.add(person)
        attribution = Experience(person, source, matter, who["role"], topic)
        changes.append(annotate(view, digest([token, person]), attribution))
    return tuple(changes)
