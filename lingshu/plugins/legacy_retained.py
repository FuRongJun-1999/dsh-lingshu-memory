"""冻结历史原件的同号对照。没有删除动作也不能忽略回收站的独立反证。"""

from collections import Counter, defaultdict

from ..kernel.model import check, short
from .legacy_fields import ARCHIVES, node_layer, parse_header, temporary_node_name

RETAINED = (*ARCHIVES, "self_backup")


def header_of(raw):
    """功能名：读取历史原件或身份头部。适用条件：冻结清单核对过的字节。
    子功能：不完整、重复和异常字段统一暂缓。不适用条件：从路径或正文反推编号。
    """
    try:
        return parse_header(raw)
    except (ValueError, OverflowError, RecursionError):
        return None


def identifier(header):
    """功能名：核对来源标识。适用条件：已单独解析的旧头。
    子功能：只接受与图和审计相同约束的编号。不适用条件：以空白、目录或文件名配对。
    """
    value = header.get("id") if header is not None else None
    return value if short(value, 256) else None


def sidecar(name: str, raw: bytes) -> tuple[str | None, bool]:
    """功能名：识别改名副本的旧编号。适用条件：已按清单核验文件，提供非节点文件的头部前缀。
    子功能：只解析形似旧头部的字节，返回编号和是否存在无法核清编号的伴随件或分层资料。
    不适用条件：不按文件名授予资格，不把普通附件、目录名或正文里的编号当成旧记录。
    """
    companion = temporary_node_name(name)
    start = 3 if raw.startswith(b"\xef\xbb\xbf") else 0
    if not raw.startswith((b"---\n", b"---\r\n"), start):
        return None, companion
    ref = identifier(header_of(raw))
    return ref, ref is None and (companion or node_layer(name) is not None)


class Retained:
    """核对进程内保留旧编号。报告只交付固定状态和汇总。"""

    def __init__(self):
        """功能名：准备独立分区。适用条件：同一份冻结清单。子功能：分层计数。不适用条件：跨库合并。"""
        self.by_layer = defaultdict(Counter)
        self.issues = defaultdict(Counter)
        self.ids = set()

    def observe(self, layer, header):
        """功能名：登记一件历史材料。适用条件：确认归档层。
        子功能：分开统计坏头和缺号，重复件保留次数。不适用条件：恢复有效状态。
        """
        check(layer in RETAINED, "layer")
        ref = identifier(header)
        if ref is None:
            self.issues[layer]["header_defer" if header is None else "missing_id"] += 1
        else:
            self.by_layer[layer][ref] += 1
            self.ids.add(ref)

    def report(self, graph, history):
        """功能名：按旧编号对照历史和动作。适用条件：候选与全部日志已扫描。
        子功能：分别看同号、重复、撤回和缺证据，避免用总数相等替代逐件核对。
        不适用条件：断言同号即为同一版本，或者认定撤回记录必须有回收站副本。
        """
        revoked = {k for k, t in history.nodes.items() if "withdrawal" in t.flags}
        active = graph.nodes.keys()
        groups = {}
        for layer in RETAINED:
            keys = self.by_layer.get(layer, {})
            gaps = self.issues.get(layer, {})
            overlap = keys.keys() & active
            groups[layer] = dict(
                files=sum(keys.values()) + sum(gaps.values()),
                invalid=dict(gaps),
                ids=len(keys),
                repeated_ids=sum(n > 1 for n in keys.values()),
                also_candidate=len(overlap),
                also_withdrawn=len(keys.keys() & revoked),
                candidate_without_withdrawal=len(overlap - revoked),
            )
        trash = self.by_layer.get("trash", {}).keys()
        return dict(
            layers=groups,
            unresolved_files=sum(sum(c.values()) for c in self.issues.values()),
            overlapping_candidate_ids=len(self.ids & active),
            withdrawal_without_trash=len(revoked - trash),
            trash_without_withdrawal=len(trash - revoked),
        )


def additions(graph, history):
    """功能名：汇总同号增写次数。适用条件：跨批审计已核对，候选按旧编号去重。
    子功能：区分无记录、单次、多次及内容校验位变动。另计撤回与其他动作。
    不适用条件：由校验位相同推断同一写入或忽略元数据改版。
    """
    groups = defaultdict(Counter)
    for ref in graph.nodes:
        trace = history.nodes.get(ref)
        count = trace.additions if trace else 0
        flags = trace.flags if trace else set()
        if not count:
            key = "none"
        elif "missing_payload" in flags:
            key = "incomplete"
        elif count == 1:
            key = "one"
        else:
            key = "different_marks" if "payload_conflict" in flags else "repeated_mark"
        groups[key].update(
            ids=1,
            additions=count,
            also_withdrawn=int("withdrawal" in flags),
            only_additions=int(
                count > 0
                and not flags - {"addition", "payload_conflict", "missing_payload"}
            ),
        )
    return dict(groups)
