"""在持有人进程内重建冻结源关系。输出只含固定枚举与数量。"""

from collections import Counter

from .adapters import frozen
from .kernel.model import check
from .plugins import legacy_fields as fields
from .plugins.legacy_evolution import projection
from .plugins.legacy_graph import Network, shape


def network(files, history):
    """功能名：重建候选层的有向关系。适用条件：同一清单的旧历史已核对。
    子功能：跨批合并旧号，反查引用和撤回，区分没有日志和存在争议。
    不适用条件：给读者枚举关系、跟随旧文档路径或用节点头授权。
    """
    graph = Network()
    projections = {}
    counts, groups, states = Counter(), Counter(), Counter()
    for member in files:
        layer = fields.category(member.name)
        if layer not in fields.ACTIVE:
            continue
        counts["files"] += 1
        raw = frozen.checked(member, frozen.CHUNK)
        try:
            header = fields.parse_header(raw)
            item = shape(layer, header)
        except (ValueError, RecursionError, OverflowError):
            counts["header_defer"] += 1
            continue
        groups.update(key for key, _ in item.fields)
        if "missing_id" in item.flags:
            counts["missing_id"] += 1
            continue
        graph.add(header["id"], item)
        if history.evolution and header["id"] in history.evolution.latest:
            old_id = header["id"]
            projections[old_id] = (
                None if old_id in projections else projection(layer, header)
            )
        counts["indexed"] += 1
    check(
        counts["files"]
        == counts["indexed"] + counts["missing_id"] + counts["header_defer"],
        "balance",
    )
    removed = set()
    for old_id, trace in history.nodes.items():
        if "withdrawal" in trace.flags:
            removed.add(old_id)
    for old_id in graph.nodes:
        trace = history.nodes.get(old_id)
        states[trace.disposition() if trace else "no_event"] += 1
    indirect = graph.affected(removed) - removed
    report = {
        "counts": counts,
        "field_groups": groups,
        "states": states,
        "network": graph.report(),
        "withdrawn_in_index": len(graph.nodes.keys() & removed),
        "withdrawn_targets": len(graph.incoming.keys() & removed),
        "additional_withdrawal_review": len(indirect),
    }
    if history.evolution:
        report["evolution_projection"] = history.evolution.reconcile(projections)
    return graph, report
