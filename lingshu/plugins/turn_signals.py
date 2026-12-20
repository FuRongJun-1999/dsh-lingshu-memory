"""先判当轮意图，再从已许可的题名和标签中找候选。无模型调用。"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass

from ..kernel import View
from ..kernel.model import check, text
from . import inquiry
from .matching import clean

# Only merge common expressions with the same retrieval meaning. These
# rewrites never change facts, create event links or supply a missing premise.
_GROUPS = {
    "雨天": (
        "下雨天",
        "大雨天",
        "暴雨天",
        "下雨",
        "下大雨",
        "下小雨",
        "下起雨",
        "下着雨",
        "降雨",
        "雨天",
        "大雨",
        "暴雨",
        # 小雨本身也可能是姓名。保留孤立称谓，天气表达连同上下文一起归并。
        "下着小雨",
        "下起了雨",
        "雨下得",
        "有降水",
        "有雨",
    ),
    "停电": ("停电", "断电", "断了电", "供电中断"),
    "断网": ("断网", "断了网", "网络中断", "网络不通", "连不上网"),
    "报销": ("报销", "报账", "费用报支"),
    "发票": ("发票", "开票凭证"),
    "防潮": ("防潮", "防止受潮", "避免受潮"),
}
_LEADS = {
    ("library", "claim"),
    ("library", "method"),
    ("contacts", "preference"),
    ("contacts", "profile"),
}
_CHANGE = re.compile(
    r"取消|撤回|改期|改到|延期|推迟|作废|已完成|不去了|静默|闭嘴|翻旧账"
)
_SWITCH = re.compile(
    r"换(?:一?个|个新|下|一个新)?(?:话题|主题)|换(?:个|一件)事(?:说|聊)|"
    r"(?:聊|说|谈)(?:点|些|个)?(?:别的|其他的)|(?:话题|讨论|先)就?到这|到此为止|打住|免打扰|不想听|别烦我|"
    r"不提(?:了|吧|为好|$)|"
    r"不(?:再|想|用|要|必|需|许|准)?(?:说|聊|提及|提起|提这|提那|谈|继续|提醒|通知|打扰)"
)
_OPT_OUT = re.compile(
    r"(?:(?<![特分识区级类告])别(?!人)|勿|不要|不用|不必|不许|禁止|不想|不希望|停止|暂停|无需|不准|不再|先不|请勿)"
    r"[^,。!?;]{0,40}?"
    r"(?:提(?!交|前|供|取|高|炼|升|示词)|听到|听见|说|讲|问|聊|记|打扰|通知|推送|推了|再发|联想|回忆|安排|继续|发消息|给我[^,。!?;]*消息)"
)
_POSITIVE = re.compile(
    r"(?:别|不要|千万别)忘(?:记|了)?|"
    r"(?:不要|别|不是要)取消(?=(?:我的)?提醒)|"
    r"要不要(?=(?:继续|说|聊|提|谈|提醒|通知|打扰))"
)
_RESUME = re.compile(
    r"^(?:好(?:的|吧)?|那就?|我们|我想|请|现在|可以|麻烦你|先){0,5}"
    r"(?:继续|接着)"
    # A bare continuation or a named work object. Do not take 做饭 as 做.
    r"(?:(?:进行|下去|来|干|干活|做|做下去)?(?:一下)?(?:吧|呀|啊|呢|啦)?$|"
    r"(?:进行|做|干)?(?:我们|之前的|原来的)?(?:上次|上回|之前|工作|项目|任务|推进|处理|完善|开发|实现|测试|验证|研究))"
)
_PROGRESS = re.compile(
    r"进度(?!条)|下一步|(?:上次|上回)(?:说|谈|聊|做)?到哪|做到哪|进展|卡在哪|接下来(?:呢|做|怎么|该|$)"
)
_CALENDAR = re.compile(
    r"早安|早上好(?!不好)|早啊|起床|刚醒|出门|出发|动身|行程|约定|日程|提醒(?!机制|模块|算法|逻辑|功能|文案|界面|的设计)|待办|"
    r"安排(?:$|呢|吗|在|了|如何|是什么|有变|一下|时间|会议)|(?:今天|明天|本周|近期|出行|工作)的?安排|"
    r"今天(?:还)?(?:有没有|有|要)(?:(?:什么|啥|哪些|几件)(?:要做|事|要忙|计划|$)|做什么|干什么|干嘛|忙什么|约吗|事吗)|今天该做什么"
)
_NEGATED = re.compile(
    r"(?:没有|不会|不再|不想|不必|不打算|没|不|无|并非|不是|不用|无需|不需要|没必要)"
    r"(?:会|要|再|继续|什么|任何)?$"
)
_QUESTION = re.compile(r"(?:会不会|有没有|要不要|是不是|需不需要|能不能)$")
_SPLIT = re.compile(r"[,。!?;、:…]+|(?<![0-9a-z])\.+(?![0-9a-z])")
_MAX_LABELS = 16384
# 小雨 can be a contact. Keep both labels distinct in the index and use
# only the immediate clause to decide which label can be queried.
_LIGHT_RAIN = re.compile(r"(下起了?|下着|下|飘着|飘起了?|转|有|蒙蒙|阵阵)?小雨")
_PERSON_BEFORE = re.compile(
    r"(?:同事|朋友|联系|找|向|给|问|叫|通知|让|告诉|和|请|陪|帮|群里有?|名单里有?)$"
)
_PERSON_AFTER = re.compile(
    r"^(?:今天|明天|昨天|可能|也|会|要|一起){0,3}(?:参加|发言|来|去|在吗|说|回复|报名|负责|是|的消息|的电话|的联系方式|同学|老师|姐姐|和|等人)"
)
_RAIN_AFTER = re.compile(r"^(?:转|天|绵绵|淅沥|蒙蒙|一直下|还在下|时断时续)")


@dataclass(frozen=True)
class Signals:
    quiet: bool
    work: bool = False
    calendar: bool = False
    phrases: tuple[str, ...] = ()


def _phrase(value: str) -> str:
    """功能名：规范化检索副本。
    适用条件：消息、可用名称和固定词表。
    子功能：合并中文间隔，英数字之间保留单词边界。
    不适用条件：不修改交付的原始文本。
    """
    return re.sub(r"(?<![a-z0-9]) | (?![a-z0-9])", "", clean(value))


def _negated(phrase: str, position: int) -> bool:
    """功能名：区分紧邻否定和正反问句。
    适用条件：已确定日程或话题词的起点。
    子功能：只核对前方有限窗口，“不会下雨”压制，“会不会下雨”保留线索。
    不适用条件：不承诺识别反讽或跨句指代。
    """
    prefix = phrase[max(0, position - 10) : position]
    return bool(_NEGATED.search(prefix) and not _QUESTION.search(prefix))


def interpret(message: str) -> Signals:
    """功能名：区分转题、停提、续接工作和问日程。
    适用条件：单轮中文短消息，宿主已另外处理长期静默。
    子功能：归一空白标点，先消解明确的正向提醒请求，转题和否定优先，再逐句提取触发词。
    不适用条件：不替用户取消约定，不把“继续下雨”解释成继续工作。
    """
    value = _phrase(message)
    guarded = _POSITIVE.sub("", value)
    if _SWITCH.search(guarded) or _CHANGE.search(guarded) or _OPT_OUT.search(guarded):
        return Signals(True)
    phrases = tuple(piece for piece in _SPLIT.split(value) if len(piece) >= 2)
    calendar = any(
        not _negated(piece, match.start())
        for piece in _SPLIT.split(guarded)
        for match in _CALENDAR.finditer(piece)
    )
    work = any(
        _RESUME.match(piece)
        or any(not _negated(piece, m.start()) for m in _PROGRESS.finditer(piece))
        for piece in phrases
    )
    return Signals(False, work, calendar, phrases)


class Lexicon:
    """小规模、宿主显式配置的同义词表。一次替换，不递归展开。"""

    def __init__(self, aliases: tuple[tuple[str, str], ...] = ()):
        """功能名：编译本会话的别称与规范词。
        适用条件：调用方可信，最多提供六十四个“别称、题名”对。
        子功能：规范化，拒绝同词多义和级联改写，按长词优先合并等价表达。
        不适用条件：不把同义关系作为知识证据，也不接受消息自行扩展词表。
        """
        check(type(aliases) is tuple and len(aliases) <= 64, "aliases")
        names = {alias: term for term, group in _GROUPS.items() for alias in group}
        for pair in aliases:
            check(
                type(pair) is tuple
                and len(pair) == 2
                and all(text(w, 96) for w in pair),
                "aliases",
            )
            alias, term = map(_phrase, pair)
            check(
                min(len(alias), len(term)) >= 2 and names.get(alias, term) == term,
                "aliases",
            )
            names[alias] = term
        check(all(names.get(term, term) == term for term in names.values()), "aliases")
        self.names = names
        patterns = []
        for name in sorted(names, key=lambda x: (-len(x), x)):
            left = r"(?<![a-z0-9])" if name[0].isascii() and name[0].isalnum() else ""
            right = r"(?![a-z0-9])" if name[-1].isascii() and name[-1].isalnum() else ""
            patterns.append(left + re.escape(name) + right)
        self.pattern = re.compile("|".join(patterns))

    def fold(self, phrase: str) -> str:
        """功能名：将同义短语对齐。
        适用条件：只处理检索用的题名、标签、允许话题和当前消息。
        子功能：统一全半角、大小写和空格，按词表一次替换。
        不适用条件：不改写原文或来源。
        """
        return self.pattern.sub(lambda match: self.names[match[0]], _phrase(phrase))


def _person_context(phrase: str, start: int, end: int) -> bool:
    """功能名：检查同名词左右的人物线索。
    适用条件：查询遇到已知既可作天气又可作人名的词。
    子功能：在短窗口内查找称呼、联系动作或参与谓语，供消歧和短名称复核共用。
    不适用条件：这些线索不认证身份，不代替精确的人物编号。
    """
    return bool(
        _PERSON_BEFORE.search(phrase[max(0, start - 6) : start])
        or _PERSON_AFTER.match(phrase[end : end + 14])
    )


def _matches(label: str, phrase: str) -> bool:
    """功能名：核对完整名称或局部相隔的双字段。
    适用条件：词表已归一，候选来自同一句话。
    子功能：核对易混的短名称，长词允许插入最多八个字，两段各自检查否定。
    不适用条件：不以单字相同、跨句碎片或任意乱序词作为命中。
    """
    if len(label) < 2:
        return False
    start = phrase.find(label[:2])
    while start != -1:
        if label == "小雨" and not _person_context(phrase, start, start + len(label)):
            start = phrase.find(label, start + 1)
            continue
        prefix = phrase[start - 1] if start else ""
        if not _negated(phrase, start) and not (
            prefix.isascii()
            and prefix.isalnum()
            and label[0].isascii()
            and label[0].isalnum()
        ):
            suffix = phrase[start + len(label) : start + len(label) + 1]
            if phrase.startswith(label, start) and not (
                label[-1].isascii()
                and label[-1].isalnum()
                and suffix.isascii()
                and suffix.isalnum()
            ):
                return True
            if len(label) >= 4 and not any(ch.isascii() for ch in label):
                for cut in range(2, len(label) - 1):
                    if not phrase.startswith(label[:cut], start):
                        break
                    pos = start + cut
                    # The gap can contain a negation aimed at the second half.
                    end = start + len(label) + 8
                    offset = phrase.find(label[cut:], pos, end)
                    if offset >= 0 and not _negated(phrase, offset):
                        return True
        start = phrase.find(label[:2], start + 1)
    return False


def _rain_sense(match: re.Match) -> str:
    """功能名：区分天气词与同名联系人。
    适用条件：检索副本里出现可能是人名的“小雨”。
    子功能：明确的降雨语境查天气，人际动词和未明语境保留原字面供完整名称匹配。
    不适用条件：不修改索引原文，不推定任意姓名或证明现实天气。
    """
    if _person_context(match.string, match.end() - 2, match.end()):
        return match[0]
    if match[1] or _RAIN_AFTER.match(match.string[match.end() : match.end() + 6]):
        return "雨天"
    return match[0]


def _query_phrases(lexicon: Lexicon, signals: Signals) -> tuple[str, ...]:
    """功能名：生成经过词义筛选的查找片段。
    适用条件：自动联想与明确话题都须处理同名歧义。
    子功能：先检查短词的人物与天气语境，再对各个分句作受限词表替换。
    不适用条件：不允许跨分句拼接文字，不把猜测写成事实。
    """
    return tuple(
        lexicon.fold(_LIGHT_RAIN.sub(_rain_sense, phrase)) for phrase in signals.phrases
    )


def explicit_topics(
    lexicon: Lexicon, topics: tuple[str, ...], signals: Signals
) -> tuple[str, ...]:
    """功能名：从指定话题内寻找改写和分隔表达。
    适用条件：宿主显式限制了话题范围。
    子功能：只改写检索副本，折叠后相同的话题只保留首个原话题，供现有补证路径复查。
    不适用条件：不添加宿主名单外的话题，不合并折叠后仍不同的话题。
    """
    phrases = _query_phrases(lexicon, signals)
    matched = {}
    for topic in topics:
        folded = lexicon.fold(topic)
        if folded not in matched and any(_matches(folded, p) for p in phrases):
            matched[folded] = topic
    return tuple(matched.values())


class TopicIndex:
    """仅保留授权视图中可达的联想题名、标签及桥接编号。"""

    def __init__(
        self,
        view: View,
        event: str,
        related: tuple[str, ...],
        lexicon: Lexicon,
        *,
        within=None,
        filings=None,
    ):
        """功能名：从可读原件建立会话专用的联想目录。
        适用条件：持有人明确开启自动发现，当前事项与可跨入事项已经授权。
        子功能：按本次范围和可选编目收窄或补充题名，沿显式连接最多两跳，限制事项数和词条数。
        不适用条件：不从全文挖掘隐含关系，不收录原聊天、不可读材料或未获准事项。
        """
        self.entries = defaultdict(list)
        self.truncated = False
        queue = deque([(event, ())])
        allowed = set(related)
        count = steps = 0
        while queue:
            current, via = queue.popleft()
            steps += 1
            if steps > 16:
                self.truncated = True
                return
            eligible = view.readable(current)
            if within is not None:
                eligible = eligible.intersection(within)
            for ident in sorted(eligible):
                note = view.live[ident]
                if (note.part, note.kind) not in _LEADS:
                    continue
                labels = {}
                slip = filings.get(ident) if filings else None
                extra = (
                    (slip.function_name, *slip.purposes, *slip.aliases) if slip else ()
                )
                for name in (note.title, *note.tags, *extra):
                    value = lexicon.fold(name)
                    labels.setdefault(value, name)
                for label, name in labels.items():
                    if len(label) < 2:
                        continue
                    count += 1
                    if count > _MAX_LABELS:
                        self.truncated = True
                        return
                    self.entries[label[:2]].append((label, ident, via, name))
            if allowed:
                for other, bridge in inquiry._links(view, allowed, eligible):
                    if len(via) >= 2:
                        self.truncated = True
                        return
                    allowed.remove(other)
                    queue.append((other, (*via, bridge)))

    def choose(
        self, lexicon: Lexicon, signals: Signals, limit: int, *, condition=None
    ) -> tuple[str, dict | None]:
        """功能名：在消息涉及的索引桶中找唯一候选。
        适用条件：缓存仅用于跳过无关轮次，交付前仍核对版本、时窗、桥梁及原件权限。
        子功能：按标签总检查数限额，同一目标合并，不同目标并存或目录截断时暂缓。
        不适用条件：不由分数替用户消解同名人物或冲突。
        """
        if self.truncated:
            return "limit", None
        phrases = _query_phrases(lexicon, signals)
        heads = dict.fromkeys(p[i : i + 2] for p in phrases for i in range(len(p) - 1))
        hit = None
        for head in heads:
            for label, ident, via, name in self.entries.get(head, ()):
                limit -= 1
                if limit < 0:
                    return "limit", None
                if not any(_matches(label, phrase) for phrase in phrases):
                    continue
                if condition and not condition(ident):
                    continue
                if hit is not None and hit[0] != ident:
                    return "ambiguous", None
                hit = ident, {"topic": name, "via": via, "lead_only": True}
        return hit if hit else ("no_match", None)
