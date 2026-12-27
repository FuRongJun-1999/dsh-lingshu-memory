"""在既有 Engine 排序之前缩小候选。资料范围由已发布的版本决定。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from types import MappingProxyType
from uuid import uuid4

from .identities import Context, resolve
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
    human = Route("", "", "common", "本机人工")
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
                route = result[change.target] if change.target else human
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


def _within(search, view, assigned, who, cross):
    """功能名：限定当前请求的候选。适用条件：已重验身份、原件归属及时间投影。
    子功能：仅在同版本、同投影、同会话、同工作、同跨查选项和同部件集时复用编号集。
    不适用条件：不能替代最后的原件、授权、时间与归属检查。
    """
    cache = search._probe.routes.persona_index if search._probe is not None else None
    key = who, cross, view.enabled, view.horizon.subject
    if (cache is not None and assigned is cache.assigned and cache.editions is view.editions
            and cache.key == key):
        return Selection(view, cache.ids)
    ids = frozenset(k for k in view.live if assigned[k].allows(who, cross)
                    and usable(view, k, search.registry.readers))
    within = Selection(view, ids)
    if cache is not None and assigned is cache.assigned:
        cache.editions, cache.key, cache.ids = view.editions, key, ids
    return within


def recall(engine: Engine, conversation: str, query: str, *, cross: bool = False,
           limit: int = 8, budget: int = 16384) -> dict:
    """功能名：按工作范围查证原文。适用条件：本实例会话与明确的关键词。
    子功能：原始资格先于排名，多部件共用最终限额，交付前重核时间、来源和当前归属。
    不适用条件：不返回候选、已失效的演化结果或他人会话正文。
    """
    check(text(query, 256) and type(cross) is bool, "query")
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
        within = _within(search, view, assigned, who, cross)
        ids = within.ids
        hits, pages = [], []
        truncated = False
        for part in engine.registry.readers:
            page = search.in_view(part, Query(query, limit, 262144, inspect=True), view, within=within)
            check(page.status not in ("invalid", "unavailable", "paused"), "unavailable")
            pages.append(page)
            hits.extend(page.hits)
            truncated |= bool(page.omitted)
        output = []
        budget -= len(canonical(dict(status="found", items=[], truncated=False)).encode("utf8")) - 1
        for hit in sorted(hits, key=lambda h: (-h.score, h.document.id)):
            rid = hit.document.id
            check(rid in ids, "scope")
            note = view.live[rid]
            route = assigned[rid]
            entry = dict(id=rid, task=route.name, area=route.area, title=note.title,
                         content=note.body, part=note.part, source=note.source,
                         occurred=note.occurred.isoformat(), use=hit.use,
                         basis=sorted(note.references & ids))
            size = len(canonical(entry).encode("utf8")) + 1
            if len(output) >= limit or size > budget:
                truncated = True
                continue
            budget -= size
            output.append(entry)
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
        return dict(status="found" if output else "budget" if truncated else "unknown",
                    items=output, truncated=truncated)
