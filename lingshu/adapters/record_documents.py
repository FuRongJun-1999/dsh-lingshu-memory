"""受管版本与独立原件之间的转换。旧版号继续由完整事件计算，不把索引当正文。"""

from hashlib import sha256

from ..kernel import duties, legacy_cues
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import Rejected, check
from ..kernel.records import PARTS
from . import originals


def decode_identity(blob):
    """功能名：统一解码受管记录身份。适用条件：读取、索引维护和迁入查重。
    子功能：先核对公共字段、任务密级、读者上限和旧件来源结构，畸形记录统一拒绝。
    不适用条件：不恢复身份、不签发授权，不替代行坐标、版本及原件摘要核对。
    """
    check(type(blob) is str, "integrity")
    try:
        ident = loads(blob)
    except Rejected as exc:
        raise Rejected("integrity") from exc
    check(
        type(ident) is dict
        and all(
            type(ident.get(k)) is str and ident[k]
            for k in ("id", "scope", "account", "part", "origin")
        )
        and ident["part"] in PARTS
        and type(ident.get("audience")) is list
        and all(type(s) is str and s for s in ident["audience"])
        and ("subject" not in ident or type(ident["subject"]) is str),
        "integrity",
    )
    if "classification" in ident:
        check(ident["origin"] == "recorded", "integrity")
        duties.validate_label(ident["classification"])
    if ident["origin"] == "recorded":
        check(
            not any(k in ident for k in ("old_id", "legacy", "run", "source")),
            "integrity",
        )
    else:
        legacy = ident.get("legacy")
        check(
            ident["origin"] == "legacy"
            and all(
                type(ident.get(k)) is str and ident[k]
                for k in ("run", "old_id", "source")
            )
            and type(legacy) is dict
            and type(legacy.get("origin")) is dict
            and type(legacy["origin"].get("missing")) is list
            and type(legacy.get("start")) is int
            and {
                "layer",
                "classification",
                "protection",
                "history",
                "issues",
                "history_gaps",
            }
            <= legacy.keys(),
            "integrity",
        )
    return ident


def decode_entry(blob):
    """功能名：解码受管版本。
    适用条件：读取内联旧库或 Markdown 账本的修订行。
    子功能：检查公共字段与正文类型，畸形记录一律报告完整性失败。
    不适用条件：替代版本摘要、原件和读权核对。
    """
    check(type(blob) is str, "integrity")
    try:
        event = loads(blob)
    except Rejected as exc:
        raise Rejected("integrity") from exc
    check(
        type(event) is dict
        and {"content", "previous", "review"} <= event.keys()
        and (event["content"] is None or type(event["content"]) in (str, dict))
        and all(
            type(event.get(k)) is str
            for k in ("title", "at", "action", "actor", "status")
        )
        and (
            event["review"] is None
            or (type(event["review"]) is dict and "reviewed_version" in event["review"])
        ),
        "integrity",
    )
    return event


def source(db, identity, inline):
    """功能名：取回迁入前的旧文件。
    适用条件：有读取原件资格或已授权的整户核验。
    子功能：按格式只选一个权威来源，并与导入时的原始字节摘要核对。
    不适用条件：用提取正文拼接旧文件头，或从 SQLite 恢复丢失的 Markdown。
    """
    check(identity["origin"] == "legacy", "source")
    expected = identity["source"]
    if db.markdown:
        check(inline is None, "source")
        return originals.read(db.reads, "legacy", expected)
    check(type(inline) is bytes and sha256(inline).hexdigest() == expected, "source")
    return inline


def _new(pending, ident, event, version, raw):
    """功能名：固定新增、订正或迁入的正文。
    适用条件：完整版本摘要已经生成。
    子功能：旧件逐字保留，新增和修改各自带标题、出处与当时坐标。记录正文起点。
    不适用条件：在核准或重开时复制正文，或用历史文件中的状态批准使用。
    """
    if event["action"] == "import":
        start = ident["legacy"]["start"]
        check(
            type(raw) is bytes
            and sha256(raw).hexdigest() == ident["source"]
            and type(start) is int
            and 0 <= start <= len(raw)
            and raw[start:] == event["content"].encode("utf8"),
            "source",
        )
        bucket = "legacy"
    else:
        check(raw is None, "source")
        bucket = ident["part"]
        fields = dict(
            id=ident["id"],
            part=bucket,
            account=ident["account"],
            scope=ident["scope"],
            author=event["actor"],
            known_at=event["at"],
            origin=ident["origin"],
            action=event["action"],
            version=version,
            previous=event["previous"],
            **{k: event[k] for k in ("purpose", "occurred_on") if k in event},
        )
        if "old_id" in ident:
            fields.update(old_id=ident["old_id"], source=ident["source"])
        raw, start = originals.document(event["title"], fields, event["content"])
    return dict(md=pending.add(bucket, raw), size=len(raw), start=start)


def encode(pending, ident, event, version, folded, *, raw=None, previous=None):
    """功能名：生成受管修订元数据。
    适用条件：明文版本已通过变更或迁移检查。
    子功能：核准与重开沿用同一原件，撤回写空指针，绑定字面投影和版本供翻页校验。
    不适用条件：由摘要恢复正文或从未引用的独立文件自动建账。
    """
    action = event["action"]
    if action in ("add", "edit", "import"):
        pointer = _new(pending, ident, event, version, raw)
    elif action == "withdraw":
        pointer = None
    else:
        check(action in ("verify", "reopen") and type(previous) is dict, "history")
        pointer = previous
    stored = dict(event, content=pointer)
    stored["projection"] = digest([ident, stored, version, folded])
    return canonical(stored), pointer


def verify_projection(ident, stored, version, folded):
    """功能名：核对页内候选的字段组合。
    适用条件：新版 SQLite 的完整修订行。
    子功能：验证读者上限、索引列、原件指针和既有版号的组合，供跳过无关行。
    不适用条件：替代原件逐字回读、最新权限复核或数字签名。
    """
    stamp = stored.pop("projection", None)
    check(stamp == digest([ident, stored, version, folded]), "integrity")


def resolve(tree, ident, stored, *, cues=None):
    """功能名：把受管原文放回原有事件。
    适用条件：已通过身份检查或持有维护权。
    子功能：分开旧件和本机文件，按字节偏移读取正文，保留换行、空格和 Unicode。
    不适用条件：从索引补字、从标题寻找替代物，或返回未经版本复算的材料。
    """
    ref = stored["content"]
    if stored["action"] == "withdraw":
        check(ref is None, "integrity")
        return dict(stored, content="")
    check(type(ref) is dict and set(ref) == {"md", "size", "start"}, "integrity")
    key, size, start = ref["md"], ref["size"], ref["start"]
    check(type(start) is int and type(size) is int and 0 <= start <= size, "integrity")
    bucket = ident["part"]
    if ident["origin"] == "legacy" and key == ident["source"]:
        bucket = "legacy"
        check(start == ident["legacy"]["start"], "source")
    elif stored["action"] == "import":
        raise Rejected("source")
    raw = originals.read(tree, bucket, key, size=size)
    if cues is not None:
        check(bucket == "legacy" and legacy_cues.project(raw) == cues, "integrity")
    try:
        return dict(stored, content=raw[start:].decode("utf8"))
    except UnicodeDecodeError as exc:
        raise Rejected("integrity") from exc
