"""已签发账户的受管记忆。读取、写入、版本审阅使用同一份权限和原件。"""

from __future__ import annotations

from contextlib import ExitStack, closing
from datetime import datetime, timezone
from functools import partial
from heapq import merge
from itertools import chain
from operator import itemgetter
from pathlib import Path

from ..kernel import duties
from ..kernel.legacy_cues import Context
from ..kernel.ledger import digest
from ..kernel.mandate import delegate
from ..kernel.material import Material
from ..kernel.model import check, key, text
from ..kernel.records import (
    ACTIONS,
    PARTS,
    Filters,
    Reader,
    available,
    present,
    validate_request,
)
from . import dsh_personal, record_buckets, record_cues, record_documents, record_terms
from .issued_access import load_policy
from .record_store import (
    VISIBLE,
    append,
    checked,
    current,
    has_state,
    head_row,
    identity_of,
    materialize,
    transaction,
)

_RECENT = 192
_POSITIONS = 32


def _commit(rid: str, event: dict, version: str, replay: bool) -> dict:
    """功能名：返回单笔写入结果。适用条件：命令匹配已提交的版本。
    子功能：分开原提交状态、提交时间和重放标志。不适用条件：代替再次读取当前状态。
    """
    return dict(
        id=rid,
        version=version,
        action=event["action"],
        at=event["at"],
        committed_state=event["status"],
        duplicate=replay,
    )


def _snapshot(db, actor: Reader) -> tuple[str, int]:
    """功能名：生成受管列表版本。适用条件：指定读事务。
    子功能：合并记录末端和发布变化，返回绑定身份及授权版的摘要与最高序号。不适用条件：凭版本号读取原文。
    """
    high = db.execute("SELECT coalesce(max(seq),0) FROM revisions").fetchone()[0]
    states = db.execute("SELECT ticket,state,finished FROM imports ORDER BY ticket")
    return digest(
        [
            actor.account,
            actor.subject,
            actor.session,
            actor.stamp,
            high,
            record_cues.ready(db),
            [list(row) for row in states],
        ]
    ), high


def _remember(cache, key, value):
    """功能名：限制连接内的热位置数量。
    适用条件：仅保留按授权版本及查询参数摘要区分的位置。
    子功能：最近使用的条目后移，超出容量淘汰最早条目。
    不适用条件：保存原文、读取资格或空结果。
    """
    cache.pop(key, None)
    if len(cache) >= _POSITIONS:
        cache.pop(next(iter(cache)))
    cache[key] = value


def _locate(db, addresses, scopes, needle):
    """功能名：按上次成功定位的页回查本版记录。
    适用条件：账户、会话、授权、版本、迁入可见性和全部查询条件相同。
    子功能：在当前事务重查末版和字面，核对每个序号与版号，有缺项就走完整查询。
    不适用条件：跳过首次读者上限、复核状态、分桶条件或原件校验。
    """
    marks = ",".join("?" for _ in addresses)
    areas = ",".join("?" for _ in scopes)
    rows = db.execute(
        "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq "
        "FROM revisions e CROSS JOIN records r ON r.id=e.id AND e.version=r.latest "
        f"WHERE e.seq IN ({marks}) AND r.scope IN ({areas}) AND " + VISIBLE,
        (*[seq for seq, _, _ in addresses], *scopes),
    )
    by_address = {(r["seq"], r["version"]): r for r in rows}
    direct, catalog = [], []
    for seq, version, supplemental in addresses:
        row = by_address.get((seq, version))
        if row is None or (needle in row["folded"]) == supplemental:
            return None
        (catalog if supplemental else direct).append(row)
    return direct, catalog


