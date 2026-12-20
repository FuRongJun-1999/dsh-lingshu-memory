"""为持有人规划完整的阅读清单。先比较原文 UTF-8 字节数，再比较不同版本的件数。计量不含打开账本和显示标题的成本。"""

from __future__ import annotations

from dataclasses import dataclass
from heapq import heappop, heappush

from ..kernel import Engine, Horizon
from ..kernel.model import check, keys, text
from ..kernel.proof import closure


@dataclass(frozen=True)
class Request:
    targets: tuple[str, ...]
    max_items: int = 12
    max_bytes: int = 4096
    max_states: int = 2048
    event: str | None = None

    def __post_init__(self):
        """功能名：核对阅读目标与搜索额度。
        适用条件：给定非空且无重复的目标编号，可限定事项。
        子功能：检查事项、目标数，以及原件条数、正文字节和搜索状态数的范围。
        不适用条件：零额度可以登记，不能据此判断材料是否存在。
        """
        check(self.event is None or text(self.event, 96), "event")
        check(keys(self.targets, 16) and self.targets, "selection")
        for n, maximum in (
            (self.max_items, 64),
            (self.max_bytes, 262144),
            (self.max_states, 8192),
        ):
            check(type(n) is int and 0 <= n <= maximum, "budget")


@dataclass(frozen=True)
class Step:
    id: str
    via: tuple[str, ...]
    body_bytes: int


@dataclass(frozen=True)
class Reading:
    status: str
    head: str | None = None
    steps: tuple[Step, ...] = ()
    body_bytes: int = 0
    examined: int = 0

    @property
    def ids(self):
        """功能名：列出阅读步骤中的版本编号。
        适用条件：已有一份阅读规划结果。
        子功能：按规划的先后顺序提取编号，保留先读依据再读结论的次序。
        不适用条件：不打开正文，空列表不说明缺失的原因。
        """
        return tuple(row.id for row in self.steps)


@dataclass(frozen=True)
class Original:
    id: str
    body: str


def _extensions(current, proven, allowed):
    """功能名：选择下一批可能补足的依据。
    适用条件：已知当前候选集合、已证条目和每条结论的可用路径。
    子功能：优先选必须增加材料且选择最少的缺口，共用前提去重，若只剩内部循环则尝试全部外部入口。
    不适用条件：不把相互引用视作依据，不判定新增材料一定可行。
    """
    cycle_exits = set()
    smallest = None
    for k in sorted(current - proven):
        choices = {frozenset(path) - current for path in allowed[k]}
        if frozenset() in choices:
            cycle_exits.update(choices - {frozenset()})
        elif smallest is None or len(choices) < len(smallest):
            smallest = choices
    return smallest if smallest is not None else cycle_exits


def preflight(request: Request):
    """功能名：提前判断阅读资源是否足够启动。
    适用条件：已收到阅读请求，尚不需要访问账本。
    子功能：条数或字节为零时报告预算不足，搜索状态数为零时报告搜索受限。
    不适用条件：通过仅允许继续检查，不保证有可读的证据。
    """
    check(type(request) is Request, "request")
    if not request.max_items or not request.max_bytes:
        return Reading("budget")
    if not request.max_states:
        return Reading("limit")
    return None


def _estimate(selected, allowed, cost):
    """功能名：估算还需补充的最少字节和条数。
    适用条件：每项义务已知所有可选依据及单件成本。
    子功能：只为可能新增集合互不相交的缺口累加各自下界，有重合时避免重复计费。
    不适用条件：两个下界可来自不同路径，不能由此认定存在满足两者的计划。
    """
    reserved = set()
    amount = count = 0
    for k in sorted(selected):
        routes = allowed[k]
        if not routes or any(selected.issuperset(p) for p in routes):
            continue
        missing = [frozenset(p) - selected for p in routes]
        possible = frozenset().union(*missing)
        if reserved.isdisjoint(possible):
            amount += min(sum(map(cost, p)) for p in missing)
            count += min(map(len, missing))
            reserved.update(possible)
    return amount, count


def in_view(view, request):
    """功能名：取当前视图中的首个阅读结果。
    适用条件：给定同一读者快照和已限定目标的请求。
    子功能：从有序搜索取出首份完整方案或停止原因。
    不适用条件：不读取新快照，也不复核交付时的状态。
    """
    return next(routes(view, request))


