"""A narrow Chinese preference grammar. A lexical neighbour is not a witness.

The optional local reader only recognises a named drink and a sugar choice.
Other domains retain the existing ranker. Unknown constructions in this
domain remain available as owner-only candidates, never a guessed polarity.
"""

from __future__ import annotations

import re
from dataclasses import replace

from ..kernel.parts import Match
from .search import clean, names_of

# A general statement covers a particular variety. The converse, or a
# substitution between siblings, needs its own evidence.
_FAMILY = {
    "美式": "咖啡",
    "拿铁": "咖啡",
    "卡布奇诺": "咖啡",
    "摩卡": "咖啡",
    "红茶": "茶",
    "绿茶": "茶",
    "乌龙茶": "茶",
}
_DRINK = re.compile(
    r"(?:美式|拿铁|卡布奇诺|摩卡)(?:咖啡)?|咖啡|可乐|奶茶|红茶|绿茶|乌龙茶|茶"
)
_SUGAR = re.compile(
    r"(?P<without>(?:不要|不想|别|不|免|不需要|无需)(?:再)?(?:加|放|用)?(?:方|白|白砂)?糖|[无零0]糖)"
    r"|(?P<with>(?:加|放|要|有)(?:方|白|白砂)?糖)"
)
# Consume a small, explicit set of neutral words only. Leftover negations,
# alternatives, new objects or questions make the binding uncertain.
_NEUTRAL = re.compile(
    r"平时|今天|长期|默认|这次|一般|通常|每次|喜欢|习惯|偏好|一杯|选择|想喝|[我喝点请要的都里只来]"
)
_BOUNDARY = re.compile(r"[,;。；!！\n]")
_EXCEPTION = re.compile(r"除外|除了|除非|但是|例外|改成|改为|不过|如果")


def _objects(s):
    return tuple(name.removesuffix("咖啡") or "咖啡" for name in _DRINK.findall(s))


def _read(s, fallback=None):
    objects = _objects(s)
    matches = list(_SUGAR.finditer(s))
    if len(objects) > 1 or len(matches) != 1 or "要不要" in s:
        return None
    rest = _NEUTRAL.sub("", _SUGAR.sub("", _DRINK.sub("", s)))
    if rest:
        return None
    return (objects[0] if objects else fallback, matches[0].lastgroup)


def _corresponds(obj, wanted):
    return obj == wanted or obj == _FAMILY.get(wanted) and obj is not None


def _supports(doc, wanted, polarity):
    body = clean(doc.body.replace("\n", "。").replace("\r", "。")).replace(" ", "")
    if _EXCEPTION.search(body) or "?" in body:
        return False
    # Subject labels may identify a short answer ("今天加糖"), but cannot
    # transfer a statement about another object into the selected subject.
    fallback = doc.subject
    if fallback:
        labels = _objects(clean(fallback))
        if len(labels) != 1 or not _corresponds(labels[0], wanted):
            return False
        fallback = labels[0]
    if not fallback and not _objects(body):
        labels = {d for s in names_of(doc) for d in _objects(clean(s))}
        if len(labels) == 1:
            fallback = next(iter(labels))
    choices = set()
    for clause in _BOUNDARY.split(body):
        if "糖" not in clause:
            continue
        pair = _read(clause, fallback)
        if not pair or pair[0] is None:
            return False
        obj, value = pair
        if _corresponds(obj, wanted):
            choices.add(value)
    return choices == {polarity}


def assess(phrase, docs, proposed, *, expand):
    """功能名：把不符合明确饮食偏好的匹配降为候选。
    适用条件：查询同时出现糖和可识别饮食对象，已有一组匹配提议。
    子功能：核对对象和偏好方向，不符时标为候选，只有允许扩展时才补入受支持的匹配。
    不适用条件：普通查询保留原排序，不借此判断无关的偏好、情绪或授权。
    """
    q = clean(phrase).replace(" ", "")
    if "糖" not in q or not _objects(q):
        return proposed
    request = _read(q)
    ranked = {m.id: m for m in proposed}
    for doc in docs:
        if request and _supports(doc, *request):
            if expand:
                ranked.setdefault(doc.id, Match(doc.id, 1))
        elif doc.id in ranked:
            ranked[doc.id] = replace(ranked[doc.id], candidate_only=True)
    return tuple(ranked.values())
