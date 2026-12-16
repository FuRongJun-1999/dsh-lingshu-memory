"""Portable lexical and optional host semantic search. No model downloads."""

from __future__ import annotations

from dataclasses import dataclass, replace
from unicodedata import normalize

from ..kernel.model import check
from ..kernel.parts import Match, Registry


def clean(s):
    return " ".join(normalize("NFKC", s).casefold().split())


def tokens(text):
    s = clean(text)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def names_of(doc):
    return (doc.title, doc.event, *doc.tags) + ((doc.subject,) if doc.subject else ())


def lexical(phrase, docs, at):
    """Match title, event and body, with explicit host aliases. No sentiment inference."""
    q = clean(phrase)
    qgrams = tokens(q)
    answers = []
    for doc in docs:
        names = tuple(clean(x) for x in names_of(doc))
        body = clean(doc.body)
        if not q:
            score = 1
        elif q in names:
            score = 6
        elif any(q in name for name in names):
            score = 5
        elif q in body:
            score = 4
        else:
            shared = qgrams & tokens(" ".join(names) + " " + body)
            if not shared or len(shared) * 5 < len(qgrams) * 2:
                continue
            score = 3 * len(shared) / len(qgrams)
        age = max(0, (at - doc.occurred).total_seconds() / 86400)
        if doc.role == "duty":
            score += 0.25
        elif doc.role != "personal":
            score += 0.1 * 2 ** (-age / 14)
        answers.append(Match(doc.id, score))
    return tuple(answers)


@dataclass(frozen=True)
class Shelf:
    part: str
    label: str
    kinds: tuple[str, ...]
    scorer: object = lexical
    api: int = 1
    kind_labels: tuple[tuple[str, str], ...] = ()
    review_rank: object = None

    def rank(self, phrase, candidates, at):
        return self.scorer(phrase, candidates, at)


MATCH_MODES = ("related", "exact", "broad")


def builtins(mode="related"):
    from .contacts import CONTACTS
    from .diary import DIARY
    from .library import LIBRARY
    from .preference import assess
    from .term_search import anchored, distinctive, literal

    check(mode in MATCH_MODES, "match_mode")
    ranker = {"exact": literal, "related": anchored, "broad": distinctive}[mode]

    def score(phrase, docs, at):
        return assess(phrase, docs, ranker(phrase, docs, at), expand=mode != "exact")

    return Registry(
        tuple(
            replace(reader, scorer=score, review_rank=score)
            for reader in (DIARY, LIBRARY, CONTACTS)
        )
    )


def hybrid(semantic, base=lexical):
    """Fuse only ids returned for this exact eligible pool. A bad provider fails the review."""

    def rank(phrase, docs, at):
        native = sorted(base(phrase, docs, at), key=lambda m: -m.score)
        dense = semantic(phrase, docs)
        ids = {d.id for d in docs}
        check(
            type(dense) is tuple
            and all(type(id) is str and id in ids for id in dense)
            and len(set(dense)) == len(dense),
            "semantic_ids",
        )
        weights = {m.id: 0.4 / (9 + i) for i, m in enumerate(native)}
        for i, k in enumerate(dense):
            weights[k] = weights.get(k, 0) + 0.6 / (9 + i)
        return tuple(Match(k, v) for k, v in weights.items())

    return rank
