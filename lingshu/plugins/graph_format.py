"""旧图静态副本的格式规则。只处理已交付的字节和对象，不访问文件。"""

import json
import math

from ..kernel.model import check

FIELDS = frozenset(
    "id layer path tags importance confidence condition_space non_applicable_conditions verification_basis created_at edges protected sensitivity content".split()
)
SLOTS = (
    "observation_position",
    "time_window",
    "observation_tool",
    "existence_constraint",
)
RELATIONS = frozenset(
    {
        "generalizes",
        "instance_of",
        "reference",
        "depends_on",
        "derived_from",
        "collaborator",
        "tension",
    }
)


def _object(pairs):
    """功能名：还原单个对象。适用条件：键值对仍保留原始次序。子功能：建表并拒绝重名。不适用条件：不认证来源。"""
    obj = dict(pairs)
    check(len(obj) == len(pairs), "duplicate")
    return obj


def decode(raw: str):
    """功能名：复核旧图的一项 JSON 值。
    适用条件：调用者已经按副本编码读出文本，可来自表头、清单或逐行记录。
    子功能：拒绝重复键，并复查非有限数和无法编码的孤立代理码。
    不适用条件：不判断该值符合哪种业务字段，也不执行正文。
    """
    obj = json.loads(raw, object_pairs_hook=_object)
    json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
    return obj


def nonblank(s: object) -> bool:
    """功能名：检查非空文本。适用条件：节点编号或条件字段。子功能：排除非字符串和纯空白。不适用条件：不判断语义。"""
    return type(s) is str and bool(s.strip())


def index_rows(data: bytes) -> dict[str, tuple[int, dict]]:
    """功能名：按旧编号建立只读索引。
    适用条件：每个非空行是一条含编号的节点记录，允许文件头有 UTF-8 签名。
    子功能：保留从一开始的原始行号，拒绝空索引、空白编号和重复编号。
    不适用条件：不猜测多版本顺序，不凭编号打开文件。
    """
    rows = {}
    for line, raw in enumerate(data.decode("utf-8-sig").split("\n"), 1):
        if not raw.strip():
            continue
        row = decode(raw)
        check(
            type(row) is dict and nonblank(row.get("id")) and row["id"] not in rows,
            "row",
        )
        rows[row["id"]] = (line, row)
    check(rows, "empty")
    return rows


def finite_number(x: object) -> bool:
    """功能名：检查数值。适用条件：时间或权重。子功能：排除布尔值、非有限数和超出浮点范围的整数。不适用条件：不判断时区。"""
    if type(x) not in (float, int):
        return False
    try:
        return math.isfinite(x)
    except OverflowError:
        return False


def structure(row: dict, rows: dict, catalog: dict) -> tuple[list[str], list[dict]]:
    """功能名：核对节点结构。
    适用条件：旧版导出记录和同一副本索引。
    子功能：分开列出条件四槽、排除条件、保护、来源线索及每条边的目标行。
    不适用条件：缺边不等于不存在，关系名称不自动变成证明或否定。
    """
    flags = []
    if set(row) - FIELDS:
        flags.append("extra_fields")
    for name in ("path", "layer", "content", "verification_basis"):
        if not nonblank(row.get(name)):
            flags.append("missing_" + name)
    for name in ("tags", "non_applicable_conditions"):
        value = row.get(name)
        if type(value) is not list or not all(map(nonblank, value)):
            flags.append("invalid_" + name)
        elif not value and name != "tags":
            flags.append("empty_exclusions")
    if not finite_number(row.get("created_at")):
        flags.append("missing_created_at")
    if row.get("protected") is not False:
        flags.append("protected_or_unknown")
    if row.get("sensitivity") not in (
        "public",
        "internal",
        "restricted",
        "private",
        "secret",
    ):
        flags.append("unknown_sensitivity")
    elif row["sensitivity"] != "public":
        flags.append("review_access")
    cs = row.get("condition_space")
    if type(cs) is not dict:
        cs = {}
    if set(cs) - set(SLOTS):
        flags.append("extra_conditions")
    for slot in SLOTS:
        v = cs.get(slot)
        ok = (
            (
                type(v) is list
                and len(v) == 2
                and all(map(finite_number, v))
                and v[0] <= v[1]
            )
            if slot == "time_window"
            else nonblank(v)
        )
        if not ok:
            flags.append("review_" + slot)
    edges = []
    if type(row.get("edges")) is not list:
        flags.append("invalid_edges")
    else:
        for edge in row["edges"]:
            check(type(edge) is dict and nonblank(edge.get("target")), "edge")
            target = rows.get(edge["target"])
            rel = edge.get("relation_type")
            check(rel is None or type(rel) is str, "relation")
            outer = catalog.get(edge["target"]) if not target else None
            if not target:
                flags.append("external_target" if outer else "unresolved_target")
            if rel not in RELATIONS:
                flags.append("unknown_relation" if rel else "unlabeled_relation")
            edges.append(
                {
                    "to_line": target[0] if target else None,
                    "external_line": outer[0] if outer else None,
                    "relation": rel if rel in RELATIONS else "unclassified",
                }
            )
    return sorted(set(flags)), edges
