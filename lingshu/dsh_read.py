"""DSH 宿主已绑定范围内的查找、候选和引用。这里只消费显式交付的视图和引擎。"""

import hashlib
import heapq
import json
from dataclasses import asdict, dataclass
from itertools import islice, zip_longest

from .kernel import Engine, Horizon, Note, View
from .kernel.ledger import Edition, digest
from .kernel.model import check, key
from .plugins.catalog_records import Files, Filing


@dataclass(frozen=True, repr=False)
class ReadLimits:
    """受管通道本次传入的限制。检索器没有获取或更新权限的入口。"""

    account: str
    withdrawn: dict[str, frozenset[str]]
    selection: dict[str, frozenset[str]] | None


@dataclass(frozen=True, repr=False)
class Source:
    """宿主已打开的会话或发布范围。编号和引擎成组传递，避免靠列表下标对齐。"""

    scope: str
    namespace: str
    engine: Engine
    transfer_head: str | None = None
    transfers: frozenset[str] = frozenset()
    transfer_ticket: str | None = None


def eligible(note: Note, label: str, namespace: str) -> bool:
    """功能名：限制可进入检索的原件类型。
    适用条件：已由宿主绑定来源和范围，调用者另行核对本轮可读集合。
    子功能：所有库排除控制记录，会话私库还要求来源一致、日记部件与消息类型。
    不适用条件：仅凭类型不能确认当前读取资格，也不能证明陈述属实。
    """
    return note.role != "control" and (
        label != "session"
        or (note.source, note.part, note.kind) == (namespace, "diary", "message")
    )


def _matches(
    view,
    label,
    namespace,
    term,
    exact,
    *,
    allowed,
    account,
    query=None,
    filings=None,
    candidates=None,
    translated=False,
):
    """功能名：逐条给出匹配分和可回读的原件。
    适用条件：已有同一视图的可读集合，按词项打分时还提供本轮有效编目。
    子功能：按候选顺序过滤范围与原件类型，分别按引用、原文子串或编目线索匹配。
    不适用条件：不代替交付前复验，不把静态私库原编号当作动态引用。
    """
    needle = term if exact else term.casefold()
    for id in reversed(view.editions) if candidates is None else candidates:
        if id not in allowed:
            continue
        row = view.editions[id]
        n = row.note
        if not eligible(n, label, namespace):
            continue
        score = query.score(n.body, filings.get(id)) if query else 0
        if not exact and (not score if query else needle not in n.body.casefold()):
            continue
        result = payload(label, namespace, account, id, row)
        if not exact or (id == term if translated else result["id"] == term):
            yield score, result


def payload(
    label: str, namespace: str, account: str | None, id: str, row: Edition
) -> dict[str, str]:
    """功能名：封装原文、范围和本次可用的引用。
    适用条件：调用方已核对原件范围、来源和可读状态。
    子功能：静态私库保留原编号，动态私库和发布库以来源、编号、登记时间和正文生成不透明引用。
    不适用条件：不附内部目录，引用本身不授予下一次回读权限。
    """
    n = row.note
    if label == "session":
        ref = id
        source = namespace
        if account:
            source = (
                "src-" + hashlib.sha256(f"{account}:{namespace}".encode()).hexdigest()
            )
            ref = (
                "prv-"
                + hashlib.sha256(
                    f"{source}:{id}:{row.known.isoformat()}:{n.body}".encode()
                ).hexdigest()
            )
    else:
        source = "src-" + hashlib.sha256(f"{namespace}:{n.source}".encode()).hexdigest()
        # 同名发布库重建后，旧引用不能悄悄指向同号的新正文。
        stamp = f"{source}:{id}:{row.known.isoformat()}:{n.body}"
        ref = "pub-" + hashlib.sha256(stamp.encode()).hexdigest()
    return {
        "id": ref,
        "content": n.body,
        "origin": n.origin,
        "source": source,
        "scope": label,
        "part": n.part,
        "kind": n.kind,
    }


def _interleave(streams):
    """功能名：轮流选取不同来源的命中项。
    适用条件：每路按自身顺序产出匹配项，不用空值表示一条记录。
    子功能：每轮从尚未耗尽的各路各取一项，按输入顺序跳过空位。
    不适用条件：不比较相关度、不去重，也不裁定原件真伪。
    """
    for row in zip_longest(*streams):
        yield from (item for item in row if item is not None)


