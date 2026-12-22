"""冻结副本的固定分类和字段处置。所有字符串标签均来自本模块的有限词表。"""

from __future__ import annotations

import json
import math
import re
from collections import Counter

from ..kernel.model import check
from . import graph_format

ACTIVE = ("knowledge", "contextual", "structural")
PROTECTION_SOURCE = "a9927d32a2c29a13f82c2dcdba31aabf14d1c726ade8bbc579f41a3930222918"
IDENTITY = ("self", "anchor")
ARCHIVES = (
    "trash",
    "_protected_history",
    "rejected",
    "unresolved",
    "goals",
    "hippocampus",
)
LAYERS = ACTIVE + IDENTITY + ARCHIVES
# 每一个已知字段都有一个去向。分类只表示审查责任，不能把同一组字段压扁成一个值。
GROUPS = {
    "origin": "id layer path source source_id migrated_from content_kind",
    "binding": "actor owner author writer tenant session dsh_session_uuid workspace project role harness",
    "access": "sensitivity protected immutable protection_reason grantor grantee untrusted untrusted_markers",
    "horizon": (
        "created_at received_at timestamp valid_from valid_until temporal deadline "
        "effective_from effective_until believed_at valid_since starts_at expires_at expire_at expiry validUntil"
    ),
    "state": (
        "lifecycle_state merge_count last_merge_at last_access access_count short_term "
        "promoted_at promoted_from promotion_basis demotion consolidated_at consolidated_into "
        "contextualization_basis contextualized_at contextualized_from induced_at induced_concept "
        "induced_from induction"
    ),
    "condition": (
        "condition condition_ref condition_space non_applicable_conditions spatial "
        "semantic_coordinates modality ccg_exempt"
    ),
    "graph": (
        "edges depends_on derived_from derived_relation relation_type relations subgraph "
        "entity_id reciprocal rel_from rel_to state_links"
    ),
    "catalog": "aliases tags doc_ref code_ref bucket_zh important_refs uncertain_refs",
    "evidence": (
        "audit_source evidence evidence_at evidence_batch evidence_blindspot_reason evidence_count "
        "evidence_doc evidence_joined_by evidence_log evidence_source evidence_status evidence_tier "
        "negative_evidence positive_evidence dsh_log"
    ),
    "legacy_review": (
        "confidence consistency decision issues_count pid redteam_verdict rejection_reason reviewed_by "
        "reviewer round trust verification_basis verification_evidence verification_history "
        "verification_method verification_state verified_at verify verify_hash"
    ),
    "attention": (
        "affect emotion importance importance_components importance_confirmed_by importance_self "
        "importance_source information_gap strength"
    ),
    "self_review": (
        "contract_id dimensions identity_ref self_relation self_state state_attributes state_hash "
        "state_history state_ref state_subject state_ts state_version prev_state_hash record_hash "
        "status status_hash status_summary"
    ),
    "insight": (
        "insight_category insight_conditions insight_evidence insight_history insight_missing "
        "insight_source insight_state insight_statement insight_window_open prediction"
    ),
    "work": (
        "goal_status goal_text task_created_at task_memory task_name task_slug task_status task_updated_at"
    ),
}
FIELDS = {name: group for group, words in GROUPS.items() for name in words.split()}
LOGS = {
    "_audit.jsonl": "audit",
    "_deletions.jsonl": "deletion",
    "_protected_audit.jsonl": "preimage_log",
    "_crypto.jsonl": "crypto",
    "_backfill.jsonl": "backfill",
}


def node_layer(name: str) -> str | None:
    """功能名：辨认旧节点所属的目录。适用条件：清单内相对路径。
    子功能：按首层及旧自我备份命名判断，不依赖扩展名。不适用条件：不能由此认定附件是可迁节点。
    """
    first, sep, _ = name.partition("/")
    if sep and first in LAYERS:
        return first
    if sep and re.fullmatch(r"self\.bak\.\d{8}-\d{6}", first):
        return "self_backup"
    return None


def temporary_node_name(name: str) -> bool:
    """功能名：辨认旧节点的写入临时文件名。适用条件：清单中的相对路径。
    子功能：只取末段，识别 .md.tmp 及带分隔符的后缀，排除目录片段和 .md.tmpl。
    不适用条件：不能靠名称确定编号或判断原件是否写完。
    """
    leaf = name.rsplit("/", 1)[-1].lower()
    return re.search(r"\.md\.tmp(?:[._-]|\Z)", leaf) is not None


def category(name):
    """功能名：按根内相对路径分区。适用条件：已核验清单中的文件。
    子功能：只有 Markdown 按节点目录分层，另区分操作日志和其他资料。不适用条件：由文件名授权。
    """
    if name.lower().endswith(".md"):
        return node_layer(name) or "other_markdown"
    first, sep, _ = name.partition("/")
    if name in LOGS:
        return LOGS[name]
    if first == "_audit_archive" and sep:
        return "audit_archive"
    if first == "_crypto_archive" and sep:
        return "crypto_archive"
    if name.endswith(".jsonl"):
        return "other_log"
    return "other_file"


def disposition(layer):
    """功能名：确定源材料的处置。适用条件：固定分类标签。
    子功能：身份单独复核、旧副本留存、证据另查。不适用条件：激活、封存或丢弃。
    """
    if layer in ACTIVE:
        return "candidate_defer"
    if layer in IDENTITY:
        return "identity_defer"
    if layer in (*ARCHIVES, "self_backup"):
        return "retain_history"
    if layer in (*LOGS.values(), "audit_archive", "crypto_archive"):
        return "retain_evidence"
    return "unclassified_defer"


