"""在既有 Engine 排序之前缩小候选。资料范围由已发布的版本决定。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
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


def routes(store, log) -> dict[str, Route]:
    """功能名：沿原提交链恢复版本归属。适用条件：持锁取得已核对账本。
    子功能：按不可变编号验证登记，桌面订正沿用前身归属，漏项停止交付。
    不适用条件：不把缺失的 AI 元数据当作公开记录。
    """
    with catalog(store) as db:
        registry = {rid: Route(sid, job, area, name)
                    for rid, sid, job, area, name in db.execute(
                        "SELECT r.id,r.sid,r.job,r.area,j.name FROM requests r "
                        "JOIN jobs j ON j.id=r.job WHERE r.state IN ('saved','publishing')")}
    result = {}
    human = Route("", "", "common", "本机人工")
    for commit in log.commits:
        for change in commit.changes:
            if not change.note:
                continue
            rid = change.note.id
            if rid.startswith("ai."):
                route = registry.get(rid)
                check(route and route.identifier(rid.split(".")[1]) == rid, "integrity")
            else:
                route = result[change.target] if change.target else human
            result[rid] = route
    return result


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
        ids = frozenset(k for k in view.live if assigned[k].allows(who, cross)
                        and usable(view, k, engine.registry.readers))
        within = Selection(view, ids)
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
        check(verified.head == log.head and routes(store, verified) == assigned, "stale_snapshot")
        engine.check_active(store.scope)
        end = datetime.now(UTC)
        fresh = search.snapshot(Horizon(end, end, view.horizon.subject))
        check(fresh.head == view.head and all(usable(fresh, r["id"], engine.registry.readers) for r in output),
              "stale_snapshot")
        with catalog(store) as db:
            check(who == resolve(db, conversation), "stale_snapshot")
        return dict(status="found" if output else "budget" if truncated else "unknown",
                    items=output, truncated=truncated)
