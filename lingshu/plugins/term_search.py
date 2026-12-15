"""A local Chinese text ranker. Frequencies come from the eligible shelf only."""

from __future__ import annotations

from collections import Counter
from math import log1p

from ..kernel.parts import Match
from .search import clean


def terms(s):
    # Keep phrase positions within the same run. Do not bridge a field boundary.
    stream = clean(s)
    out = Counter()
    previous = ""
    for c in stream:
        if not c.isalnum():
            previous = ""
            continue
        out[c] += 1
        if previous:
            out[previous + c] += 1
        previous = c
    return out


def distinctive(phrase, docs, at):
    """An experimental, interchangeable ranker. Exact phrases and rarer pairs matter most."""
    q = clean(phrase)
    wanted = terms(phrase)
    if not wanted:
        from .search import lexical

        return lexical(phrase, docs, at)
    rows = []
    seen = Counter()
    for doc in docs:
        counts = terms(doc.body)
        for value in (doc.title, doc.event, *doc.tags):
            extra = terms(value)
            counts.update(extra)
            counts.update(extra)
        tf = {t: counts[t] for t in wanted if t in counts}
        seen.update(tf.keys())
        rows.append((doc, tf, counts.total()))
    mean = sum(size for _, _, size in rows) / max(1, len(rows)) or 1.0
    weights = {
        t: (1 if len(t) == 2 else 0.2) * log1p((len(rows) - n + 0.5) / (n + 0.5))
        for t, n in seen.items()
    }
    scored = []
    for doc, tf, size in rows:
        if not tf:
            continue
        norm = 0.4 + 0.6 * size / mean
        strength = sum(
            weights[t] * 2.2 * freq / (freq + 1.2 * norm) for t, freq in tf.items()
        )
        # A direct title lookup is independent of corpus frequency. Keep the
        # arbitrary ranking units out of any importance or confidence display.
        if q == clean(doc.title):
            strength = 1000000
        elif q in tuple(clean(x) for x in (doc.event, *doc.tags)):
            strength += 8
        elif any(q in clean(x) for x in (doc.title, doc.event, *doc.tags, doc.body)):
            strength += 4
        scored.append(Match(doc.id, strength))
    return tuple(scored)


def literal(phrase, docs, at):
    """Only contiguous text after case, whitespace and width normalization."""
    q = clean(phrase)
    from .search import lexical

    eligible = tuple(
        d
        for d in docs
        if any(q in clean(t) for t in (d.title, d.event, *d.tags, d.body))
    )
    return lexical(q, eligible, at)


def anchored(phrase, docs, at):
    """Related material needs at least one consecutive pair or an exact short match."""
    q = clean(phrase)
    pairs = {t for t in terms(q) if len(t) == 2}
    if not pairs:
        return literal(phrase, docs, at)
    eligible = tuple(
        d
        for d in docs
        if any(
            t in field
            for field in map(clean, (d.title, d.event, *d.tags, d.body))
            for t in pairs
        )
    )
    return distinctive(q, eligible, at)
