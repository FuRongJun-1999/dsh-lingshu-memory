"""在既有 Engine 排序之前缩小候选。资料范围由已发布的版本决定。"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from types import MappingProxyType
from uuid import uuid4

from .identities import Context, chat_code, contains_handle, resolve
from .instance_data import catalog
from .persona_materials import RETOLD_COPY
from ..kernel import Engine, Horizon, Query, Selection
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, text


@dataclass(frozen=True)
class Route:
    sid: str
    job: str
    area: str
    name: str
    actor: str = "local"
    original_job: str = ""
    creator: str = ""

    def identifier(self, nonce: str | None = None) -> str:
        """功能名：将归属绑定到原件号。适用条件：提交或复查一版 AI 原件。
        子功能：将随机号与归属摘要组合，管理表错配时拒绝。不适用条件：不认证系统用户。
        """
        nonce = nonce or uuid4().hex
        return "ai." + nonce + "." + digest([nonce, self.sid, self.job, self.area])[:32]

    def marker(self) -> str:
        """功能名：提供可核对的作者标记。适用条件：已验证归属。
        子功能：复用工作台聊天标记。不适用条件：不交付凭据或内部摘要。
        """
        return chat_code(self.sid) if self.sid else "本机"

    def allows(self, who: Context | None, cross: bool) -> bool:
        """功能名：判断候选范围。适用条件：当前窗口已识别。
        子功能：会话层仅限原窗口，工作层允许显式扩大，共同层全人格可读。不适用条件：不授予写权。
        """
        if who is None:
            return self.area == "common" and not cross
        if self.area == "session":
            return self.sid == who.sid and self.job == who.job
        return self.area == "common" or (self.area == "work" and (cross or who.job in (self.job, self.original_job)))


@dataclass
class _Index:
    """仅绑定当前文件端口的已验证清单。重读归属表后才能使用。"""

    registry: dict
    assigned: Mapping[str, Route]
    editions: object = None
    key: tuple = ()
    ids: frozenset[str] = frozenset()
    pools: tuple[frozenset[str], ...] = ()
    different: frozenset[str] = frozenset()


def routes(store, log) -> Mapping[str, Route]:
    """功能名：沿原提交链恢复版本归属。适用条件：持锁取得已核对账本。
    子功能：每次查登记表，仅在同一账本及归属完全一致时复用已验索引，桌面订正沿用前身归属。
    不适用条件：不把缺失的 AI 元数据当作公开记录。
    """
    with catalog(store) as db:
        registry = {rid: (sid, job, area, name, actor)
                    for rid, sid, job, area, name, actor in db.execute(
                        "SELECT r.id,r.sid,r.job,r.area,j.name,r.actor FROM requests r "
                        "JOIN jobs j ON j.id=r.job WHERE r.state IN ('saved','publishing')")}
    cache = store._routes if store._cached is not None and store._cached.log is log else None
    if cache is not None and cache.persona_index is not None and cache.persona_index.registry == registry:
        return cache.persona_index.assigned
    result = {}
    local = Route("", "", "common", "本机记录")
    for commit in log.commits:
        for position,change in enumerate(commit.changes):
            if not change.note:
                continue
            rid = change.note.id
            # 控制记录沿用各自的独立编号，权限来源使用原提交的申请令牌。
            generated = rid.startswith("piece.") and commit.token in registry
            if generated:
                check(rid=="piece."+digest([commit.token,position])[:40],"integrity")
            origin = (commit.token if (change.note.role == "control" or generated)
                      and commit.token in registry else rid)
            desktop_piece = rid.startswith("piece.") and (commit.token or "").startswith("desk.review.")
            if desktop_piece:
                check(rid=="piece."+digest([commit.token,position])[:40],"integrity")
                parents=change.note.references or {c.target for c in commit.changes if c.op=="archive"}
                check(len(parents)==1 and next(iter(parents)) in result,"integrity")
                source_route=result[next(iter(parents))]
                route=Route(source_route.sid,source_route.job,source_route.area,source_route.name,"local",
                            source_route.original_job,source_route.creator)
            elif origin.startswith("ai."):
                check(origin in registry, "integrity")
                route = Route(*registry[origin])
                check(route.actor in ("approved", "edited", "automatic"), "integrity")
                check(route.identifier(origin.split(".")[1]) == origin, "integrity")
            else:
                if change.target:
                    prior = result[change.target]
                    route = Route(prior.sid, prior.job, prior.area, prior.name)
                else:
                    route = local
            if change.target:
                original=result[change.target]
                check(route.area==original.area or original.area!="session","integrity")
                route=Route(route.sid,route.job,route.area,route.name,route.actor,
                            original.original_job or original.job,original.creator or original.marker())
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


def _different_titles(view, ids: frozenset[str], display=None) -> frozenset[str]:
    """功能名：识别可见材料中的同题不同文。适用条件：已经剔除不可读和正式争议记录。
    子功能：仅比较规范化题名及完整正文，先于数量与字节截断。不适用条件：不推断语义矛盾或泄露其他范围。
    """
    seen, different = {}, set()
    for rid in ids:
        note = view.live[rid]
        name = display[rid].get("title", note.title) if display else note.title
        title = name.strip().casefold()
        if seen.setdefault(title, note.body) != note.body:
            different.add(title)
    return frozenset(different)


def _own_pending(db, who: Context, query: str) -> bool:
    """功能名：仅提醒本会话同题待批。适用条件：当前会话查询完整题名。
    子功能：复核提交摘要，只返回布尔值。不适用条件：不交付正文、待办编号、其他会话或旧工作的待办。
    """
    rows = db.execute("SELECT id,stamp,draft FROM requests WHERE state='pending' AND sid=? AND job=?",
                      (who.sid, who.job))
    title = query.strip().casefold()
    for rid, stamp, raw in rows:
        data = loads(raw)
        check(digest([rid, data]) == stamp, "integrity")
        if data.get("title", "").strip().casefold() == title:
            return True
    return False


def _raw(note):
    """功能名：判断是否归入原始材料。适用条件：聊天查阅本库资料。
    子功能：对转述副本的本地修订仍保留转述分类。不适用条件：该分类不能决定证明是否独立。
    """
    return note.root and RETOLD_COPY not in note.tags


def _within(store, search, view, assigned, who, cross, channel):
    """功能名：为原始记录与派生材料分别限定候选。适用条件：已重验身份和归属。
    子功能：先做同一份可见性检查，再按版本依据分路，缓存绑定工作、会话、投影与部件集。
    不适用条件：不能把原始记录等同于用户亲口确认，不能替代交付前的重查。
    """
    cache = search._probe.routes.persona_index if search._probe is not None else None
    key = who, cross, view.enabled, view.horizon.subject
    if (cache is not None and assigned is cache.assigned and cache.editions is view.editions
            and cache.key == key):
        ids, pools, different = cache.ids, cache.pools, cache.different
    else:
        # 历史凭据也要在排名和同题比较之前剔除，不能占掉正常命中或产生虚假的核对提示。
        with catalog(store) as db:
            ids = frozenset(k for k, note in view.live.items()
                            if assigned[k].allows(who, cross) and usable(view, k, search.registry.readers)
                            and not contains_handle(db, k, note.source, assigned[k].name, note.title, note.body))
        derived = frozenset(k for k in ids if not _raw(view.live[k]))
        pools = (ids - derived if derived else ids, derived)
        different = _different_titles(view, ids)
        if cache is not None and assigned is cache.assigned:
            cache.editions, cache.key, cache.ids, cache.pools = view.editions, key, ids, pools
            cache.different = different
    return ids, different, tuple(Selection(view, pool) for kind, pool in zip(("raw", "derived"), pools)
                                 if pool and channel in ("all", kind))


_POLICY = ("只列已保存材料。批准保存不代表核实，incomplete 为待核实。"
           "转述和猜测不算用户确认，计划不等于完成。按来源核对日期，以明确更正为准，缺证据请说明。")


def _entries(search, view, pools, ids, assigned, query, limit, different, display):
    """功能名：分路检索单人格记忆并标明计划原件。适用条件：已锁定同一投影和可读集合。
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
            entries.append(dict(id=rid, task=route.name, area=route.area, title=note.title, saved_by=route.actor,
                                content=note.body, source=note.source,
                                part="plan" if (note.part, note.kind) == ("library", "goal") else note.part,
                                occurred=note.occurred.isoformat(), use=hit.use,
                                channel="raw" if _raw(note) else "derived", origin=note.origin,
                                basis=sorted(note.references & ids), **_source_date(note)))
            if route.original_job and route.original_job!=route.job:
                entries[-1].update(creator=route.creator,editor=route.marker())
            if display:
                entries[-1].update(display[rid])
            if entries[-1]["title"].strip().casefold() in different:
                entries[-1]["needs_check"] = True
    # 部分词面命中的原始记录不能盖住按完整标题点名的现行知识。
    # 只信任内核的核实状态，AI 提炼的同名摘要也不能自行取得这个优先位。
    title = query.strip().casefold()
    for i, row in enumerate(entries):
        if row["use"] == "ready" and row["title"].strip().casefold() == title:
            entries.insert(0, entries.pop(i))
            break
    return pages, entries


