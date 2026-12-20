"""DSH 单会话试接。宿主必须隔离每条连接，工具参数没有选库权。"""

import argparse
import asyncio
import hashlib
import heapq
import json
import secrets
from dataclasses import asdict
from time import monotonic
from datetime import datetime, timezone
from itertools import islice, zip_longest
from pathlib import Path

from .adapters.dsh_access import current
from .adapters.journal import local_store
from .kernel import Change, Engine, Horizon, Note, Rejected
from .kernel.ledger import digest
from .kernel.model import check, key, parse_time, text
from .plugins import context_review
from .plugins.auto_filing import complete_filing
from .plugins.catalog_records import Files, Filing, file_change
from .plugins.cue_index import CueIndex
from .plugins.recall_cues import CueQuery
from .plugins.search import builtins


def _open_engine(folder: Path) -> Engine:
    """功能名：为已绑定目录装配独立的 DSH 记忆引擎。
    适用条件：通道按宿主指定的会话或发布范围算出了目录。
    子功能：只打开已有本机账本，使用工作台默认的关联检索部件。
    不适用条件：不创建工作台会话，不沿用界面设置，不替代每次交付前的资格核对。
    """
    store = local_store(folder)
    return Engine(store, store.scope, builtins())


def directory(home, session):
    """功能名：定位会话工作台。
    适用条件：宿主提供账户专用绝对目录和不可复用的会话编号。
    子功能：逐字节区分大小写，固定子目录名，不拼接外来路径。
    不适用条件：目录名不能认证调用者，禁止在不同账户间共享根目录。
    """
    check(home.is_absolute() and key(session), "binding")
    return home / hashlib.sha256(session.encode()).hexdigest()


def scope_directory(home, domain, scope):
    """功能名：定位独立发布库。
    适用条件：宿主指定域、发布根目录和一个已授权范围。
    子功能：区分域、范围类型及对象，目录与任何私有会话分开。
    不适用条件：编号不能证明成员资格，也不从域名推断公开权限。
    """
    check(
        isinstance(home, Path)
        and home.is_absolute()
        and key(domain)
        and type(scope) is str,
        "binding",
    )
    kind, _, subject = scope.partition(":")
    check(
        scope == "public" or (kind in ("shared", "project", "self") and key(subject)),
        "binding",
    )
    digest = hashlib.sha256(f"{domain}:{scope}".encode()).hexdigest()
    return home / ("scope-" + digest)


def _eligible(note, label, namespace):
    """功能名：限定可检索原件。适用条件：范围已绑定。
    子功能：建表和交付都限制私库的来源和类型。不适用条件：管理记录不进入检索。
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
    allowed=None,
    account=None,
    query=None,
    filings=None,
    candidates=None,
):
    """功能名：从一份工作台挑出可交付的原文。
    适用条件：已有当前双时间视图和绑定范围。
    子功能：复用可读集合，发布库引用按范围隔离，私库沿用原有编号。
    不适用条件：不向外提供发布目录、原始内部编号或管理记录。
    """
    if allowed is None:
        allowed = view.readable()
    needle = term if exact else term.casefold()
    for id in reversed(view.editions) if candidates is None else candidates:
        if id not in allowed:
            continue
        row = view.editions[id]
        n = row.note
        if not _eligible(n, label, namespace):
            continue
        score = query.score(n.body, filings.get(id)) if query else 0
        if not exact and (not score if query else needle not in n.body.casefold()):
            continue
        result = _payload(label, namespace, account, id, row)
        if not exact or result["id"] == term:
            yield score, result


def _payload(label, namespace, account, id, row):
    """功能名：交付可回读原件。适用条件：已经核对范围。
    子功能：同版原件跨入口使用相同的不透明引用。不适用条件：不给调用者内部路径。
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
    """功能名：轮流选取命中项。适用条件：每路可迭代。子功能：跳过空路。不适用条件：不裁定真假。"""
    for row in zip_longest(*streams):
        yield from (item for item in row if item is not None)


def _filings(view, allowed, historical, denied):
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


