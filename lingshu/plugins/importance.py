"""印象反映偏离程度，影响估计反映遗忘代价，两者供持有人分别回顾。"""

from __future__ import annotations

from collections import defaultdict, deque
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

from ..kernel.model import Note, check, key, number
from ..kernel.proof import View


@dataclass(frozen=True)
class Impression:
    novelty: float
    deviation: float | None
    low: float
    high: float
    previous: str | None
    cold: bool
    shared: int
    total: int


@dataclass(frozen=True)
class Impact:
    lost: tuple[str, ...]
    goal_cards: tuple[str, ...]
    duties: tuple[str, ...]
    keepsakes: tuple[str, ...]
    checks: tuple[str, ...]
    unpriced: tuple[str, ...]
    minutes: float
    acquisition: float | None


@dataclass(frozen=True)
class Segment:
    keys: tuple[str, ...]
    strongest: tuple[str, ...]
    peak: tuple[float, float] | None
    impact: Impact


def grams(text):
    """功能名：提取单条消息去空白后的不同相邻双字。
    适用条件：输入为一段已获准使用的文字。
    子功能：移除空白后按连续字符成对取集合，不足两字时保留原短串。
    不适用条件：不跨消息拼接，不判断语义等价或事实真伪。
    """
    s = "".join(text.split())
    return {s[i : i + 2] for i in range(max(1, len(s) - 1))}


# 同一块内每位代表一条旧消息。多层二进制位分别累计每条消息的交集大小。
_BLOCK = 1024
_DEFAULT_WEIGHT = 0.7


def _add(planes, mask):
    """功能名：将新命中加入同一块内各条消息的计数。
    适用条件：掩码中每一位对应一条既往消息，位面从低位排列。
    子功能：用按位交集找进位，异或更新当前位面，必要时扩展最高位。
    不适用条件：不跨块累计，不计重复出现的同一词项。
    """
    i = 0
    while mask and i < len(planes):
        carry = planes[i] & mask
        planes[i] ^= mask
        mask = carry
        i += 1
    if mask:
        planes.append(mask)


def _best(planes):
    """功能名：找出当前块里最高的重合数及最近位置。
    适用条件：各位面已经按消息位置对齐。
    子功能：从最高位到最低位保留最大前缀，取最终集合中最大的位序。
    不适用条件：没有命中时返回零和负一，不返回内容。
    """
    candidates = 0
    count = 0
    for pos in range(len(planes) - 1, -1, -1):
        high = planes[pos] if not candidates else candidates & planes[pos]
        if high:
            candidates = high
            count |= 1 << pos
    return count, candidates.bit_length() - 1


def _message(n: Note) -> bool:
    """功能名：判断一条记录是否参与原话印象比较。
    适用条件：输入为持有人视图中的记录。
    子功能：只选择日记中的自述消息。
    不适用条件：不把观察、转述和其他部件的正文混作先前原话。
    """
    return n.part == "diary" and n.kind == "message" and n.origin == "stated"


def _bounds(
    total: int, shared: int, deviation: float | None, weight: float
) -> tuple[float, float, float]:
    """功能名：计算新颖度和印象分数的上下界。
    适用条件：当前消息有非空词项集合，给定单条最大重合数、个人偏差和词面权重。
    子功能：以未重合比例计算词面项，偏差已知就取单值，未知时保留剩余权重的整个范围，分数按百分制舍入。
    不适用条件：不拿外在表达替代内在偏差，不把分数解释为事实可信度。
    """
    novelty = (total - shared) / total
    start = novelty * weight
    rest = 1 - weight
    low = start if deviation is None else start + rest * deviation
    high = start + rest if deviation is None else low
    return novelty, round(100 * low, 6), round(100 * high, 6)