def routes(view, request):
    """功能名：按正文成本依次寻找完整的阅读计划。
    适用条件：用户指定目标版本、阅读与搜索额度，可限定同一事项。
    子功能：在可读集合内按字节和条数下界扩展，复核每条依据，连续产出可用方案，最后报告预算或搜索边界。
    不适用条件：不会为已齐备的方案继续添加冗余原件，搜索触顶不能证明无解，封装开销需另计。
    """
    if early := preflight(request):
        yield early
        return
    targets = frozenset(request.targets)
    # 重新计算留下的可读依据，避免用已停用、受质疑、依赖不全或已归档的条目连接路径。
    eligible = view.readable(request.event)
    if not targets <= eligible:
        yield Reading("blocked", view.head)
        return
    allowed = {
        k: tuple(p for p in view.live[k].paths if eligible.issuperset(p))
        for k in eligible
    }
    sizes = {}

    def cost(k):
        """功能名：计算一份原文的阅读字节。
        适用条件：编号来自本次搜索的可用版本。
        子功能：按 UTF-8 编码正文，结果只缓存在本次搜索内。
        不适用条件：不计标题、来源或整个账本的读取成本。
        """
        if k not in sizes:
            sizes[k] = len(view.live[k].body.encode("utf8"))
        return sizes[k]

    first = sum(map(cost, targets))
    if len(targets) > request.max_items or first > request.max_bytes:
        yield Reading("budget", view.head)
        return

    # A* 同时比较两项下界。同分时先扩展接近完成的方案，再按编号稳定排序。后续选择只依赖已选集合。
    def entry(selected, total):
        """功能名：排定候选阅读集合的检查优先级。
        适用条件：已知所选版本集合及累计正文成本。
        子功能：依次比较字节下界、条数下界、已选数量和稳定的编号顺序，并保留实际成本。
        不适用条件：不改变原文的可信程度，也不决定能否交付。
        """
        more, extra = _estimate(selected, allowed, cost)
        return (
            total + more,
            len(selected) + extra,
            -len(selected),
            tuple(sorted(selected)),
            total,
        )

    frontier = [entry(targets, first)]
    seen = {targets}
    examined = 0
    while frontier:
        if examined >= request.max_states:
            yield Reading("limit", view.head, examined=examined)
            return
        least, fewest, _, ids, total = heappop(frontier)
        examined += 1
        count = len(ids)
        if least > request.max_bytes or fewest > request.max_items:
            continue
        witnesses = {}
        proven = closure({k: view.live[k] for k in ids}, witnesses=witnesses)
        if len(proven) == count:
            ordered = tuple(k for k in ids if k not in witnesses) + tuple(witnesses)
            steps = tuple(Step(k, witnesses.get(k, ()), cost(k)) for k in ordered)
            yield Reading("ready", view.head, steps, total, examined)
            continue
        current = frozenset(ids)
        if count == request.max_items:
            continue
        for extra in sorted(
            _extensions(current, proven, allowed), key=lambda s: tuple(sorted(s))
        ):
            if len(extra) + count > request.max_items:
                continue
            new = current | extra
            if new in seen:
                continue
            amount = total + sum(map(cost, extra))
            if amount > request.max_bytes:
                continue
            # 交叉循环可能留下很多待选集合，另设数量上限控制占用。
            if len(seen) >= 8192:
                yield Reading("limit", view.head, examined=examined)
                return
            seen.add(new)
            heappush(frontier, entry(new, amount))
    yield Reading("budget", view.head, examined=examined)


def _prepare(engine, request, horizon, expected):
    """功能名：规划一次受版本约束的阅读。
    适用条件：已指定请求和双时间，可提供预期账本版本。
    子功能：暂停或零额度时提前返回，其余情况取快照、核对版本并返回计划及所用视图。
    不适用条件：不交付正文，调用者仍要核对快照是否有效。
    """
    check(type(request) is Request and type(horizon) is Horizon, "request")
    if engine.paused:
        return Reading("paused"), None
    if early := preflight(request):
        return early, None
    view = engine.snapshot(horizon)
    check(expected is None or view.head == expected, "stale_snapshot")
    return in_view(view, request), view


def plan(engine: Engine, request: Request, horizon: Horizon, *, expected=None):
    """功能名：向持有人返回阅读顺序和成本。
    适用条件：给定引擎、阅读目标与双时间。
    子功能：生成阅读计划，有快照时在返回前检查版本。
    不适用条件：不交付原文，受限结果不能用来断定无可行路径。
    """
    draft, view = _prepare(engine, request, horizon, expected)
    if view is not None:
        engine.validate(view)
    return draft


def read_selected(
    engine: Engine, request: Request, horizon: Horizon, *, expected, picked
):
    """功能名：按已确认的编号顺序取回正文。
    适用条件：持有人提供非空选择及预期账本版本。
    子功能：重新规划，只有当前结果齐备且编号顺序完全相同时才取正文，并在返回前再次复核。
    不适用条件：不接受任意排序或局部选择，不授权对外转发。
    """
    check(type(expected) is str and keys(picked, 64) and picked, "selection")
    current, view = _prepare(engine, request, horizon, expected)
    check(
        current.status == "ready" and current.ids == picked and view is not None,
        "selection",
    )
    rows = tuple(Original(k, view.live[k].body) for k in current.ids)
    engine.validate(view)
    return current, rows


def read(engine: Engine, request: Request, draft: Reading, horizon: Horizon):
    """功能名：按原阅读计划复查后回读。
    适用条件：已有齐备计划并给出本轮双时间。
    子功能：复查指定版本和顺序，逐项比对重算计划和旧计划，完全相同才返回正文。
    不适用条件：不能只凭曾经展示过的计划复用过期材料。
    """
    check(type(draft) is Reading and draft.status == "ready", "selection")
    current, rows = read_selected(
        engine, request, horizon, expected=draft.head, picked=draft.ids
    )
    check(current == draft, "selection")
    return rows
