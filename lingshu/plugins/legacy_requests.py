"""旧工具只读请求的窄适配。新返回值必须按灵枢 1.0 解读。"""

from dataclasses import dataclass

from ..kernel.model import check, key
from .legacy_authority import record_id, SHA

NAMES = frozenset(("cg", "mdcg_get", "mdcg_search", "mdcg_recall"))


@dataclass(frozen=True, repr=False)
class Bridge:
    """一个已验收批次，旧域仅用于还原编号，均由宿主固定。"""

    ticket: str
    tenant: str

    def __post_init__(self):
        """功能名：检查连接绑定。适用条件：独立受管只读连接。
        子功能：只接受单一回执和可作启动参数的域编号。不适用条件：凭旧域建立权限。
        """
        check(
            type(self.ticket) is str
            and SHA.fullmatch(self.ticket)
            and key(self.tenant),
            "binding",
        )

    def translate(self, name, args):
        """功能名：翻译旧查询或旧号。适用条件：宿主已选定批次。
        子功能：区分原话、编号和操作，只接受能逐项核对的最小参数集。
        不适用条件：复现旧预算、异步任务、全文偏移、旧报错和副作用。
        """
        check(type(args) is dict and name in NAMES, "unsupported")
        if name == "cg":
            check(args.get("op") == "read", "unsupported")
            args = {k: v for k, v in args.items() if k != "op"}
        if name in ("cg", "mdcg_get") and set(args) == {"node_id"}:
            return "memory_get", {"id": record_id(self.tenant, args["node_id"])}
        check(name != "mdcg_get" and set(args) == {"query"}, "unsupported")
        return "memory_read", args

    def narrow(self, sources, selection):
        """功能名：把连接限定在一笔已核准转述。适用条件：本轮已重新查询读者和首批回执。
        子功能：排除会话、新写入和其他范围，进一步取宿主圈选交集。
        不适用条件：无匹配时自动换库，或把回执当成读取资格。
        """
        current = [s for s in sources if s.transfer_ticket == self.ticket]
        check(len(current) == 1, "unavailable")
        source = current[0]
        ids = source.transfers
        if selection is not None:
            ids = ids.intersection(selection.get(source.scope, ()))
        return {source.scope: ids}
