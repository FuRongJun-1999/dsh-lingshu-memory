"""双库调阅与可选的持有人确认。调用现有工作台查询和记录接口，不构造合并账本。"""

from contextlib import ExitStack
from dataclasses import asdict
from threading import Lock
from time import monotonic
from uuid import uuid4

from . import edit_flow
from ..adapters.journal import inspect_head
from ..adapters.shared_journal import SharedJournal
from ..adapters.local_authority import check_holder, check_joint_reader
from ..adapters.record_store import transaction
from ..plugins.importance import assess
from ..kernel import Horizon
from ..kernel.ledger import canonical, loads
from ..kernel.material import Material
from ..kernel.model import Rejected, check, text


def _personal_card(row, view):
    """功能名：投影个人版本。适用条件：原视图内的可见条目。
    子功能：分开展示依据、时间和用途。不适用条件：映射为受管核准或自动使用授权。
    """
    note = row.note
    proof = view.proofs.get(note.id)
    return dict(
        id=note.id,
        version=note.id,
        revision=row.revision,
        title=note.title,
        part=note.part,
        kind=note.kind,
        origin=note.origin,
        source=note.source,
        occurred=note.occurred.isoformat(),
        known_at=row.known.isoformat(),
        state=row.state,
        archived=row.archived,
        complete=note.complete,
        belief=proof.belief if proof else "unknown",
        use=proof.use if proof else row.state,
        readable=note.id in view.readable(),
    )


def _chain(view, rid):
    """功能名：定位订正与变化链。适用条件：持有人当前双时间视图。
    子功能：只沿投影保留的前身链接遍历，撤回会切断链接。不适用条件：按相同标题、例外或出处猜测历史。
    """
    check(rid in view.editions, "unavailable")
    related = {rid}
    row = view.editions[rid]
    while row.predecessor in view.editions:
        related.add(row.predecessor)
        row = view.editions[row.predecessor]
    for item in view.history:
        if item.predecessor in related:
            related.add(item.note.id)
    return [r for r in reversed(view.history) if r.note.id in related]