def filings_for(
    view: View, allowed: frozenset[str], historical: View | None, denied: frozenset[str]
) -> dict[str, Filing]:
    """功能名：只调阅可用原件的编目。适用条件：权限和依赖已核对。
    子功能：回看时只接受两时点同一版编目，排除撤回的编目。
    不适用条件：不能沿旧别名恢复已替换的编目。
    """
    files = Files(view, allowed=allowed)
    past = Files(historical, allowed=allowed).previous if historical else None
    return {
        id: entry
        for id, entry in files.items.items()
        if files.previous[id] not in denied
        and (past is None or past.get(id) == files.previous[id])
    }


def permitted(
    view: View, allowed: frozenset[str], denied: frozenset[str]
) -> frozenset[str]:
    """功能名：收紧可用原件及引用范围。
    适用条件：可读集合已按本轮用途和可选的历史时点收窄，并取得撤回清单。
    子功能：先移除撤回项，再沿引用反向逐层排除失去所需原件的记录。
    不适用条件：不添加范围外原件，不让过去可读的版本恢复当前资格。
    """
    if not denied and allowed == view.readable():
        return allowed
    pool = set(allowed) - denied
    reverse = {}
    missing = []
    for id in pool:
        for ref in view.editions[id].note.references:
            reverse.setdefault(ref, []).append(id)
            if ref not in pool:
                missing.append(id)
    while missing:
        id = missing.pop()
        if id in pool:
            pool.remove(id)
            missing.extend(reverse.get(id, ()))
    return frozenset(pool)


def _consult(source, view):
    """功能名：在受管查档时附带迁移转述。适用条件：受管入口已核对首批回执和授权版本。
    子功能：只取同一末端、同一首批、未撤回、未归档、无争议的有效转述。
    不适用条件：改写事实可读集、接入推导、替宿主批准普通转述或旧隔离档案。
    """
    if not source.transfers:
        return view.readable()
    check(
        source.transfer_head == view.head and not source.scope.startswith("session:"),
        "stale_transfer",
    )
    return view.readable().union(
        k
        for k in source.transfers
        if k in view.live
        and k not in view.disputes
        and not view.editions[k].archived
        and view.editions[k].revision == 1
        and view.live[k].origin == "retold"
        and not view.live[k].archive_only
        and not view.live[k].complete
        and view.live[k].role == "review"
    )


def _readable(
    source: Source, view: View, limits: ReadLimits | None, horizon: Horizon | None
) -> tuple[frozenset[str], View | None, frozenset[str]]:
    """功能名：按来源核对当前、历史、选定和撤回范围。
    适用条件：已有本轮的来源与当前快照，回看由受管通道另给时间。
    子功能：静态查询使用当前可读集，受管查询取同版本的历史交集，再核对撤回和引用依赖。
    不适用条件：已圈定的清单缺少本范围时不得改为读取全库，不切换引擎补找。
    """
    if limits is None:
        return view.readable(), None, frozenset()
    allowed = _consult(source, view)
    denied = limits.withdrawn.get(source.scope, frozenset())
    if limits.selection is not None:
        allowed = allowed.intersection(limits.selection.get(source.scope, ()))
    historical = None
    if horizon:
        historical = source.engine.snapshot(horizon)
        check(historical.head == view.head, "stale_snapshot")
        allowed = allowed.intersection(_consult(source, historical))
    return permitted(view, allowed, denied), historical, denied


def _record(
    originals: dict, source: Source, view: View, account: str, allowed: frozenset[str]
) -> None:
    """功能名：记录双库对照首屏的原件清单。
    适用条件：本地复核已按完整范围和迁移编号圈定原件。
    子功能：对每份合格原件保留可回读引用、正文摘要与登记项摘要，供逐项对照。
    不适用条件：内部清单不发给普通工具，不从检索命中反推应有的原件集合。
    """
    label = source.scope.partition(":")[0]
    for target in allowed:
        row = view.editions[target]
        if eligible(row.note, label, source.namespace):
            item = payload(label, source.namespace, account, target, row)
            originals[source.scope, target] = (
                item["id"],
                hashlib.sha256(item["content"].encode()).hexdigest(),
                digest(asdict(row)),
            )


