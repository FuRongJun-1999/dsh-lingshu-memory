"""仅对已获准的原件使用编目线索。别名保留在单条记录内，不构造全局同义关系。"""

import re
from dataclasses import dataclass

from .matching import clean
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


_ASK = re.compile(
    r"^(?:请问|麻烦你|我想知道|请)?(?:帮我|替我)?(?:查询|查找|核对|查一下|找一下|查一查|找一找|查查|查|找)?"
)
_END = re.compile(
    r"(?:安排|定|放|存放)?(?:[去到在]哪[里儿]?(?:查找|查询|找|查)|在什么地方|在哪里|在哪儿|在哪|"
    r"是什么时候|什么时候|什么时间|何时|几点(?:开始)?|谁负责|怎么做|是什么|是多少|多少|吗|呢)$"
)
_DAY = re.compile(r"(上上|下下|上|下|本|这)?(?:星期|礼拜|周)([一二三四五六日天])")
_CODE = re.compile(r"[a-z0-9_]+(?:[.-][a-z0-9_]+)*")
_TASK = re.compile(
    r"(?:^|[ 的是由])(?:是由|是|由)?((?:(?![是谁由的])[一-鿿]){2,6}) *(负责|提交|审核|主持|承办|办理)"
)
_PURPOSE = re.compile(r"(?:用于|用来)([一-鿿]{2,12}?)的")
_BREAK = re.compile(r"[,。!?;、\n]|(?<![0-9a-z])\.+(?![0-9a-z])")


def _day(match):
    """功能名：统一星期写法。适用条件：原文明确提及星期。子功能：保留周次。不适用条件：不推算绝对日期。"""
    week = "本" if match[1] == "这" else (match[1] or "")
    return week + ("日" if match[2] == "天" else match[2])


@dataclass(frozen=True)
class Compound:
    """仅用于缩窄查找的显式字面条件，不是已确认的事件或关系。"""

    terms: tuple[str, ...]
    day: str
    actor: str
    action: str
    purpose: str
    code: str

    @classmethod
    def parse(cls, raw, *, question=False):
        """功能名：拆解单一中文事项。适用条件：短问句或显式查找。
        子功能：保留星期、执行者及动作、用途和完整编号，剩余实词都须命中。
        不适用条件：不猜并列、排除、指代或跨句关系，不能识别时保留原有查法。
        """
        if not 4 <= len(raw) <= 96 or not re.fullmatch(r"[一-鿿a-z0-9_. -]+", raw):
            return None
        text = _END.sub("", _ASK.sub("", raw)).strip()
        wrapped = text != raw
        if not (wrapped or question) or re.search(
            "不|没|除了|排除|或者|还是|以及|分别|取消|撤回|更正|改期|几号|哪天|几月|哪一年",
            text,
        ):
            return None
        days = list(_DAY.finditer(text))
        codes = _CODE.findall(text)
        purposes = _PURPOSE.findall(text)
        if max(len(days), len(codes), len(purposes)) > 1:
            return None
        code = codes[0] if codes else ""
        if code and (len(code) < 2 or not re.search("[a-z]", code)):
            return None
        text = _CODE.sub(" ", _DAY.sub(" ", _PURPOSE.sub(" ", text)))
        task = _TASK.search(text)
        actor, action = task.groups() if task else ("", "")
        if task:
            text = text[: task.start()] + " " + text[task.end() :]
        terms = tuple(_TECH.fold(s) for s in re.split("[ 的]+", text) if s)
        if not terms or not (task or purposes or code or (wrapped and days)):
            return None
        if len(terms) > 6 or any(not re.fullmatch(r"[一-鿿]{2,24}", t) for t in terms):
            return None
        return cls(
            terms,
            _day(days[0]) if days else "",
            actor,
            action,
            purposes[0] if purposes else "",
            code,
        )

    def anchors(self):
        """功能名：列出必要双字。适用条件：复合问句倒排。子功能：只选命中必含的词。不适用条件：不从跨段接缝造词。"""
        return tuple(
            t[:2] for t in (*self.terms, self.actor, self.action, self.code) if t
        )

    def matches(self, body, filing, cues):
        """功能名：逐条核对复合条件。适用条件：已授权的原文及同版编目。
        子功能：人物与动作相连，星期和编号在同一分句，用途可由本条用途字段补足。
        不适用条件：身份标签不证明谁执行了动作，不拼接不同原件或不同分句。
        """
        filed = filing and self.purpose in tuple(map(clean, filing.purposes))
        extra = tuple(_TECH.fold(s) for s in cues)
        for clause in _BREAK.split(body):
            if not clause:
                continue
            if self.day and {_day(m) for m in _DAY.finditer(clause)} != {self.day}:
                continue
            if self.code and not _contains(self.code, clause):
                continue
            if self.actor:
                fragment = _DAY.sub(" ", clause)
                match = re.search(self.actor + " *" + self.action, fragment)
                if not match or re.search(
                    r"(?:不|非|未|不是|并非)(?:由|让)? *$", fragment[: match.start()]
                ):
                    continue
                if clause.count(self.action) > 1:
                    continue
            if (
                self.purpose
                and not filed
                and not re.search(r"(?<![不未非])(?:用于|用来)" + self.purpose, clause)
            ):
                continue
            fields = (_TECH.fold(clause), *extra)
            if all(
                any(t in f for f in fields) or _covered(t, fields) for t in self.terms
            ):
                return True
        return False


class CueQuery:
    def __init__(self, phrase):
        """功能名：准备候选问法。适用条件：本轮主动查证。子功能：保留原问、精简问法和一次词表对齐。不适用条件：不改原文或递归扩词。"""
        normalized = clean(phrase)
        self.raw = normalized.rstrip("？?。").strip()
        self.compound = Compound.parse(self.raw, question=normalized.endswith("?"))
        core = _SUFFIX.sub("", _PREFIX.sub("", self.raw)).strip()
        self.core = core if len(core) >= 2 else self.raw
        self.lexicon = _TECH if _HAN.fullmatch(self.core) else _TERMS
        self.folded = self.lexicon.fold(self.core)

    def score(self, body, filing, *, labels=()):
        """功能名：按匹配依据排列候选。适用条件：已通过当前授权的单版原件。
        子功能：原文优先，再查功能名、用途、记录身份、别名及组合条件。
        不适用条件：不推断登录身份，不给候选增加事实资格。
        """
        if not self.raw:
            return 0
        if self.compound:
            body = clean("。".join(body.splitlines()))
            cues = (*cue_fields(filing), *labels)
            if not self.compound.matches(body, filing, cues):
                return 0
            return 5 if _contains(self.raw, body) else 1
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