def _portrait_entries(lens,entries,view,pools,assigned,different,display):
    """功能名：将联系人线索解析回本次可查的原件。适用条件：已计算权限和检索范围。
    子功能：限定当前选择、实际日期、可用状态和同题提醒。不适用条件：不使用索引当原件，不绕过末次复核。
    """
    if not lens:
        return entries
    automatic = lens.get("automatic", False)
    phrase = lens.get("cue", "").strip().casefold()
    rows=lens.get("rows",{})
    scoped=set().union(*(pool.ids for pool in pools))
    result=[]
    for rid,fragments in rows.items():
        focus = fragments[0]
        if rid not in scoped or rid not in display:
            continue
        n=view.live[rid]
        proof=view.proofs.get(rid)
        if not _raw(n) or n.references or not proof or proof.use not in ("ready","incomplete"):
            continue
        route=assigned[rid]
        item=dict(id=rid,task=route.name,area=route.area,title=n.title,saved_by=route.actor,content=n.body,source=n.source,
            part="plan" if n.kind=="goal" else n.part,occurred=n.occurred.isoformat(),use=proof.use,channel="raw",origin=n.origin,
            basis=[],contact=focus,**_source_date(n))
        item.update(display[rid])
        if len(fragments) > 1:
            item["contact_fragments"] = fragments
        if route.original_job and route.original_job!=route.job:
            item.update(creator=route.creator,editor=route.marker())
        if item["title"].strip().casefold() in different or any("verify" in fact for fact in fragments):
            item["needs_check"]=True
            for fact in fragments:
                fact["verify"]="记录存在不同说法，先核对人物、时间、场合与原件。"
        result.append(item)
    if automatic:
        # 人物片段不合格时，绝不能以普通提醒重新交付同一份原件。
        guarded = lens["guarded"] | rows.keys()
        return result + [row for row in entries if row["id"] not in guarded]
    if not (result or lens.get("matched") or lens.get("choices") or lens.get("verify")):
        return entries
    originals, related = [], []
    included = {row["id"] for row in result}
    for row in entries:
        if row["id"] in included or row["channel"] != "raw" or not phrase:
            continue
        exact = phrase in row["title"].casefold() or phrase in row["content"].casefold()
        if not exact and (lens.get("choices") or row["id"] not in lens.get("references", ())):
            continue
        (originals if exact else related).append(dict(row, reference_only=True,
            contact_notice="已找到相关原话，仅供查证。未据此确认人物归属、分工或偏好。"))
    return originals + result + related