def message_floor(view: View, target: str) -> float | None:
    """功能名：仅为一份当前可读原话计算默认印象下界。
    适用条件：持有人对明确版本提交使用反馈，目标仍在本次可读集合中。
    子功能：按登记顺序与先前自述逐条比较，保留最大的单条重合量，到目标或完全重合就停止，其他原件返回空。
    不适用条件：不计算整份日记的峰值或遗忘代价，不拼接不同原话的匹配，不用后来的消息评分。
    """
    check(key(target) and target in view.readable(), "missing_target")
    note = view.live[target]
    if not _message(note):
        return None
    terms = grams(note.body)
    shared = 0
    for row in view.history:
        prior = row.note
        if prior.id == target:
            break
        if _message(prior):
            shared = max(shared, len(terms & grams(prior.body)))
            if shared == len(terms):
                break
    return _bounds(len(terms), shared, note.feeling.deviation, _DEFAULT_WEIGHT)[1]


class Deviation:
    """宿主按顺序提供同一发言人已获准使用的消息。"""

    def __init__(self, word_weight=_DEFAULT_WEIGHT):
        """功能名：启动一条自述消息流的偏差统计。
        适用条件：词面信息权重在零至一之间。
        子功能：记录本次权重，准备空的分块倒排表和顺序表。
        不适用条件：不在不同持有人或无关会话之间自动复用旧索引。
        """
        check(number(word_weight, 1), "weight")
        self.weight = word_weight
        self.index = defaultdict(dict)
        self.sequence = []

    def next(self, id, body, feeling):
        """功能名：算出当前消息的印象并纳入后续比较。
        适用条件：宿主按已授权顺序提供编号、原话与个人感受。
        子功能：按词项汇总每条早先消息的重合量，并列选最近一次，计算印象区间后才登记当前消息。
        不适用条件：不借用后续消息，不将整个历史的词项并集当作一条原话。
        """
        tokens = grams(body)
        counts = defaultdict(list)
        for token in tokens:
            for block, bits in self.index[token].items():
                _add(counts[block], bits)
        best, tie = 0, None
        for block, planes in counts.items():
            strength, position = _best(planes)
            index = block * _BLOCK + position
            if strength > best or (strength == best and (tie is None or index > tie)):
                best, tie = strength, index
        e = feeling.deviation
        n, low, high = _bounds(len(tokens), best, e, self.weight)
        out = Impression(
            n,
            e,
            low,
            high,
            None if tie is None else self.sequence[tie],
            not self.sequence,
            best,
            len(tokens),
        )
        block, offset = divmod(len(self.sequence), _BLOCK)
        bit = 1 << offset
        for token in tokens:
            posting = self.index[token]
            posting[block] = posting.get(block, 0) | bit
        self.sequence.append(id)
        return out


def consequences(view: View, removed: frozenset[str]) -> Impact:
    """功能名：估计一组记忆缺失对当前决策的影响。
    适用条件：拟移除编号均在本次有效范围，反证和控制记录保持不变。
    子功能：单列目标卡，重算失去支撑的目标及相关角色，估计重建与复核的净时间差、维护开销和取得成本。
    不适用条件：不删除记录，不把未计价目标的损失当作已知零，不承诺真实节省时间。
    """
    check(removed <= view.live.keys(), "outside_view")
    # 估算时保持问题不变。丢失目标卡和丢失支撑目标的最后一套依据分别记录。
    goals = frozenset(k for k in removed if view.live[k].kind == "goal")
    lost = view.lost(removed - goals)
    affected = sorted(lost)

    def roles(r):
        """功能名：在受影响的记录中找出指定职责。
        适用条件：已有直接移除和间接失去支撑的编号。
        子功能：合并两组编号，排序后按角色筛选。
        不适用条件：不扩大影响范围，不修改任何职责。
        """
        return tuple(k for k in sorted(lost | removed) if view.live[k].role == r)

    net = Fraction(0)
    unknown = []
    for k in affected:
        n = view.live[k]
        if n.kind != "goal":
            continue
        c = n.cost
        if None in (c.rebuild, c.verify, c.chance):
            unknown.append(k)
        else:
            net += Fraction(str(c.chance)) * (
                Fraction(str(c.rebuild)) - Fraction(str(c.verify))
            )
    net -= sum(Fraction(str(view.live[k].cost.maintenance)) for k in removed)
    first = [view.live[k].cost.acquisition for k in sorted(removed)]
    acquisition = round(sum(first), 6) if first and None not in first else None
    return Impact(
        tuple(affected),
        tuple(sorted(goals)),
        roles("duty"),
        roles("personal"),
        roles("review"),
        tuple(unknown),
        round(float(net), 6),
        acquisition,
    )