def _partition(
    db, scopes, needle, state, part, filters, low, high, buckets, terms, calendar
):
    """功能名：按序号区间和授权分桶建立候选游标。
    适用条件：已区分热区、分桶目录和词面索引。
    子功能：在加载版本前用索引排除范围、日期与用途不符的行，始终回连实际末版及迁入状态。
    不适用条件：以游标命中代替访问策略或交付未经核验的文件。
    """
    source, order = "revisions e ", "e.seq"
    conditions, params = (
        record_buckets.predicates(scopes, part, filters) if buckets else ([], [])
    )
    if terms:
        source = (
            "record_terms_v1 CROSS JOIN revisions e ON e.seq=record_terms_v1.rowid "
        )
        order = "record_terms_v1.rowid"
        conditions.append("record_terms_v1 MATCH ?")
        params.append(terms)
    elif calendar:
        source += calendar
    elif buckets and len(scopes) == 1:
        source += record_buckets.driver(filters)
    conditions.extend((order + ">?", order + "<=?"))
    params.extend((low, high))
    if state:
        conditions.append("e.state=?")
        params.append(state)
    if needle:
        conditions.append("instr(e.folded,?)>0")
        params.append(needle)
    marks = ",".join("?" for _ in scopes)
    conditions.extend((f"r.scope IN ({marks})", VISIBLE))
    return db.execute(
        "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded,e.seq "
        "FROM " + source + "CROSS JOIN records r ON r.id=e.id AND e.version=r.latest "
        "WHERE " + " AND ".join(conditions) + " ORDER BY " + order + " DESC",
        (*params, *scopes),
    )


def _candidates(db, scopes, needle, verification, part, high, ceiling, filters):
    """功能名：从近到远查找当前修订。
    适用条件：查询快照和已授权范围已经固定。
    子功能：热页先查地址，精确分桶按范围归并，未指定分桶时衔接近期段和词面索引。
    不适用条件：预先截断未核准的命中或跳过读者及状态复核。
    """
    state = verification
    buckets = record_buckets.ready(db)
    if state and (
        not has_state(db)
        or db.execute("SELECT 1 FROM revisions WHERE state IS NULL LIMIT 1").fetchone()
    ):
        state = None
    scoped = buckets and len(scopes) <= 16
    calendar = record_buckets.small_calendar(db, scopes, filters) if buckets else ""
    if calendar or buckets and filters.active and not needle:
        floor = 0
    elif scoped:
        floor = record_buckets.recent_floor(db, scopes, ceiling, _RECENT)
    else:
        floor = max(0, ceiling - _RECENT)
    terms = None
    while ceiling:
        groups = [(s,) for s in scopes] if scoped and not terms else [scopes]
        with ExitStack() as stack:
            streams = [
                stack.enter_context(
                    closing(
                        _partition(
                            db,
                            group,
                            needle,
                            state,
                            part,
                            filters,
                            floor,
                            ceiling,
                            buckets,
                            terms,
                            calendar,
                        )
                    )
                )
                for group in groups
            ]
            yield from merge(*streams, key=itemgetter("seq"), reverse=True)
        ceiling, floor = floor, 0
        if ceiling:
            terms = record_terms.match(db, needle, scopes, state, part, ceiling, high)


def _ordered(direct, lookup, qualify):
    """功能名：依次查找直接证据与目录线索。适用条件：已固定读取快照。
    子功能：正文优先。句中命中按相关性取三件，再按版本顺序补两件同核验状态的近期记录，继续原序。
    不适用条件：把目录顺序当热页位置，或从换版先后推断事实发生时间。
    """
    yield from qualify(direct, False)
    if lookup is None:
        return
    reserved = {}
    with closing(lookup()) as stream:
        for candidate in qualify(stream, True):
            row, _, _, event, _, route = candidate
            if route["exact"] or "related" in route["fields"]:
                yield candidate
                continue
            state = event["status"]
            first = reserved.setdefault(state, set())
            if len(first) == 3:
                # 先过读权和条件再占名额。两路都不读取原件，交付时才复核。
                with closing(lookup(recent=state)) as recent:
                    for extra in qualify(recent, True):
                        latest, _, _, revision, _, match = extra
                        if (
                            latest["seq"] not in first
                            and revision["status"] == state
                            and "related" not in match["fields"]
                        ):
                            first.add(latest["seq"])
                            yield extra
                            if len(first) == 5:
                                break
            if row["seq"] not in first:
                if len(first) < 3:
                    first.add(row["seq"])
                yield candidate


