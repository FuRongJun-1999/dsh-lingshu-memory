"""在既有 Engine 排序之前缩小候选。资料范围由已发布的版本决定。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import MappingProxyType
from uuid import uuid4

from .identities import Context, contains_handle, resolve
from .instance import catalog
from ..kernel import Engine, Horizon, Query, Selection
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, text


@dataclass(frozen=True)
class Route:
    sid: str
    job: str
    area: str
    name: str

    def identifier(self, nonce: str | None = None) -> str:
        """功能名：将归属绑定到原件号。适用条件：提交或复查一版 AI 原件。
        子功能：将随机号与归属摘要组合，管理表错配时拒绝。不适用条件：不认证系统用户。
        """
        nonce = nonce or uuid4().hex
        return "ai." + nonce + "." + digest([nonce, self.sid, self.job, self.area])[:32]

    def allows(self, who: Context, cross: bool) -> bool:
        """功能名：判断候选范围。适用条件：当前窗口已识别。
        子功能：会话层仅限原窗口，工作层允许显式扩大，共同层全人格可读。不适用条件：不授予写权。
        """
        if self.area == "session":
            return self.sid == who.sid and self.job == who.job
        return self.area == "common" or (self.area == "work" and (cross or self.job == who.job))


@dataclass
class _Index:
    """仅绑定当前文件端口的已验证清单。重读归属表后才能使用。"""

    registry: dict
    assigned: Mapping[str, Route]
    editions: object = None
    key: tuple = ()
    ids: frozenset[str] = frozenset()
    pools: tuple[frozenset[str], ...] = ()


def routes(store, log) -> Mapping[str, Route]:
    """功能名：沿原提交链恢复版本归属。适用条件：持锁取得已核对账本。
    子功能：每次查登记表，仅在同一账本及归属完全一致时复用已验索引，桌面订正沿用前身归属。
    不适用条件：不把缺失的 AI 元数据当作公开记录。
    """
    with catalog(store) as db:
        registry = {rid: (sid, job, area, name)
                    for rid, sid, job, area, name in db.execute(
                        "SELECT r.id,r.sid,r.job,r.area,j.name FROM requests r "
                        "JOIN jobs j ON j.id=r.job WHERE r.state IN ('saved','publishing')")}
    cache = store._routes if store._cached is not None and store._cached.log is log else None
    if cache is not None and cache.persona_index is not None and cache.persona_index.registry == registry:
        return cache.persona_index.assigned
    result = {}
    local = Route("", "", "common", "本机记录")
    for commit in log.commits:
        for change in commit.changes:
            if not change.note:
                continue
            rid = change.note.id
            if rid.startswith("ai."):
                check(rid in registry, "integrity")
                route = Route(*registry[rid])
                check(route.identifier(rid.split(".")[1]) == rid, "integrity")
            else:
                route = result[change.target] if change.target else local
            result[rid] = route
    assigned = MappingProxyType(result)
    if cache is not None:
        cache.persona_index = _Index(registry, assigned)
    return assigned


def usable(view, rid: str, enabled=None) -> bool:
    """功能名：排除失效的原件和依赖。适用条件：当前时点显式查原文。
    子功能：检查现行版本、归档、争议和所有前提，过期版本不沿用上次结论。
    不适用条件：不能据此把内容标为已核准。
    """
    todo = [rid]
    seen = set()
    while todo:
        key = todo.pop()
        if key in seen:
            continue
        seen.add(key)
        note = view.live.get(key)
        if (note is None or (enabled is not None and note.part not in enabled)
                or key in view.disputes or view.editions[key].archived
                or note.archive_only or note.kind == "hypothesis" or note.against):
            return False
        todo.extend(note.references)
    return True


SOURCE_DATE = "资料标注日期 "


def valid_source_date(value) -> bool:
    """功能名：核对资料上标注的日期。适用条件：助手转录了明确的年月日。
    子功能：要求日历上存在且严格按年、月、日书写。不适用条件：不猜测年份，不认证来源或变更记账时间。
    """
    if type(value) is not str or len(value) != 10:
        return False
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def _source_date(note) -> dict:
    """功能名：读取单一明确的资料日期。适用条件：记录保留了标准日期标签。
    子功能：分开返回标注日期和发生时点。不适用条件：旧标签含糊时不替用户选取一个值。
    """
    values = [t[len(SOURCE_DATE):] for t in note.tags if t.startswith(SOURCE_DATE)]
    return {"source_date": values[0]} if len(values) == 1 and valid_source_date(values[0]) else {}


def _within(search, view, assigned, who, cross, channel):
    """功能名：为原始记录与派生材料分别限定候选。适用条件：已重验身份和归属。
    子功能：先做同一份可见性检查，再按版本依据分路，缓存绑定工作、会话、投影与部件集。
    不适用条件：不能把原始记录等同于用户亲口确认，不能替代交付前的重查。
    """
    cache = search._probe.routes.persona_index if search._probe is not None else None
    key = who, cross, view.enabled, view.horizon.subject
    if (cache is not None and assigned is cache.assigned and cache.editions is view.editions
            and cache.key == key):
        ids, pools = cache.ids, cache.pools
    else:
        ids = frozenset(k for k in view.live if assigned[k].allows(who, cross)
                        and usable(view, k, search.registry.readers))
        derived = frozenset(k for k in ids if not view.live[k].root)
        pools = (ids - derived if derived else ids, derived)
        if cache is not None and assigned is cache.assigned:
            cache.editions, cache.key, cache.ids, cache.pools = view.editions, key, ids, pools
    return ids, tuple(Selection(view, pool) for kind, pool in zip(("raw", "derived"), pools)
                      if pool and channel in ("all", kind))


_POLICY = ("材料仅供查证。原始记录也可能是转述，助手猜测不算用户确认，计划不等于完成。"
           "以明确更正为准，冲突并列存疑。日期按来源核对，缺原文或证据不足时说明不确定。")


def _entries(search, view, pools, ids, assigned, query, limit):
    """功能名：分路检索单人格记忆。适用条件：已锁定同一投影和可读集合。
    子功能：每路独立计分，先放原始记录。点名核实过的现行条目时优先交付一条精确匹配。
    不适用条件：不从摘要展开未命中或越界的原件，不向模型交付隐藏的依据编号。
    """
    pages, entries = [], []
    for pool in pools:
        hits = []
        for part in search.registry.readers:
            page = search.in_view(part, Query(query, limit, 262144, inspect=True), view, within=pool)
            check(page.status not in ("invalid", "unavailable", "paused"), "unavailable")
            pages.append(page)
            hits.extend(page.hits)
        for hit in sorted(hits, key=lambda h: (-h.score, h.document.id)):
            rid = hit.document.id
            check(rid in pool.ids, "scope")
            note = view.live[rid]
            route = assigned[rid]
            entries.append(dict(id=rid, task=route.name, area=route.area, title=note.title,
                                content=note.body, part=note.part, source=note.source,
                                occurred=note.occurred.isoformat(), use=hit.use,
                                channel="raw" if note.root else "derived", origin=note.origin,
                                basis=sorted(note.references & ids), **_source_date(note)))
    # 部分词面命中的原始记录不能盖住按完整标题点名的现行知识。
    # 只信任内核的核实状态，AI 提炼的同名摘要也不能自行取得这个优先位。
    title = query.strip().casefold()
    for i, row in enumerate(entries):
        if row["use"] == "ready" and row["title"].strip().casefold() == title:
            entries.insert(0, entries.pop(i))
            break
    return pages, entries


def _packet(items, truncated):
    """功能名：说明单人格材料的用途与缺口。适用条件：已挑选本次交付的整条记录。
    子功能：只用交付内容标记未附依据与预算截断，保持空结果的既有返回格式。
    不适用条件：没有独立证据清单，不能按相关性或条数宣称找全。
    """
    if not items:
        return dict(status="budget" if truncated else "unknown", items=[], truncated=truncated)
    gaps = ["retrieval_incomplete"]
    if truncated:
        gaps.append("budget_truncated")
    raw = {i["id"] for i in items if i["channel"] == "raw"}
    if any(not i["basis"] or not raw.issuperset(i["basis"])
           for i in items if i["channel"] == "derived"):
        gaps.append("raw_not_included")
    return dict(status="found", items=items, truncated=truncated, reading_policy=_POLICY,
                coverage_certified=False, coverage_gaps=gaps)


def _pack(entries, limit, budget, omitted):
    """功能名：按最终 JSON 字节数交付整条记录。适用条件：两路已独立排列。
    子功能：先试完整结果，再依次核算正文、元数据、说明、缺口与分隔符，跳过放不下的整条。
    不适用条件：不截断原话，不把每路取件的额度相加作为模型输出预算。
    """
    if not omitted and len(entries) <= limit:
        packet = _packet(entries, False)
        if len(canonical(packet).encode("utf8")) <= budget:
            return packet
    items = []
    used = 0
    for entry in entries:
        if len(items) == limit:
            break
        size = len(canonical(entry).encode("utf8")) + bool(items)
        if used + size > budget:
            continue
        header = _packet([*items, entry], True)
        header["items"] = []
        if len(canonical(header).encode("utf8")) + used + size <= budget:
            items.append(entry)
            used += size
    return _packet(items, True)

def recall(engine: Engine, conversation: str, query: str, *, cross: bool = False,
           limit: int = 8, budget: int = 16384, channel: str = "all") -> dict:
    """功能名：按工作范围查证原文。适用条件：本实例会话与明确的关键词。
    子功能：原始资格先于排名，多部件共用最终限额，交付前重核时间、来源和当前归属。
    不适用条件：不返回候选、已失效的演化结果或他人会话正文。
    """
    check(text(query, 256) and type(cross) is bool and channel in ("all", "raw", "derived"), "query")
    check(type(limit) is int and 1 <= limit <= 30 and type(budget) is int
          and 256 <= budget <= 65536, "budget")
    store = engine.store
    with store.lock:
        with catalog(store) as db:
            who = resolve(db, conversation)
        engine.check_active(store.scope)
        search = engine._for_search()
        log = search._load()
        assigned = routes(store, log)
        now = datetime.now(UTC)
        view = search.focus(search.snapshot(Horizon(now, now)), query)
        check(view is not None, "clarify")
        ids, pools = _within(search, view, assigned, who, cross, channel)
        pages, entries = _entries(search, view, pools, ids, assigned, query, limit)
        # 旧安装件可能把会话凭据写成了普通原文。保持本机原件不变，整条不交给助手。
        with catalog(store) as db:
            entries = [row for row in entries if not contains_handle(db, canonical(row))]
        packet = _pack(entries, limit, budget, any(page.omitted for page in pages))
        output = packet["items"]
        search._certify(view, pages)
        verified = search._load()
        check(verified.head == log.head, "stale_snapshot")
        current = routes(store, verified)
        check(current is assigned or current == assigned, "stale_snapshot")
        engine.check_active(store.scope)
        end = datetime.now(UTC)
        fresh = search.snapshot(Horizon(end, end, view.horizon.subject))
        check(fresh.head == view.head and all(current[r["id"]].allows(who, cross)
              and usable(fresh, r["id"], engine.registry.readers) for r in output),
              "stale_snapshot")
        with catalog(store) as db:
            check(who == resolve(db, conversation), "stale_snapshot")
        return packet
