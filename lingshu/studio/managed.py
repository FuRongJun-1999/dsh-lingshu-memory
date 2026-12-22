"""本机受管记忆工作台。每个服务仅持有一个由启动者绑定的身份。"""

from threading import Lock
from ..adapters.records import Records
from ..kernel.ledger import canonical, loads
from ..kernel.model import Rejected, check, key
from ..plugins.legacy_fields import parse_header


class ManagedStudio:
    """只接收界面动作，排除签发、迁入、维护和切换账户。"""

    managed_records = True

    def __init__(self, store: Records):
        """功能名：固定会话。适用条件：本机宿主已认证并选择唯一会话。
        子功能：先确认受管库存在并核对资格，按请求串行操作。不适用条件：由浏览器选择身份。
        """
        self.store = store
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
        子功能：列表只回预览，原件按需读取，修改用精确版本。不适用条件：将未验证内容送入决策或改写旧资料。
        """
        store = self.store
        if action == "watch" and not params:
            return dict(snapshot=store.snapshot())
        if action == "list" and set(params) <= {
            "query",
            "part",
            "scope",
            "verification",
            "offset",
            "snapshot",
        }:
            result = store.search(limit=12, **params)
            for hit in result["hits"]:
                body = hit.pop("content")
                hit["excerpt"] = body[:92] + ("…" if len(body) > 92 else "")
            return dict(
                result,
                subject=store.actor.subject,
                session=store.actor.session,
                account=store.actor.account,
                scopes=store.scopes(),
            )
        if action in ("add", "edit", "withdraw", "verify", "reopen"):
            check(
                set(params) == {"confirmed", "data"}
                and params["confirmed"] is True
                and type(params["data"]) is dict
                and "action" not in params["data"],
                "confirmation",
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
            result = dict(item=store.get(rid, version=params.get("version")))
        elif action == "history" and extra <= {"before"}:
            rows = store.history(rid, limit=13, before=params.get("before"))
            result = dict(versions=rows[:12], truncated=len(rows) > 12)
        elif action == "original" and not extra:
            item = store.original(rid)
            raw = item.pop("raw")
            result = dict(
                item=item, header=parse_header(raw), original=raw.decode("utf-8-sig")
            )
        else:
            raise Rejected("invalid")
        check(store.snapshot() == params["snapshot"], "stale_snapshot")
        return result