def _check_score(result: Impression, note: Note, seen: Collection[str]) -> None:
    """功能名：核对替换评分器返回的印象。
    适用条件：已有当前原话和此前参加评分的编号集合。
    子功能：核对区间、原始偏差、首次标记、计数与先前来源，拒绝用外在表现填充未知偏差。
    不适用条件：只验证字段和归属，不重新计算或认证外部算法的分数。
    """
    check(
        type(result) is Impression
        and number(result.novelty, 1)
        and number(result.low, 100)
        and number(result.high, 100)
        and result.low <= result.high
        and (result.deviation is None or number(result.deviation, 1))
        and result.deviation == note.feeling.deviation
        and type(result.cold) is bool
        and result.cold == (not seen)
        and type(result.shared) is int
        and type(result.total) is int
        and 0 <= result.shared <= result.total
        and result.total > 0
        and (result.previous is None) == (result.shared == 0)
        and (
            result.previous is None or key(result.previous) and result.previous in seen
        ),
        "score",
    )


class Review:
    """只回顾一份快照。分数不能用来授予资格、设定情绪或批准披露。"""

    def __init__(self, view: View, *, scorer=None, _cache=None, _event=None):
        """功能名：为当前视图建立消息印象及日期、事项索引。
        适用条件：输入为一份持有人视图，可替换整条消息流的评分器。
        子功能：按本次可见历史先后评分并核对输出，只为在用版本记分，按查看时区和事项分组。
        不适用条件：不授予额外读取资格，不根据印象分数自动遗忘或执行操作。
        """
        self.view = view
        self.scores = {}
        self.by_day = defaultdict(list)
        self.by_event = defaultdict(list)
        scorer = Deviation() if scorer is None else scorer
        seen = set()
        if _cache is not None:
            _cache.prepare(view, _event)
        for entry in view.history:
            n = entry.note
            if _cache is not None:
                if entry.state != "live" or n.event != _event:
                    continue
                if _message(n):
                    self.scores[n.id] = _cache.values[n.id]
            elif _message(n):
                result = scorer.next(n.id, n.body, n.feeling)
                _check_score(result, n, seen)
                seen.add(n.id)
                if entry.state == "live":
                    self.scores[n.id] = result
            if entry.state != "live":
                continue
            self.by_day[
                n.occurred.astimezone(view.horizon.valid_at.tzinfo).date()
            ].append(n.id)
            self.by_event[n.event].append(n.id)

    def segment(self, ids: Iterable[str]) -> Segment:
        """功能名：估计选中记录的印象峰值与移除影响。
        适用条件：输入为同一视图中的记录编号，可含无印象分的条目。
        子功能：按出现顺序去重，取最高下界和最高上界，保留有可能达到峰值的编号，再按整组计算影响。
        不适用条件：不把缺分视为零分，不把单条代价简单相加。
        """
        ids = tuple(dict.fromkeys(ids))
        scores = {k: self.scores[k] for k in ids if k in self.scores}
        bounds = None
        strongest = ()
        if scores:
            bounds = (
                max(s.low for s in scores.values()),
                max(s.high for s in scores.values()),
            )
            strongest = tuple(k for k, s in scores.items() if s.high >= bounds[0])
        return Segment(ids, strongest, bounds, consequences(self.view, frozenset(ids)))

    def day(self, day: date):
        """功能名：汇总指定日期的当前记录。
        适用条件：以本次查看时区确定日界。
        子功能：取得当天编号集合，统一计算印象区间和影响。
        不适用条件：不使用机器本地日界，不以获知日替代事件发生日。
        """
        return self.segment(self.by_day.get(day, ()))

    def event(self, name: str, *, day: date | None = None):
        """功能名：汇总一个事项或该事项的某一天。
        适用条件：提供事项名称，可以附加日期限制。
        子功能：先选事项，再按需与当天编号求交，统一进行分组回顾。
        不适用条件：不按相似名称合并事项，不猜测跨日经历。
        """
        ids = self.by_event.get(name, ())
        if day is not None:
            valid = set(self.by_day.get(day, ()))
            ids = [k for k in ids if k in valid]
        return self.segment(ids)