class UnifiedDesk:
    """一次本机绑定只服务一个在用视图。窗口重新选库即换票，不持久化查询和选材。"""

    unified_read = True

    def __init__(self, personal, managed, key_file, *, edit=False):
        """功能名：固定两个原入口。适用条件：启动者已经完成本机绑定。
        子功能：保存服务端对象、授权复核和串行锁。不适用条件：由页面提交身份、路径、授权或原始操作。
        """
        self.edit = edit is True
        self.personal = personal
        self.managed = managed
        self.key_file = key_file
        self.lock = Lock()
        self._clear()
        self.check_access()

    def check_access(self):
        """功能名：核对实际挂载对象。适用条件：主机选定的两个入口。
        子功能：从个人原库取范围与目录，复核受管绑定。不适用条件：不接受客户端自报的持有人。
        """
        store = self.personal.store
        if isinstance(store, SharedJournal):
            check(
                store.managed is self.managed and store.key_file == self.key_file,
                "access",
            )
            store.check_access()
            return
        check_joint_reader(
            self.managed, store.path.parent, store.scope.owner, self.key_file
        )

    def _clear(self):
        """功能名：清空窗口。适用条件：初始化、切库或拒绝。
        子功能：清除旧查询和版本票据。不适用条件：撤回已交付的副本。
        """
        self.ticket = self.source = self.snapshot = self.ai = None
        self.pending = self.last = None
        self.refs = {}
        self.dates = {}

    def _ref(self, item):
        """功能名：签发临时定位符。适用条件：本次获准的检索或历史页。
        子功能：只在内存保存编号与版本。不适用条件：把定位符当读权。
        """
        ref = uuid4().hex
        self.refs[ref] = (item["id"], item["version"])
        return dict(item, ref=ref)

    def _personal(self, action, args, rid, stack):
        """功能名：个人库只读调阅。适用条件：已绑定持有人，已选择个人来源。
        子功能：沿用 find、detail、双时间投影和最终原件复核。不适用条件：不直接读取索引或管理记录。
        """
        session = self.personal
        now = session.now()
        if action == "search":
            check(set(args) <= {"query", "at", "known", "history", "filters"}, "invalid")
            self.dates = {k: args[k] for k in ("at", "known") if k in args}
        horizon = session._horizon(dict(op="find", **self.dates), now)
        required = set()
        view, inspect = stack.enter_context(session._read_view(horizon, now, delivery=required))
        if action != "search":
            check(self.snapshot == view.head, "stale_snapshot")
        self.snapshot = view.head
        common = dict(head=view.head, config=session.config, **self.dates)
        if action == "search":
            result = inspect(
                dict(
                    op="find",
                    phrase=args["query"],
                    history=args.get("history", False),
                    **({"filters": args["filters"]} if "filters" in args else {}),
                    **common,
                )
            )
            hits = [
                self._ref(
                    dict(
                        _personal_card(view.editions[k], view), match=result["flags"][k]
                    )
                )
                for k in result["ids"]
            ]
            output = dict(
                hits=hits,
                **{
                    k: result[k]
                    for k in (
                        "omitted",
                        "failed",
                        "ambiguous",
                        "review_limited",
                        "review_outside",
                        "disputed",
                    )
                },
            )
        elif action == "history":
            rows = _chain(view, rid)
            start = args.get("offset", 0)
            required.update(row.note.id for row in rows[start : start + 12])
            output = dict(
                versions=[
                    self._ref(_personal_card(row, view))
                    for row in rows[start : start + 12]
                ],
                truncated=len(rows) > start + 12,
            )
        else:
            check(not args or (set(args) == {"importance"} and args["importance"] is True), "invalid")
            result = inspect(dict(op="detail", id=rid, **common))
            item = dict(
                result["card"],
                version=rid,
                content=result["body"],
                utterance=result["utterance"],
                trust=result["trust"],
            )
            output = Material.personal(item, view.editions[rid]).detail()
            if args and rid in view.readable():
                event = view.editions[rid].note.event
                values = (
                    session._event_values.evaluate(view, event)
                    if session._shared_reads() else assess(view, event)
                )
                if rid in values:
                    required.update(values)
                    output["importance"] = asdict(values[rid])
            if self.edit and not self.dates and edit_flow.can_correct(view, rid):
                if self._options():
                    output["allowed"] = ["edit"]
        return output

    def _authorized_ai(self):
        """功能名：识别持有人可查阅的 AI 原入口。适用条件：已经由原统一窗口验证的同一受管账户。
        子功能：同时核实本人、显式会话分配、AI 主体、非委派和本人范围。不适用条件：不使用 AI 的执行权限、不发新证。
        """
        current = self.managed
        with transaction(current.home, current.actor) as (_, policy):
            owner = self.personal.store.scope.owner
            check_holder(current, policy, owner, self.key_file)
            info = policy.governance
            return {
                sid: subject for sid, subject in sorted(policy.sessions.items())
                if info["operators"][sid] == owner and info["principals"].get(subject) in {"ai", "service"}
                and sid not in info.get("duties", {}) and sid not in policy.retired
                and sid in policy.audiences.get("self:" + subject, ())
            }

    def _ai_entry(self, selected=None):
        """功能名：打开一个受权只读窗口。适用条件：用户点击原入口的查阅按钮。
        子功能：只返回有权的主体，使用原先的持有人执行会话，限制在单个本人范围。不适用条件：浏览未分配的账户、原 AI 会话、其他项目或改写操作。
        """
        from ..adapters.records import Records

        allowed = self._authorized_ai()
        if not allowed and selected is None:
            return dict(unavailable=True, readonly=True, actions=[], rights={}, ticket=None)
        sid = next(iter(allowed)) if selected is None else selected
        check(type(sid) is str and sid in allowed, "access")
        subject = allowed[sid]
        store = Records(self.managed.home, self.managed.actor.account, subject, sid)
        check(store.actor.stamp == self.managed.actor.stamp and store.actor.operator == self.managed.actor.operator
              and store.actor.operator_kind == "human", "access")
        scope = "self:" + subject
        check(scope in store.scopes(), "access")
        self.ai = store
        return dict(ticket=self.ticket, account=store.actor.account, subject=subject,
                    operator=store.actor.operator, session=sid, scopes=[scope],
                    choices=[dict(subject=v, session=k) for k,v in allowed.items()],
                    readonly=True, actions=["search", "get", "history"], rights={}, filters=["verification"])

    def _managed(self, action, args, rid, version):
        """功能名：受管库只读调阅。适用条件：当前授权版本和固定会话。
        子功能：在 Records 内筛选、读指定版和查看受审历史，保留旧件查档限制。不适用条件：不能加载宿主情景或核准。
        """
        store = self.ai if self.source == "ai" else self.managed
        if self.source == "ai":
            check(store is not None, "access")
            if action == "search":
                scope = "self:" + store.actor.subject
                check(args.get("scope", scope) == scope, "access")
                args["scope"] = scope
            else:
                check("original" not in args, "access")
        if action == "search":
            check(set(args) <= {"query", "scope", "verification", "offset"}, "invalid")
            offset = args.get("offset", 0)
            check(not offset or self.snapshot is not None, "stale_snapshot")
            result = store.search(
                **args, limit=12, snapshot=self.snapshot if offset else None
            )
            self.snapshot = result.pop("snapshot")
            for i, hit in enumerate(result["hits"]):
                body = hit.pop("content")
                hit["excerpt"] = body[:92] + ("…" if len(body) > 92 else "")
                result["hits"][i] = self._ref(hit)
            return result
        check(store.snapshot() == self.snapshot, "stale_snapshot")
        if action == "history":
            rows = store.history(rid, limit=13, before=args.get("before"))
            return dict(
                versions=[
                    self._ref(dict(r, id=rid, use="reference_only")) for r in rows[:12]
                ],
                truncated=len(rows) > 12,
            )
        if args:
            check(args == {"original": True} and args["original"] is True, "invalid")
            item = store.original(rid)
            check(item["version"] == version, "stale_snapshot")
            return Material.legacy(item).detail()
        output = store.material(rid, version=version).detail()
        if self.edit and self.source == "managed":
            output["allowed"] = edit_flow.managed_actions(
                self._options(), output["item"]
            )
        return output

    def _options(self):
        """功能名：列出本窗口实际可用动作。适用条件：持有人显式启用编辑。
        子功能：取原有范围、写权、复核权和格式的交集。不适用条件：将按钮显示当作授权。
        """
        caps = self.managed.capabilities()
        if self.source == "personal":
            scope = "self:" + self.personal.store.scope.owner
            if not getattr(self.personal.store, "markdown", True):
                return {}
            return (
                {scope: ["write"]} if "write" in caps["scopes"].get(scope, ()) else {}
            )
        return {
            s: [r for r in rights if r in ("write", "review")]
            for s, rights in caps["scopes"].items()
            if "review" in rights or "write" in rights
        }

    def _target(self, args):
        """功能名：绑定本页目标。适用条件：已查阅的当前版。
        子功能：限定本窗口引用，历史查询与过时快照不可改。不适用条件：按外部编号定位。
        """
        ref = args.pop("ref")
        check(
            type(ref) is str and ref in self.refs and self.snapshot and not self.dates,
            "stale_snapshot",
        )
        return self.refs[ref]

    def _propose(self, params):
        """功能名：冻结待确认内容。适用条件：已启用编辑的当前窗口。
        子功能：限定一种动作，一次预览，五分钟内有效。不适用条件：入库、自动调阅或后台审批。
        """
        check(self.pending is None, "invalid")
        token = "entry-" + uuid4().hex
        action = params.pop("action")
        target = None if action == "add" else self._target(params)
        rights = self._options()
        if self.source == "personal":
            session = self.personal
            now = session.now()
            engine = session.engine()
            view = engine.snapshot(Horizon(now, now))
            if target:
                check(self.snapshot == view.head, "stale_snapshot")
            data, head, preview = edit_flow.personal(
                view,
                target,
                rights,
                session.config,
                session.store.scope.owner,
                now,
                action,
                params,
                token,
            )
            engine.validate(view)
        else:
            head = self.managed.snapshot()
            item = None
            if target:
                check(self.snapshot == head, "stale_snapshot")
                rid, version = target
                item = self.managed.get(rid, version=version)
                check(item["current"], "stale_snapshot")
            data, head, preview = edit_flow.managed(
                head,
                item,
                rights,
                action,
                params,
                token,
            )
        if action == "edit":
            check(
                any(preview["before"][k] != v for k, v in preview["after"].items()),
                "unchanged",
            )
        self.snapshot = head
        self.pending = edit_flow.Proposal(
            token, action, canonical(data), head, monotonic() + 300
        )
        return dict(proposal=token, action=action, **preview)

    def _decide(self, params):
        """功能名：裁定或查回执。适用条件：同一窗口持有未失效的提案。
        子功能：只提交服务端冻结件，驳回不写，重复确认只回原结果。不适用条件：以回执代替当前授权和最新事实。
        """
        token = params["proposal"]
        choice = params["decision"]
        check(
            set(params) == {"proposal", "decision"} and choice in ("approve", "reject"),
            "invalid",
        )
        if self.last and token == self.last["proposal"]:
            check(choice == self.last["decision"], "invalid")
            return dict(receipt=self.last, replayed=True)
        p = self.pending
        check(p and p.token == token and monotonic() <= p.expires, "stale_snapshot")
        receipt = dict(proposal=token, decision=choice, action=p.action)
        if choice == "approve":
            data = loads(p.payload)
            if self.source == "personal":
                ack = self._write_personal(data)
                receipt.update(
                    id=token,
                    version=token,
                    revision=ack["revision"],
                    committed_state="personal_entry",
                )
            else:
                ack = self.managed._submit(
                    p.action, data, binding=(self.key_file, p.snapshot)
                )
                receipt.update(ack)
        self.pending = None
        self.last = receipt
        self.snapshot = None
        self.refs.clear()
        self.dates = {}
        return dict(receipt=receipt, replayed=False)

    def _write_personal(self, data):
        """功能名：通过原个人入口记账。适用条件：持有本人写权，确认内容固定。
        子功能：共库复用受管事务，双目录持有签发锁再交原入口校验。不适用条件：核准事实或对外签发。
        """
        session = self.personal
        if isinstance(session.store, SharedJournal):
            return session.request(data)
        m = self.managed
        owner = session.store.scope.owner
        with transaction(m.home, m.actor) as (_, policy):
            check_holder(m, policy, owner, self.key_file)
            check(m.actor.allowed(policy, "self:" + owner, "write"), "access")
            return session.request(data)

    def _dispatch(self, body, stack):
        """功能名：限定统一窗口协议。适用条件：通过会话标记的本机请求。
        子功能：拒绝额外字段，选库和检索均替换旧引用。不适用条件：透传任意 op、动作或过滤条件。
        """
        check(type(body) is dict, "invalid")
        action = body["op"]
        actor = self.managed.actor
        if action == "open":
            self._clear()
            if body.get("source") == "ai":
                check(set(body) <= {"op", "source", "session"}, "invalid")
                self.source = "ai"
                self.ticket = uuid4().hex
                return self._ai_entry(body.get("session"))
            check(
                set(body) == {"op", "source"}
                and body["source"] in ("personal", "managed"),
                "invalid",
            )
            self.source = body["source"]
            self.ticket = uuid4().hex
            scope = self.personal.store.scope
            rights = self._options() if self.edit else {}
            actions = ["search", "get", "history"]
            if rights:
                actions.extend(["propose", "decide", "receipt"])
            return dict(
                ticket=self.ticket,
                account=actor.account,
                subject=actor.subject,
                operator=actor.operator,
                session=actor.session,
                project=scope.project,
                owner=scope.owner,
                scopes=list(self.managed.scopes()),
                actions=actions,
                rights=rights,
                readonly=not rights,
                filters=(
                    ["at", "known", "history", "filters"]
                    if self.source == "personal"
                    else ["scope", "verification"]
                ),
            )
        check(self.ticket and body["ticket"] == self.ticket, "stale_snapshot")
        if self.source == "ai":
            check(action in ("watch", "search", "get", "history") and self.ai is not None, "access")
        check(body["source"] == self.source, "invalid")
        check(set(body) == {"op", "ticket", "source", "params"}, "invalid")
        args = body["params"]
        check(type(args) is dict, "invalid")
        rid = version = None
        if action in ("propose", "decide", "receipt"):
            check(self.edit, "access")
            if action == "propose":
                return self._propose(args)
            if action == "decide":
                return self._decide(args)
            check(
                set(args) == {"proposal"}
                and self.last
                and args["proposal"] == self.last["proposal"],
                "unavailable",
            )
            return dict(receipt=self.last)
        if action == "watch":
            check(not args, "invalid")
            if self.snapshot and self.source == "personal":
                store = self.personal.store
                current = (
                    store.check_access()
                    if isinstance(store, SharedJournal)
                    else inspect_head(store.path.parent, store.scope)
                )
                check(current == self.snapshot, "stale_snapshot")
            return dict(active=True)
        if action == "search":
            check(text(args["query"], 128), "invalid")
            self.pending = None
            self.refs.clear()
        else:
            check(action in ("get", "history"), "invalid")
            ref = args.pop("ref")
            check(type(ref) is str and ref in self.refs, "stale_snapshot")
            rid, version = self.refs[ref]
            if action == "history":
                if self.source == "personal":
                    n = args.get("offset", 0)
                    check(
                        set(args) <= {"offset"} and type(n) is int and n >= 0, "invalid"
                    )
                else:
                    check(set(args) <= {"before"}, "invalid")
        if self.source == "personal":
            return self._personal(action, args, rid, stack)
        return self._managed(action, args, rid, version)

    def request_json(self, payload):
        """功能名：封装一次窗口请求。适用条件：服务端固定双库绑定。
        子功能：串行分派，交付前复查快照、授权和持有人，拒绝时不返回部分正文。不适用条件：取代原件校验。
        """
        with self.lock:
            try:
                self.check_access()
                with ExitStack() as stack:
                    result = self._dispatch(loads(payload.decode("utf8")), stack)
                    output = canonical(dict(source=self.source, **result)).encode("utf8")
                    if self.source in ("managed", "ai") and self.snapshot:
                        route = self.ai if self.source == "ai" else self.managed
                        check(route.snapshot() == self.snapshot, "stale_snapshot")
                    if self.source == "ai" and self.ai is not None:
                        actor = self.ai.actor
                        check(self._authorized_ai().get(actor.session) == actor.subject, "access")
                self.check_access()
                return None, output
            except Rejected as exc:
                reason = str(exc)
                if reason not in (
                    "stale_snapshot",
                    "stale_access",
                    "access",
                    "invalid",
                    "holder_key",
                    "integrity",
                    "original_unavailable",
                ):
                    reason = "unavailable"
            except (TypeError, KeyError, ValueError, OverflowError, RecursionError):
                reason = "invalid"
            except (OSError, RuntimeError):
                reason = "unavailable"
            self._clear()
            return reason, b""
