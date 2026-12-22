"""仅对已获准的原件使用编目线索。别名保留在单条记录内，不构造全局同义关系。"""

import re
from dataclasses import dataclass

from ._negation import DIRECT_DENIAL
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
    """功能名：核对一个连续片段。
    适用条件：查询和单个待查字段均已归一化。
    子功能：先比子串，涉及字母、数字或下划线时再核对两端及点号、连字符连接的编号边界。
    不适用条件：不按编号的一部分命中更长编号，不做同义替换。
    """
    if query not in field:
        return False
    if not _WORD.search(query):
        return True
    left = r"(?<![a-z0-9_])(?<![a-z0-9_][.-])" if _WORD.match(query[0]) else ""
    right = r"(?![a-z0-9_]|[.-][a-z0-9_])" if _WORD.match(query[-1]) else ""
    return bool(re.search(left + re.escape(query) + right, field))


def _covered(q, fields):
    """功能名：检查多个字段能否完整覆盖短中文问法。
    适用条件：已取得同一原件和编目对应的候选字段，问法符合纯中文长度限制。
    子功能：从起点逐步标记可达的结束位置，要求每段至少两字且在一个字段内连续出现。
    不适用条件：只覆盖部分字词不算命中，分段覆盖不证明人物与动作的关系。
    """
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
    """功能名：取本条编目的检索线索。
    适用条件：只传入本轮可用的编目，缺少编目时返回空元组。
    子功能：按同一顺序清理功能名、记录身份、用途和别名，供倒排和逐条评分共用。
    不适用条件：记录身份只供查找，不能用来决定读取权限或确认执行人。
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
_DENIAL = re.compile(DIRECT_DENIAL + r"是*(?:再)?(?:安排)?(?:交由|由|让|被)?$")
_QUALIFIER = r"(?:(?:日常|例行|定期|常规|临时|自动|手动|每日|每周|每月) *的? *)?"
_PURPOSE = re.compile(r"(?:用于|用来)([一-鿿]{2,12}?)的")
_BREAK = re.compile(r"[,。!?;、\n]|(?<![0-9a-z])\.+(?![0-9a-z])")


def _day(match):
    """功能名：比较明确写出的星期。
    适用条件：匹配结果来自星期、礼拜或周的字面写法。
    子功能：将这周并入本周，将周天并入周日，保留上周、下周等限定。
    不适用条件：不推算绝对日期，不把未注明周次的说法改成本周。
    """
    week = "本" if match[1] == "这" else (match[1] or "")
    return week + ("日" if match[2] == "天" else match[2])


def _assigned(clause, actor, action):
    """功能名：核对单个动作的执行人。
    适用条件：问句已指定姓名和动作，当前分句已核对星期。
    子功能：从唯一动作向左核对姓名、可选的“本人”和明确起点，排除紧邻的否定和劝阻。
    不适用条件：不从长姓名中截取短名，不推断职称、多人分工或复杂否定的含义。
    """
    before, found, after = clause.partition(action)
    if not found or action in after:
        return False
    subject = _DAY.sub(" ", before).rstrip()
    if subject.endswith("本人") and not subject.endswith(actor):
        subject = subject[:-2].rstrip()
    if not subject.endswith(actor):
        return False
    lead = subject[: -len(actor)]
    # 星期可夹在姓名与动作之间。不能先去掉所有空白，否则会丢失人名起点。
    if lead and not lead.endswith((" ", "由", "让", "是", ":")):
        return False
    return not _DENIAL.search(lead.replace(" ", ""))


def _for_purpose(clauses, purpose, filed):
    """功能名：选择能支持指定用途的分句。
    适用条件：原件已按标点分句，问句明确给出“用于”或“用来”的对象。
    子功能：核对直接用途及常见限定，遇到否定时停用编目补词，肯定分句须自行写明用途和对象。
    不适用条件：不删除编目，不把不同用途的否定混用，不推断前后事实的先后。
    """
    marker = re.compile(r"(?:用于|用来) *" + _QUALIFIER + re.escape(purpose))
    positive = []
    denied = False
    for clause in clauses:
        start = 0
        for match in marker.finditer(clause):
            if _DENIAL.search(clause[start : match.start()].replace(" ", "")):
                denied = True
                break
            start = match.end()
        else:
            if start:
                positive.append(clause)
    return (clauses if filed and not denied else positive), denied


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
        """功能名：为复合问句列出必需的双字。
        适用条件：已解析的问句含中文实词，可能另有执行人、动作和编号。
        子功能：从每个足够长的必要片段各取起始双字，便于倒排表挑选少见线索。
        不适用条件：不从相邻片段接缝造词，不使用可有多种写法的星期作为必需键。
        """
        return tuple(
            t[:2] for t in (*self.terms, self.actor, self.action, self.code) if t
        )

    def matches(self, body, filing, cues):
        """功能名：逐条核对复合条件。适用条件：已授权的原文及同版编目。
        子功能：核对执行人、动作、星期和编号。所问用途被否定时，肯定分句须自带全部实词。
        不适用条件：身份标签不证明谁执行了动作，不拼接不同原件或不同分句。
        """
        clauses = _BREAK.split(body)
        denied = False
        if self.purpose:
            filed = filing and self.purpose in tuple(map(clean, filing.purposes))
            clauses, denied = _for_purpose(clauses, self.purpose, filed)
        # 已明确否认用途时，编目身份/别名不能再替异对象的肯定分句补齐实词。
        extra = () if denied else tuple(_TECH.fold(s) for s in cues)
        for clause in clauses:
            if not clause:
                continue
            if self.day and {_day(m) for m in _DAY.finditer(clause)} != {self.day}:
                continue
            if self.code and not _contains(self.code, clause):
                continue
            if self.actor and not _assigned(clause, self.actor, self.action):
                continue
            fields = (_TECH.fold(clause), *extra)
            if all(
                any(t in f for f in fields) or _covered(t, fields) for t in self.terms
            ):
                return True
        return False


class CueQuery:
    def __init__(self, phrase):
        """功能名：准备同一问题的多种查找方式。
        适用条件：主动查证的输入是一条文本问句。
        子功能：保留清理后的原问，尝试解析复合条件，去除常见问法后按字符类型选择一次词表对齐。
        不适用条件：精简后过短就沿用原问，不改写原件也不递归扩词。
        """
        normalized = clean(phrase)
        self.raw = normalized.rstrip("？?。").strip()
        self.compound = Compound.parse(self.raw, question=normalized.endswith("?"))
        core = _SUFFIX.sub("", _PREFIX.sub("", self.raw)).strip()
        self.core = core if len(core) >= 2 else self.raw
        self.lexicon = _TECH if _HAN.fullmatch(self.core) else _TERMS
        self.folded = self.lexicon.fold(self.core)

    def score(self, body, filing, *, labels=()):
        """功能名：按匹配依据给单条候选计分。
        适用条件：同一可读原件、有效编目及可选的复核标签已经就绪。
        子功能：复合问句先核齐所有条件，再区分原句与组合命中，普通问句依次检查原文、编目、精简问法、词表和分段覆盖。
        不适用条件：零分只说明当前查法未匹配，得分不证明事实、身份或授权。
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
