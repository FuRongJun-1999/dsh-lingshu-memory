"""只接收可信宿主提供的复核记录。普通记忆、模型和工具参数均不能签发记录。"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256

from framework.attestation import verification_eligible
from .ledger import digest
from .model import Scope, check, instant, key, text


@dataclass(frozen=True)
class ReviewSubject:
    scope: Scope
    event: str
    ident: str
    revision: int
    source: str
    content_sha: str
    edition_sha: str
    known: datetime


@dataclass(frozen=True)
class Receipt:
    """宿主复核记录。来源主体与资料编号分开，当前资格由宿主每次重查。"""

    subject: ReviewSubject
    author: str
    verifier: str
    purpose: str
    method: str
    credential_at: datetime
    verified_at: datetime
    expires_at: datetime
    method_allowed: bool
    credential_active: bool


def subjects(view, identifiers, event):
    """功能名：固定独立复核对象。
    适用条件：持有人已取得当前事项可读的记录。
    子功能：绑定工作区、事项、版本、来源、正文与整份版本，排除摘录及未决记录。
    不适用条件：摘要不证明身份，也不能让旧记录恢复可读。
    """
    check(text(event, 96), "scope")
    ready = view.readable(event)
    result = {}
    for ident in identifiers:
        check(ident in ready, "not_readable")
        result[ident] = _bind(view, ident, event)
    return result


def _bind(view, ident, event):
    """功能名：绑定一个可读版本。适用条件：本组已按事项筛选。
    子功能：分别摘要原文与完整版本。不适用条件：不对其他版本作保证。
    """
    edition = view.editions[ident]
    note = edition.note
    return ReviewSubject(
        view.scope,
        event,
        ident,
        edition.revision,
        note.source,
        sha256(note.body.encode("utf-8")).hexdigest(),
        digest(asdict(edition)),
        edition.known,
    )


def _ticks(value):
    """功能名：统一凭据时钟。适用条件：带时区的时间。
    子功能：用整数微秒保留严格先后。不适用条件：不从本机读取时钟。
    """
    delta = value - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def applies(target, receipt, now, purpose):
    """功能名：核对宿主确认的独立复核。
    适用条件：来自可信宿主的当前凭据状态、规范主体编号和本次用途。
    子功能：检查时效、版本、来源主体、用途与方法，沿用影子库禁止自证的判据。
    不适用条件：不接受聊天文字作为凭据，不签名、不认证、不授权执行。
    """
    return verdict(target, receipt, now, purpose) == "verified"


def verdict(target, receipt, now, purpose):
    """功能名：说明独立复核未通过的原因。
    适用条件：当前可见的版本，宿主返回的记录与查询用途。
    子功能：核对绑定、身份、用途、时间和凭据，输出固定原因码。
    不适用条件：不展示不匹配记录中的身份，不授予执行权限。
    """
    if receipt is None:
        return "missing"
    if (
        type(target) is not ReviewSubject
        or type(receipt) is not Receipt
        or type(receipt.subject) is not ReviewSubject
        or receipt.subject != target
        or type(receipt.subject.revision) is not int
    ):
        return "mismatch"
    if not all(key(v) for v in (receipt.author, receipt.verifier, receipt.method)):
        return "invalid"
    if receipt.verifier.casefold() in (
        receipt.author.casefold(),
        target.source.casefold(),
    ):
        return "self_review"
    if purpose not in ("recall", "restore") or receipt.purpose not in (purpose, "full"):
        return "purpose"
    if not all(
        instant(t)
        for t in (
            target.known,
            receipt.credential_at,
            receipt.verified_at,
            now,
            receipt.expires_at,
        )
    ):
        return "invalid"
    if not (
        receipt.credential_at < receipt.verified_at
        and target.known <= receipt.verified_at <= now
        and receipt.verified_at < receipt.expires_at
    ):
        return "time"
    if now >= receipt.expires_at:
        return "expired"
    if receipt.credential_active is not True:
        return "inactive"
    if receipt.method_allowed is not True:
        return "method"
    eligible = verification_eligible(
        subject_revision=target.revision,
        subject_sha=target.content_sha,
        proof_revision=receipt.subject.revision,
        proof_sha=receipt.subject.content_sha,
        verifier_id=receipt.verifier,
        source_id=receipt.author,
        scope_covers=receipt.purpose in (purpose, "full"),
        method_allowed=receipt.method_allowed,
        credential_exists=receipt.credential_active,
        credential_time=_ticks(receipt.credential_at),
        verified_at=_ticks(receipt.verified_at),
    )
    return "verified" if eligible else "invalid"