def _qualified(
    db,
    actor,
    policy,
    stream,
    supplemental=False,
    *,
    indexed,
    context,
    part=None,
    verification=None,
    filters=None,
    automatic=False,
):
    """功能名：按同一套读权和条件筛选直接命中和目录候选。适用条件：已固定当前授权与搜索上下文。
    子功能：复核末版和筛选项，旧件订正后不复用旧词，未解条件和错误处置件仅供查证。
    不适用条件：用目录替代原件复算，或从别名推断身份与核准。
    """
    supplied = (
        context.observation_position or context.observation_tool or context.observed_on
    )
    for row in stream:
        identity = identity_of(row)
        if not available(policy, actor, identity):
            continue
        if (
            automatic
            and identity.get("classification", {}).get("level") == "restricted"
        ):
            continue
        if part is not None and part != identity["part"]:
            continue
        _, event = checked(db, row, identity=identity, projection=True)
        if event["status"] == "withdrawn":
            continue
        if verification is not None and event["status"] != verification:
            continue
        if filters is not None and not filters.accepts(event):
            continue
        cues = route = None
        if identity["origin"] == "legacy":
            if not indexed and (automatic or supplied):
                continue
            if not indexed:
                route = dict(
                    fields=[],
                    conditions="needs_review",
                    importance=None,
                    exact=False,
                    use="reference_only",
                )
            else:
                check(
                    type(event["content"]) is dict and "md" in event["content"],
                    "integrity",
                )
            if indexed and event["content"]["md"] == identity["source"]:
                cues = record_cues.lookup(db, identity)
                route = context.match(cues)
                if route is None or (
                    automatic and route["conditions"] == "needs_review"
                ):
                    continue
        if supplemental and (
            not route or not route["fields"] or (automatic and not route["exact"])
        ):
            continue
        yield row, supplemental, identity, event, cues, route


def _detail(db, actor, policy, row, indexed):
    """功能名：按指定版次核对原件与适用条件。适用条件：先核对当前可见版本，再查同号旧版。
    子功能：每版只使用自身指向的旧原件及相应条件，订正后分开判定。不适用条件：绕过当前撤回。
    """
    selected = next(
        _qualified(
            db,
            actor,
            policy,
            (row,),
            context=Context(""),
            indexed=indexed,
        ),
        None,
    )
    check(selected is not None, "unavailable")
    _, _, identity, entry, cues, route = selected
    if db.markdown:
        entry = materialize(db, row, identity, entry, cues=cues)
    return identity, entry, route


def _describe(hit, route, via):
    """功能名：区分版本核准与本次适用性。适用条件：已核读的受管记录。
    子功能：列表和按号查证均保留条件待核，弱联想只供参考。不适用条件：修改核准或历史。
    """
    if route and (route["fields"] or route["conditions"] != "unspecified"):
        hit["legacy_route"] = dict(route, via=via)
        if route["conditions"] == "needs_review" or (
            via == "catalog" and not route["exact"]
        ):
            hit["use"] = "reference_only"


