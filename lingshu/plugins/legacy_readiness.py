"""冻结库的必要条件核对。文件已存在不等于操作历史足够或获准转换。"""

from collections import Counter, defaultdict

from ..kernel.model import Rejected, check, short
from . import legacy_fields as fields
from . import legacy_sources
from .legacy_authority import OLD, session_status
from .legacy_intake import CONVERTIBLE, check_metadata
from .legacy_origin import ABSENT
from .legacy_retained import Retained, additions, identifier

ROUTES = {
    "stable_id": ("id",),
    "part_and_kind": ("layer",),
    "verified_binding_only": OLD,
    "retold_bounds": ("role", "condition_space", "non_applicable_conditions"),
    "start_bound": ("created_at",),
    "catalog_tags": ("aliases", "tags"),
    "must_have_no_targets": ("edges", "depends_on", "derived_from"),
    "access_checks": (
        "sensitivity",
        "protected",
        "immutable",
        "importance",
        "importance_source",
        "untrusted",
        "untrusted_markers",
    ),
    "source_checks_only": (
        "lifecycle_state",
        "negative_evidence",
        "positive_evidence",
        "verification_basis",
        "verification_state",
        "confidence",
        "merge_count",
        "modality",
        "access_count",
        "last_access",
        "evidence_count",
    ),
}
STEPS = (
    "header",
    "identity_key",
    "archive_key",
    "level",
    "protection",
    "session_and_origin",
    "shape",
    "standalone",
    "fields",
    "one_add",
)


def field_table(frequencies):
    """功能名：生成逐字段处置表。适用条件：三层候选均已盘点。
    子功能：交叉核对转换器白名单，每个已知字段恰有一个去向。未知名称不输出。
    不适用条件：看到已知字段就自动忽略值、密级、条件或授权。
    """
    mapped = {name: path for path, keys in ROUTES.items() for name in keys}
    check(mapped.keys() == CONVERTIBLE <= fields.FIELDS.keys(), "field_table")
    check(len(mapped) == sum(map(len, ROUTES.values())), "field_table")
    return {
        name: {
            "group": group,
            "route": mapped.get(name, "defer"),
            "files": {layer: frequencies[layer][name] for layer in fields.ACTIVE},
        }
        for name, group in fields.FIELDS.items()
    }


def _classify(header, shape, size):
    """功能名：检查只凭原件可排除的情形。适用条件：有可解析的头部。
    子功能：记录相互独立的障碍，缺键可另找外证，明示空值不补写。
    不适用条件：判定外部身份有效、正文真实、旧验签通过或时间当前有效。
    """
    issues, requests = set(), set()
    if shape.flags & {"missing_id", "layer_mismatch"}:
        issues.add("identity_key")
    if header.get("sensitivity") not in ("public", "internal"):
        issues.add("level")
    protection = fields.protection(header)
    if protection == "undeclared":
        requests.add("protection_basis")
    elif protection != "clear":
        issues.add("protection")
    missing = set(OLD) - header.keys()
    if (
        session_status(header) != "declared"
        or not missing <= ABSENT
        or any(not short(header[k], 256) for k in OLD if k in header)
    ):
        issues.add("session_and_origin")
    elif missing:
        requests.add("external_origin")
    if size > 1024 * 1024 or shape.flags - {
        "missing_id",
        "layer_mismatch",
        "unknown_fields",
    }:
        issues.add("shape")
    if shape.edges:
        issues.add("standalone")
    if header.keys() - CONVERTIBLE:
        issues.add("fields")
    if not (shape.flags - {"unknown_fields", "layer_mismatch", "missing_id"}):
        try:
            # 独立计量受支持的字段。前一项的拒绝始终留在 issues 中。
            check_metadata({k: v for k, v in header.items() if k in CONVERTIBLE})
        except Rejected:
            issues.add("shape")
    return issues, requests