class Reader:
    """每条连接独享候选索引，不持有续页句柄或发放权限。"""

    def __init__(self, *, indexed: bool) -> None:
        """功能名：建立连接内的检索状态。
        适用条件：宿主已明确选择是否使用编目与倒排检索。
        子功能：保存本条连接的匹配方式，创建空索引表。
        不适用条件：不从目录寻找账本，不共享其他连接建好的表。
        """
        check(type(indexed) is bool, "binding")
        self.indexed = indexed
        self._indexes = {}

    def clear(self) -> None:
        """功能名：释放本连接保留的查找索引。
        适用条件：授权变更或无法复核，原有缓存不能再用。
        子功能：去掉范围、编目和倒排表的引用，待下次取得视图后重建。
        不适用条件：不撤销已经发出的资料，不擦除本机账本。
        """
        self._indexes.clear()

    def _candidates(self, view, label, namespace, allowed, filings, query):
        """功能名：按库复用本连接的倒排表。适用条件：已求出可读原件及编目交集。
        子功能：按账本版本、读取集合及有效编目替换旧表，连接关闭即可丢弃。
        不适用条件：不能跳过本轮查权、版本复核或用于编号回读。
        """
        from .plugins.cue_index import CueIndex

        slot = (label, namespace)
        state = (view.head, frozenset(allowed), frozenset(filings.items()))
        previous = self._indexes.get(slot)
        if previous is None or previous[0] != state:
            self._indexes.pop(slot, None)
            index = CueIndex(
                (key, row.note.body, filings.get(key))
                for key, row in reversed(view.editions.items())
                if key in allowed and eligible(row.note, label, namespace)
            )
            self._indexes[slot] = (state, index)
        else:
            index = previous[1]
        return index.candidates(query)

    def page(
        self,
        sources: tuple[Source, ...],
        current: Horizon,
        exact: bool,
        args: dict,
        *,
        limits: ReadLimits | None = None,
        horizon: Horizon | None = None,
        offset: int = 0,
        previous: str | None = None,
        inventory: bool = False,
        translated: bool = False,
    ) -> tuple[dict, str | None]:
        """功能名：从本次已绑定的范围交付一页候选及续页核对值。
        适用条件：各库按同一时间读取，受管查询另附限制，对照清单限已圈定范围的首次查找。
        子功能：按完整范围名缩小可读集合，合并候选，复验全部快照及上一页状态。
        不适用条件：不分发续页凭据，不替宿主核对当前身份，不把命中当作判断依据。
        """
        check(sources and sources[0].scope.startswith("session:"), "binding")
        if translated:
            check(
                exact and limits is not None and limits.selection is not None, "binding"
            )
        if inventory:
            check(
                limits is not None
                and limits.selection is not None
                and not exact
                and horizon is None
                and not offset,
                "binding",
            )
        if horizon or offset or previous is not None:
            check(limits is not None and not exact, "binding")
        check(set(args) == ({"id"} if exact else {"query"}), "arguments")
        term = args["id" if exact else "query"]
        check(
            key(term)
            if exact
            else type(term) is str and term.strip() and len(term) <= 128,
            "term",
        )
        query = None
        if self.indexed and not exact:
            from .plugins.recall_cues import CueQuery

            query = CueQuery(term)
        groups, originals = {}, {}
        snapshots, heads = [], []
        for source in sources:
            scope, namespace, engine = source.scope, source.namespace, source.engine
            label = scope.partition(":")[0]
            view = engine.snapshot(current)
            snapshots.append((engine, view))
            allowed, historical, denied = _readable(source, view, limits, horizon)
            if translated:
                allowed = allowed.intersection(source.transfers)
            if inventory:
                _record(originals, source, view, limits.account, allowed)
            filings = filings_for(view, allowed, historical, denied) if query else {}
            if limits is not None:
                heads.append((view.head, tuple(sorted(allowed)), sorted(filings)))
            groups.setdefault(label, []).append(
                _matches(
                    view,
                    label,
                    namespace,
                    term,
                    exact,
                    allowed=allowed,
                    account=limits.account if limits is not None else None,
                    translated=translated,
                    query=query,
                    filings=filings,
                    candidates=self._candidates(
                        view, label, namespace, allowed, filings, query
                    )
                    if query
                    else None,
                )
            )
        ordered = [
            _interleave(groups[label])
            for label in ("session", "shared", "project", "public", "self")
            if label in groups
        ]
        stream = _interleave(ordered)
        if query:
            stream = heapq.nlargest(offset + 6, stream, key=lambda hit: hit[0])
        hits = [item for _, item in islice(stream, offset, offset + 6)]
        for engine, snapshot in snapshots:
            engine.validate(snapshot)
        result = {"hits": hits[:5], "truncated": len(hits) > 5}
        if inventory:
            result["inventory"] = originals
        state = None
        if limits is not None:
            state = hashlib.sha256(json.dumps(heads).encode()).hexdigest()
            check(previous is None or state == previous, "stale_cursor")
        return result, state