def _packet(items, truncated, pending=False, scope=None):
    """功能名：说明单人格材料的用途与缺口。适用条件：已挑选本次交付的整条记录。
    子功能：只用交付内容标记未附依据与预算截断，保持空结果的既有返回格式。
    不适用条件：没有独立证据清单，不能按相关性或条数宣称找全。
    """
    extra = {"scope": scope} if scope else {}
    if not items and not truncated:
        return dict(status="pending" if pending else "unknown", items=[], truncated=False, **extra)
    if pending:
        extra["pending"] = True
    if not items:
        return dict(status="budget", items=[], truncated=True, **extra)
    gaps = ["retrieval_incomplete"]
    if truncated:
        gaps.append("budget_truncated")
    raw = {i["id"] for i in items if i["channel"] == "raw"}
    if any(not i["basis"] or not raw.issuperset(i["basis"])
           for i in items if i["channel"] == "derived"):
        gaps.append("raw_not_included")
    policy = _POLICY
    if any(item.get("match") == "related" for item in items):
        policy += "标为 related 的材料仅供参考，题目和正文没有完整查询字样。"
    if any(item.get("session") for item in items):
        policy += ("session 只比对本次可见原件，字面符合不代表活动仍有效。按 checks 核对地区、活动和场次。"
                   "reference_only 仅供查证，不能据此给出当前安排。变化依据见 change_source，时间以原话为准。")
    if any(item.get("contact_notice") for item in items):
        policy += "标有 contact_notice 的条目只供核对原话，不作人物结论。"
    if any(item.get("needs_check") for item in items):
        policy += "同题记录有不同说法，请核对原件，不要自行选一个当结论。"
    return dict(status="found", items=items, truncated=truncated, reading_policy=policy,
                coverage_certified=False, coverage_gaps=gaps, **extra)


def _pack(entries, limit, budget, omitted, pending=False, scope=None):
    """功能名：按最终 JSON 字节数交付整条记录。适用条件：两路已独立排列。
    子功能：先试完整结果，再依次核算正文、元数据、说明、缺口与分隔符，跳过放不下的整条。
    不适用条件：不截断原话，不把每路取件的额度相加作为模型输出预算。
    """
    if not omitted and len(entries) <= limit:
        packet = _packet(entries, False, pending, scope)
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
        header = _packet([*items, entry], True, pending, scope)
        header["items"] = []
        if len(canonical(header).encode("utf8")) + used + size <= budget:
            items.append(entry)
            used += size
    return _packet(items, True, pending, scope)


