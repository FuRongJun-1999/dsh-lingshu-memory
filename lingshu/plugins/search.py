"""Portable lexical and optional host semantic search. No model downloads."""

from __future__ import annotations

from dataclasses import replace

from ..kernel.model import check
from ..kernel.parts import Match, Registry
from .matching import Shelf, clean, lexical, names_of, tokens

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
