"""旧库伴随文件的只读分区。只返回固定标签，不改动旧文件和主节点的分类。"""

import re

from .legacy_fields import disposition, temporary_node_name

EVOLUTION = "_evolution/ledger.md"
INDEXES = frozenset(
    "_index.json _bucket_sessions.json _bucketindex_meta.json _bucketskel.json "
    "_bucketterms.json _days.json _postings.json _postings_meta.json _reach_index.json "
    "_refindex.json _sessions.json".split()
)
HOT = frozenset(("_hot/hot_meta.json", "_hot/hot_nodes.json", "_hot/hot_postings.json"))
CONTROL = frozenset(
    "_doc_allow.json _gate_state.json _gates.json _intent_consumed.json _sources.json "
    "_tick_hook.json _writelimit.json".split()
)
AUXILIARY = frozenset(
    "_" + tag + ".jsonl"
    for tag in (
        "coldverify consistency crosscheck forgetting gates heartbeat insight intent "
        "intent_consumed_reasons lifecycle link maintain metacognition prediction recent "
        "reconcile refine reflection scrub state_events sustain trust units values "
        "vision_evidence write_2pc write_attempts"
    ).split()
)
IDENTITY = frozenset(
    ("_selfstmt.json", "_self_state.jsonl", "_identity.jsonl", "SELF_INDEX.md")
)


def classify(layer, name, size):
    """功能名：明确非活跃材料去向。适用条件：已固定的根内路径、字节数和主分类。
    子功能：优先保留节点与正式日志原分类，分离凭据、身份、演化、缓存和未知输入。
    不适用条件：从文件名推断已授权、停写成功、内容完整或文件可删。
    """
    if layer not in ("other_file", "other_log", "other_markdown"):
        return layer, disposition(layer)
    if name == EVOLUTION:
        return "evolution", "retain_evidence"
    standard = re.sub(r"\.[0-9]{1,16}\.jsonl\Z", ".jsonl", name)
    if standard in IDENTITY:
        return "identity_material", "identity_material_defer"
    if size == 0 and name.endswith(".lock"):
        return "empty_lock", "runtime_hold"
    if name in ("_keys.json", "_tokens.json", "master.key") or name.startswith(
        ("_keys.json.", "_tokens.json.", "master.key.")
    ):
        return "key_material", "credential_hold"
    if name in INDEXES or name in HOT:
        return ("hot_index" if name in HOT else "lookup_index"), "derived_hold"
    if name in CONTROL:
        return "control", "configuration_defer"
    if standard in AUXILIARY or standard in (
        "_access.log",
        "hippocampus/inbox.jsonl",
        "hippocampus/decisions.jsonl",
    ):
        return "auxiliary_log", "auxiliary_defer"
    if layer == "other_log" and "sessions" in name.split("/")[:-1]:
        return "possible_session", "session_review"
    if layer == "other_file" and temporary_node_name(name):
        return "possible_partial", "companion_defer"
    if name.startswith("_index.json."):
        return "index_companion", "companion_defer"
    return layer, disposition(layer)
