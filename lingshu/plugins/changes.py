"""Conservative Chinese cues for *review*. Only a separate owner action can write."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key, text
from .search import clean, tokens

# Abstain on questions, hypotheticals, negations and reports of someone else's words.
# A missed suggestion can still be entered through the ordinary manual editor.
_TENTATIVE = re.compile(
    r"""[?？“”‘’「」『』"']|吗|是否|要不要|怎么办|能否|为什么|好不好|可不可以|"""
    r"如果|假如|假设|要是|比如|举例|以为|一旦|打算|考虑|听说|据说|转述|引用|"
    r"可能|也许|或许|似乎|尚未|暂缓|建议|准备|希望|好像|不确定|还没|"
    r"谁说|误以为|开玩笑|(?:他|她|对方|朋友|有人)说|(?:吧|呢)[。!！\s]*$"
)
_NEGATED = re.compile(
    r"(?:不|未|没|别|勿|无须|禁止|取消|拒绝|否认|无需|并非|不能|不用|不要|没有|从未|并未|并没)"
    r"[^，。；,;!\n]{0,9}(?:改|延|提前|推迟|纠正|更正|弄错|写错|记错|说错|撤|取消|作废|收回|反证|反例|相反|不符|矛盾|推翻)"
)
_CUES = (
    (
        "withdraw",
        re.compile(
            r"撤回|撤销|作废|收回(?:前|原|这|那|上|刚|之|先)|取消(?:了|原|这|那|上|刚|之|先|安排|预约|约定|活动|会议)"
        ),
    ),
    (
        "challenge",
        re.compile(
            r"反证|反例|相矛盾|与[^，。；]{1,24}(?:不符|相反|矛盾)|无法复现|复测未通过|不支持原结论|推翻原结论"
        ),
    ),
    (
        "correct",
        re.compile(
            r"更正|纠正|勘误|(?:写|记|弄|说|填|录|报|标|算)错了?|有误|口误|不是[^，。；]{1,30}[，, ]*而是"
        ),
    ),
    (
        "reschedule",
        re.compile(
            r"改期|延期|延后|推迟|提前(?:到|至|了)|顺延|改在|改到|改至|挪到|移至|调整到"
        ),
    ),
    ("update", re.compile(r"改为|改成|换成|调整为|变更为|从现在起|今后改|以后改")),
)
_TIME = re.compile(
    r"周[一二三四五六日天末]|星期|礼拜|[今明后]天|[今明]晚|下[月周]|[上中下]午|晚上|凌晨|[0-9零一二三四五六七八九十两]+(?:[点时年月日号分]|:[0-9])|[0-9]{1,4}[-/][0-9]+"
)
_EDITABLE = frozenset(
    (
        "claim",
        "method",
        "goal",
        "message",
        "event",
        "promise",
        "profile",
        "preference",
        "agreement",
    )
)


@dataclass(frozen=True)
class Suggestion:
    relation: str
    target: str
    cue: str
    affected: tuple[str, ...]
    fingerprint: str


@dataclass(frozen=True)
class Review:
    status: str
    candidates: tuple[Suggestion, ...] = ()
    omitted: int = 0


def _classify(s):
    if _TENTATIVE.search(s) or _NEGATED.search(s):
        return "uncertain", ""
    hits = {kind: m.group() for kind, pattern in _CUES if (m := pattern.search(s))}
    if not hits:
        return "no_cue", ""
    if "correct" in hits and "update" in hits:
        del hits["update"]
    if len(hits) != 1:
        return "mixed", ""
    kind, cue = next(iter(hits.items()))
    if kind == "update" and _TIME.search(s):
        kind = "reschedule"
    if (
        kind == "reschedule"
        and cue in ("改在", "改到", "改至", "挪到", "移至", "调整到")
        and not _TIME.search(s)
    ):
        kind = "update"
    return kind, cue


def _priority(note, phrase):
    # Similarity orders possible targets. It never resolves ambiguity on its own.
    words = tokens(clean(note.title + " " + note.body))
    query = tokens(phrase)
    title = clean(note.title)
    return (
        title in phrase,
        len(query & words) / max(1, len(query)),
        note.occurred,
        note.id,
    )


def suggest(view, event, message, *, focus=None, limit=8):
    """Inspect the active exact event only. No lookups in withdrawn/archived history."""
    check(text(event, 96) and text(message, 4000), "message")
    check(focus is None or key(focus), "target")
    check(type(limit) is int and 1 <= limit <= 32, "budget")
    phrase = clean(message)
    kind, cue = _classify(phrase)
    if not cue:
        return Review(kind)
    items = [
        n
        for n in view.live.values()
        if n.event == event
        and (focus is None or focus == n.id)
        and not view.editions[n.id].archived
        and n.kind in _EDITABLE
        and n.origin in ("stated", "observed")
        and n.complete
        and not n.against
        and (kind in ("withdraw", "challenge") or n.root)
    ]
    if not items:
        return Review("no_target")
    if kind == "challenge" and not any(
        pair in view.enabled for pair in (("diary", "event"), ("library", "claim"))
    ):
        return Review("unavailable")
    items.sort(key=lambda n: _priority(n, phrase), reverse=True)
    choices = []
    for n in items[:limit]:
        loss = view.lost(frozenset((n.id,))) - {n.id}
        affected = tuple(sorted(loss))
        stamp = digest(
            [
                asdict(view.scope),
                view.head,
                sorted(view.enabled),
                event,
                message,
                n.id,
                kind,
                affected,
            ]
        )
        choices.append(Suggestion(kind, n.id, cue, affected, stamp))
    return Review(
        "choose" if len(items) > 1 else "proposed",
        tuple(choices),
        len(items) - len(choices),
    )


def confirm(
    engine,
    *,
    expected,
    token,
    now,
    event,
    message,
    target,
    fingerprint,
    title=None,
    body=None,
    due=None,
):
    """Recompute on the current owner view. An explicit, complete restatement is required.

    The caller supplies no operation, origin, source lineage, paths or permissions.
    For an uncertain write, use the ledger receipt by token before proposing again.
    """
    check(key(target) and key(token), "target")
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    choices = suggest(view, event, message, focus=target).candidates
    check(len(choices) == 1 and choices[0].fingerprint == fingerprint, "selection")
    relation = choices[0].relation
    old = view.live[target]
    if relation == "withdraw":
        check(title is None and body is None and due is None, "restatement")
        change = Change("withdraw", target, utterance=message)
    else:
        check(text(title, 96) and text(body, 16000), "restatement")
        id = "review-" + digest([token, fingerprint])[:32]
        if relation == "challenge":
            check(due is None, "due")
            part, kind = (
                ("diary", "event")
                if ("diary", "event") in view.enabled
                else ("library", "claim")
            )
            n = Note(id, part, kind, title, body, event, now, id, against=(old.id,))
            change = Change("add", note=n, utterance=message)
        else:
            check(due is None or old.kind == "promise", "due")
            check(old.due is None or due is not None, "due")
            op = "correct" if relation == "correct" else "change"
            when = old.occurred if op == "correct" else now
            # Keep the old expiry and obligations. Old observations, costs, emotions
            # and tags (which can contain obsolete values) are not new evidence.
            n = Note(
                id,
                old.part,
                old.kind,
                title,
                body,
                event,
                when,
                id,
                role=old.role,
                until=old.until,
                due=due,
            )
            change = Change(op, old.id, n, message)
    return engine.submit((change,), expected=expected, token=token, known=now)
