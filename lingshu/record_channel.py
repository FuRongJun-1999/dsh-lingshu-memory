"""DSH 显式查证和宿主主动调阅共用受管账户。工具无权签发、迁入或审阅。"""

from __future__ import annotations

import secrets
from time import monotonic

from .adapters.records import Records
from .kernel.model import check, key, text

OPERATIONS = {
    "memory_write": ("add", {"token", "part", "title", "content"}),
    "memory_edit": ("edit", {"token", "id", "expected", "title", "content"}),
    "memory_withdraw": ("withdraw", {"token", "id", "expected"}),
}
PAGE = 5
CHARS = 6000


class RecordChannel:
    """范围和操作上限来自受信任的宿主，不接受会话消息覆盖。"""

    def __init__(
        self, home, session, account, subject, scope, *, writable=False, personal=None
    ):
        """功能名：绑定一个受管范围。适用条件：已认证的账户、主体和会话。
        子功能：复核签发权限，按宿主开关限制读写，隔离游标。不适用条件：跨会话复用连接。
        """
        if personal is not None:
            check(
                scope == "self:" + subject and personal.get("write") is writable,
                "access",
            )
        self.store = Records(home, account, subject, session, personal=personal)
        check(
            not writable or self.store.actor.operator_kind != "human", "human_operator"
        )
        self.scope = scope
        grants = self.store.scopes()
        check(
            type(scope) is str
            and scope in grants
            and type(writable) is bool
            and (not writable or "write" in grants[scope]),
            "access",
        )
        self.writable = writable
        self.pages = {}

    def _page(self, result, *state):
        """功能名：签出下一页。适用条件：还有可读内容。
        子功能：短期、连接内、单次使用，按最早签出淘汰。不适用条件：持久化材料或跨连接续读。
        """
        while len(self.pages) >= 32:
            del self.pages[next(iter(self.pages))]
        token = secrets.token_hex(24)
        self.pages[token] = (monotonic() + 120, state)
        result["cursor"] = token

    def _search(self, query, auto, filters, offset=0, snapshot=None):
        """功能名：分离主动调阅和显式查证。适用条件：一个问题和固定范围。
        子功能：主动只查条件可用的核准版本，显式保留未验证标记与弱候选续页。
        不适用条件：从命中推断可执行或用摘要代替原件。
        """
        check(text(query, 128), "query")
        page = self.store.search(
            query,
            scope=self.scope,
            limit=PAGE,
            offset=offset,
            snapshot=snapshot,
            verification="verified" if auto else None,
            automatic=auto,
            **filters,
        )
        for hit in page["hits"]:
            check(
                not auto
                or (hit["verification"] == "verified" and hit["use"] == "reviewed"),
                "verification",
            )
            hit["partial"] = len(hit["content"]) > 1200
            hit["content"] = hit["content"][:1200]
        result = dict(
            hits=page["hits"],
            mode="reviewed_only" if auto else "lookup",
            truncated=page["truncated"],
        )
        if "legacy_index" in page:
            result["legacy_index"] = page["legacy_index"]
        if page["truncated"]:
            self._page(
                result,
                "search",
                query,
                auto,
                filters,
                offset + len(page["hits"]),
                page["snapshot"],
            )
        return result

    def _get(self, rid, version=None, start=0, head=None):
        """功能名：分段核对正文。适用条件：当前可读且同范围。
        子功能：重查头版、历史版和读取资格，标示片段位置。不适用条件：交付原始头部或已撤回内容。
        """
        current = self.store.get(rid, scope=self.scope)
        check(
            current["scope"] == self.scope
            and (head is None or head == current["version"]),
            "unavailable",
        )
        item = (
            current
            if version is None
            else self.store.get(rid, version=version, scope=self.scope)
        )
        size = len(item["content"])
        stop = min(start + CHARS, size)
        item.update(
            content=item["content"][start:stop],
            start=start,
            end=stop,
            total=size,
            partial=start > 0 or stop < size,
        )
        if version is not None:
            check(
                self.store.get(rid, scope=self.scope)["version"] == current["version"],
                "stale_snapshot",
            )
        result = dict(item=item)
        if stop < size:
            self._page(result, "get", rid, item["version"], stop, current["version"])
        return result

    def _history(self, rid, before=None, head=None):
        """功能名：查受管版本沿革。适用条件：固定当前版本。
        子功能：列出审阅和编辑动作，旧版本只供查证。不适用条件：按迁入时间推断旧事件生效时间。
        """
        item = self.store.get(rid, scope=self.scope)
        check(
            item["scope"] == self.scope and (head is None or head == item["version"]),
            "unavailable",
        )
        rows = self.store.history(rid, limit=PAGE + 1, before=before, scope=self.scope)
        check(
            self.store.get(rid, scope=self.scope)["version"] == item["version"],
            "stale_snapshot",
        )
        result = dict(id=rid, versions=rows[:PAGE])
        if len(rows) > PAGE:
            self._page(
                result, "history", rid, rows[PAGE - 1]["version"], item["version"]
            )
        return result

    def _dispatch(self, name, args):
        """功能名：核对受管操作形状。适用条件：独立工具入口。
        子功能：限定字段，检查游标的期限和绑定，写入绑定宿主范围。不适用条件：旧协议和审阅升格。
        """
        check(type(name) is str and type(args) is dict, "arguments")
        fields = set(args)
        if name in ("memory_read", "memory_recall"):
            allowed = {
                "query",
                "part",
                "since",
                "through",
                "date_by",
                "purpose",
                "observation_position",
                "observation_tool",
                "observed_on",
            }
            check(
                "query" in args
                and fields <= allowed
                and all(type(v) is str for v in args.values()),
                "arguments",
            )
            filters = {k: v for k, v in args.items() if k != "query"}
            return self._search(args["query"], name == "memory_recall", filters)
        if name == "memory_history" and fields == {"id"}:
            return self._history(args["id"])
        if name == "memory_get" and fields in ({"id"}, {"id", "version"}):
            check("version" not in args or key(args["version"]), "version")
            return self._get(args["id"], args.get("version"))
        if name == "memory_next" and fields == {"cursor"}:
            token = args["cursor"]
            check(key(token) and token in self.pages, "cursor")
            until, (op, *params) = self.pages.pop(token)
            check(monotonic() < until, "cursor")
            return {"search": self._search, "history": self._history, "get": self._get}[
                op
            ](*params)
        check(self.writable and name in OPERATIONS, "operation")
        action, required = OPERATIONS[name]
        optional = {"purpose", "occurred_on"} if action in ("add", "edit") else set()
        check(required <= fields <= required | optional, "arguments")
        return dict(receipt=self.store.submit(action, scope=self.scope, **args))

    def call(self, name, args):
        """功能名：交付可辨别的受管结果。适用条件：连接仍有当前授权。
        子功能：返回类型标记及签发摘要，限制交付用途，旧会话拒绝。不适用条件：模型自行认证、审批和自动执行。
        """
        result = self._dispatch(name, args)
        check(self.scope in self.store.scopes(), "access")
        return dict(
            result,
            format="lingshu-records/1",
            access_stamp=self.store.actor.stamp,
            use="reference_only",
        )
