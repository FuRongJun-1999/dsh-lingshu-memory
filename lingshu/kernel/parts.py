"""Explicit, replaceable part readers. Plugins only propose rankings within their own view."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import datetime
from types import MappingProxyType
from typing import Callable, Protocol

from framework.review_bundle import Budget, Node, read_bundle

from .ledger import Ledger, Store, check_batch, digest, original_key, scheduled
from .model import (
    Change,
    Horizon,
    Receipt,
    Rejected,
    Scope,
    check,
    instant,
    key,
    keys,
    number,
    text,
)
from .proof import View
from .turn_reads import ProjectionWindow, ReadBudget


@dataclass(frozen=True)
class Document:
    id: str
    kind: str
    title: str
    body: str
    event: str
    tags: tuple[str, ...]
    occurred: datetime
    due: datetime | None
    role: str
    subject: str | None = None


@dataclass(frozen=True)
class Query:
    phrase: str
    limit: int = 6
    max_bytes: int = 4096
    inspect: bool = False
    history: bool = False

    def __post_init__(self):
        """功能名：核对查询内容、结果上限和查阅模式。
        适用条件：上层提交查询字词、条数、正文预算与查看选项。
        子功能：检查字词和数值范围，要求查历史时同时打开检查模式。
        不适用条件：本层允许零预算和空词，不能代替宿主更严格的输入限制。
        """
        check(
            type(self.phrase) is str and (not self.phrase or text(self.phrase, 256)),
            "query",
        )
        check(
            type(self.limit) is int
            and 0 <= self.limit <= 100
            and type(self.max_bytes) is int
            and 0 <= self.max_bytes <= 262144,
            "budget",
        )
        check(
            type(self.inspect) is bool
            and type(self.history) is bool
            and (not self.history or self.inspect),
            "query",
        )


@dataclass(frozen=True)
class Slot:
    """A leaf may require a real observation or method, not just an adjacent title."""

    key: str
    part: str
    kinds: tuple[str, ...] = ()
    origins: tuple[str, ...] = ()
    same_event: bool = False

    def __post_init__(self):
        """功能名：核对任务需要的材料槽。
        适用条件：给定槽名、所属部件、允许的种类和来源。
        子功能：拒绝保留名和非法标识，检查事项限制为布尔值。
        不适用条件：不核对对应部件当前是否启用。
        """
        check(
            key(self.key)
            and self.key != "group"
            and key(self.part)
            and self.part != "group"
            and keys(self.kinds)
            and keys(self.origins)
            and type(self.same_event) is bool,
            "slot",
        )

    def accepts(self, n, phrase):
        """功能名：判断材料能否填入指定槽。
        适用条件：已按槽所属部件选择候选。
        子功能：逐项检查种类、来源，按需要求事项与查询完全相同。
        不适用条件：不做近义扩展，也不代替权限或证据核对。
        """
        return (
            (not self.kinds or n.kind in self.kinds)
            and (not self.origins or n.origin in self.origins)
            and (not self.same_event or n.event == phrase)
        )


@dataclass(frozen=True)
class Plan:
    nodes: tuple[Node, ...]
    slots: tuple[Slot, ...]

    def __post_init__(self):
        """功能名：核对阅读计划中的槽表。
        适用条件：任务提供一组有名称的材料要求。
        子功能：确认槽类型、名称合法且互不重复。
        不适用条件：不展开节点或判断现有预算够不够。
        """
        check(
            type(self.slots) is tuple
            and all(type(s) is Slot for s in self.slots)
            and keys(tuple(s.key for s in self.slots)),
            "slots",
        )


@dataclass(frozen=True)
class Match:
    id: str
    score: float
    candidate_only: bool = False


@dataclass(frozen=True)
class Hit:
    document: Document
    belief: str
    use: str
    score: float


class Reader(Protocol):
    api: int
    part: str
    label: str
    kinds: tuple[str, ...]

    def rank(
        self, phrase: str, candidates: tuple[Document, ...], at: datetime
    ) -> tuple[Match, ...]:
        """功能名：约定部件排序入口。
        适用条件：内核只传递当前候选文档、查询和生效时点。
        子功能：读取器按自身规则返回编号、分值与候选限制。
        不适用条件：不能自行加载其他资料，匹配也不授予执行许可。
        """
        ...


@dataclass(frozen=True)
class Result:
    status: str
    hits: tuple[Hit, ...] = ()
    matched: int = 0
    bytes_used: int = 0
    omitted: int = 0
    # Review material is never returned as ordinary usable evidence.
    disputes: int = 0
    reviews: tuple[tuple[Hit, ...], ...] = ()
    evidence_count: int = 0
    duplicates: int = 0
    weak: int = 0
    review_limited: bool = False
    ranked: int = 0
    review_outside: bool = False


@dataclass(frozen=True)
class Selection:
    """An owner-side narrowing of one projection. Never a grant to read."""

    view: View
    ids: frozenset[str]

    def __post_init__(self):
        """功能名：把筛选出的编号绑定到一个视图。
        适用条件：已有当前视图和不可变的候选编号集合。
        子功能：检查集合类型以及所有编号是否都在该视图中。
        不适用条件：只能缩小候选范围，不能扩大授权，也不能沿用到另一视图。
        """
        check(
            type(self.view) is View
            and type(self.ids) is frozenset
            and self.ids <= self.view.editions.keys(),
            "selection",
        )


class Registry:
    """Installed readers are trusted Python. Record content can never name code to import."""

    def __init__(self, readers: tuple[Reader, ...]):
        """功能名：登记可替换的部件读取器。
        适用条件：宿主已选好一组可信的本地读取器。
        子功能：检查接口版本、部件名、种类、显示名、排序入口及重名情况，建立只读映射。
        不适用条件：不能按记忆正文动态加载代码，也不隔离不可信的插件。
        """
        check(type(readers) is tuple and len(readers) <= 32, "plugin")
        slots = {}
        for r in readers:
            check(
                all(hasattr(r, k) for k in ("api", "part", "label", "kinds", "rank")),
                "plugin",
            )
            check(
                type(r.api) is int
                and r.api == 1
                and key(r.part)
                and r.part != "group"
                and text(r.label, 40)
                and keys(r.kinds)
                and r.kinds
                and callable(r.rank)
                and (
                    getattr(r, "review_rank", None) is None or callable(r.review_rank)
                ),
                "plugin",
            )
            names = getattr(r, "kind_labels", ())
            check(
                type(names) is tuple
                and all(
                    type(pair) is tuple
                    and len(pair) == 2
                    and pair[0] in r.kinds
                    and text(pair[1], 40)
                    for pair in names
                )
                and len(dict(names)) == len(names),
                "plugin_labels",
            )
            check(r.part not in slots, "duplicate_part")
            slots[r.part] = r
        self._route = None
        self.readers = MappingProxyType(slots)
        self.enabled = frozenset((r.part, k) for r in readers for k in r.kinds)

    def replace(self, reader):
        """功能名：在新注册表替换一个读取器。
        适用条件：部件名称已在原表登记。
        子功能：保留其他读取器及顺序，重建时统一核对接口。
        不适用条件：不能借替换添加未登记部件或修改旧注册表。
        """
        check(reader.part in self.readers, "unknown_part")
        return Registry(
            tuple(reader if k == reader.part else r for k, r in self.readers.items())
        )

    def subset(self, names):
        """功能名：按指定顺序启用部分读取器。
        适用条件：给出已登记且不重复的部件名元组。
        子功能：核对名称后创建仅含所选部件的注册表。
        不适用条件：不自动补入缺失部件，也不放宽使用者范围。
        """
        check(
            type(names) is tuple and keys(names) and set(names) <= self.readers.keys(),
            "unknown_part",
        )
        registry = Registry(tuple(self.readers[k] for k in names))
        registry._route = self._route
        return registry


def document(n, subject=None):
    """功能名：生成交给排序器的文档。
    适用条件：上层已选好一条允许进入候选池的记录。
    子功能：复制编号、种类、题名、正文、事项、标签和时间等检索字段，附带适用对象。
    不适用条件：不传完整账本或证据图，也不自行决定能否公开。
    """
    return Document(
        n.id,
        n.kind,
        n.title,
        n.body,
        n.event,
        n.tags,
        n.occurred,
        n.due,
        n.role,
        subject,
    )


@dataclass(frozen=True, slots=True, repr=False)
class Upcoming:
    """只给日程预览的未生效条目。没有正文、来源、标签或依据。"""

    id: str
    kind: str
    title: str
    event: str
    occurred: datetime
    due: datetime | None
    until: datetime | None


@dataclass(frozen=True, repr=False)
class EditBasis:
    """供受信持有人命令重建一批变更。重试所用的历史不能作为当前读取结果。"""

    ledger: Ledger
    view: View
    known: datetime
    replay: bool


def _route_key(registry, part, query, view, within, wide_key=None):
    """功能名：界定一条可复用的检索定位。
    适用条件：内置排序器，投影、持有人和账本由文件端口绑定。
    子功能：区分问句、时效、预算、模式和精确筛选集，不留存原始查询文字。
    不适用条件：外部排序、端口不能精确区分的大集合或检索计划中的特殊约束。
    """
    if registry._route is None:
        return None
    subset = None
    if within is not None:
        if len(within.ids) == len(view.editions):
            subset = "all"
        elif len(within.ids) <= 4096:
            subset = within.ids
        else:
            subset = wide_key(view, within.ids) if wide_key is not None else None
            if subset is None:
                return None
    return (
        registry._route(query.phrase),
        part,
        digest(query.phrase),
        query.limit,
        query.max_bytes,
        query.inspect,
        query.history,
        subset,
    )


@dataclass(frozen=True)
class _Page:
    """只在同一时态投影内重用的紧凑定位。"""

    stats: Result
    groups: tuple
    instant: str | None
    rerank: frozenset | None


def _addresses(result, view, docs, proposals, instant):
    """功能名：压缩热查询的定位信息。
    适用条件：内置排序刚完成，未开始热度调序。
    子功能：保留编号、分值、候选标记及统计，时效性排序还要保留完整的小候选集。
    不适用条件：保存正文、授权或把上一轮前几名当成全部候选。
    """
    groups = (result.hits, *result.reviews)
    routes = tuple(
        tuple((hit.document.id, hit.score, hit.use == "candidate") for hit in group)
        for group in groups
    )
    # 新近度会改变相对顺序，但不会改变词面候选；必须把预算外、去重前的候选也带回。
    rerank = None
    if instant is not None and len(proposals) <= 512:
        pool = {m.id for m in proposals}
        for k in tuple(pool):
            group = view.disputes.get(k)
            if group:
                if len(group) > 512:
                    break
                pool.update(group.intersection(docs))
                if len(pool) > 512:
                    break
        else:
            rerank = frozenset(pool)
    return _Page(replace(result, hits=(), reviews=()), routes, instant, rerank)


def _hit(view, doc, score, candidate):
    """功能名：统一判定普通和热定位命中的交付状态。
    适用条件：同一投影的已选版本。
    子功能：按当前证明、争议和候选标记区分可用、待核或仅作线索。
    不适用条件：将分值或热度作为可信度。
    """
    proof = view.proofs.get(doc.id)
    use = proof.use if proof else view.editions[doc.id].state
    if doc.id in view.disputes:
        use = "review"
    elif candidate:
        use = "candidate"
    return Hit(doc, proof.belief if proof else "unknown", use, score)


def _reopen(plan, view, query, within):
    """功能名：在原投影中按热定位重新取材。
    适用条件：范围、版本、时间窗口和查询条件均相同。
    子功能：逐项复查筛选、可读状态、争议和证明，按当前版本重建条目。
    不适用条件：直接交付上一次的正文或免除后续原件复核。
    """
    groups = []
    for group in plan.groups:
        hits = []
        for key, score, candidate in group:
            check(within is None or key in within.ids, "selection")
            check(
                query.inspect or key in view.disputes or key in view.readable(),
                "selection",
            )
            row = view.editions[key]
            hits.append(_hit(view, document(row.note, row.subject), score, candidate))
        groups.append(tuple(hits))
    return replace(plan.stats, hits=groups[0], reviews=tuple(groups[1:]))


class Engine:
    """Local owner operations. One already-bound scope per engine. No implicit output grants."""

    def __init__(self, store: Store, scope: Scope, registry: Registry, *, paused=False):
        """功能名：组装单一范围的记忆引擎。
        适用条件：已选定存储端口、范围、部件表和暂停状态。
        子功能：检查范围一致、部件表和暂停标志类型，保存本实例的依赖。
        不适用条件：不替换存储持有人，不从外部自动选择范围。
        """
        check(type(scope) is Scope and store.scope == scope, "scope")
        check(type(registry) is Registry and type(paused) is bool, "configuration")
        self.scope = scope
        self._probe = None
        self.registry = registry
        self.store = store
        self.paused = paused

    def check_active(self, scope: Scope) -> None:
        """功能名：检查当前会话能否访问指定范围。
        适用条件：已由本机宿主绑定范围，读取、写入或检查索引提示前。
        子功能：拒绝暂停、范围类型不符和存储绑定改变，不读取账本。
        不适用条件：不能判断具体原件的可读性或代替宿主授权。
        """
        check(not self.paused, "paused")
        check(type(scope) is Scope and self.scope == scope == self.store.scope, "scope")

    def revision_hint(self):
        """功能名：为联想索引取得可选的变动提示。
        适用条件：当前范围可用，宿主需要判断是否值得重新找线索。
        子功能：在内核内查询可选的存储能力，不支持时返回空值。
        不适用条件：提示相同不能证明内容仍然可交付，返回材料前必须重新核对。
        """
        self.check_active(self.scope)
        hint = getattr(self.store, "revision_hint", None)
        return hint() if callable(hint) else None

    def _load(self, *, budget: ReadBudget | None = None):
        """功能名：按当前范围加载账本。
        适用条件：引擎需要生成视图或复查既有视图。
        子功能：先核对暂停和存储绑定，按要求使用限额端口，再复核返回的账本范围。
        不适用条件：暂停时不读取，错误范围不能作为空库继续执行。
        """
        self.check_active(self.scope)
        if budget is None:
            log = (self._probe or self.store).read()
        else:
            read = getattr(self.store, "read_bounded", None)
            check(callable(read), "input_unavailable")
            budget.reads += 1
            log = read(budget)
        check(log.scope == self.scope, "scope")
        return log

    def snapshot(
        self,
        horizon,
        *,
        budget: ReadBudget | None = None,
        window: ProjectionWindow | None = None,
    ):
        """功能名：把一份账本固定到指定时点和部件。
        适用条件：调用者提供已经校验过的双时间截点。
        子功能：加载同一范围账本，限额即时查询可在核验后复用投影，其他查询重新生成。
        不适用条件：视图不保证之后仍新鲜，交付前需要重新核对。
        """
        check(type(horizon) is Horizon, "horizon")
        if budget is not None:
            check(
                type(budget) is ReadBudget
                and (window is None or type(window) is ProjectionWindow),
                "budget",
            )
            return (window or ProjectionWindow()).snapshot(
                self._load(budget=budget), horizon, self.registry.enabled, budget
            )
        check(window is None, "budget")
        log = self._load()
        if self._probe is not None:
            return self._probe.routes.project(log, horizon, self.registry.enabled)
        return View(log, horizon, self.registry.enabled)

    def current_projection(self, now: datetime, window: ProjectionWindow) -> View:
        """功能名：获取可复用的当前查询投影。
        适用条件：内部普通调阅已固定宿主时钟，使用同一时点检查已知与生效状态。
        子功能：索引端口自己管理时窗，普通账本先核对范围再按版本和时间复用。
        不适用条件：不代替限额读取、历史查询或交付时的版本复核。
        """
        horizon = Horizon(now, now)
        if self._probe is not None:
            return self.snapshot(horizon)
        check(type(window) is ProjectionWindow, "budget")
        return window.snapshot(
            self._load(),
            horizon,
            self.registry.enabled,
            ReadBudget(max_changes=1048576),
        )

    def schedule_view(
        self, *, expected: str, now: datetime
    ) -> tuple[View, tuple[Upcoming, ...]]:
        """功能名：从同一版本取得当前视图和到时可能生效的预告。
        适用条件：本机持有人按当前时刻读取日程，指定提交版本。
        子功能：只预览启用日程的联系人约定与承诺，取出名称、时间及识别字段，保留原视图。
        不适用条件：预告不作当前证据，不包含未来正文，交付结果前仍需复核版本。
        """
        log = self._load()
        check(log.head == expected, "stale_snapshot")
        view = View(log, Horizon(now, now), self.registry.enabled)
        enabled = view.enabled
        eligible = enabled & {("contacts", "promise"), ("contacts", "agreement")}
        if ("contacts", "schedule") not in enabled or not eligible:
            return view, ()
        return view, tuple(
            Upcoming(n.id, n.kind, n.title, n.event, n.occurred, n.due, n.until)
            for n in scheduled(log, now, eligible)
        )

    def activity_view(
        self, event: str, since: datetime, now: datetime
    ) -> tuple[View, dict]:
        """功能名：在单一视图内统计事项变更。
        适用条件：本机持有人查看截至现在、按获知时间划分的登记活动。
        子功能：只统计本事项历史中仍可核对的普通版本。新增、纠正、转入归档分开计数，恢复后再归档另计。
        不适用条件：统计已撤回、部件停用、另一事项或管理记录，不交付隐藏原文。
        """
        check(
            text(event, 96) and instant(since) and instant(now) and since <= now,
            "period",
        )
        log = self._load()
        view = View(log, Horizon(now, now), self.registry.enabled)
        counted = {row.note.id: row for row in view.history if row.note.event == event}
        totals = {"added": 0, "corrected": 0, "archived": 0}
        archived = set()
        for commit in log.commits:
            if commit.known > now:
                continue
            recent = commit.known >= since
            for change in commit.changes:
                if change.op == "archive" and change.target in counted:
                    if recent and change.target not in archived:
                        totals["archived"] += 1
                    archived.add(change.target)
                elif change.op == "restore":
                    archived.discard(change.target)
                elif recent and change.note and change.note.id in counted:
                    if change.op == "add":
                        totals["added"] += 1
                    elif change.op == "correct" and counted[change.note.id].corrected:
                        totals["corrected"] += 1
        return view, totals

    def empty_head(self) -> str:
        """功能名：核实首次初始化所需要的空账本版本。
        适用条件：本机持有人准备向尚未使用的范围写入起始材料。
        子功能：复核范围和暂停状态，没有任何历史提交才返回起点摘要。
        不适用条件：全被撤回或全部不可见仍然有历史，不得视作空库。
        """
        log = self._load()
        check(not log.commits, "not_empty")
        return log.head

    def submitted_at(self, token: str) -> datetime | None:
        """功能名：按令牌查找本机首次提交时刻。
        适用条件：持有人重建只依赖时钟的固定变更，需避免跨日重试改变批次。
        子功能：按当前范围和暂停设置加载账本，核对令牌，只返回原时刻或空值。
        不适用条件：不能证明本次内容相同，不交付原件，依赖旧状态的编辑用 submit_edit。
        """
        log = self._load()
        prior = log.lookup(token)
        if prior["status"] == "committed":
            return log.commits[prior["revision"] - 1].known
        return None

    def submit_initial(
        self,
        build: Callable[[EditBasis], tuple[Change, ...]],
        *,
        expected: str,
        token: str,
        known: datetime,
    ) -> Receipt:
        """功能名：按当前状态准备一次固定编号的初始化。
        适用条件：可信本机代码必须检查现在是否已经载入，重复载入应直接拒绝。
        子功能：按同一账本构造变更，检查版本和令牌，拒绝准备期间其他窗口抢先提交的重复回执。
        不适用条件：构造函数只核对和准备，不外发材料或写入。可重放的编辑用 submit_edit。
        """
        check(callable(build), "configuration")
        log = self._load()
        prior = log.lookup(token)
        view = View(log, Horizon(known, known), self.registry.enabled)
        # 同一练习再次载入，应先由构造函数明确指出当前已有的固定编号。
        changes = build(EditBasis(log, view, known, False))
        check(log.head == expected, "stale_snapshot")
        check(prior["status"] == "unknown", "token_conflict")
        receipt = self.submit(changes, expected=expected, token=token, known=known)
        check(not receipt.duplicate, "token_conflict")
        return receipt

    def submit_edit(
        self,
        build: Callable[[EditBasis], tuple[Change, ...]],
        *,
        expected: str,
        token: str,
        known: datetime,
    ) -> Receipt:
        """功能名：按首次提交前的状态构造持有人编辑。
        适用条件：使用原版本和原令牌重取回执，或在当前版本登记新操作。
        子功能：核对范围和版本。准备期间有人抢先使用同一令牌时，只按已登记的时刻和版本复核一次。
        不适用条件：构造函数必须允许重复调用，不能外发历史或执行写入。固定批次直接用 submit。
        """
        check(callable(build), "configuration")

        def prepare(log, at, replay):
            """功能名：按指定版本准备编辑。适用条件：已取本次操作前的账本。
            子功能：校验版本并按当时时刻与当前启用部件构造变动。
            不适用条件：不以历史视图代替当前读取授权。
            """
            check(log.head == expected, "stale_snapshot")
            view = View(log, Horizon(at, at), self.registry.enabled)
            return build(EditBasis(log, view, at, replay))

        log = self._load()
        prior = log.lookup(token)
        if prior["status"] == "unknown":
            changes = prepare(log, known, False)
            try:
                result = self.submit(
                    changes, expected=expected, token=token, known=known
                )
            except Rejected as exc:
                if str(exc) != "token_conflict":
                    raise
            else:
                if not result.duplicate:
                    return result
            # 先提交的窗口可能用了另一个时刻，也可能基于另一版本。
            # 相同批次只说明账本内容相同，不能替代编辑的原版本检查。
            log = self._load()
            prior = log.lookup(token)
            check(prior["status"] == "committed", "token_conflict")

        index = prior["revision"] - 1
        at = log.commits[index].known
        before = Ledger(log.scope, log.commits[:index])
        changes = prepare(before, at, True)
        return self.submit(changes, expected=expected, token=token, known=at)

    def submit(
        self,
        changes,
        *,
        expected,
        token,
        known,
        check_current: Callable[[EditBasis], None] | None = None,
    ):
        """功能名：对当前部件提交一批确定的记忆变动。
        适用条件：引擎未暂停，存储范围一致，可信持有人入口可另传当前版本的业务检查。
        子功能：在同一份账本上核对当次条件、目标及批外引用，再由存储端加锁复核版本与令牌。
        不适用条件：业务检查不得外发历史或修改状态，旧版本重放只核对回执，不复用当前条件。
        """
        self.check_active(self.scope)
        check_batch(changes)
        log = None
        if check_current is not None:
            check(callable(check_current), "configuration")
            log = self._load()
            if log.head == expected:
                view = View(log, Horizon(known, known), self.registry.enabled)
                check(
                    check_current(EditBasis(log, view, known, False)) is None,
                    "configuration",
                )
        targets = {c.target for c in changes if c.target}
        external = set()
        for ch in changes:
            if ch.note:
                external.update(ch.note.references)
                reader = self.registry.readers.get(ch.note.part)
                check(
                    reader is not None and ch.note.kind in reader.kinds,
                    "unsupported_kind",
                )
        external.difference_update(c.note.id for c in changes if c.note)
        if targets or external:
            if log is None:
                log = self._load()
            # 未知或停用的版本不能间接引用。最终版本和重复提交仍由账本原子核对。
            allowed = {
                c.note.id
                for commit in log.commits
                for c in commit.changes
                if c.note and (c.note.part, c.note.kind) in self.registry.enabled
            }
            check(targets <= allowed, "missing_target")
            check(external <= allowed, "missing_reference")
        if check_current is not None and log.head != expected:
            # 没有按预期版本执行附加检查，只能核对已在本份账本中的旧提交。
            check(log.lookup(token)["status"] == "committed", "stale_snapshot")
        return self.store.write(changes, expected=expected, token=token, known=known)

    def _for_search(self, port=None):
        """功能名：隔离一次内置查询的索引访问。
        适用条件：同一持有人下的内置部件，可显式沿用本次多部件查询的端口。
        子功能：保留原引擎，查询副本只在内部查索引，交付前统一核验。
        不适用条件：宿主限额读取、外部插件、提交和通用快照。
        """
        self.check_active(self.scope)
        if port is None:
            factory = getattr(self.store, "_search_port", None)
            if self.registry._route is None or factory is None:
                return self
            port = factory()
            if port is None:
                return self
        check(port.store is self.store, "scope")
        engine = Engine(self.store, self.scope, self.registry, paused=self.paused)
        engine._probe = port
        return engine

    def _certify(self, view, results):
        """功能名：交付前核验本轮使用的全部原件。
        适用条件：内置检索在同一版视图下完成各部件排序。
        子功能：普通命中与待核组一并去重，再次检查持有人及实际文件。
        不适用条件：此处不放行权限、不代替未命中原件的全库检查。
        """
        if self._probe is not None:
            self.check_active(view.scope)
            ids = {
                h.document.id
                for result in results
                for group in (result.hits, *result.reviews)
                for h in group
            }
            self._probe.certify(view, ids)

    def search(self, part, query, horizon):
        """功能名：在单个部件内检索。
        适用条件：已给出部件名、查询和双时间条件。
        子功能：按暂停、预算、部件可用性依次判断，再获取视图进行匹配。
        不适用条件：前置条件不满足不能解释为原件不存在。
        """
        check(key(part) and type(query) is Query and type(horizon) is Horizon, "query")
        if self.paused:
            return Result("paused")
        if not query.limit or not query.max_bytes:
            return Result("budget")
        if part not in self.registry.readers:
            return Result("unavailable")
        engine = self._for_search()
        view = engine.snapshot(horizon)
        if engine._probe is None:
            return engine.in_view(part, query, view)
        scoped = engine.focus(view, query.phrase)
        result = (
            Result("review") if scoped is None else engine.in_view(part, query, scoped)
        )
        engine._certify(scoped or view, (result,))
        return result

    def validate(self, view, *, budget: ReadBudget | None = None):
        """功能名：复核查询前后的版本与范围。
        适用条件：排序或组装过程中保留了一份原始视图。
        子功能：检查范围和启用种类，再比对存储端的最新摘要，指定额度时与首读共用。
        不适用条件：不能让已经送达宿主的旧材料自动消失。
        """
        check(
            view.scope == self.scope and view.enabled == self.registry.enabled,
            "scope",
        )
        check(self._load(budget=budget).head == view.head, "stale_snapshot")

    def focus(self, view, phrase):
        """功能名：从查询文字确定临时例外的适用对象。
        适用条件：视图尚未指定对象，关键词中可能包含对象名称。
        子功能：无匹配时沿用原视图，唯一匹配时重建同版本视图，多解时返回待澄清信号。
        不适用条件：不在多个对象之间猜测，不跨版本合并。
        """
        if view.horizon.subject is not None or not phrase:
            return view
        names = {name for name in view.conditional_subjects if name in phrase}
        if not names:
            return view
        if len(names) > 1:
            return None
        focused = self.snapshot(replace(view.horizon, subject=next(iter(names))))
        check(focused.head == view.head, "stale_snapshot")
        return focused

    def in_view(self, part, query, view, *, slot=None, within=None):
        """功能名：在已定视图中检索一个部件。
        适用条件：已知部件、查询和视图，可附上任务要求或更小的候选范围。
        子功能：先核对可读资格与任务条件，分开普通和待复核项，调用排序器前后都检查版本。
        不适用条件：不接受其他视图的筛选集，插件出错时不交付半份结果。
        """
        check(key(part) and type(query) is Query and type(view) is View, "query")
        check(slot is None or type(slot) is Slot and slot.part == part, "slot")
        check(
            view.scope == self.scope and view.enabled == self.registry.enabled,
            "scope",
        )
        if self.paused:
            return Result("paused")
        if not query.limit or not query.max_bytes:
            return Result("budget")
        reader = self.registry.readers.get(part)
        if reader is None:
            return Result("unavailable")
        self.validate(view)
        if slot is None:
            view = self.focus(view, query.phrase)
            if view is None:
                return Result("review")
        # Bind the selection to the *focused* horizon, including objections
        # and disabled readers. A stale filter must never widen the search.
        if within is not None:
            check(type(within) is Selection and within.view is view, "selection")
        route = instant = rerank = None
        if self._probe is not None and slot is None:
            route = _route_key(self.registry, part, query, view, within,
                               getattr(self._probe.routes, "wide_key", None))
            if route is not None:
                if route[0][2]:
                    instant = view.horizon.valid_at.isoformat()
                plan = self._probe.routes.plan(view, route)
                if plan is not None:
                    if plan.instant == instant:
                        return _reopen(plan, view, query, within)
                    rerank = plan.rerank
        # A same-event leaf can only cite evidence grounded within that
        # event. Apply this before any ranking or per-leaf limit.
        eligible = (
            view.readable(query.phrase)
            if slot is not None and slot.same_event
            else view.readable()
        )
        docs, pending, enabled_groups = {}, {}, {}
        review_rank = getattr(reader, "review_rank", None)
        rows = view.history
        if rerank is not None:
            rows = (view.editions[k] for k in sorted(rerank))
        elif (
            self.registry._route is not None
            and within is not None
            and len(within.ids) < len(rows)
        ):
            rows = (view.editions[k] for k in sorted(within.ids))
        for row in rows:
            n = row.note
            if within is not None and n.id not in within.ids:
                continue
            if n.part != part or (
                not query.history and (row.archived or row.state != "live")
            ):
                continue
            pool = docs
            if not query.inspect and n.id not in eligible:
                # Third party rankers keep their original, readable-only input.
                # Opt-in review is isolated from normal ranking and task slots.
                group = view.disputes.get(n.id)
                if slot or not group or review_rank is None:
                    continue
                if group not in enabled_groups:
                    enabled_groups[group] = group <= view.live.keys()
                if not enabled_groups[group]:
                    continue
                pool = pending
            if slot and not slot.accepts(n, query.phrase):
                continue
            if n.kind not in reader.kinds:
                return Result("invalid")
            pool[n.id] = document(n, row.subject)
        try:
            proposals = (
                _propose(reader.rank, query, docs, view.horizon)
                if docs or within is None
                else ()
            )
            if pending:
                proposals += _propose(review_rank, query, pending, view.horizon)
                docs.update(pending)
        except Exception:  # noqa: BLE001 - isolate failures at the trusted plugin boundary
            # Do not expose arbitrary code's error string or partial results.
            return Result("invalid")
        self.validate(view)
        ranked = len(docs) if rerank is None else plan.stats.ranked
        result = replace(_select(view, query, docs, proposals, within), ranked=ranked)
        if route is not None:
            plan = _addresses(result, view, docs, proposals, instant)
            self._probe.routes.plan(view, route, plan)
        return result

    def bundle(
        self,
        nodes: tuple[Node, ...] | Plan,
        budget: Budget,
        query: Query,
        horizon: Horizon,
        *,
        expected=None,
    ):
        """功能名：在同一视图内按计划组装材料。
        适用条件：使用普通查询，可指定预期版本及各槽需要的材料类型。
        子功能：按节点访问槽，共用条数和正文额度，记录每步回执，取件后重新检查视图。
        不适用条件：不接受持有人检查模式，不自动改变调用方预算。
        """
        check(type(query) is Query and not query.inspect, "owner_only")
        if type(nodes) is Plan:
            slots = {s.key: s for s in nodes.slots}
            nodes = nodes.nodes
        else:
            slots = {k: Slot(k, k) for k in self.registry.readers}
        view = None
        receipts = []
        left = query.max_bytes
        remaining = query.limit

        def visit(slot_id):
            """功能名：为一个计划槽读取至多一条命中。
            适用条件：槽已登记，使用本轮剩余额度。
            子功能：首次可查时建立视图并比对预期版本，逐槽记账，再向计划器报告结果及命中。
            不适用条件：不把暂停、无额度或待复核当作没有记忆。
            """
            nonlocal view, left, remaining
            slot = slots[slot_id]
            unit = slot.part
            if (
                self.paused
                or not left
                or not remaining
                or unit not in self.registry.readers
            ):
                reason = (
                    "paused"
                    if self.paused
                    else "unavailable"
                    if unit not in self.registry.readers
                    else "budget"
                )
                result = Result(reason)
            else:
                if view is None:
                    view = self.snapshot(horizon)
                    check(expected is None or view.head == expected, "stale_snapshot")
                result = self.in_view(
                    unit, Query(query.phrase, 1, left), view, slot=slot
                )
            receipts.append((unit, result))
            left -= result.bytes_used
            remaining -= len(result.hits)
            state = (
                "found"
                if result.hits
                else "unavailable"
                if result.status in ("paused", "budget", "review")
                else result.status
            )
            return state, result.hits

        parts = read_bundle(nodes, budget, visit, units=tuple(slots))
        if view is not None:
            self.validate(view)
        return parts, tuple(receipts)


def _propose(ranker, query, docs, horizon):
    """功能名：核对排序器提出的匹配。
    适用条件：读取器只收到当前候选文档。
    子功能：逐项核对编号、得分、重复项和候选标志，限制返回数量。
    不适用条件：排序器不能补交池外原件，也不能用分数替代证据。
    """
    proposals = ranker(query.phrase, tuple(docs.values()), horizon.valid_at)
    check(type(proposals) is tuple and len(proposals) <= len(docs), "proposal")
    seen = set()
    for r in proposals:
        check(
            type(r) is Match
            and key(r.id)
            and r.id in docs
            and r.id not in seen
            and number(r.score)
            and type(r.candidate_only) is bool,
            "proposal",
        )
        seen.add(r.id)
    return proposals


def _select(view, query, docs, proposals, within=None):
    """功能名：在条数和字节预算内选取完整结果。
    适用条件：排序提议已经校验，当前视图包含可用状态和争议关系。
    子功能：先排候选、去重，再按整组计算争议和正文用量，区分待核、遗漏及普通命中。
    不适用条件：这里计算正文开销，包含来源与结构的总字节还需由交付层检查。
    """
    ranked = sorted(proposals, key=lambda m: m.id)
    ranked.sort(
        key=lambda m: (not m.candidate_only, m.score, docs[m.id].occurred), reverse=True
    )
    scores = {m.id: m.score for m in ranked}
    candidates = {m.id for m in ranked if m.candidate_only}
    hits = []
    reviews = []
    selected = set()
    copies = set()
    groups = set()
    limited = outside = False
    charged = omitted = used = duplicates = 0
    for match in ranked:
        k = match.id
        group = view.disputes.get(k)
        if group:
            if group in groups:
                continue
            groups.add(group)
            # Do not export another shelf's content, identifiers or sizes.
            visible = group.intersection(docs)
            limited |= visible != group
            outside |= within is not None and not group <= within.ids
            if not query.inspect and visible != group:
                omitted += len(visible)
                continue
            keys_in_unit = [k, *sorted(visible - {k})]
        else:
            if not query.inspect:
                if k in candidates:
                    continue
                row = view.editions[k]
                n = row.note
                if n.root and not n.against:
                    # Collapse only interchangeable editions. A different view of
                    # this source still has its own address and reading cost.
                    signature = original_key(row)
                    if signature in copies:
                        duplicates += 1
                        continue
                    copies.add(signature)
            keys_in_unit = [k]
        size = len(keys_in_unit)
        if charged + size > query.limit:
            limited |= bool(group)
            omitted += size
            continue
        cost = sum(len(docs[ref].body.encode("utf8")) for ref in keys_in_unit)
        if used + cost > query.max_bytes:
            limited |= bool(group)
            omitted += size
            continue
        unit = []
        for ref in keys_in_unit:
            hit = _hit(view, docs[ref], scores.get(ref, 0), ref in candidates)
            if hit.use == "ready":
                selected.add(ref)
            unit.append(hit)
        if group and not query.inspect:
            reviews.append(tuple(unit))
        else:
            hits.extend(unit)
        charged += size
        used += cost
    weak = len(candidates - view.disputes.keys())
    if not ranked:
        status = "unknown"
    elif not hits and (groups or weak and not omitted):
        status = "review"
    elif not hits:
        status = "budget"
    elif omitted or groups and not query.inspect:
        status = "partial"
    else:
        status = "found"
    return Result(
        status,
        tuple(hits),
        charged + omitted + duplicates + (0 if query.inspect else weak),
        used,
        omitted,
        disputes=len(groups),
        reviews=tuple(reviews),
        evidence_count=len(view.direct_sources(selected)),
        duplicates=duplicates,
        weak=weak,
        review_limited=limited,
        review_outside=outside,
    )
