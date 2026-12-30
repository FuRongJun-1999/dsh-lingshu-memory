"""Portable lexical and optional host semantic search. No model downloads."""

from __future__ import annotations

from dataclasses import replace

from ..kernel.model import check
from ..kernel.parts import Match, Registry
from .matching import MATCH_MODES, Shelf, clean, lexical, names_of, tokens

# 保留宿主已经使用的导入位置，基础插件直接依赖 matching。
__all__ = [
    "MATCH_MODES",
    "Shelf",
    "builtins",
    "clean",
    "hybrid",
    "lexical",
    "names_of",
    "tokens",
]


class PairBuckets:
    """按已授权文档延迟建立关联检索双字桶。只保留一个投影。"""

    def __init__(self):
        """功能名：初始化双字桶。适用条件：内置关联排序。
        子功能：限制总地址和词项数。不适用条件：持久索引或跨投影复用。
        """
        self.editions = None
        self.postings = {}
        self.indexed = set()
        self.remaining = 4_000_000

    def bind(self, editions):
        """功能名：绑定投影。适用条件：已经按人物聚焦。
        子功能：投影更换立即清空。不适用条件：凭发布时间猜测可见性。
        """
        if self.editions is not editions:
            self.__init__()
            self.editions = editions
        return self

    def select(self, phrase, docs):
        """功能名：按关联检索的必要条件取并集。适用条件：本轮允许排序的文档。
        子功能：逐字段建桶，保留原顺序；超限回到原算法。不适用条件：偏好、别名或争议组裁定。
        """
        from .term_search import terms

        pairs = {t for t in terms(clean(phrase)) if len(t) == 2}
        if not pairs or not docs or self.remaining <= 0:
            return docs
        for doc in docs:
            if doc.id in self.indexed:
                continue
            words = set()
            for field in (*names_of(doc), doc.body):
                if len(field) > 131072:
                    return docs
                words.update(tokens(field))
            self.remaining -= len(words)
            if self.remaining <= 0 or len(self.postings) + len(words) > 131072:
                self.postings.clear()
                self.indexed.clear()
                self.remaining = 0
                return docs
            for word in words:
                if word not in self.postings:
                    self.postings[word] = []
                self.postings[word].append(doc.id)
            self.indexed.add(doc.id)
        ids = set()
        for pair in pairs:
            ids.update(self.postings.get(pair, ()))
        return tuple(d for d in docs if d.id in ids)


def builtins(mode="related", *, filings=None, _projected=False, _buckets=None, _whole_words=False, _labels=None):
    """功能名：为三类记忆装配内置检索器。
    适用条件：使用关联、连续匹配或宽泛匹配模式之一。
    子功能：按模式选定排序办法，为单人格关联查询补整词权重，登记普通及复核入口。
    不适用条件：不按正文加载外部模型，未知模式直接拒绝。
    """
    from .contacts import CONTACTS
    from .diary import DIARY
    from .library import LIBRARY
    from .preference import assess
    from .term_search import anchored, distinctive, literal, word_anchored

    check(mode in MATCH_MODES, "match_mode")
    related = word_anchored if _whole_words else anchored
    ranker = {"exact": literal, "related": related, "broad": distinctive}[mode]

    def relabel(doc):
        """功能名：按当前事项匹配。适用条件：已核对本次业务视图。
        子功能：临时替换标题、事项和别名。不适用条件：不修改原文或复用普通检索缓存。
        """
        if doc.id not in _labels:
            return doc
        name, event, aliases = _labels[doc.id]
        return replace(doc, title=name, event=event, tags=doc.tags + aliases)

    def score(phrase, docs, at):
        """功能名：为当前检索模式核对偏好候选。
        适用条件：候选已经按具体模式匹配，可能涉及明确的饮食偏好。
        子功能：检查目标和偏好方向，关联模式按本次编目补待查候选。
        不适用条件：不因偏好改变事实依据，也不绕过部件范围。
        """
        if _labels:
            # 只投影已获准传入排名器的文档。不能把业务改名写进原文索引或普通查询的定位缓存。
            docs = tuple(relabel(doc) for doc in docs)
        pool = _buckets.select(phrase, docs) if _buckets is not None and mode == "related" else docs
        matches = assess(phrase, docs, ranker(phrase, pool, at), expand=mode != "exact")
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

    def route(phrase):
        """功能名：识别词面排序的时钟依赖。
        适用条件：内置排序，查询和编目来自当前投影。
        子功能：对会用到新近度的检索保留精确时刻，固定词频的查询可跨相邻时刻复用。
        不适用条件：用命中热度改变事实或跳过原件检查。
        """
        from .term_search import terms

        words = terms(phrase)
        timed = (
            mode == "exact"
            or not words
            or mode == "related"
            and not any(len(t) == 2 for t in words)
        )
        return mode, bool(filings), timed, _whole_words

    registry = Registry(
        tuple(
            replace(reader, scorer=score, review_rank=score)
            for reader in (DIARY, LIBRARY, CONTACTS)
        )
    )
    if not _labels and (filings is None or _projected):
        registry._route = route
    return registry


def hybrid(semantic, base=lexical):
    """功能名：将基础匹配与宿主给出的语义次序合并。
    适用条件：宿主显式配置两种排序，且都只处理同一批已授权文档。
    子功能：创建只调整分值的排序器，保留基础匹配已有的弱候选限制。
    不适用条件：不启用模型或补证，不能仅凭次序认定事实可信。
    """

    def rank(phrase, docs, at):
        """功能名：核对当前池中的编号并按名次加权。
        适用条件：基础排序返回匹配，语义排序返回不重复的文档编号元组。
        子功能：校验候选来源，保留已有匹配的限制，为只在语义侧出现的编号生成普通匹配。
        不适用条件：不允许池外编号或重复结果，异常交由调用方处理。
        """
        native = sorted(base(phrase, docs, at), key=lambda m: -m.score)
        ids = {d.id for d in docs}
        flags = {m.id: m.candidate_only for m in native}
        check(len(flags) == len(native) and flags.keys() <= ids, "proposal")
        dense = semantic(phrase, docs)
        check(
            type(dense) is tuple
            and all(type(id) is str and id in ids for id in dense)
            and len(set(dense)) == len(dense),
            "semantic_ids",
        )
        weights = {m.id: 0.4 / (9 + i) for i, m in enumerate(native)}
        for i, k in enumerate(dense):
            weights[k] = weights.get(k, 0) + 0.6 / (9 + i)
        return tuple(
            Match(k, v, candidate_only=flags.get(k, False)) for k, v in weights.items()
        )

    return rank