@dataclass(frozen=True)
class Value:
    novelty: float | None
    acquisition: float | None
    rebuild: float | None
    reuse_sources: int
    critical: bool
    priority: int
    reason: str

    @property
    def grade(self) -> str:
        """功能名：返回可解释的分级。适用条件：当前事项已测量。
        子功能：把顺序映射为可展示的等级。不适用条件：不代表事实概率。
        """
        return ("unknown", "routine", "useful", "high", "critical")[self.priority]


def assess(view: View, event: str) -> dict[str, Value]:
    """功能名：给事项内有完整依据的当前版本逐项估值。
    适用条件：部件和双时间已固定，只用本事项可读原件。
    子功能：比较同类前文，折算取得与重建分钟，按来源去重直接复用，沿必经前提传递损失等级。
    不适用条件：词面差异不等于信息比特，依赖次数不证明外部迁移成功，未标关键不等于无风险。
    """
    return ValueCache().evaluate(view, event)


class _Prefix:
    """同一个服务串行持有一个可重用的评分前缀。"""

    def _resume(self, binding, notes):
        """功能名：定位可续算的消息。适用条件：同范围、同一有序前缀。
        子功能：前缀变化则重建，开始计算前作废旧绑定。不适用条件：跳过当前可见性判断。
        """
        if self.binding != binding or notes[: len(self.prefix)] != self.prefix:
            self.__init__()
        self.binding = None
        return len(self.prefix)


class ImpressionCache(_Prefix):
    """详情保留跨事项的先前自述，对当前事项最后一条之后的消息不做预测。"""

    def __init__(self):
        """功能名：清空详情印象。适用条件：单一授权窗口。
        子功能：分开历史印象与当前可读五维价值。不适用条件：跨用户保留评分。
        """
        self.binding = None
        self.prefix = ()
        self.stream = Deviation()
        self.values = {}

    def prepare(self, view, event):
        """功能名：计算事项所需的印象前缀。适用条件：持有人详情。
        子功能：既往自述含旧版，按实际顺序增算；短查询不缩掉已核对的相同前缀。
        不适用条件：用同名事项替代消息内容或把评分当权限。
        """
        binding = view.scope, view.enabled, view.horizon.subject
        notes = []
        end = 0
        for row in view.history:
            if _message(row.note):
                notes.append(row.note)
                if row.note.event == event and row.state == "live":
                    end = len(notes)
        notes = tuple(notes[:end])
        if self.binding == binding and self.prefix[:end] == notes:
            return
        start = self._resume(binding, notes)
        for n in notes[start:]:
            result = self.stream.next(n.id, n.body, n.feeling)
            _check_score(result, n, self.values)
            self.values[n.id] = result
        self.prefix, self.binding = notes, binding


