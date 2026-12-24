"""旧原件的交付条件与持有人逐件决定。未验证只降低采信资格，绝不代替权限。"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..kernel.ledger import digest
from ..kernel.model import check, key, short
from .legacy_authority import OLD, SHA
from .legacy_fields import ACTIVE, FIELDS, PROTECTION_SOURCE, protection
from .legacy_inheritance import (
    EXTENDED,
    MISSING,
    PLACEHOLDERS,
    PROTECTED,
    declared,
    retention,
)

SELF_CONSENT = "managed-consent/3"
SELF_FORMATS = (SELF_CONSENT, EXTENDED)
INHERITANCE = "current-and-future-self"
CLOSED = frozenset(
    (
        "deleted",
        "deleted_at",
        "withdrawn",
        "withdrawn_at",
        "revoked",
        "revoked_at",
        "forgotten",
        "forgotten_at",
        "tombstone",
        "retired",
        "retracted",
        "retracted_at",
        "archived",
        "archived_at",
        "trashed",
        "superseded_by",
        "consolidated_into",
    )
)
ACCESS_NAME = re.compile(
    r"private|protected|sensitivity|secret|security|access|acl|sealed|encrypt|"
    r"permission|visibility|owner|identity|audience|tenant|reader|restrict|"
    r"revok|withdraw|forget|delet|tombstone|redact|lifecycle|privacy|clearance|"
    r"grant|session|workspace|(?:^|_)scope|classified|confidential",
    re.I,
)


def content(raw):
    """功能名：分离展示正文。适用条件：已解析旧头部的完整原件。
    子功能：只移除头部分隔，保留正文换行。不适用条件：据此重写原件。
    """
    sep = re.search(rb"\r?\n---\r?\n", raw)
    check(sep is not None, "header")
    return raw[sep.end() :].decode("utf8")


def readable_title(fm, body):
    """功能名：生成可追溯的迁入标题。适用条件：持有人采用第二或第三版批准单。
    子功能：依次检查显式标题、功能名、正文首行和单行文献标签，避开路径和链接。
    不适用条件：读取外部文件、改写原件或从标题推断内容已经核准。
    """
    for field in ("title", "function_name"):
        if short(fm.get(field), 96):
            return fm[field], field
    # 只看有限前缀，长行的省略号也占一个字符。文献引用只能采用纯文本标签。
    lines = body[:2048].lstrip().splitlines()
    line = re.sub(r"^#{1,6}[ \t]+", "", lines[0]).strip() if lines else ""
    if len(line) > 96:
        line = line[:95].rstrip() + "…"
    for source, label in (("first_line", line), ("doc_ref", fm.get("doc_ref"))):
        if (
            short(label, 96)
            and any(c.isalnum() for c in label)
            and not re.search(r"[/\\<>]|^[A-Za-z]+:|~~~", label)
            and not label.startswith(chr(96))
        ):
            return label, source
    return "旧库记录", "fallback"


def barrier(layer, fm, body, *, inherit=None):
    """功能名：识别禁止自动交付的原件。适用条件：已解析的当前层。
    子功能：检查密级、保护、撤回、身份边界及密文标记。缺少旧验证记录不影响此判定。
    不适用条件：确认可读身份、解释正文自然语言或推断旧条件已经满足。
    """
    if layer not in ACTIVE or fm.get("layer") != layer:
        return "layer"
    reason = restriction(fm, inherit=inherit)
    if reason:
        return reason
    if not body.strip() or "\x00" in body or "<!-- mdcg-enc:" in body.casefold():
        return "sealed_or_empty"
    return ""


def restriction(fm, *, audit=False, inherit=None):
    """功能名：核对原件和历史事件中的限制。适用条件：完整头部或有旧号的非轮换事件。
    子功能：明确的保护、密级、身份层及访问限制均优先。审计中未填写的密级仍须从原件核对。
    不适用条件：用写入人的权限上限推定被写入内容的密级或当前读者。
    """
    if audit and "layer" in fm and fm["layer"] not in ACTIVE:
        return "layer"
    if (not audit or "sensitivity" in fm) and fm.get("sensitivity") not in (
        "public",
        "internal",
    ):
        return "sensitivity"
    if (
        (
            protection(fm) not in ("clear", "undeclared")
            and not (inherit in PROTECTED and retention(fm) == inherit)
        )
        or fm.get("grantor")
        or fm.get("grantee")
    ):
        return "protection"
    if fm.get("untrusted", False) is not False or fm.get("untrusted_markers"):
        return "untrusted"
    if (
        fm.get("lifecycle_state", "active") != "active"
        or any(fm.get(k) is not None and fm[k] is not False for k in CLOSED)
        or fm.get("status", "active") != "active"
    ):
        return "inactive"
    if any(
        k not in FIELDS
        and k not in CLOSED
        and not (audit and k == "clearance")
        and ACCESS_NAME.search(k)
        for k in fm
    ):
        return "access_unknown"
    return ""


def _check_safeguards(item, source):
    """功能名：核对持有人对保护和缺失会话的独立声明。适用条件：第四版批准单的一组原件。
    子功能：检查两种决定各自的引用、已知保护规则与原会话状态。不适用条件：以签名外观替代钥匙、原件或历史复算。
    """
    rule = item["safeguards"]
    check(
        type(rule) is dict
        and rule.keys()
        == {
            "retention",
            "session",
            "audit_placeholder",
            "protection_ref",
            "missing_session_ref",
        }
        and type(rule["retention"]) is str
        and rule["retention"] in (PROTECTED | {"ordinary"})
        and type(rule["audit_placeholder"]) is bool
        and type(rule["session"]) is str
        and (
            rule["session"] in MISSING
            if item["old"].get("session") is None
            else rule["session"] == "declared"
        ),
        "safeguards",
    )
    if rule["retention"] in PROTECTED:
        check(
            source == PROTECTION_SOURCE and declared(rule["protection_ref"]),
            "inherit_protection",
        )
    else:
        check(rule["protection_ref"] is None, "inherit_protection")
    if rule["session"] in MISSING or rule["audit_placeholder"]:
        check(declared(rule["missing_session_ref"]), "missing_session")
    else:
        check(rule["missing_session_ref"] is None, "missing_session")


def _entries(items, version):
    """功能名：展开明确列举的保管决定。适用条件：同组共用旧归属与独立资格依据。
    子功能：绑定成员次序和整组摘要，每项仍按独立的编号、原件摘要和旧归属复核。
    不适用条件：按目录、数量、前缀或审批后追加的成员授权。
    """
    decision = "assignment" if version in SELF_FORMATS else "custody"
    fields = {"old", decision, "eligibility", "members"}
    if version == EXTENDED:
        fields.add("safeguards")
    for item in items:
        if version in SELF_FORMATS:
            check(type(item) is dict and "members" in item, "group")
        if (
            version == "managed-consent/1"
            or type(item) is not dict
            or "members" not in item
        ):
            yield item, None
            continue
        members = item["members"]
        check(
            item.keys() == fields
            and type(members) is list
            and 1 <= len(members) <= 100_000,
            "group",
        )
        group = digest(item)
        for number, member in enumerate(members, 1):
            check(
                type(member) is dict
                and member.keys() == {"id", "sha256"}
                and member["id"] != "*",
                "member",
            )
            yield (
                dict(
                    member,
                    old=item["old"],
                    **{decision: item[decision]},
                    eligibility=item["eligibility"],
                    **(
                        {"safeguards": item["safeguards"]}
                        if version == EXTENDED
                        else {}
                    ),
                ),
                dict(digest=group, number=number),
            )


@dataclass(frozen=True, repr=False)
class Consent:
    """按冻结清单、当前授权和原件字节固定的一份离线决定。"""

    scope: str
    owner_ref: str
    items: dict
    protection_source: str | None
    version: str
    groups: dict

    @classmethod
    def read(cls, data, manifest, actor, policy, *, holder=None):
        """功能名：核对持有人授权单。适用条件：宿主另行核过决定来源和文件摘要。
        子功能：固定范围、签发版、名单、来源、旧号和完整文件摘要，跨组去重并检查总量。
        不适用条件：自行签发授权或从可读推断可写。
        """
        check(
            type(data) is dict
            and data.keys() - {"protection_source"}
            == {
                "format",
                "manifest",
                "account",
                "subject",
                "session",
                "stamp",
                "scope",
                "readers",
                "owner_ref",
                "items",
            }
            and data["format"]
            in ("managed-consent/1", "managed-consent/2", *SELF_FORMATS)
            and data["manifest"] == manifest,
            "consent",
        )
        check(
            data["stamp"] == actor.stamp
            and data["account"] == actor.account
            and data["subject"] == actor.subject
            and data["session"] == actor.session,
            "binding",
        )
        source = data.get("protection_source")
        check(
            source in (None, PROTECTION_SOURCE) and declared(data["owner_ref"]),
            "consent",
        )
        scope = data["scope"]
        check(type(scope) is str and actor.allowed(policy, scope, "import"), "access")
        assigning = data["format"] in SELF_FORMATS
        extended = data["format"] == EXTENDED
        if assigning:
            check(
                policy.governance is not None
                and holder == policy.governance["holder"] == actor.operator
                and actor.operator_kind == "human"
                and scope == "self:" + actor.subject,
                "holder",
            )
        else:
            check(holder is None, "consent")
        listed = data["readers"]
        members = (
            {actor.session}
            if scope.startswith("session:")
            else set(policy.audiences[scope])
        )
        check(
            type(listed) is list
            and all(map(key, listed))
            and set(listed) == members
            and len(members) == len(listed),
            "readers",
        )
        items = data["items"]
        check(type(items) is list and 1 <= len(items) <= 100_000, "selection")
        chosen = {}
        groups = {}
        seen = set()
        for item, group in _entries(items, data["format"]):
            if assigning:
                check(
                    item["assignment"] == INHERITANCE
                    and type(item["old"]) is dict
                    and (
                        declared(item["old"].get("session"))
                        or (extended and item["old"].get("session") is None)
                    )
                    and all(item["old"].get(k) is None for k in OLD if k != "session"),
                    "assignment",
                )
                if extended:
                    _check_safeguards(item, source)
            check(len(chosen) < 100_000, "selection")
            check(
                type(item) is dict
                and set(item)
                - (
                    (
                        {"assignment", "eligibility", "safeguards"}
                        if extended
                        else {"assignment", "eligibility"}
                    )
                    if assigning
                    else {"attestation", "eligibility", "custody"}
                )
                == {"id", "sha256", "old"}
                and short(item["id"], 256)
                and type(item["sha256"]) is str
                and SHA.fullmatch(item["sha256"])
                and type(item["old"]) is dict
                and item["old"].keys() == set(OLD)
                and all(
                    declared(v) or ((assigning or "custody" in item) and v is None)
                    for v in item["old"].values()
                ),
                "item",
            )
            if "eligibility" in item:
                check(declared(item["eligibility"]), "eligibility")
            if "custody" in item:
                check(
                    scope == "session:" + actor.session
                    and "attestation" not in item
                    and any(v is None for v in item["old"].values())
                    and declared(item["custody"])
                    and "eligibility" in item,
                    "custody",
                )
            if "attestation" in item:
                check(
                    scope.startswith("session:") and declared(item["attestation"]),
                    "attestation",
                )
            check(item["id"] not in chosen and item["sha256"] not in seen, "duplicate")
            seen.add(item["sha256"])
            chosen[item["id"]] = item
            if group is not None:
                groups[item["id"]] = group
        return cls(scope, data["owner_ref"], chosen, source, data["format"], groups)

    def origin(self, fm):
        """功能名：逐件核对旧归属。适用条件：摘要与旧号唯一且未被保护规则拦截。
        子功能：拒绝已声明身份冲突，保留成组决定坐标，缺值只允许见证、受限保管或独立确认当前本人范围。
        不适用条件：替换旧记录中的未知项、默认指派给当前账户或对全项目放宽。
        """
        item = self.items[fm["id"]]
        if protection(fm) == "undeclared":
            check(self.protection_source == PROTECTION_SOURCE, "undeclared_protection")
        old = item["old"]
        assignment = item.get("assignment")
        if assignment:
            check(
                all(fm.get(k) is None for k in OLD if k != "session"),
                "identity_conflict",
            )
        missing = []
        for k in OLD:
            value = fm.get(k)
            if (
                value is None
                or type(value) is str
                and (not value.strip() or value.strip().casefold() in PLACEHOLDERS)
            ):
                missing.append(k)
                if assignment or "custody" in item:
                    check(old[k] is None, "identity_conflict")
            else:
                check(declared(value) and value == old[k], "identity_conflict")
        check(
            not missing or assignment or "attestation" in item or "custody" in item,
            "unresolved_owner",
        )
        for key_name, canonical in (
            ("dsh_session_uuid", "session"),
            ("project", "workspace"),
        ):
            if fm.get(key_name) is not None:
                check(fm[key_name] == old[canonical], "identity_conflict")
        return dict(
            owner_ref=self.owner_ref,
            decision=digest(item),
            missing=missing,
            attestation=item.get("attestation"),
            eligibility=item.get("eligibility"),
            protection_source=self.protection_source,
            **({"group": self.groups[fm["id"]]} if fm["id"] in self.groups else {}),
            **({"assignment": assignment} if assignment else {}),
            **({"safeguards": item["safeguards"]} if "safeguards" in item else {}),
            **({"custody": item["custody"]} if "custody" in item else {}),
        )
