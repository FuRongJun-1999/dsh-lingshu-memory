"""本机受管记忆工作台。每个服务仅持有一个由启动者绑定的身份。"""

from threading import Lock
from ..adapters import self_view
from ..adapters.records import Records
from ..kernel.self_view import ACTIONS as SELF_ACTIONS
from ..kernel.ledger import canonical, loads
from ..kernel.model import Rejected, check, key
from ..plugins.legacy_fields import parse_header


class ManagedStudio:
    """只接收界面动作，排除签发、迁入、维护和切换账户。"""

    managed_records = True

    def __init__(
        self, store: Records, *, review_scope: str | None = None, holder_key_file=None
    ):
        """功能名：固定会话。适用条件：本机宿主已认证并选择唯一会话。
        子功能：核对受管库和审阅范围，按请求串行操作。不适用条件：由浏览器选择身份。
        """
        self.store = store
        if review_scope is not None:
            check(
                type(review_scope) is str
                and "review" in store.scopes().get(review_scope, ()),
                "access",
            )
        if holder_key_file is not None:
            check(review_scope is None, "access")
            self_view.check_holder(store, holder_key_file)
        self.holder_key_file = holder_key_file
        self.review_scope = review_scope
        self._lock = Lock()
        store.snapshot()

    def request_json(self, body: bytes) -> tuple[str | None, bytes]:
        """功能名：接收本机页面消息。适用条件：回环、同源及本页标记已由服务验证。
        子功能：严格解码，拒绝未声明参数，错误只给出固定原因。不适用条件：回显原文、内部异常和授权表。
        """
        with self._lock:
            try:
                args = loads(body)
                check(
                    type(args) is dict
                    and set(args) == {"op", "action", "params"}
                    and args["op"] == "managed"
                    and type(args["action"]) is str
                    and type(args["params"]) is dict,
                    "invalid",
                )
                result = self._invoke(args["action"], args["params"])
                return None, canonical(result).encode("utf8")
            except Rejected as exc:
                reason = str(exc)
                if reason in (
                    "stale_access",
                    "unavailable",
                    "store_unavailable",
                    "access",
                    "integrity",
                    "original_unavailable",
                    "original_permissions",
                    "markdown_upgrade_required",
                    "holder_key",
                    "key_path",
                    "account",
                ):
                    return "unavailable", b""
                if reason in (
                    "stale_snapshot",
                    "token_conflict",
                    "state",
                    "basis",
                    "evidence",
                    "content",
                    "version",
                    "clock",
                    "date",
                    "purpose",
                    "unchanged",
                    "duplicate",
                ):
                    return reason, b""
                return "invalid", b""
            except (
                TypeError,
                ValueError,
                KeyError,
                IndexError,
                OverflowError,
                RecursionError,
            ):
                return "invalid", b""
            except (OSError, RuntimeError):
                return "unavailable", b""

    def _invoke(self, action, params):
        """功能名：分派受管查阅和确认。适用条件：已签发且仍有效。
        子功能：列表只回预览，原件按需读取，专用审阅页只允许固定范围的核准和重开。
        不适用条件：将未验证内容送入决策或改写旧资料。
        """
        store = self.store
        scope = self.review_scope
        if action in SELF_ACTIONS:
            check(scope is None, "access")
            return self_view.run(store, action, params, self.holder_key_file)
        if action == "watch" and not params:
            return dict(snapshot=store.snapshot())
        if action == "list" and set(params) <= {
            "query",
            "part",
            "scope",
            "verification",
            "purpose",
            "date_by",
            "observation_position",
            "observation_tool",
            "observed_on",
            "since",
            "through",
            "offset",
            "snapshot",
        }:
            if scope is not None:
                check(params.get("scope") in (None, scope), "access")
                params["scope"] = scope
            result = store.search(limit=12, **params)
            for hit in result["hits"]:
                body = hit.pop("content")
                hit["excerpt"] = body[:92] + ("…" if len(body) > 92 else "")
            allowed = store.capabilities()
            return dict(
                result,
                markdown=allowed["markdown"],
                subject=store.actor.subject,
                **({"duty": allowed["duty"]} if "duty" in allowed else {}),
                self_view="duty" not in allowed
                and scope is None
                and store.actor.operator is not None
                and "self:" + store.actor.subject in allowed["scopes"],
                session=store.actor.session,
                account=store.actor.account,
                scopes=allowed["scopes"] if scope is None else {scope: ["review"]},
                **({"review_scope": scope} if scope is not None else {}),
            )
        if action in ("add", "edit", "withdraw", "verify", "reopen"):
            check(
                set(params) == {"confirmed", "data"}
                and params["confirmed"] is True
                and type(params["data"]) is dict
                and "action" not in params["data"],
                "confirmation",
            )
            if scope is not None:
                check(
                    action in ("verify", "reopen")
                    and params["data"].get("scope") == scope,
                    "access",
                )
            return dict(receipt=store.submit(action, **params["data"]))
        check(
            action in ("get", "history", "original")
            and set(params) >= {"snapshot", "id"}
            and key(params["id"]),
            "invalid",
        )
        rid = params["id"]
        check(store.snapshot() == params["snapshot"], "stale_snapshot")
        extra = set(params) - {"snapshot", "id"}
        if action == "get" and extra <= {"version"}:
            result = dict(
                item=store.get(rid, version=params.get("version"), scope=scope)
            )
        elif action == "history" and extra <= {"before"}:
            rows = store.history(
                rid, limit=13, before=params.get("before"), scope=scope
            )
            result = dict(versions=rows[:12], truncated=len(rows) > 12)
        elif action == "original" and not extra:
            item = store.original(rid, scope=scope)
            raw = item.pop("raw")
            result = dict(
                item=item, header=parse_header(raw), original=raw.decode("utf-8-sig")
            )
        else:
            raise Rejected("invalid")
        check(store.snapshot() == params["snapshot"], "stale_snapshot")
        return result
