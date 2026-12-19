"""对话内的原轮位置、词频和日历。该索引可以从已获准的前缀重建。"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from heapq import nlargest
from math import log, sqrt

from ._chat_terms import (
    _ASK,
    _FOLLOW,
    _KEEP,
    _LOW,
    _RETRO,
    _RICH,
    _STOP,
    _STOPDATE,
    _UPSET,
    _WEAK,
    atoms,
    salience,
    terms,
    themes,
)
from .answer_review import Turn
from .chat_dates import Mention
from .turn_signals import Lexicon, explicit_topics, interpret


_LEXICON = Lexicon(
    tuple(
        (word, "雨天")
        for word in ("有阵雨", "飘雨", "有雷雨", "毛毛细雨", "掉雨点", "下起了小雨")
    )
)
_TOPICS = tuple(dict.fromkeys(_LEXICON.names.values()))


def equivalent_terms(key: str) -> tuple[str, ...]:
    """功能名：沿用检索别名检查后文。适用条件：原话已命中。子功能：同组词一起检查更正、撤回和反证。不适用条件：不把同主题的词都当同义词。"""
    if key not in _LEXICON.names:
        return (key,)
    return tuple(
        t for t, group in _LEXICON.names.items() if group == _LEXICON.names[key]
    )


@dataclass(frozen=True)
class Query:
    """会话上下文。cut 以前（含）为获准前缀，其后是本次尚未归档的对话。"""

    text: str
    at: datetime
    cut: int
    keys: frozenset[str]
    topics: set[int]
    asked: bool
    past: bool
    calm: bool
    blocked: bool

    @classmethod
    def parse(cls, q: str, at: datetime, cut: int):
        """功能名：提取本轮信号。适用条件：问题和时点已验证。子功能：识别询问、回顾和叫停。不适用条件：不诊断人的情绪。"""
        return cls(
            q,
            at,
            cut,
            terms(q),
            themes(q),
            bool(_ASK.search(q)),
            bool(_RETRO.search(q)),
            not _UPSET.search(q),
            bool(_STOP.search(q)),
        )


@dataclass(frozen=True)
class Due:
    """原话中可疑似指向目标日的一项线索。"""

    score: float
    pos: int
    hint: Mention
    links: tuple[int, ...]


class Index:
    """位置从一开始，允许外部原轮编号有空洞。内部位置永远不能代替原轮号。"""

    def __init__(self):
        """功能名：建立空索引。适用条件：单一可见会话。子功能：分开用户和助手的词频、发言时刻与时标。不适用条件：不跨人或跨视图复用。"""
        self.rows = [None]
        self.time = [None]
        self.tokens = [None]
        self.topics = [None]
        self.weight = [0.0]
        self.posts = defaultdict(list)
        self.dates = [()]
        self.calendar = defaultdict(list)
        self.size = 0
        self.lengths = [0]
        self.total_terms = 0

    def __len__(self):
        """功能名：定位前缀。适用条件：同一索引。子功能：扣除占位位置。不适用条件：不作全库统计。"""
        return len(self.rows) - 1

    def append(self, row: Turn, when: datetime, dates: tuple[Mention, ...]):
        """功能名：追加原轮。适用条件：已验证可读、顺序和日期。子功能：将每个词的本轮频次和日期入口分别入表。不适用条件：不接受原地更正。"""
        u = Counter(atoms(row.user))
        a = Counter(atoms(row.assistant))
        pos = len(self.rows)
        self.rows.append(row)
        self.time.append(when)
        self.tokens.append(frozenset(t for t in u if len(t) > 1 and t not in _WEAK))
        self.topics.append(themes(row.user))
        self.weight.append(salience(row.user))
        self.size += len(row.user)
        length = u.total() + a.total()
        self.lengths.append(length)
        self.total_terms += length
        for term in u.keys() | a.keys():
            self.posts[term].append((pos, u[term], a[term]))
        self.dates.append(dates)
        for d in dates:
            self.calendar[d.on].append((pos, d))

    def rewind(self, cut: int):
        """功能名：退回已知前缀。适用条件：本轮临时资料用完或失败。子功能：同步回退原件、词频、长度和日历。不适用条件：不涉及账本撤销。"""
        while len(self) > cut:
            row = self.rows.pop()
            for term in set(atoms(row.user)) | set(atoms(row.assistant)):
                self.posts[term].pop()
                if not self.posts[term]:
                    del self.posts[term]
            for d in self.dates.pop():
                self.calendar[d.on].pop()
                if not self.calendar[d.on]:
                    del self.calendar[d.on]
            self.time.pop()
            self.tokens.pop()
            self.topics.pop()
            self.weight.pop()
            self.size -= len(row.user)
            self.total_terms -= self.lengths.pop()

    def related(self, pos: int, keys: frozenset[str], limit: int) -> tuple[int, ...]:
        """功能名：联查补充原话。适用条件：原轮有可区分的共词。子功能：取最多十五个低频入口、按间隔及词权排序。不适用条件：不把重词当作同一件事。"""
        n = len(self)
        # 关联至少要两条原件。短窗口中的复查不能因相对频率上限低于两条而失效。
        maximum = min(max(2, n * 0.18 + 1), 380)
        seed = sorted(
            (len(self.posts[g]), g)
            for g in self.tokens[pos]
            if 1 < len(self.posts[g]) <= maximum
        )
        scores = defaultdict(float)
        for count, term in seed[:15]:
            w = log((n + 1) / (count + 0.5)) ** 1.7 * (1.65 if term in keys else 1)
            for i, f, _ in self.posts[term]:
                if i != pos and f:
                    scores[i] += w

        def rate(i):
            """功能名：计算关联候选分。适用条件：共词候选。子功能：限制长度及时间偏差。不适用条件：不据此推翻旧记录。"""
            gap = abs((self.time[i] - self.time[pos]).total_seconds())
            return (
                scores[i]
                / (2 + sqrt(1 + len(self.tokens[i]) / 12))
                * (
                    1
                    + 0.25 * self.weight[i]
                    + 0.45 / (1 + gap / 86400)
                    + 0.38 * (gap < 1800)
                )
            )

        return tuple(nlargest(limit, scores, key=rate))

    def due(self, q: Query) -> list[Due]:
        """功能名：查当天及晚间的次日约定。适用条件：日期有时区偏移。子功能：按天取原文、同日旁证和后续变动。不适用条件：跨偏移不猜当地日期。"""
        day = q.at.date()
        days = {day: 1.0}
        if q.at.hour >= 17:
            days[day + timedelta(days=1)] = 0.55
        candidates = {}
        for d, factor in days.items():
            for i, m in self.calendar.get(d, ()):
                if self.time[i].utcoffset() != q.at.utcoffset():
                    continue
                score = m.score * factor
                if score < 2.65:
                    continue
                score += min(2.4, len(self.tokens[i] & q.keys) * 0.8)
                if not self.tokens[i]:
                    score *= 0.75
                raw = self.rows[i].user
                if _STOPDATE.search(raw) and "改到" not in raw and "改在" not in raw:
                    score -= 1.5
                # 同轮同时提到两天时，今天优先于晚间预告。
                candidates.setdefault(i, (score, m))
        ranked = nlargest(9, candidates, key=lambda i: (candidates[i][0], i))
        result = []
        for i in ranked:
            score, m = candidates[i]
            links = self.related(i, q.keys, 7)
            if any(
                j in candidates
                and candidates[j][1].on == m.on
                and self.tokens[i] & self.tokens[j]
                for j in links
            ):
                score += 1.25
            result.append(Due(round(score, 3), i, m, links))
        return sorted(result, key=lambda x: (x.score, x.pos), reverse=True)

    def matches(self, q: Query) -> list[int]:
        """功能名：查找候选原轮。适用条件：可读的非空前缀。子功能：按词项倒排检索，以对话近况补入较弱线索。不适用条件：不代表全文之外的语义理解。"""
        n = len(self)
        avg = self.size / n
        extra = set()
        for i in range(max(n - 3, q.cut + 1), n + 1):
            extra.update(self.tokens[i] - q.keys)
        scores = defaultdict(float)
        strong = defaultdict(float)
        for term in list(dict.fromkeys(atoms(q.text))) + sorted(extra)[:80]:
            entries = self.posts.get(term)
            if not entries:
                continue
            idf = log((n + 1) / (len(entries) + 0.5))
            if term in _LOW or (idf < 0.75 and (len(term) == 1 or len(entries) > 1)):
                continue
            weight = idf**1.85
            if len(term) == 1:
                weight *= 0.55
            if term in _WEAK:
                weight *= 0.55
            if term in extra:
                weight *= 0.32 if len(q.keys) < 9 else 0.12
            for i, u, a in entries:
                if i > q.cut:
                    break
                # 自然联想沿用分角色的词频上限。显式查证使用同一倒排表的整轮频次。
                u, a = min(4, u), min(3, a)
                norm = 0.55 + 0.45 * len(self.rows[i].user) / max(10, avg)
                value = weight * (
                    1.85 * u / (u + 0.85 * norm)
                    if u
                    else 0.33 * 1.7 * a / (a + 0.7 * norm)
                )
                scores[i] += value
                if u and len(term) > 1 and term not in extra:
                    strong[i] = max(strong[i], value)
        likely = nlargest(260, scores, key=scores.get)
        for i in range(q.cut, max(0, q.cut - 70), -1):
            if (q.at - self.time[i]).total_seconds() > 90000:
                break
            if i in scores and i not in likely:
                likely.append(i)

        def rank(i):
            """功能名：对查询命中重排。适用条件：词项匹配。子功能：用话题、近期程度和原句信号调整。不适用条件：不判断记忆真假。"""
            age = (q.at - self.time[i]).total_seconds() / 86400
            overlap = len(self.topics[i] & q.topics)
            x = (
                (scores[i] + 0.4 * strong[i])
                * (1 + 0.24 * self.weight[i])
                * (1 + 0.25 * min(3, overlap))
            )
            return x * (1 + 2 / (1 + age) + 0.4 * (age <= 1)), i

        return sorted(likely, key=rank, reverse=True)

    def aliases(self, q: Query) -> dict[int, str]:
        """功能名：按同义线索另找候选。适用条件：可读的历史前缀。子功能：每个别称只查末尾二十个位置并核对用户原词。不适用条件：不扩展否定话题，不把同词当作事实。"""
        topics = explicit_topics(_LEXICON, _TOPICS, interpret(_KEEP.sub("", q.text)))
        if not topics:
            return {}
        related = {}
        for alias, topic in _LEXICON.names.items():
            if topic not in topics:
                continue
            for pos, user, _ in self.posts.get(alias[:2], ())[-20:]:
                if user and pos <= q.cut and alias in self.rows[pos].user:
                    related[pos] = alias
        return {pos: related[pos] for pos in sorted(related, reverse=True)[:6]}

    def rank(self, q: Query, dates: list[Due]) -> list[int]:
        """功能名：为同一场景里的近况、补充和旧约留位。适用条件：需要查旧话。子功能：按各路名次择优、只返回截止前位置。不适用条件：不改变原话和日期。"""
        base = self.matches(q) or (list(self.aliases(q)) if q.asked else [])
        scores = {i: 1 / (6 + k) for k, i in enumerate(base)}
        short = self.size / len(self) <= 60

        def reserve(i, weight):
            """功能名：按位置去重。适用条件：旧候选。子功能：各路取高。不适用条件：不引入临时对话的原件。"""
            if i <= q.cut:
                scores[i] = max(scores.get(i, 0), weight)

        for k, i in enumerate(base[:16]):
            for j in (i - 1, i + 1, i - 2, i + 2):
                if (
                    not 0 < j <= q.cut
                    or abs((self.time[i] - self.time[j]).total_seconds()) > 1800
                ):
                    continue
                u = self.rows[j].user
                if len(u) < 5:
                    continue
                common = self.tokens[i] & self.tokens[j]
                rare = sum(
                    len(self.posts[t]) < max(20, 0.02 * len(self)) for t in common
                )
                if (
                    rare and (rare >= 2 or self.tokens[j] & q.keys or _FOLLOW.search(u))
                ) or (
                    short and abs(i - j) == 1 and _FOLLOW.search(u) and _RICH.search(u)
                ):
                    reserve(j, (0.76 if abs(i - j) == 1 else 0.61) / (7 + k))
        recent = [i for i in base if (q.at - self.time[i]).total_seconds() < 86400]
        for k, i in enumerate(recent[:6]):
            reserve(i, 1 / (8 + 4 * k))
        for j in range(q.cut, max(0, q.cut - 16), -1):
            if (q.at - self.time[j]).total_seconds() < 90000 and (
                self.weight[j] >= 0.35
                or self.topics[j] & q.topics
                or self.tokens[j] & q.keys
            ):
                reserve(j, 1 / (13 + 2.5 * (q.cut - j)))
        for k, i in enumerate(base[:5]):
            for r, j in enumerate(self.related(i, q.keys, 4)):
                if self.tokens[j] & q.keys or self.weight[j] > 0.2:
                    reserve(j, 1 / (11 + 3 * k + 4 * r))
        for k, d in enumerate(dates):
            i = d.pos
            if d.score < 3.6:
                continue
            reserve(i, 1 / (2 + 2 * k))
            for r, j in enumerate(d.links[:4]):
                reserve(j, 1 / (7 + k * 3 + r * 3))
            for j in (i - 1, i + 1):
                if (
                    0 < j <= q.cut
                    and abs((self.time[j] - self.time[i]).total_seconds()) < 900
                ):
                    if (
                        _RICH.search(self.rows[j].user)
                        or self.tokens[i] & self.tokens[j]
                    ):
                        reserve(j, 1 / (12 + 4 * k))
        return sorted(scores, key=lambda i: (-scores[i], -i))