class ValueCache(_Prefix):
    """只持有一个范围的可读序列。一个缓存由同一服务串行使用。"""

    def __init__(self) -> None:
        """功能名：初始化五维评分。适用条件：每个读取会话独占。
        子功能：分开保存可见前缀、双字索引和最终分级。不适用条件：不持久化原文或权限。
        """
        self.binding = self.editions = None
        self.prefix = ()
        self.streams = defaultdict(Deviation)
        self.values = {}

    def evaluate(self, view: View, event: str) -> dict[str, Value]:
        """功能名：增量评估当前可读集合。适用条件：已重新取得通过时间检查的视图。
        子功能：相同投影直接复用，纯追加复用前文，含依赖时重新传播等级，前缀变化则重算。
        不适用条件：不以同名、条数或旧权限断言集合相同。
        """
        binding = (view.scope, event, view.enabled, view.horizon.subject)
        if self.binding == binding and self.editions is view.editions:
            return self.values
        ready = view.readable(event)
        notes = tuple(row.note for row in view.history if row.note.id in ready)
        start = self._resume(binding, notes)
        if len(notes) > start:
            fresh = {}
            for n in notes[start:]:
                stream = self.streams[n.part, n.kind, n.origin]
                d = stream.next(n.id, n.body, n.feeling)
                fresh[n.id] = None if d.cold else d.novelty
            if any(n.paths for n in notes):
                novelty = {k: v.novelty for k, v in self.values.items()}
                novelty.update(fresh)
                self.values = _dependencies(view, notes, ready, novelty)
            else:
                extra = {}
                for n in notes[start:]:
                    info = fresh[n.id]
                    critical = n.role == "duty" or "生存关键" in n.tags
                    extra[n.id] = Value(
                        info,
                        n.cost.acquisition,
                        n.cost.rebuild,
                        0,
                        critical,
                        *_grade(n, info, 0, critical),
                    )
                self.values = {**self.values, **extra}
        self.prefix = notes
        self.binding = binding
        self.editions = view.editions
        return self.values


def _dependencies(
    view: View,
    notes: tuple[Note, ...],
    ready: frozenset[str],
    novelty: dict[str, float | None],
) -> dict[str, Value]:
    """功能名：复核五维估值的关系部分。适用条件：顺序评分已完成，存在有向依据。
    子功能：重新查齐替代路径、直接使用者和关键前提，兼顾新增依据对旧结论的影响。
    不适用条件：不按访问热度推断依赖。
    """
    users = defaultdict(set)
    required = {}
    critical = set()
    for n in notes:
        if n.role == "duty" or "生存关键" in n.tags:
            critical.add(n.id)
        paths = [set(path) for path in n.paths if ready.issuperset(path)]
        if paths and not n.root:
            required[n.id] = set.intersection(*paths)
            for dep in set.union(*paths):
                if view.live[dep].source != n.source:
                    users[dep].add(n.source)

    pending = deque(critical)
    while pending:
        for dep in required.get(pending.popleft(), ()):
            if dep not in critical:
                critical.add(dep)
                pending.append(dep)

    result = {}
    for k, info in novelty.items():
        note = view.live[k]
        cost = note.cost
        count = len(users[k])
        tier, reason = _grade(note, info, count, k in critical)
        result[k] = Value(
            info,
            cost.acquisition,
            cost.rebuild,
            count,
            k in critical,
            tier,
            reason,
        )
    return result


def _grade(note: Note, info: float | None, count: int, critical: bool) -> tuple[int, str]:
    """功能名：按可核对的优先条件分级。适用条件：同一可读版本的五个维度。
    子功能：先保护责任、标注和重建代价，首次取得成本只作次级线索。不适用条件：不以缺测认定低价值。
    """
    cost = note.cost
    if critical:
        return 4, "critical" if note.role == "duty" or "生存关键" in note.tags else "critical_dependency"
    if "重要" in note.tags:
        return 3, "marked"
    if cost.rebuild is not None and cost.rebuild >= 60:
        return 3, "rebuild"
    if count:
        return (3 if count >= 2 else 2), "reuse"
    if cost.rebuild is not None and cost.rebuild >= 15:
        return 2, "rebuild"
    if cost.acquisition is not None and cost.acquisition >= 60:
        return 2, "acquisition"
    if info is not None and info >= 0.8:
        return 2, "novelty"
    if info is None and cost.rebuild is None and cost.acquisition is None:
        return 0, "unknown"
    return 1, "routine"