class Records:
    """由可信宿主创建并绑定一个现场身份。权限有变即要求重新绑定。"""

    def __init__(
        self,
        home: Path | str,
        account: str,
        subject: str,
        session: str,
        *,
        personal=None,
    ):
        """功能名：绑定一份受管读写会话。适用条件：上层已确认实际操作人和账户。
        子功能：统一目录类型，要求已签发授权、主体匹配并固定当前版，分页位置仅限本对象。
        不适用条件：外部调用者自行挑选身份。
        """
        if not isinstance(home, (Path, str)):
            raise TypeError("home 须为 Path 或路径字符串")
        check(not isinstance(home, str) or bool(home.strip()), "home")
        home = Path(home)
        policy = load_policy(home, require_issued=True)
        self.home = home
        self.actor = (
            dsh_personal.reader(home, account, subject, session, policy, **personal)
            if personal is not None
            else Reader(
                account,
                subject,
                session,
                policy.stamp,
                *delegate(policy.governance, session),
            )
        )
        self.actor.check(policy)
        self._positions: dict[str, int] = {}
        self._hot: dict[str, tuple] = {}

    def snapshot(self) -> str:
        """功能名：读取受管账本的当前标记。适用条件：固定账户与会话。
        子功能：重验权限并核对版次及批次状态。不适用条件：枚举正文或签发其他权限。
        """
        with transaction(self.home, self.actor) as (db, _):
            return _snapshot(db, self.actor)[0]

    def scopes(self) -> dict:
        """功能名：列出本次可读范围与各自操作。适用条件：受管会话仍有效。
        子功能：按已授予会话返回写入、审阅和迁入资格。不适用条件：披露其他读者名单。
        """
        return self.capabilities()["scopes"]

    def capabilities(self) -> dict:
        """功能名：识别当前磁盘格式和实际可用操作。
        适用条件：受管会话已固定身份。
        子功能：保持旧格式查阅，只有升级后才交付可变更操作及已签发的任务限制。
        不适用条件：改变已签发权限或在浏览器发起升级。
        """
        with transaction(self.home, self.actor) as (db, policy):
            scopes = {
                scope: [
                    r
                    for r in ("write", "review", "import")
                    if db.markdown and self.actor.allowed(policy, scope, r)
                ]
                for scope in self.actor.scopes(policy)
            }
            result = dict(scopes=scopes, markdown=db.markdown)
            if task := duties.duty(policy.governance, self.actor.session):
                result["duty"] = dict(task)
            return result

    def submit(self, action: str, **data) -> dict:
        """功能名：提交受管写入、修订、审阅或撤回。适用条件：宿主在本次调用授予相应操作。
        子功能：按账户、主体和会话隔离令牌，核对岗位、任务、密级和版本，新增时固定主体、记录密级并保留回执。
        不适用条件：静态写入器、凭旧核验自动升级或持过期身份重领回执。
        """
        return self._submit(action, data)

    def _submit(self, action, data, *, binding=None):
        """功能名：按原权限提交。适用条件：受管动作或持有人预览后的确认。
        子功能：在写事务内重验可选的持有人绑定与预览快照。不适用条件：从用户命令传入授权选项。
        """
        validate_request(action, data)
        scope = data["scope"]
        actor = self.actor
        request = digest([actor.account, actor.subject, actor.session, data["token"]])
        fingerprint = digest([action, data])
        with transaction(self.home, actor, writing=True) as (db, policy):
            if binding is not None:
                from .local_authority import check_holder

                key_file, expected = binding
                check_holder(self, policy, actor.subject, key_file)
                check(_snapshot(db, actor)[0] == expected, "stale_snapshot")
            check(actor.allowed(policy, scope, ACTIONS[action]), "access")
            task = duties.duty(policy.governance, actor.session)
            prior = db.execute(
                "SELECT a.fingerprint,e.id,e.entry,e.version,e.folded,r.scope,r.run,r.identity "
                "FROM receipts a JOIN revisions e ON e.version=a.version "
                "JOIN records r ON r.id=e.id WHERE a.request=?",
                (request,),
            ).fetchone()
            if prior is not None:
                check(prior["fingerprint"] == fingerprint, "token_conflict")
                identity = identity_of(prior)
                duties.mutation(task, identity, action, actor.session)
                current(
                    db, actor, policy, identity["id"], include_closed=True, scope=scope
                )
                _, event = checked(db, prior, identity=identity)
                return _commit(identity["id"], event, prior["version"], True)
            previous = None
            if action == "add":
                identity = dict(
                    id="rec-" + request,
                    account=actor.account,
                    origin="recorded",
                    scope=scope,
                    part=data["part"],
                    audience=actor.audience(policy, scope),
                )
                if task:
                    identity["classification"] = dict(
                        task=task["task"],
                        level=task["level"],
                        **(
                            {"session": actor.session}
                            if task["level"] == "private"
                            else {}
                        ),
                    )
                if actor.operator is not None:
                    identity["subject"] = actor.subject
                check(available(policy, actor, identity), "unavailable")
            else:
                identity, previous, version = current(
                    db, actor, policy, data["id"], scope=scope
                )
                check(version == data["expected"], "stale_snapshot")
            duties.mutation(task, identity, action, actor.session)
            entry, version = append(
                db,
                actor,
                identity,
                action,
                data,
                datetime.now(timezone.utc),
                previous,
                position=task["role"] if task else None,
            )
            db.execute(
                "INSERT INTO receipts VALUES(?,?,?)", (request, fingerprint, version)
            )
            return _commit(identity["id"], entry, version, False)

    def original(self, rid: str, *, scope: str | None = None) -> dict:
        """功能名：按当前资格查旧原件。适用条件：可读的旧来源记录。
        子功能：重验整单可见性、撤回、当前读者及原始字节摘要，返回未改写字节和历史坐标。
        不适用条件：把原件上的旧验证标记继承为新版核准、读取前像或追踪外部链接。
        """
        check(key(rid), "identifier")
        with transaction(self.home, self.actor) as (db, policy):
            ident, _, head = current(db, self.actor, policy, rid, scope=scope)
            check(ident["origin"] == "legacy", "unavailable")
            inline = db.execute(
                "SELECT original FROM records WHERE id=?", (rid,)
            ).fetchone()[0]
            raw = record_documents.source(db, ident, inline)
            return dict(
                id=rid,
                version=head,
                old_id=ident["old_id"],
                source=ident["source"],
                legacy=ident["legacy"],
                raw=raw,
                verification="unverified",
                use="reference_only",
            )

    def get(
        self, rid: str, *, version: str | None = None, scope: str | None = None
    ) -> dict:
        """功能名：读取当前或指定旧版。适用条件：仍有当前原件读取资格。
        子功能：先核最新撤回，再按编号与版次精确定位，历史版本始终只供参考。
        不适用条件：从已撤回正文或其他记录借用已核验结论。
        """
        return self._read_version(rid, version, scope)[0]

    def material(self, rid: str, *, version: str | None = None, scope: str | None = None) -> Material:
        """功能名：调阅受管证据。适用条件：已绑定账户的当前或历史版。
        子功能：与原详情共用一次事务，取该版真实前身。不适用条件：复活撤回件或借用其他版本的审阅。
        """
        item, previous = self._read_version(rid, version, scope)
        return Material.managed(item, previous)

    def _read_version(self, rid, version, scope):
        """功能名：定位可读版次。适用条件：已签发账户。
        子功能：先核现状再读指定版，前身只从已核对的版本行取得。不适用条件：按时间猜测版本。
        """
        check(key(rid) and (version is None or key(version)), "identifier")
        with transaction(self.home, self.actor) as (db, policy):
            indexed = db.markdown and record_cues.ready(db)
            row = head_row(db, rid, scope)
            identity, entry, route = _detail(db, self.actor, policy, row, indexed)
            head = row["version"]
            if version is not None and version != head:
                row = db.execute(
                    "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded "
                    "FROM revisions e JOIN records r ON e.id=r.id WHERE e.id=? AND e.version=?",
                    (rid, version),
                ).fetchone()
                check(row is not None, "unavailable")
                identity, entry, route = _detail(db, self.actor, policy, row, indexed)
            result = present(identity, entry, version or head, detail=True)
            result["current"] = result["version"] == head
            _describe(result, route, "id")
            if not result["current"]:
                result["use"] = "reference_only"
            return result, entry["previous"]

    def history(
        self, rid: str, *, limit=20, before: str | None = None, scope: str | None = None
    ) -> list[dict]:
        """功能名：查看版本及每次审阅的依据。适用条件：当前仍有权读取该原件。
        子功能：回溯指向前版的链，区分记忆主体、会话主体和实际执行人，保留核验与撤销信息。
        不适用条件：恢复旧版权限或让已撤回记忆再出现。
        """
        check(
            key(rid)
            and type(limit) is int
            and 1 <= limit <= 100
            and (before is None or key(before)),
            "arguments",
        )
        with transaction(self.home, self.actor) as (db, policy):
            identity, _, head = current(db, self.actor, policy, rid, scope=scope)
            expected = head
            items = []
            for row in db.execute(
                "SELECT r.id,r.scope,r.identity,r.run,e.entry,e.version,e.folded "
                "FROM revisions e JOIN records r ON e.id=r.id WHERE e.id=? ORDER BY seq DESC",
                (rid,),
            ):
                check(row["version"] == expected, "integrity")
                _, event = checked(db, row)
                expected = event["previous"]
                if before is not None:
                    if before == row["version"]:
                        before = None
                    continue
                items.append(
                    dict(
                        version=row["version"],
                        actor=event["actor"],
                        **(
                            {"position": event["position"]}
                            if "position" in event
                            else {}
                        ),
                        **(
                            {
                                "subject": identity.get("subject"),
                                "operator": event["operator"],
                                "operator_kind": event["operator_kind"],
                            }
                            if "operator" in event
                            else {}
                        ),
                        current=row["version"] == head,
                        verification=event["status"],
                        at=event["at"],
                        action=event["action"],
                        review=event["review"],
                        reason=event["reason"],
                    )
                )
                if len(items) == limit:
                    break
            else:
                check(expected is None and before is None, "unavailable")
            return items

    def search(
        self,
        query: str = "",
        *,
        scope: str | None = None,
        part: str | None = None,
        verification: str | None = None,
        since: str | None = None,
        through: str | None = None,
        purpose: str | None = None,
        date_by: str = "known",
        observation_position: str | None = None,
        observation_tool: str | None = None,
        observed_on: str | None = None,
        automatic: bool = False,
        limit: int = 20,
        offset: int = 0,
        snapshot: str | None = None,
    ) -> dict:
        """功能名：按当前权限查询受管记忆。适用条件：已绑定的显式查询。
        子功能：核对范围和快照，按观测条件选择目录查询路径，复核当前读权、版次、部件和条件后再截断。
        不适用条件：把未验证的命中注入自动推理或依赖分页猜测总数。
        """
        check(
            type(automatic) is bool
            and (not automatic or (verification == "verified" and bool(query)))
            and (query == "" or text(query, 128))
            and type(limit) is int
            and 1 <= limit <= 100
            and type(offset) is int
            and 0 <= offset <= 1_000_000
            and (not offset or snapshot is not None)
            and (part is None or type(part) is str and part in PARTS)
            and verification in (None, "unverified", "verified"),
            "arguments",
        )
        with transaction(self.home, self.actor) as (db, policy), ExitStack() as readers:
            scopes = self.actor.scopes(policy)
            if scope is not None:
                check(scope in scopes, "access")
                scopes = (scope,)
            stamp, high = _snapshot(db, self.actor)
            check(snapshot is None or snapshot == stamp, "stale_snapshot")
            # 仅在当前绑定对象里记少量查询摘要和接下来的行号，不缓存正文或资格。
            needle = query.casefold()
            context = Context(
                query, observation_position, observation_tool, observed_on
            )
            indexed = db.markdown and record_cues.ready(db)
            filters = Filters(since, through, purpose, date_by)
            page = [
                stamp,
                list(scopes),
                needle,
                part,
                verification,
                since,
                through,
                purpose,
                date_by,
                observation_position,
                observation_tool,
                observed_on,
                automatic,
            ]
            cache_key = digest([page, offset, limit])
            ceiling = high
            next_offset = offset + limit
            if offset:
                bound = self._positions.get(digest([page, offset]))
                if bound is not None:
                    ceiling = bound
                    offset = 0
            addresses = self._hot.get(cache_key)
            located = _locate(db, addresses, scopes, needle) if addresses else None
            if located is not None:
                offset = 0
            hits, locations = [], []
            truncated = False
            qualify = partial(
                _qualified,
                db,
                self.actor,
                policy,
                part=part,
                verification=verification,
                filters=filters,
                context=context,
                automatic=automatic,
                indexed=indexed,
            )
            if located is not None:
                direct, catalog = located
                eligible = chain(qualify(direct), qualify(catalog, True))
            else:
                direct = readers.enter_context(
                    closing(
                        _candidates(
                            db,
                            scopes,
                            needle,
                            verification,
                            part,
                            high,
                            ceiling,
                            filters,
                        )
                    )
                )
                lookup = None
                if indexed and context.query:
                    lookup = partial(
                        record_cues.candidates,
                        db,
                        scopes,
                        context.query,
                        needle,
                        VISIBLE,
                        verification,
                        automatic,
                        part,
                        filters,
                        page_end=offset + limit,
                        constrained=any(
                            (observation_position, observation_tool, observed_on)
                        ),
                    )
                eligible = readers.enter_context(
                    closing(_ordered(direct, lookup, qualify))
                )
            for row, supplemental, identity, event, cues, route in eligible:
                if offset:
                    offset -= 1
                    continue
                locations.append((row["seq"], row["version"], supplemental))
                if len(hits) == limit:
                    if not supplemental:
                        _remember(
                            self._positions, digest([page, next_offset]), row["seq"]
                        )
                    truncated = True
                    break
                if db.markdown:
                    event = materialize(db, row, identity, event, cues=cues)
                hit = present(identity, event, row["version"])
                _describe(
                    hit,
                    route,
                    "catalog" if supplemental else "text" if context.query else "list",
                )
                hits.append(hit)
            if located is not None:
                check(tuple(locations) == addresses, "integrity")
            if hits and not offset:
                _remember(self._hot, cache_key, tuple(locations))
            result = dict(hits=hits, truncated=truncated, snapshot=stamp)
            if db.markdown and not indexed:
                result["legacy_index"] = "rebuild_required"
            return result