def _lines(raw):
    """功能名：按旧节点逐行还原头部。适用条件：UTF-8 和 JSON 单行字段。
    子功能：只解析首个完整闭合头，保留空值，拒绝重复键、非标准值和未闭合头。
    不适用条件：把异常值猜作文本、读取正文或打开字段指向的文件。
    """
    front, sep, _ = raw.replace(b"\r\n", b"\n").partition(b"\n---\n")
    check(sep, "header")
    lines = front.decode("utf-8-sig").split("\n")
    check(len(lines) > 1 and lines[0] == "---", "header")
    values = {}
    for line in lines[1:]:
        name, colon, value = line.partition(":")
        check(colon and name.strip() == name and name and name not in values, "field")
        values[name] = value
    return values


def parse_header(raw):
    """功能名：严格读取旧节点头。适用条件：完整原件或包含完整头的前缀。
    子功能：逐个复核所有值，拒绝任何不可表示项。不适用条件：修复或替换原值。
    """
    return {k: graph_format.decode(v) for k, v in _lines(raw).items()}


def _nonfinite(value):
    """功能名：区分非有限数值。适用条件：严格解析已经失败的单个字段。
    子功能：仅供诊断计数，覆盖子对象和数组。不适用条件：取值、归一化或授权。
    """
    if isinstance(value, float):
        return not math.isfinite(value)
    if isinstance(value, (list, dict)):
        return any(
            _nonfinite(v)
            for v in (value.values() if isinstance(value, dict) else value)
        )
    return False


def _partial(raw):
    """功能名：异常头中的独立观察。适用条件：整体暂缓且字段边界仍无歧义。
    子功能：只计可单独核对的保护和密级，标明非有限数。不适用条件：生成可写字段集。
    """
    stats, flags = Counter(header_defer=1), Counter()
    try:
        pairs = _lines(raw)
    except ValueError:
        return stats, Counter(), flags
    for name, value in pairs.items():
        try:
            val = graph_format.decode(value)
        except (ValueError, OverflowError, RecursionError):
            try:
                if _nonfinite(json.loads(value)):
                    stats["nonfinite_defer"] = 1
            except (ValueError, OverflowError, RecursionError):
                pass
            continue
        if name in ("sensitivity", "protected"):
            flags.update(
                "partial_" + label
                for label in access_flags({name: val})
                if label.startswith(name + "_")
            )
    return stats, Counter(), flags


def protection(fm):
    """功能名：重核旧保护语义。适用条件：两版同摘要 protect.py 第 250 至 317 行。
    子功能：对照层、显式保护、不可改、分数来源和确认者，另列未声明和异常。
    不适用条件：授权解除保护、继承旧口令或把机器自评当作人类确认。
    """
    if fm.get("layer") in IDENTITY or fm.get("self_state") is True:
        return "identity"
    if fm.get("protected") is True or fm.get("immutable") is True:
        return "explicit"
    if any(
        type(fm[k]) is not bool
        for k in ("protected", "immutable", "self_state")
        if k in fm
    ):
        return "uncertain"
    importance, source = fm.get("importance", 0), fm.get("importance_source")
    if (
        type(importance) not in (int, float)
        or not 0 <= importance <= 1
        or source not in (None, "heuristic", "hint", "recalc", "recalc_rollback")
        # weights.py 555–559 行：重算高分同时落显式保护位，单有分数需查前像。
        or (source == "recalc" and importance >= 0.70)
    ):
        return "uncertain"
    if importance >= 0.70 and (
        source is None or source == "hint" and fm.get("importance_confirmed_by")
    ):
        return "score"
    if fm.get("protection_reason"):
        return "uncertain"
    return "clear" if "protected" in fm else "undeclared"


def access_flags(fm):
    """功能名：记录旧权限维度。适用条件：已解析的头部。
    子功能：区分显式假、缺失、空值与格式错误，主体信息只计是否提供。
    不适用条件：依密级、会话名或保护位自行推断新读者。
    """
    labels = ["protection_" + protection(fm)]
    for name, options, kind in (
        ("sensitivity", ("public", "internal", "private", "secret"), str),
        ("protected", (True, False), bool),
    ):
        value = fm.get(name)
        if name not in fm:
            label = "missing"
        elif value is None:
            label = "null"
        elif type(value) is kind and value in options:
            label = str(value).lower()
        else:
            label = "invalid"
        labels.append(name + "_" + label)
    for key in ("tenant", "actor", "owner", "session", "dsh_session_uuid"):
        labels.append(
            key + ("_present" if graph_format.nonblank(fm.get(key)) else "_absent")
        )
    return labels


def inspect_header(raw, layer):
    """功能名：按白名单汇总迁移缺口。适用条件：完整或有界前缀。
    子功能：未知键只记数量，检查层、编号与阅读约束。失败封闭。
    不适用条件：展示原值、泄露自定义键，或把识别过字段当作可直写。
    """
    try:
        fm = parse_header(raw)
    except (ValueError, OverflowError, RecursionError):
        return _partial(raw)
    known = Counter({k: 1 for k in fm if k in FIELDS})
    stats = Counter(header_ok=1)
    if len(fm) != len(known):
        stats.update(unknown_field_defer=1, unknown_fields=len(fm) - len(known))
    if not graph_format.nonblank(fm.get("id")):
        stats["missing_id"] += 1
    if layer in ACTIVE + IDENTITY and fm.get("layer") != layer:
        stats["layer_review"] += 1
    return stats, known, Counter(access_flags(fm))
