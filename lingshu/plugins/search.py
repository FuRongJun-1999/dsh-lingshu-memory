"""Portable lexical and optional host semantic search. No model downloads."""

from __future__ import annotations

from dataclasses import dataclass, replace
from unicodedata import normalize

from ..kernel.model import check
from ..kernel.parts import Match, Registry


def clean(s):
    """功能名：统一检索时的写法。
    适用条件：题名、正文或查询需要按同一标准比较。
    子功能：按 NFKC 规范化，折叠大小写，把连续空白整理成单个空格。
    不适用条件：不改变保存的原文，不推断同义词。
    """
    return " ".join(normalize("NFKC", s).casefold().split())


def tokens(text):
    """功能名：提取相邻双字片段。
    适用条件：检索词或候选文字需要做局部重合比较。
    子功能：先统一写法，再取相邻两字符集合，单个字符单独保留。
    不适用条件：不是中文分词，不凭片段相同推断语义一致。
    """
    s = clean(text)
    if len(s) < 2:
        return {s} if s else set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def names_of(doc):
    """功能名：列出可用作名称的字段。
    适用条件：已取得允许排序的文档。
    子功能：依次取标题、事项、标签，有适用对象时再附上对象名。
    不适用条件：不把正文或内部来源编号加入名称列表。
    """
    return (doc.title, doc.event, *doc.tags) + ((doc.subject,) if doc.subject else ())


def lexical(phrase, docs, at):
    """功能名：按词面匹配程度排列文档。
    适用条件：宿主已限定候选，并提供用于计算新近程度的时点。
    子功能：区分整名、名称包含、正文包含和片段重合，按职责或时间作小幅调整。
    不适用条件：不能认证事实、推测情绪，也不能补回上游已经排除的文档。
    """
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
        """功能名：把当前候选交给选定的评分方法。
        适用条件：部件已在注册表中绑定评分方法。
        子功能：传入检索词、候选及时间，原样交回匹配提议。
        不适用条件：不在此处确认提议是否合法，也不直接向用户返回正文。
        """
        return self.scorer(phrase, candidates, at)


MATCH_MODES = ("related", "exact", "broad")


def builtins(mode="related", *, filings=None):
    """功能名：为三类记忆装配内置检索器。
    适用条件：使用关联、连续匹配或宽泛匹配模式之一。
    子功能：按模式选定排序办法，为日记、图书馆和联系人登记普通及复核入口。
    不适用条件：不按正文加载外部模型，未知模式直接拒绝。
    """
    from .contacts import CONTACTS
    from .diary import DIARY
    from .library import LIBRARY
    from .preference import assess
    from .term_search import anchored, distinctive, literal

    check(mode in MATCH_MODES, "match_mode")
    ranker = {"exact": literal, "related": anchored, "broad": distinctive}[mode]

    def score(phrase, docs, at):
        """功能名：为当前检索模式核对偏好候选。
        适用条件：候选已经按具体模式匹配，可能涉及明确的饮食偏好。
        子功能：检查目标和偏好方向，关联模式按本次编目补待查候选。
        不适用条件：不因偏好改变事实依据，也不绕过部件范围。
        """
        matches = assess(phrase, docs, ranker(phrase, docs, at), expand=mode != "exact")
        if not filings or mode != "related" or not phrase:
            return matches
        from .recall_cues import CueQuery

        query = CueQuery(phrase)
        seen = {m.id for m in matches}
        return tuple(matches) + tuple(
            Match(doc.id, score, candidate_only=True)
            for doc in docs
            if doc.id not in seen and doc.id in filings
            if (score := query.score("", filings[doc.id]))
        )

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
