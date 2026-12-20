"""仅对已获准的原件使用编目线索。别名保留在单条记录内，不构造全局同义关系。"""

import re

from .search import clean
from .turn_signals import Lexicon

_WORD = re.compile(r"[a-z0-9_]")
_HAN = re.compile(r"[一-鿿]{4,24}")
_PREFIX = re.compile(r"^(?:请问|帮我查一下|查一下|什么时候|何时|哪里|如何|怎么)")
_SUFFIX = re.compile(
    r"(?:在哪里|在哪儿|在哪|是什么|是多少|多少|怎么办|怎么做|是什么时候|吗|呢)$"
)
_TERMS = Lexicon()
# 旧库技术词组中取强关联项。单词容易多义，只在复合检索中参与，
# 不把“记忆”和“记录”、“发现”和“识别”等弱关联写成同义。
_TECH = Lexicon(
    (
        ("图片", "图像"),
        ("视觉", "图像"),
        ("画面", "图像"),
        ("检测", "识别"),
        ("转化", "转换"),
        ("变换", "转换"),
        ("试验", "实验"),
        ("评估", "评测"),
        ("声音", "语音"),
        ("音频", "语音"),
        ("聊天", "对话"),
        ("含义", "语义"),
        ("意思", "语义"),
    )
)


def _contains(query, field):
    """功能名：核对连续词。适用条件：已归一化的字段。子功能：字母数字标识按边界匹配。不适用条件：不拆分编号。"""
    if query not in field:
        return False
    if not _WORD.search(query):
        return True
    left = r"(?<![a-z0-9_])(?<![a-z0-9_][.-])" if _WORD.match(query[0]) else ""
    right = r"(?![a-z0-9_]|[.-][a-z0-9_])" if _WORD.match(query[-1]) else ""
    return bool(re.search(left + re.escape(query) + right, field))


def _covered(q, fields):
    """功能名：核对组合问法。适用条件：短中文查询。子功能：要求每段至少两字且覆盖所有字。不适用条件：不把单个重合词当作整句。"""
    if not _HAN.fullmatch(q):
        return False
    ends = {0}
    for end in range(2, len(q) + 1):
        if any(
            end - start >= 2 and any(q[start:end] in field for field in fields)
            for start in ends
        ):
            ends.add(end)
    return len(q) in ends


def cue_fields(filing):
    """功能名：列出检索字段。适用条件：可读版本的编目。
    子功能：索引和逐条核对使用同一份字段清单。不适用条件：不读取授权标签或审计信息。
    """
    if filing is None:
        return ()
    return tuple(
        clean(s)
        for s in (
            filing.function_name,
            filing.identity,
            *filing.purposes,
            *filing.aliases,
        )
        if s
    )


class CueQuery:
    def __init__(self, phrase):
        """功能名：准备候选问法。适用条件：本轮主动查证。子功能：保留原问、精简问法和一次词表对齐。不适用条件：不改原文或递归扩词。"""
        self.raw = clean(phrase).rstrip("？?。").strip()
        core = _SUFFIX.sub("", _PREFIX.sub("", self.raw)).strip()
        self.core = core if len(core) >= 2 else self.raw
        self.lexicon = _TECH if _HAN.fullmatch(self.core) else _TERMS
        self.folded = self.lexicon.fold(self.core)

    def score(self, body, filing):
        """功能名：按匹配依据排列候选。适用条件：已通过当前授权的单版原件。
        子功能：原文优先，再查功能名、用途、记录身份、别名及组合条件。
        不适用条件：不推断登录身份，不给候选增加事实资格。
        """
        if not self.raw:
            return 0
        body = clean(body)
        if _contains(self.raw, body):
            return 5
        cues = cue_fields(filing)
        if any(_contains(self.raw, s) for s in cues):
            return 4
        fields = (body, *cues)
        if self.core != self.raw and any(_contains(self.core, s) for s in fields):
            return 3
        if _WORD.search(self.core) or len(self.core) < 2:
            return 0
        folded = tuple(self.lexicon.fold(s) for s in fields)
        if self.folded and any(_contains(self.folded, s) for s in folded):
            return 2
        return 1 if _covered(self.folded, folded) else 0
