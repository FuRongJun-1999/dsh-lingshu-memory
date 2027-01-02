"""A local Chinese text ranker. Frequencies come from the eligible shelf only."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from datetime import date
from math import inf, log1p, nextafter

from ..kernel.parts import Document, Match
from .matching import clean, lexical, names_of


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


_WORD = re.compile("[a-z0-9]+")
_SESSION = re.compile(r"第[一二三四五六七八九1-9]场")
_NUMBERED = re.compile(r"[\d零一二三四五六七八九十两百千]场")
_ALTERNATE = str.maketrans("一二三四五六七八九123456789", "123456789一二三四五六七八九")
_EXCLUDED = re.compile(
    r"不|非|除|别|勿|莫|以外|之外|其他场|其它场|跳过|忽略|略过|无效|失效|"
    r"取消|作废|撤销|撤消|撤回|停办|暂停|延期|改期|场[馆地景所]"
)
_CLAUSE = re.compile(r"[,。.!?;，！？；\n]")
_SERIAL = re.compile(r" ([a-z]+)[0-9]{4,}$")
_REQUEST = re.compile(r"(?:请|帮我|麻烦)?(?:问|查|查一下|查询|找|找一下|看看|我要参加|参加)?")
_DETAIL = re.compile(
    r"(?:的)?(?:(?:集合|碰头|报到|签到|比赛)?(?:点|地点|时间|安排|入口|地址|详情|签到码)|"
    r"(?:在|到|去)?哪(?:里|儿|个\w{1,4})?(?:集合|碰头|报到|签到)?)?[?。]?"
)


def _activity_tags(tags: tuple[str, ...]) -> tuple[str, ...]:
    """功能名：比较场次的活动标签。适用条件：已按权限筛选的原件。
    子功能：资料标注日期属于出处，日期不同或只有一方标注都不改变活动。
    不适用条件：不剔除无效日期、取消提示或其他业务标签。
    """
    values = []
    for tag in tags:
        if tag.startswith("资料标注日期 "):
            value = tag.removeprefix("资料标注日期 ")
            try:
                if len(value) == 10 and date.fromisoformat(value).isoformat() == value:
                    continue
            except ValueError:
                pass
        values.append(clean(tag))
    return tuple(sorted(values))


def _session_context(
    doc: Document,
) -> tuple[bool, str, str, str, str, tuple[str, ...], str, str] | None:
    """功能名：提取可比较的场次分句。
    适用条件：题名与正文合计只有一个序数和一个带数字的场次。
    子功能：保留场次两侧的完整文字及事项、标签、对象。正文场次另比对题名，仅忽略末尾独立长编号的数字。
    不适用条件：跳过单侧线索、常见否定、并列、复合数字和场馆等词，事项、标签、对象含排除词同样跳过。
    """
    if doc.title.count("第") + doc.body.count("第") != 1:
        return None
    title = "第" in doc.title
    field = doc.title if title else doc.body
    extra = (doc.event, *doc.tags, doc.subject or "")
    if (_EXCLUDED.search(doc.title) or _EXCLUDED.search(doc.body)
            or any(_EXCLUDED.search(value) for value in extra)
            or len(_NUMBERED.findall(doc.title)) + len(_NUMBERED.findall(doc.body)) != 1):
        return None
    clause = clean(next(s for s in _CLAUSE.split(field) if "第" in s))
    found = _SESSION.search(clause)
    if not found:
        return None
    left, right = clause[:found.start()].strip(), clause[found.end():].strip()
    if min(len(left), len(right)) < 2:
        return None
    name = "" if title else _SERIAL.sub(r" \1#", clean(doc.title))
    # 场次放在末位，前面的字段共同识别活动。
    return (title, name, left, right, clean(doc.event),
            _activity_tags(doc.tags), clean(doc.subject or ""), found.group())


def _session_bonus(
    phrase: str, docs: Iterable[Document], matches: tuple[Match, ...]
) -> tuple[Match, ...]:
    """功能名：在同一活动的多个场次中优先匹配另一种数字写法。
    适用条件：单一场次一至九，原首位候选指向同一活动的其他场次。
    子功能：核对同字段、题名、场次两侧完整线索及事项、标签、对象，最多补一分，保留候选标志。
    不适用条件：不扩大候选，不推断别名，不处理精确题名、歧义或常见排除说法；事项、标签、对象不一致不补分。
    """
    phrase = clean(phrase)
    session = _SESSION.search(phrase)
    if (not session or phrase.count("第") != 1 or len(_NUMBERED.findall(phrase)) != 1
            or _EXCLUDED.search(phrase) or re.search(r"\d", _SESSION.sub("", phrase))):
        return matches
    best = max(m.score for m in matches)
    if best >= 1000000:
        return matches
    alternate = session.group().translate(_ALTERNATE)
    leaders = {m.id for m in matches if m.score == best}
    eligible = {m.id for m in matches if m.score + 1 >= best}
    contexts = {d.id: _session_context(d) for d in docs if d.id in eligible}
    activity = None
    for key in leaders:
        part = contexts.get(key)
        if not part or part[-1] == session.group():
            return matches
        if activity is not None and part[:-1] != activity:
            return matches
        activity = part[:-1]
    if not activity:
        return matches
    _, _, left, right = activity[:4]
    before = phrase[:session.start()].rstrip(" ,")
    after = phrase[session.end():].lstrip()
    # “柳台第二场航模赛”或“柳台的航模赛，第二场”。只命中一侧时不推断另一侧。
    if after.startswith(right) and before.endswith(left):
        request, detail = before[:-len(left)], after[len(right):]
    elif before.endswith(left + right):
        request, detail = before[:-len(left + right)], after
    elif before.endswith(left + "的" + right):
        request, detail = before[:-len(left + "的" + right)], after
    else:
        return matches
    if not (_REQUEST.fullmatch(request.strip()) and _DETAIL.fullmatch(detail.strip())):
        return matches
    target = (*activity, alternate)
    if all(contexts[key] == target for key in leaders):
        return matches
    return tuple(
        Match(m.id, min(m.score + 1, nextafter(best, inf)), m.candidate_only)
        if contexts.get(m.id) == target else m for m in matches
    )


def word_anchored(phrase, docs, at):
    """功能名：补充中文场次与英文整词匹配。适用条件：单人格关联查询已按范围和材料类型分组。
    子功能：保留原有候选，单场次核对另一写法，英文多词按本组词频与篇幅补分。
    不适用条件：不跨组统计，不从语料外补词，不改变连续匹配和宽泛匹配。
    """
    matches = anchored(phrase, docs, at)
    if matches and "第" in phrase and "场" in phrase:
        return _session_bonus(phrase, docs, matches)
    if not phrase.isascii() or not matches:
        return matches
    words = set(_WORD.findall(phrase.lower()))
    if len(words) < 2:
        return matches
    eligible = {m.id for m in matches}
    rows, counts = {}, Counter()
    for doc in docs:
        if doc.id not in eligible:
            continue
        tokens = _WORD.findall(doc.body.lower())
        for name in names_of(doc):
            tokens.extend(_WORD.findall(name.lower()) * 2)
        subset = Counter(word for word in tokens if word in words)
        counts.update(subset.keys())
        rows[doc.id] = len(tokens), subset
    mean = sum(length for length, _ in rows.values()) / len(rows) or 1
    weights = {w: log1p((len(rows) - n + 0.5) / (n + 0.5)) for w, n in counts.items()}
    scored = []
    for match in matches:
        length, tf = rows[match.id]
        norm = 0.4 + 0.6 * length / mean
        bonus = sum(weights[w] * 2.2 * freq / (freq + 1.2 * norm) for w, freq in tf.items())
        scored.append(Match(match.id, match.score + bonus, match.candidate_only))
    return tuple(scored)