class Channel:
    def __init__(
        self,
        home,
        session,
        *,
        writable=False,
        scope_home=None,
        domain=None,
        scopes=(),
        indexed=False,
        auto_file=False,
        writer_role="",
    ):
        """功能名：绑定一份私库和显式授权的发布库。
        适用条件：所有工作台均已初始化，范围由可信宿主选定。
        子功能：限定私库写入，拒绝重复、超额或不完整范围。
        不适用条件：任一库缺失时不回退，不改变其他库的内容。
        """
        check(type(scopes) is tuple and len(scopes) <= 8, "binding")
        check(scopes or (scope_home is None and domain is None), "binding")
        paths = [scope_directory(scope_home, domain, s) for s in scopes]
        check(len(set(paths)) == len(paths), "binding")
        folder = directory(home, session)
        self.roots = (home, scope_home) if scopes else (home,)
        if not isinstance(self, ManagedChannel):
            self._static_only()
        self.engine = _open_engine(folder)
        self.writable = writable
        check(type(indexed) is bool and (not writer_role or writable), "binding")
        check(type(auto_file) is bool and (not auto_file or writable), "binding")
        self.auto_file = auto_file
        self.indexed = indexed or auto_file
        self._indexes = {}
        self.writer_role = Filing(identity=writer_role).identity
        self.source = "dsh-" + folder.name
        self.publications = tuple(
            (s.partition(":")[0], p.name, _open_engine(p))
            for s, p in zip(scopes, paths)
        )

    def _static_only(self):
        """功能名：限制旧静态入口。适用条件：未启用动态表的目录。子功能：发现授权表就停用静态读取。不适用条件：不能防止本机持有人移走文件。"""
        for root in self.roots:
            try:
                (root / "read-access.json").lstat()
            except FileNotFoundError:
                continue
            raise Rejected("managed_access_required")

    def call(self, name, args):
        """功能名：记录工具陈述或查阅当前会话。
        适用条件：私库限本通道日记，发布库限已授权范围。
        子功能：按令牌重放，读取前过滤可用原件，交付前核对版本。
        不适用条件：不证明陈述属实，不发送归档、撤回或未授权记录。
        """
        check(type(args) is dict, "arguments")
        self._static_only()
        now = datetime.now(timezone.utc)
        view = self.engine.snapshot(Horizon(now, now))
        if name == "memory_write":
            check(
                self.writable
                and set(args) - {"recall"} == {"token", "content"}
                and key(args["token"]),
                "write",
            )
            token = (
                "dsh-"
                + hashlib.sha256(
                    (self.source + ":" + args["token"]).encode()
                ).hexdigest()
            )
            previous = view.editions.get(token)
            stamp = previous.note.occurred if previous else now
            note = Note(
                token,
                "diary",
                "message",
                "DSH 工具陈述",
                args["content"],
                "DSH 会话",
                stamp,
                self.source,
            )
            raw = args.get("recall", {})
            check(
                type(raw) is dict
                and set(raw) <= {"function_name", "purposes", "aliases"},
                "filing",
            )
            filing = Filing.from_data(dict(raw, identity=self.writer_role))
            if self.auto_file:
                filing = complete_filing(note, filing)
            changes = (Change("add", note=note),)
            if filing != Filing():
                changes += (file_change(view.scope, token, note, filing),)
            receipt = self.engine.submit(
                changes, expected=view.head, token=token, known=now
            )
            return {
                "id": token,
                "duplicate": receipt.duplicate,
                "revision": receipt.revision,
            }
        exact = name == "memory_get"
        check(exact or name == "memory_read", "tool")
        result = self._query(view, exact, args)
        self._static_only()
        return result

    def _candidates(self, view, label, namespace, allowed, filings, query):
        """功能名：按库复用本连接的倒排表。适用条件：已求出可读原件及编目交集。
        子功能：按账本版本、读取集合及有效编目替换旧表，连接关闭即可丢弃。
        不适用条件：不能跳过本轮查权、版本复核或用于编号回读。
        """
        slot = (label, namespace)
        state = (view.head, frozenset(allowed), frozenset(filings.items()))
        previous = self._indexes.get(slot)
        if previous is None or previous[0] != state:
            self._indexes.pop(slot, None)
            index = CueIndex(
                (key, row.note.body, filings.get(key))
                for key, row in reversed(view.editions.items())
                if key in allowed and _eligible(row.note, label, namespace)
            )
            self._indexes[slot] = (state, index)
        else:
            index = previous[1]
        return index.candidates(query)

    def _query(
        self,
        view,
        exact,
        args,
        *,
        access=None,
        publications=None,
        horizon=None,
        offset=0,
        previous=None,
        inventory=False,
    ):
        """功能名：统一读链路。适用条件：通道已绑定。子功能：先核范围与版本再分页。不适用条件：不把命中用作事实或决策凭证。"""
        check(set(args) == ({"id"} if exact else {"query"}), "arguments")
        term = args["id" if exact else "query"]
        check(
            key(term)
            if exact
            else type(term) is str and term.strip() and len(term) <= 128,
            "term",
        )
        snapshots = []
        query = CueQuery(term) if self.indexed and not exact else None
        groups = {}
        scopes = [
            ("session", self.source, self.engine),
            *(self.publications if publications is None else publications),
        ]
        heads = []
        originals = {}
        for i, (label, namespace, engine) in enumerate(scopes):
            other = engine.snapshot(view.horizon) if i else view
            snapshots.append((engine, other))
            allowed = other.readable()
            historical = None
            denied = frozenset()
            if access:
                scope = access.scopes[i - 1] if i else "session:" + self.session
                denied = access.withdrawn.get(scope, frozenset())
                if self.selection is not None:
                    allowed = allowed.intersection(self.selection.get(scope, ()))
                if horizon:
                    historical = engine.snapshot(horizon)
                    check(historical.head == other.head, "stale_snapshot")
                    allowed = allowed.intersection(historical.readable())
                allowed = _permitted(other, allowed, denied)
                if inventory:
                    # 与首屏共用已收窄的视图。按范围和迁移编号核对，不能只比引用集合。
                    for target in allowed:
                        row = other.editions[target]
                        if _eligible(row.note, label, namespace):
                            item = _payload(label, namespace, self.account, target, row)
                            originals[scope, target] = (
                                item["id"],
                                hashlib.sha256(item["content"].encode()).hexdigest(),
                                digest(asdict(row)),
                            )
            filings = _filings(other, allowed, historical, denied) if query else {}
            if access:
                heads.append((other.head, tuple(sorted(allowed)), sorted(filings)))
            groups.setdefault(label, []).append(
                _matches(
                    other,
                    label,
                    namespace,
                    term,
                    exact,
                    allowed=allowed,
                    account=self.account if access else None,
                    query=query,
                    filings=filings,
                    candidates=self._candidates(
                        other, label, namespace, allowed, filings, query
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
        if access:
            state = hashlib.sha256(json.dumps(heads).encode()).hexdigest()
            check(previous is None or state == previous, "stale_cursor")
            if result["truncated"]:
                result["cursor"] = self._remember(
                    access.stamp, term, horizon, offset + 5, state
                )
        return result


def _permitted(view, allowed, denied):
    """功能名：收紧可读集合。适用条件：当前和历史视图已经取交集。子功能：剔除撤回及引用缺件的结果。不适用条件：不重新激活历史版本。"""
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
    return pool


class ManagedChannel(Channel):
    def __init__(
        self,
        home,
        session,
        account,
        subject,
        *,
        selection=None,
        indexed=False,
        review_scope=None,
    ):
        """功能名：绑定动态只读通道。
        适用条件：一账户一目录一会话一连接。
        子功能：核对身份，可由本地对照程序在匹配前进一步收窄候选。
        不适用条件：工具参数不能选库、扩大范围或写入。
        """
        self.home, self.session, self.account, self.subject = (
            home,
            session,
            account,
            subject,
        )
        self.access = current(home, account, subject, session)
        check(
            review_scope is None
            or (
                selection is None
                and (review_scope == "session" or review_scope in self.access.scopes)
            ),
            "binding",
        )
        self.review_scope = review_scope
        self.selection = (
            None
            if selection is None
            else {scope: frozenset(ids) for scope, ids in selection.items()}
        )
        super().__init__(home, session, indexed=indexed)
        self.pages = {}

    def _refresh(self):
        """功能名：更新当前授权。适用条件：单连接串行调用。子功能：拒绝版本倒退或同版变更。不适用条件：跨进程版本保序由宿主保证。"""
        access = current(self.home, self.account, self.subject, self.session)
        check(
            access.revision > self.access.revision or access.stamp == self.access.stamp,
            "stale_access",
        )
        if self.access.stamp != access.stamp:
            self._indexes.clear()
        self.access = access
        return access

    def _review(self, access, now, args):
        """功能名：在宿主绑定的库内只读复核。适用条件：可信宿主私有通道。
        子功能：逐轮核对指定用户原话、事项及当前权限，输出带出处的候选和论证。
        不适用条件：禁止参数选库，不从发言内容推断归属，不恢复旧知识资格。
        """
        check(
            self.review_scope is not None
            and set(args) <= {"matter", "query", "originals", "recent", "mode"},
            "review",
        )
        matter, query = args.get("matter"), args.get("query")
        refs = args.get("originals", [])
        recent = args.get("recent", 0)
        mode = args.get("mode", "associate")
        check(
            text(matter, 96)
            and text(query, 3200)
            and mode in ("associate", "lookup")
            and type(refs) is list
            and len(refs) <= 512
            and all(key(k) for k in refs)
            and len(set(refs)) == len(refs)
            and type(recent) is int
            and 0 <= recent <= min(8, len(refs))
            and (not recent or mode == "associate"),
            "review",
        )
        scope = self.review_scope
        if scope == "session":
            scope = "session:" + self.session
            label, namespace, engine = "session", self.source, self.engine
        else:
            check(scope in access.scopes, "binding")
            folder = scope_directory(self.home, self.account, scope)
            label, namespace, engine = (
                scope.partition(":")[0],
                folder.name,
                _open_engine(folder),
            )
        view = engine.snapshot(Horizon(now, now))
        denied = access.withdrawn.get(scope, frozenset())
        pool = frozenset(
            k
            for k in view.readable(matter)
            if _eligible(view.live[k], label, namespace)
        )
        allowed = _permitted(view, pool, denied)

        def payload(k):
            """功能名：取本轮原件。适用条件：当前候选。子功能：交付前再查集合。不适用条件：不扩大授权。"""
            check(k in allowed, "unavailable")
            return _payload(label, namespace, self.account, k, view.editions[k])

        originals = {}
        if refs:
            for k in allowed:
                n = view.live[k]
                if (n.part, n.kind, n.origin, n.role) == (
                    "diary",
                    "message",
                    "stated",
                    "normal",
                ) and n.root:
                    originals[payload(k)["id"]] = k
        check(all(ref in originals for ref in refs), "unavailable")
        ids = tuple(originals[ref] for ref in refs)
        status, via, checks = context_review.review(
            view,
            matter,
            allowed,
            denied,
            query,
            ids,
            recent,
            mode == "lookup",
            _filings(view, allowed, None, denied),
        )
        hits = {k: dict(payload(k), via=sorted(reasons)) for k, reasons in via.items()}
        routes = [
            dict(
                claim=hits[k]["id"],
                paths=[[hits[r]["id"] for r in path] for path in paths],
            )
            for k, paths in checks.items()
        ]
        engine.validate(view)
        check(self._refresh().stamp == access.stamp, "stale_access")
        return dict(
            status=status,
            hits=list(hits.values()),
            checks=routes,
            use="reference_only",
            access_stamp=access.stamp,
        )

    def _remember(self, stamp, term, horizon, offset, state):
        """功能名：签发续页句柄。适用条件：本连接有下一页。子功能：短期只留查询和版本摘要。不适用条件：不缓存命中正文。"""
        if len(self.pages) >= 16:
            self.pages.pop(next(iter(self.pages)))
        token = secrets.token_hex(24)
        self.pages[token] = (monotonic() + 60, stamp, term, horizon, offset, state)
        return token

    def call(self, name, args, *, inventory=False):
        """功能名：按实时授权交付资料。
        适用条件：宿主已固定本连接的身份和会话。
        子功能：逐次重查权限、复验续页、回看时取交集，限域对照可在首屏附清单，交付前再次查权。
        不适用条件：不恢复当年的权限，不对已发出的资料追溯收回。
        """
        check(
            not inventory or (self.selection is not None and name == "memory_read"),
            "binding",
        )
        check(
            type(args) is dict
            and name
            in (
                "memory_read",
                "memory_get",
                "memory_history",
                "memory_next",
                "memory_review",
            ),
            "arguments",
        )
        access = self._refresh()
        now = datetime.now(timezone.utc)
        if name == "memory_review":
            return self._review(access, now, args)
        horizon = previous = None
        offset = 0
        if name == "memory_next":
            check(
                set(args) == {"cursor"}
                and key(args["cursor"])
                and args["cursor"] in self.pages,
                "cursor",
            )
            deadline, stamp, term, horizon, offset, previous = self.pages.pop(
                args["cursor"]
            )
            check(monotonic() < deadline and access.stamp == stamp, "stale_cursor")
            args = {"query": term}
        elif name == "memory_history":
            check(set(args) == {"query", "valid_at", "known_by"}, "arguments")
            horizon = Horizon(
                parse_time(args["valid_at"]), parse_time(args["known_by"])
            )
            check(max(horizon.valid_at, horizon.known_by) <= now, "future")
            args = {"query": args["query"]}
        paths = [scope_directory(self.home, self.account, s) for s in access.scopes]
        publications = tuple(
            (s.partition(":")[0], p.name, _open_engine(p))
            for s, p in zip(access.scopes, paths)
        )
        view = self.engine.snapshot(Horizon(now, now))
        result = self._query(
            view,
            name == "memory_get",
            args,
            access=access,
            publications=publications,
            horizon=horizon,
            offset=offset,
            previous=previous,
            inventory=inventory,
        )
        check(self._refresh().stamp == access.stamp, "stale_access")
        result["access_stamp"] = access.stamp
        result["use"] = "reference_only"
        return result


def _properties(name, fields):
    """功能名：声明工具字段。适用条件：已选定通道。子功能：写入可附检索编目。不适用条件：模型不能声明记录身份。"""
    schema = {k: {"type": "string"} for k in fields}
    if name == "memory_review":
        schema.update(
            originals={"type": "array", "maxItems": 512, "items": {"type": "string"}},
            recent={"type": "integer", "minimum": 0, "maximum": 8},
            mode={"enum": ["associate", "lookup"], "type": "string"},
        )
    if name == "memory_write":
        schema["recall"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "function_name": {"type": "string", "maxLength": 64},
                "purposes": {
                    "type": "array",
                    "maxItems": 16,
                    "items": {"type": "string", "maxLength": 48},
                },
                "aliases": {
                    "type": "array",
                    "maxItems": 16,
                    "items": {"type": "string", "minLength": 2, "maxLength": 48},
                },
            },
        }
    return schema


async def serve(channel):
    """功能名：发布本地会话工具。
    适用条件：已绑定专用标准流及 MCP 2。
    子功能：声明参数和读写能力，统一拒绝无效请求。
    不适用条件：不暴露远程服务、管理操作或身份参数。
    """
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    specs = {
        "memory_read": (
            "按原文、功能名、用途、记录角色和别名找候选。以原文核对。"
            if channel.indexed
            else "按原文片段查私有日记与授权发布库，最多五条。陈述不代表事实。",
            ["query"],
        ),
        "memory_get": ("按编号核对当前授权可读的记录。", ["id"]),
    }
    if isinstance(channel, ManagedChannel):
        if channel.review_scope is not None:
            specs["memory_review"] = (
                "仅宿主核对本事项的授权原件，不自动采信。",
                ["matter", "query"],
            )
        specs["memory_next"] = ("按当前授权续读下一页。", ["cursor"])
        specs["memory_history"] = (
            "查当时和现在均可读的相同记录。",
            ["query", "valid_at", "known_by"],
        )
    if channel.writable:
        specs["memory_write"] = (
            "仅记录本会话陈述。可附 recall 编目，重试须沿用同一令牌、正文与编目。",
            ["token", "content"],
        )
    tools = [
        types.Tool(
            name=name,
            description=desc,
            inputSchema={
                "type": "object",
                "properties": _properties(name, fields),
                "required": fields,
                "additionalProperties": False,
            },
            annotations=types.ToolAnnotations(
                readOnlyHint=name != "memory_write",
                destructiveHint=False,
                openWorldHint=False,
            ),
        )
        for name, (desc, fields) in specs.items()
    ]

    async def list_tools(context, params):
        """功能名：枚举工具。适用条件：当前连接。子功能：隐藏禁写入口。不适用条件：不枚举会话。"""
        return types.ListToolsResult(tools=tools)

    async def call_tool(context, params):
        """功能名：交付结果。适用条件：工具调用。子功能：隔离内部错误。不适用条件：不将失败当作空结果。"""
        try:
            payload = channel.call(params.name, params.arguments)
            error = False
        except (Rejected, OSError, ValueError, TypeError):
            payload, error = {"status": "unavailable"}, True
        return types.CallToolResult(
            content=[types.TextContent(text=json.dumps(payload, ensure_ascii=False))],
            isError=error,
        )

    server = Server("lingshu-dsh", on_list_tools=list_tools, on_call_tool=call_tool)
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def main():
    """功能名：初始化工作台或启动授权通道。
    适用条件：可信宿主提供本地根目录和会话。
    子功能：单独初始化，正常启动只打开已有库。
    不适用条件：不接管旧库，不接受运行中切换会话。
    """
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--session")
    p.add_argument("--indexed", action="store_true", help="启用原文与编目联合检索")
    p.add_argument(
        "--auto-file", action="store_true", help="可写私库自动补编目并开启联合检索"
    )
    p.add_argument("--writer-role", default="", help="宿主提供的记录角色，只用于检索")
    p.add_argument("--review-scope", help="受管宿主的独立复核范围，仅限私有连接")
    p.add_argument("--account")
    p.add_argument("--subject")
    p.add_argument("--domain")
    p.add_argument("--scope-home", type=Path)
    p.add_argument("--read-scope", action="append", default=[])
    group = p.add_mutually_exclusive_group()
    group.add_argument("--init", action="store_true")
    group.add_argument("--init-scope")
    group.add_argument("--write", action="store_true")
    a = p.parse_args()
    if a.review_scope is not None and not (a.account and a.subject):
        p.error("复核仅适用于受管宿主")
    if a.auto_file and not a.write:
        p.error("自动编目仅适用于可写通道")
    if a.writer_role and not a.write:
        p.error("记录角色仅适用于可写通道")
    if a.account is not None or a.subject is not None:
        if (
            not a.account
            or not a.subject
            or a.write
            or a.init
            or a.init_scope is not None
            or a.domain is not None
            or a.scope_home is not None
            or a.read_scope
        ):
            p.error("动态读取必须独立绑定账户、主体和会话")
        try:
            channel = ManagedChannel(
                a.home,
                a.session,
                a.account,
                a.subject,
                indexed=a.indexed,
                review_scope=a.review_scope,
            )
        except (OSError, ValueError, TypeError):
            p.error("当前身份或读取资格不可核对，已暂停接入")
        asyncio.run(serve(channel))
        return
    if a.init or a.init_scope is not None:
        if (
            a.read_scope
            or a.scope_home is not None
            or (a.init and a.domain is not None)
            or (not a.init and a.session is not None)
        ):
            p.error("初始化只能选择一个目标库")
        folder = (
            directory(a.home, a.session)
            if a.init
            else scope_directory(a.home, a.domain, a.init_scope)
        )
        folder.mkdir(mode=0o700)
        local_store(folder, create=True)
        print(folder)
        return
    asyncio.run(
        serve(
            Channel(
                a.home,
                a.session,
                writable=a.write,
                auto_file=a.auto_file,
                indexed=a.indexed,
                writer_role=a.writer_role,
                scope_home=a.scope_home,
                domain=a.domain,
                scopes=tuple(a.read_scope),
            )
        )
    )


if __name__ == "__main__":
    main()
