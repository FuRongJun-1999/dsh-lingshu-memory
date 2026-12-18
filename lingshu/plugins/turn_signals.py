"""先判当轮意图，再从已许可的题名和标签中找候选。无模型调用。"""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass

from ..kernel import View
from ..kernel.model import check, text
from . import inquiry
from .search import clean

# Only merge common expressions with the same retrieval meaning. These
# rewrites never change facts, create event links or supply a missing premise.
_GROUPS = {
    "雨天": (
        "下雨",
        "下大雨",
        "下小雨",
        "下起雨",
        "下着雨",
        "降雨",
        "雨天",
        "大雨",
        "暴雨",
        "小雨",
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
    r"(?:聊|说|谈)(?:点|些|个)?(?:别的|其他的)|(?:话题|讨论|先)就?到这|到此为止|打住|免打扰|"
    r"不提(?:了|吧|为好|$)|"
    r"不(?:再|想|用|要|必|需|许|准)?(?:说|聊|提及|提起|提这|提那|谈|继续|提醒|通知|打扰)"
)
_OPT_OUT = re.compile(
    r"(?:(?<!特)别|勿|不要|不用|不必|不许|禁止|不想|停止|暂停|无需|不准|不再|先不|请勿)"
    r"[^,。!?;]{0,40}?"
    r"(?:提(?!交|前|供|取|高|炼|升|示词)|说|讲|问|聊|记|打扰|通知|推送|推了|再发|联想|回忆|安排|继续|发消息|给我[^,。!?;]*消息)"
)
_POSITIVE = re.compile(
    r"(?:别|不要|千万别)忘(?:记|了)?(?=[^,。!?;]{0,12}提醒)|"
    r"(?:不要|别|不是要)取消(?=(?:我的)?提醒)|要不要(?=提醒)"
)
_WORK = re.compile(
    r"(?:^|[,。!?;])(?:好(?:的|吧)?|那就?|我们|我想|请|现在|可以|麻烦你){0,4}"
    r"(?:继续|接着)(?:吧|呀|啊|一下|进行)?(?:$|[,。!?;]|工作|上次|之前|项目|任务|做|干|推进|处理|完善|开发|实现|测试|验证|研究)|"
    r"进度(?!条)|下一步|(?:上次|上回)(?:说|谈|聊|做)?到哪|做到哪|进展|卡在哪|接下来(?:呢|做|怎么|该|$)"
)
_CALENDAR = re.compile(
    r"早安|早上好(?!不好)|早啊|起床|刚醒|出门|出发|动身|行程|约定|日程|提醒|待办|"
    r"安排(?:$|呢|吗|在|了|如何|是什么|有变|一下|时间|会议)|(?:今天|明天|本周|近期|出行|工作)的?安排|"
    r"今天(?:还)?(?:有没有|有|要)(?:(?:什么|啥|哪些|几件)(?:要做|事|要忙|计划|$)|做什么|干嘛|约吗|事吗)|今天该做什么"
)
_NEGATED = re.compile(
    r"(?:没有|不会|不再|没|不|无|并非|不是|不用|无需|不需要)(?:会|要|再|继续)?$"
)
_QUESTION = re.compile(r"(?:会不会|有没有|要不要|是不是|需不需要|能不能)$")
_SPLIT = re.compile(r"[,。!?;、:…]+")
_MAX_LABELS = 16384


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
    return Signals(False, bool(_WORK.search(value)), calendar, phrases)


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


def _matches(label: str, phrase: str) -> bool:
    """功能名：核对完整名称或局部相隔的双字段。
    适用条件：词表已归一，候选来自同一句话。
    子功能：拒绝紧邻的否定，长词允许在两个完整片段之间插入最多八个字。
    不适用条件：不以单字相同、跨句碎片或任意乱序词作为命中。
    """
    if len(label) < 2:
        return False
    start = phrase.find(label[:2])
    while start != -1:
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
                    if phrase.find(label[cut:], pos, start + len(label) + 8) >= 0:
                        return True
        start = phrase.find(label[:2], start + 1)
    return False


def explicit_topics(
    lexicon: Lexicon, topics: tuple[str, ...], signals: Signals
) -> tuple[str, ...]:
    """功能名：从指定话题内寻找改写和分隔表达。
    适用条件：宿主显式限制了话题范围。
    子功能：只改写检索副本，返回原话题供现有补证路径复查。
    不适用条件：不添加宿主名单外的话题。
    """
    phrases = tuple(lexicon.fold(p) for p in signals.phrases)
    return tuple(
        t for t in topics if any(_matches(lexicon.fold(t), p) for p in phrases)
    )


class TopicIndex:
    """仅保留授权视图中可达的联想题名、标签及桥接编号。"""

    def __init__(
        self, view: View, event: str, related: tuple[str, ...], lexicon: Lexicon
    ):
        """功能名：从可读原件建立会话专用的联想目录。
        适用条件：持有人明确开启自动发现，当前事项与可跨入事项已经授权。
        子功能：沿显式连接最多两跳，按首个双字建表，限制事项数和词条数，记录来源路径。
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
            for ident in sorted(eligible):
                note = view.live[ident]
                if (note.part, note.kind) not in _LEADS:
                    continue
                labels = {}
                for name in (note.title, *note.tags):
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
        self, lexicon: Lexicon, signals: Signals, limit: int
    ) -> tuple[str, dict | None]:
        """功能名：在消息涉及的索引桶中找唯一候选。
        适用条件：缓存仅用于跳过无关轮次，交付前仍核对版本、时窗、桥梁及原件权限。
        子功能：按标签总检查数限额，同一目标合并，不同目标并存或目录截断时暂缓。
        不适用条件：不由分数替用户消解同名人物或冲突。
        """
        if self.truncated:
            return "limit", None
        phrases = tuple(lexicon.fold(p) for p in signals.phrases)
        heads = dict.fromkeys(p[i : i + 2] for p in phrases for i in range(len(p) - 1))
        hit = None
        for head in heads:
            for label, ident, via, name in self.entries.get(head, ()):
                limit -= 1
                if limit < 0:
                    return "limit", None
                if not any(_matches(label, phrase) for phrase in phrases):
                    continue
                if hit is not None and hit[0] != ident:
                    return "ambiguous", None
                hit = ident, {"topic": name, "via": via, "lead_only": True}
        return hit if hit else ("no_match", None)
