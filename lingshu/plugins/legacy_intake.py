"""持有人明确审阅的小批旧原件。只允许转述，不恢复成已核实事实。"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime, timezone, timedelta

from ..kernel.ledger import canonical, digest
from ..kernel.model import Change, Note, check, short
from .legacy_authority import Binding, SHA, OLD, record_id, review
from .legacy_fields import ACTIVE, category, parse_header
from .legacy_graph import shape

MAX_REQUEST = 4096
# 盘点时能识别一个键，不等于可将其转换进活跃账本。
CONVERTIBLE = frozenset(
    (
        *OLD,
        "id",
        "layer",
        "role",
        "sensitivity",
        "protected",
        "immutable",
        "importance",
        "importance_source",
        "untrusted",
        "untrusted_markers",
        "created_at",
        "condition_space",
        "non_applicable_conditions",
        "lifecycle_state",
        "edges",
        "depends_on",
        "derived_from",
        "aliases",
        "tags",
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
    )
)


@dataclass(frozen=True, repr=False)
class Approval:
    """外部持有人已逐件核对的决定，不能由源表头推导。"""

    manifest: str
    binding: Binding
    items: tuple[tuple[str, str], ...]

    @classmethod
    def read(cls, data, manifest):
        """功能名：核对批准范围。适用条件：独立固定了原件清单和审批单摘要。
        子功能：同一旧身份与单一发布范围，明确时标、用途和逐件摘要。
        不适用条件：跨域合并、旧凭证继承或从旧库自动生成审批。
        """
        check(
            type(data) is dict
            and set(data)
            == {"format", "manifest", "binding", "purpose", "time_unit", "items"},
            "approval",
        )
        check(
            data["format"] == "legacy-approval/1"
            and data["manifest"] == manifest
            and data["purpose"] == "reference_only"
            and data["time_unit"] == "unix-seconds-utc",
            "approval",
        )
        binding = Binding.from_data(data["binding"])
        check(binding.scope != "public", "scope")
        entries = data["items"]
        check(type(entries) is list and entries, "approval")
        check(len(entries) <= MAX_REQUEST, "approval_capacity")
        pairs = []
        for entry in entries:
            check(
                type(entry) is dict
                and set(entry) == {"id", "sha256"}
                and short(entry["id"], 256)
                and type(entry["sha256"]) is str
                and SHA.fullmatch(entry["sha256"]),
                "approval",
            )
            pairs.append((entry["id"], entry["sha256"]))
        for index in (0, 1):
            check(len({p[index] for p in pairs}) == len(pairs), "duplicate")
        return cls(manifest, binding, tuple(sorted(pairs)))


def _at(value, *, end=False):
    """功能名：换算已确认时标。适用条件：固定为 UTC 纪元秒。
    子功能：秒转微秒，起点向后取整、终点向前取整。不适用条件：把毫秒或缺省时间当成秒。
    """
    check(type(value) in (float, int) and 0 <= value < 7258118400, "time")
    point = datetime.fromtimestamp(value, timezone.utc)
    if end and point.timestamp() > value:
        point -= timedelta(microseconds=1)
    if not end and point.timestamp() < value:
        point += timedelta(microseconds=1)
    return point


def check_metadata(fm, *, witnessed_writer=False):
    """功能名：检查可保真转述的字段。适用条件：无争议的独立原件。
    子功能：退回未映射项、未决关系、历史合并以及不明确的生效状态。
    不适用条件：因为正面计数较高就替代核验或丢弃反证。
    """
    extra = fm.keys() - CONVERTIBLE
    check(
        not extra or (witnessed_writer and extra == {"writer", "harness"}), "unmapped"
    )
    context = canonical(
        [fm.get("condition_space"), fm.get("non_applicable_conditions")]
    )
    check(
        not any(mark in context for mark in ("骨架锚点", "待填充", "骨架节点")),
        "conditions",
    )
    check(fm.get("role") in (None, "user", "assistant"), "role")
    check(fm.get("lifecycle_state") == "active", "state")
    check(fm.get("modality", "text") == "text", "modality")
    check(
        type(fm.get("access_count", 0)) is int and fm.get("access_count", 0) >= 0,
        "access_count",
    )
    check(
        type(fm.get("evidence_count", 0)) is int and fm.get("evidence_count", 0) == 0,
        "evidence_count",
    )
    check(
        type(fm.get("merge_count", 0)) is int and fm.get("merge_count", 0) == 0, "merge"
    )
    check(
        not fm.get("untrusted_markers") and fm.get("untrusted", False) is False, "trust"
    )
    if "confidence" in fm:
        value = fm["confidence"]
        check(type(value) in (float, int) and 0 <= value <= 1, "confidence")
    for k in ("verification_state", "verification_basis"):
        check(k not in fm or short(fm[k], 256), "verification")
    check(
        fm.get("verification_state", "unknown")
        in ("verified", "unverified", "unknown"),
        "verification",
    )
    tags = fm.get("tags", [])
    check(type(tags) is list and all(short(v, 48) for v in tags), "tags")
    aliases = fm.get("aliases") or []
    check(
        len(tags) + len(aliases) <= 20
        and len(set(tags + aliases)) == len(tags) + len(aliases),
        "tags",
    )
    return tuple(tags + aliases)


def original(member, raw, old_id, approval, policy, history, now, origin=None):
    """功能名：把一件已核实的旧材料转成可查转述。适用条件：完整冻结原件和外部确认。
    子功能：核对旧增写摘要、正文和全部来源，保留边界文字，不赋予推理根资格。
    不适用条件：导入隔离摘录、无身份记录、密文、受保护内容或用旧审查代替新验证。
    """
    layer = category(member.name)
    check(layer in ACTIVE and len(raw) == member.size, "source")
    source_header = parse_header(raw)
    fm = (
        origin.overlay(member, source_header, old_id, approval, history)
        if origin
        else source_header
    )
    check(fm.get("id") == old_id and fm.get("layer") == layer, "source")
    verdict = review(layer, fm, approval.binding, policy)
    check(verdict == "access_checked", verdict)
    check(fm["sensitivity"] in ("public", "internal"), "private_hold")
    item = shape(layer, source_header)
    check(not item.flags and not item.edges, "conditions")
    tags = check_metadata(fm, witnessed_writer=bool(origin and origin.writer))
    trace = history.nodes.get(old_id)
    check(
        trace
        and trace.disposition() == "check_payload"
        and trace.flags == {"addition"},
        "history",
    )
    evidence = history.refs[old_id]
    check(len(evidence) == 1 and evidence[0].action == "add", "history")
    check(old_id in history.attribution, "audit_origin")
    keys, attribution = history.attribution[old_id]
    check(
        ("role" in keys or fm.get("role") is None)
        and attribution == digest([fm.get(k) for k in keys]),
        "audit_origin",
    )
    # 仅复算旧 mdcos._sig 的内容校验位。完整文件另由审批单和 SHA-256 清单共同固定。
    body = raw.replace(b"\r\n", b"\n").partition(b"\n---\n")[2].decode("utf8")
    check("<!-- mdcg-enc:" not in body, "sealed_hold")
    check(
        body.strip()
        and hashlib.sha1(body.strip().encode(), usedforsecurity=False).hexdigest()[:12]
        == trace.payload,
        "payload",
    )
    lower, upper = fm["condition_space"]["time_window"]
    start, end = _at(lower), _at(upper, end=True)
    created = _at(fm.get("created_at"))
    check(
        start <= now < end
        and fm["created_at"] <= evidence[0].time
        and created <= _at(evidence[0].time) <= now
        and _at(fm.get("last_access", 0)) <= now,
        "time",
    )
    locator = digest(
        [
            approval.manifest,
            member.name,
            member.sha256,
            item.digest,
            asdict(evidence[0]),
        ]
    )
    ident = record_id(approval.binding.old[0], old_id)
    bounds = canonical(
        {
            "适用条件": fm["condition_space"],
            "排除项": fm["non_applicable_conditions"],
            "旧角色": fm.get("role"),
            "原层": layer,
        }
    )
    content = (
        "旧库转述，仅供查证。原有判断未经新库核实。\n" + bounds + "\n原文如下\n" + body
    )
    part, kind = ("diary", "message") if layer == "contextual" else ("library", "claim")
    note = Note(
        ident,
        part,
        kind,
        "旧库转述",
        content,
        "旧库转述",
        max(created, start),
        "import-" + locator,
        origin="retold",
        role="review",
        tags=tags,
        until=end,
        complete=False,
    )
    return Change("add", note=note)
