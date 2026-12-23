"""个人库的派生检索列。它可重建，不能替代任何一份 Markdown 原件。"""

from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import sqlite3
import zlib

from ..kernel.ledger import Ledger, canonical, digest, loads
from ..kernel.model import Rejected, Scope, check


class Missing(Exception):
    """旧库没有这一列，或本次不能复用。只能退回原件。"""


@dataclass(frozen=True)
class Directory:
    """仅记录待打开的范围、发布点和规模。不能提供任何原文或可见性结论。"""

    marker: bytes
    scope: Scope
    head: str
    changes: int
    size: int


def install(db):
    """功能名：准备个人检索列。
    适用条件：在持有资料库锁的写事务内。
    子功能：以不可变的提交目录摘要为键，按批保存压缩的检索字段。
    不适用条件：在普通查询中建表、回填或改写账本。
    """
    db.execute(
        "CREATE TABLE IF NOT EXISTS search_frames("
        "batch TEXT PRIMARY KEY, packed BLOB NOT NULL, receipt BLOB NOT NULL) WITHOUT ROWID"
    )


def pack(values):
    """功能名：按原件位置组织一批检索文字。
    适用条件：内核已验证非空且不含零字符的正文与来源原话。
    子功能：保持顺序和原始换行，按批压缩，以便复算原有提交摘要与字节预算。
    不适用条件：保密、保存独立文件头或为缺失原件补写内容。
    """
    return zlib.compress("\0".join(values).encode("utf8"), 1)


def prepare(batch, parts):
    """功能名：在拆出独立原件前生成检索字段。
    适用条件：已知提交的全部原始字段和旧摘要。
    子功能：保留原有版号、变更数和还原长度，按顺序压缩文字。
    不适用条件：决定原件可读性或发布新版本。
    """
    info = [
        batch["digest"],
        len(batch["changes"]),
        len(canonical(batch).encode("utf8")),
    ]
    return info, pack(parts)


def put(db, ref, prev, frame):
    """功能名：写入与该批地址配对的检索列。
    适用条件：压缩检索字段、逻辑大小与新地址已准备。
    子功能：把校验值绑定在范围、上次提交和本批目录上。
    不适用条件：替代账本与目录核验。
    """
    info, packed = frame
    seal = digest([prev, ref, info, sha256(packed).hexdigest()])
    receipt = canonical([info, seal]).encode("utf8")
    db.execute(
        "INSERT INTO search_frames(batch,packed,receipt) VALUES(?,?,?) "
        "ON CONFLICT(batch) DO UPDATE SET packed=excluded.packed,receipt=excluded.receipt",
        (ref[0], packed, receipt),
    )
    try:
        check(_row(db, ref, info[2]) == (packed, receipt), "integrity")
    except Missing as exc:
        raise Rejected("integrity") from exc


def _row(db, ref, limit):
    """功能名：限量读取一组检索字段和目录回执。
    适用条件：已按发布清单核对对应提交索引。
    子功能：读取前限制压缩数据与回执长度，缺表或缺列交给原件路径处理。
    不适用条件：核准材料或授权展示内容。
    """
    cap = min(ref[2], limit)
    try:
        row = db.execute(
            "SELECT packed,receipt FROM search_frames WHERE batch=? "
            "AND typeof(packed)='blob' AND length(packed)<=? "
            "AND typeof(receipt)='blob' AND length(receipt)<=256",
            (ref[0], cap + cap // 100 + 64),
        ).fetchone()
    except sqlite3.Error as exc:
        raise Missing from exc
    if row is None:
        raise Missing
    return row


def directory(db, scope, marker, head, refs, total, limit, entry):
    """功能名：核对已发布目录。
    适用条件：只需要打开一份非空个人库，尚未请求内容。
    子功能：核对每批元数据、检索列校验和、顺序、版本、变更数及还原上限。
    不适用条件：回执不能替代提交链重放、原件核验或外部历史锚点。
    """
    first = Ledger(scope)
    prev = first.head
    size = len(first.dump().encode("utf8")) + len(refs) - 1
    count = 0
    for ref in refs:
        entry(db, ref)
        packed, data = _row(db, ref, limit)
        try:
            info, seal = loads(data)
            current, changes, logical = info
            check(
                type(current) is str
                and len(current) == 64
                and type(changes) is int
                and 1 <= changes <= 4096
                and type(logical) is int
                and logical > 0
                and seal == digest([prev, ref, info, sha256(packed).hexdigest()]),
                "integrity",
            )
        except (ValueError, TypeError, RecursionError) as exc:
            raise Missing from exc
        prev = current
        size += logical
        count += changes
    if prev != head:
        raise Missing
    check(size <= limit, "journal_limit")
    return Directory(marker, scope, head, count, len(marker) + total)


def fields(db, ref, limit):
    """功能名：限量展开当前批次的检索列。
    适用条件：清单已给出该批原件总字节和本库逻辑上限。
    子功能：先约束压缩输入，再限定展开量、流尾和字段数。每个变更至多两份原件。
    不适用条件：单凭此列返回命中，或把损坏解释成零命中。
    """
    cap = min(ref[2], limit)
    packed, _ = _row(db, ref, limit)
    try:
        stream = zlib.decompressobj()
        raw = stream.decompress(packed, cap + 1)
        check(stream.eof and not stream.unused_data and len(raw) <= cap, "integrity")
        check(raw.count(b"\0") < 8192, "integrity")
        return raw.decode("utf8").split("\0") if raw else []
    except (Rejected, UnicodeError, sqlite3.Error, zlib.error) as exc:
        raise Missing from exc