def recall(engine: Engine, conversation: str | None, query: str, *, cross: bool = False,
           limit: int = 8, budget: int = 16384, channel: str = "all", hidden=frozenset(),
           common_only: bool = False, project=None, filtered=False, lens=None, automatic=False) -> dict:
    """功能名：按工作范围查证原文。适用条件：本实例会话与明确的关键词。
    子功能：只按可见题文标明完整字样或仅相关，多部件共用最终限额，交付前重核时间、来源和当前归属。
    不适用条件：未建身份的受管首轮只可查共同原件，不返回候选、已失效的结果或他人会话正文。
    """
    check(text(query, 256) and type(cross) is bool and channel in ("all", "raw", "derived"), "query")
    check(type(limit) is int and 1 <= limit <= 30 and type(budget) is int
          and 256 <= budget <= 65536, "budget")
    store = engine.store
    with store.lock:
        if common_only:
            check(conversation is None and not cross and channel == "raw", "scope")
            who, pending = None, False
        else:
            with catalog(store) as db:
                who = resolve(db, conversation)
                pending = not filtered and _own_pending(db, who, query)
        engine.check_active(store.scope)
        search = engine._for_search()
        log = search._load()
        assigned = routes(store, log)
        now = datetime.now(UTC)
        view = search.focus(search.snapshot(Horizon(now, now)), query)
        check(view is not None, "clarify")
        ids, different, pools = _within(store, search, view, assigned, who, cross, channel)
        rank, display = search, None
        if hidden:
            ids = ids - hidden
        if project:
            rank, display = project(search, view, assigned, who, cross, ids)
            check(display.keys() <= ids, "scope")
            ids = frozenset(display)
        if hidden or project:
            pools = tuple(Selection(view, p.ids & ids) for p in pools if p.ids & ids)
            different = _different_titles(view, ids, display)
        from ..plugins import session_evidence
        # 即使只取首条也要读到同范围内的后续变更。仍由原检索器、相同权限与预算取件。
        inspect_events = session_evidence.request(query)[0] is not None
        probe_limit = 100 if inspect_events else limit
        pages, entries = _entries(rank, view, pools, ids, assigned, query, probe_limit, different, display)
        entries = _portrait_entries(lens,entries,view,pools,assigned,different,display)
        # 旧安装件可能把会话凭据写成了普通原文。保持本机原件不变，整条不交给助手。
        with catalog(store) as db:
            entries = [row for row in entries if not contains_handle(db, canonical(row))]
        # 只说明已选题文里是否有完整查询字样。不从其他会话、隐藏依据或标签推断。
        phrase = query.strip().casefold()
        from ..plugins.portrait_voices import perspective
        for row in entries:
            if not lens or not lens.get("automatic"):
                row.update(perspective(view.live[row["id"]]))
            literal = phrase in row["title"].casefold() or phrase in row["content"].casefold()
            row["match"] = "literal" if literal else "related"
        if inspect_events or automatic:
            entries = session_evidence.arrange(
                query, entries, automatic=automatic, incomplete=any(page.omitted for page in pages),
                today=now.astimezone().date(),
            )
        scope = "common" if common_only else "cross" if cross else "current"
        packet = _pack(entries, limit, budget, any(page.omitted for page in pages), pending, scope)
        if lens and lens.get("choices"):
            with catalog(store) as db:
                if not contains_handle(db, canonical(lens["choices"])):
                    info=dict(packet,contacts=lens["choices"],ambiguous=True,hint="有同名称呼，请先核对下列联系人，再按编号查看。")
                    if len(canonical(info).encode()) > budget:
                        info = dict(packet, ambiguous=True, hint="有同名，请先选择联系人。")
                        if len(canonical(info).encode()) > budget:
                            info = dict(_packet([], True, pending, scope), ambiguous=True,
                                        hint="有同名，请先选择联系人。")
                    check(len(canonical(info).encode()) <= budget, "budget")
                    packet = info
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
        if packet.get("ambiguous"):
            # 同名候选也受原件和控制记录的有效期限制。跨越期限时不能交付旧名单。
            check(fresh.controls == view.controls and fresh.editions == view.editions, "stale_snapshot")
        if who is not None:
            with catalog(store) as db:
                check(who == resolve(db, conversation), "stale_snapshot")
        return packet


def checked_response(first, rows, truncated):
    """功能名：按普通正文的原有格式重算有缺项时的交付政策。适用条件：同一会话、同一请求下已核验的原件。
    子功能：保留原范围、截断说明和待批提示，重新核对附带依据。不适用条件：不声明已查全。
    """
    return _packet(rows, first["truncated"] or truncated, first.get("pending") or first["status"]=="pending",
                   first["scope"])
