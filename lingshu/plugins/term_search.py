"""A local Chinese text ranker. Frequencies come from the eligible shelf only."""

from __future__ import annotations

from collections import Counter
from math import log1p

from ..kernel.parts import Match
from .search import clean, names_of


def _count_field(value, counts, wanted=None, weight=1):
    """功能名：统计字段的完整长度和所需词频。
    适用条件：规范化后每个字母或数字计一项，相邻两个再计一项。
    子功能：保留全部词项的长度，只累计查询需要的词频。名称权重同时作用于两者。
    不适用条件：不跨标点或字段拼词。筛选词表须包含双字里的单字。
    """
    previous = ""
    size = 0
    for c in value:
        if not c.isalnum():
            previous = ""
            continue
        size += 2 if previous else 1
        if wanted is None or c in wanted:
            counts[c] = counts.get(c, 0) + weight
            if previous:
                pair = previous + c
                if wanted is None or pair in wanted:
                    counts[pair] = counts.get(pair, 0) + weight
        previous = c
    return size * weight


def terms(s):
    """功能名：生成完整查询词表。
    适用条件：字面与相邻双字检索。
    子功能：保留首次出现顺序和重叠双字的次数。
    不适用条件：不做分词或跨字段推断。
    """
    out = Counter()
    _count_field(clean(s), out)
    return out


def distinctive(phrase, docs, at):
    """功能名：按词频排列可读文档。
    适用条件：宽泛匹配允许单字命中。
    子功能：计算全文归一化分值，保留精确名称优先级。
    不适用条件：不筛掉只含单字线索的文档。
    """
    return _rank(phrase, docs, at)


def _rank(phrase, docs, at, pairs=()):
    """功能名：在本次可用的文档内筛选和评分。
    适用条件：关联匹配要求至少一个相邻双字，宽泛匹配不传双字限制。
    子功能：每份原件只规范化一次，先筛选再按完整长度归一化，按查询词序累加。
    不适用条件：不跨权限或版本复用正文与词频，分值不代表可信度。
    """
    q = clean(phrase)
    wanted = terms(phrase)
    if not wanted:
        from .search import lexical

        return lexical(phrase, docs, at)
    rows = []
    seen = Counter()
    for doc in docs:
        names = [clean(value) for value in names_of(doc)]
        body = clean(doc.body)
        if pairs and not any(t in field for field in (*names, body) for t in pairs):
            continue

        counts = {}
        size = _count_field(body, counts, wanted)
        for value in names:
            if value:
                size += _count_field(value, counts, wanted, weight=2)
        tf = {t: counts[t] for t in wanted if t in counts}
        seen.update(tf.keys())
        exact = q == names[0]
        bonus = 0
        if q in names[1:]:
            bonus = 8
        elif q in body or any(q in value for value in names):
            bonus = 4
        rows.append((doc.id, tf, size, exact, bonus))

    mean = sum(row[2] for row in rows) / max(1, len(rows)) or 1.0
    weights = {
        t: (1 if len(t) == 2 else 0.2) * log1p((len(rows) - n + 0.5) / (n + 0.5))
        for t, n in seen.items()
    }
    scored = []
    for doc_id, tf, size, exact, bonus in rows:
        if not tf:
            continue
        norm = 0.4 + 0.6 * size / mean
        strength = sum(
            weights[t] * 2.2 * freq / (freq + 1.2 * norm) for t, freq in tf.items()
        )
        scored.append(Match(doc_id, 1000000 if exact else strength + bonus))
    return tuple(scored)


def literal(phrase, docs, at):
    """功能名：要求完整检索词连续出现。
    适用条件：当前选择连续匹配，候选已限定在允许范围。
    子功能：统一写法，在名称字段或正文内找连续文字，只给通过的文档评分。
    不适用条件：不拼合不同字段，不自动替换近义词。
    """
    q = clean(phrase)
    from .search import lexical

    eligible = tuple(
        d for d in docs if any(q in clean(t) for t in (*names_of(d), d.body))
    )
    return lexical(q, eligible, at)


def anchored(phrase, docs, at):
    """功能名：按相邻双字筛选关联原文。
    适用条件：已限定本次可见范围。
    子功能：仅在至少含一组双字的原件内计算统计量，短词沿用连续匹配。
    不适用条件：不同字段或标点两边的字不能凑成双字。
    """
    q = clean(phrase)
    pairs = {t for t in terms(q) if len(t) == 2}
    if not pairs:
        return literal(phrase, docs, at)
    return _rank(q, docs, at, pairs)