class Screening:
    """只保留进程内的同号联查键与固定标签。复核不产生写入令牌。"""

    def __init__(self, *, compare_references=False):
        """功能名：创建一次全域核对。适用条件：已复验的整库。
        子功能：分列身份层与三层候选，可选在同一次扫描核对来源声明。不适用条件：跨副本复用。
        """
        self.items = []
        self.references = [] if compare_references else None
        self.identity_ids = set()
        self.retained = Retained()
        self.identity = defaultdict(Counter)
        self.sessions = defaultdict(Counter)
        self.frequencies = defaultdict(Counter)
        self.unknown = Counter()

    def identity_item(self, layer, header):
        """功能名：逐件指定身份材料的人工处置。适用条件：自我或身份锚点。
        子功能：异常头单列，秘密只保管，其他交持有人重新核实，检查可定位旧编号。
        不适用条件：读取正文、开密、恢复主体、复制凭据或准许模型查看。
        """
        check(layer in fields.IDENTITY, "layer")
        counts = self.identity[layer]
        counts["files"] += 1
        if header is None:
            counts["header_hold"] += 1
            return
        old_id = identifier(header)
        if old_id is not None:
            if old_id in self.identity_ids:
                counts["repeated_id"] += 1
            self.identity_ids.add(old_id)
        else:
            counts["missing_id"] += 1
        level = header.get("sensitivity")
        if level == "secret" or header.get("encrypted"):
            counts["sealed_hold"] += 1
        elif level not in ("private", "internal", "public"):
            counts["classification_hold"] += 1
        else:
            counts["manual_reaffirmation"] += 1

    def candidate(self, layer, header, shape, size):
        """功能名：登记一件候选原件。适用条件：同一关系扫描的输入。
        子功能：频次按文件，缺号和坏头都留在分母。不适用条件：保存外部未知名称或推断同一人。
        """
        check(layer in fields.ACTIVE, "layer")
        if self.references is not None:
            self.references.append(legacy_sources.collect(header))
        self.sessions[layer][session_status(header)] += 1
        if header is None:
            self.items.append((layer, None, {"header"}, set()))
            return
        self.frequencies[layer].update(header.keys() & fields.FIELDS.keys())
        if header.keys() - fields.FIELDS.keys():
            self.unknown[layer] += 1
        issues, requests = _classify(header, shape, size)
        ref = header["id"] if "missing_id" not in shape.flags else None
        self.items.append((layer, ref, issues, requests))

    def finish(self, graph, history):
        """功能名：逐层合并原件、同号和历史。适用条件：关系反查和跨批旧事件已全部加载。
        子功能：前提累计通过数与各项独立阻断数分列，记录仍需外证的缺口。
        不适用条件：本次筛选通过即获准发布、选择第一条同号记忆或签发真实批准。
        """
        groups = {
            layer: {
                "files": 0,
                "sessions": self.sessions[layer],
                "blocked_by": Counter(),
                "combinations": Counter(),
                "would_require": Counter(),
                "remaining": Counter(dict.fromkeys(STEPS, 0)),
            }
            for layer in fields.ACTIVE
        }
        before_fields = []
        for index, (layer, ref, local, requests) in enumerate(self.items):
            issues = local.copy()
            if ref is not None:
                if ref in graph.duplicates or ref in self.identity_ids:
                    issues.add("identity_key")
                if ref in self.retained.ids:
                    issues.add("archive_key")
                if any(
                    edge.kind in ("unknown", "opposite", "tension")
                    for _, edge in graph.incoming.get(ref, ())
                ):
                    issues.add("standalone")
                trace = history.nodes.get(ref)
                if not (
                    trace
                    and trace.flags == {"addition"}
                    and trace.disposition() == "check_payload"
                ):
                    issues.add("one_add")
            bucket = groups[layer]
            bucket["files"] += 1
            bucket["blocked_by"].update(issues)
            mask = "+".join(k for k in STEPS if k in issues)
            bucket["combinations"][mask or "needs_review"] += 1
            bucket["would_require"].update(requests)
            for step in STEPS:
                if step in issues:
                    break
                bucket["remaining"][step] += 1
                if self.references is not None and step == "standalone":
                    before_fields.append(self.references[index])
        retained = self.retained.report(graph, history)
        summary = {
            "candidates": groups,
            "retained": retained,
            "additions": additions(graph, history),
            "unresolved_noncurrent_keys": retained["unresolved_files"]
            + sum(x["header_hold"] + x["missing_id"] for x in self.identity.values()),
            "identity": dict(self.identity),
            "identity_overlap_ids": len(graph.nodes.keys() & self.identity_ids),
            "identity_signoffs": "NOT_CHECKED",
            "field_map": field_table(self.frequencies),
            "unknown_field_files": self.unknown,
            "step_order": STEPS,
            "source_screen_remaining": sum(
                g["remaining"]["one_add"] for g in groups.values()
            ),
        }
        if self.references is not None:
            summary["references"] = {
                "all": legacy_sources.report(self.references),
                "before_fields": legacy_sources.report(before_fields),
                "disposition": "DEFER",
                "external_sources": "NOT_OPENED",
            }
        return summary
