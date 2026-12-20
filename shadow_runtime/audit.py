"""兼容账本的无正文审计，逐行核对后再交付状态和回执。"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re

from framework.spec import canonical, parse
from shadow_runtime.durability import append_line_durable, check_local_file
from shadow_runtime.writer_status import _name

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_LEGACY = {"writer_id", "seq", "ts", "tenant", "principal", "op", "node_id", "revision", "payload_sha", "prev_sha", "entry_sha"}
_CURRENT = _LEGACY | {"transaction_id"}


def _entry_sha(entry_without_sha: dict) -> str:
    """功能名：计算条目摘要。适用条件：条目未含自身摘要。子功能：汇总规范字节。不适用条件：不认证写入者。"""
    return hashlib.sha256(canonical(entry_without_sha)).hexdigest()


def _valid_audit_types(obj: dict) -> bool:
    """功能名：核对审计字段。适用条件：完整条目，旧版允许无事务号。
    子功能：核对序号、写入者、引用和摘要，整数排除布尔值。不适用条件：不判断先后关系。"""
    if type(obj["seq"]) is not int or obj["seq"] < 1:
        return False
    try:
        _name(obj["writer_id"])
    except ValueError:
        return False
    hashes = ("payload_sha", "prev_sha", "entry_sha", "transaction_id")
    return (
        type(obj["ts"]) is int and obj["ts"] >= 0
        and type(obj["revision"]) is int and obj["revision"] >= 1
        and all(type(obj[k]) is str and obj[k] for k in ("tenant", "principal", "op", "node_id"))
        and all(type(obj[k]) is str and _HEX64.fullmatch(obj[k]) for k in hashes if k in obj)
    )


def _scan(path, tenant, match=None):
    """功能名：逐行核对历史并查重。适用条件：上层串行访问，按需指定租户和待比字段。
    子功能：区分中途损坏与末行不完整，完整检查后交回第一条匹配记录。
    不适用条件：不改写旧记录，其他租户只计数，匹配不提前结束检查。"""
    empty = dict(count=0, last_seq=0, last_sha="0" * 64, foreign_rows=0)
    try:
        check_local_file(path)
        with path.open("rb") as stream:
            return _read_rows(stream, tenant, match, empty.copy())
    except FileNotFoundError:
        return dict(empty, state="missing"), None
    except OSError:
        return dict(empty, state="integrity_failure", reason="unreadable_audit"), None


def _read_rows(stream, tenant, match, head):
    """功能名：核对审计行。适用条件：二进制缓冲流与初始状态。
    子功能：复核每行及相邻摘要，完整读到末尾才交付匹配项。不适用条件：不清理残行。"""
    found = None
    for raw in stream:
        failure = dict(head, state="integrity_failure")
        is_last = not stream.peek(1)
        has_trailing_nl = raw.endswith(b"\n")
        try:
            line = raw.decode("utf-8")
        except UnicodeDecodeError:
            if is_last:
                return dict(head, state="degraded", reason="malformed_tail_utf8"), None
            return dict(failure, reason="corrupt_middle_utf8"), None
        if is_last and not has_trailing_nl:
            return dict(head, state="degraded", reason="truncated_tail"), None
        try:
            obj = parse(line)
        except (ValueError, RecursionError):
            if is_last:
                return dict(head, state="degraded", reason="malformed_tail_json"), None
            return dict(failure, reason="corrupt_middle_line"), None
        if type(obj) is not dict:
            return dict(failure, reason="invalid_audit_schema"), None
        if "body" in obj or "content" in obj:
            return dict(failure, reason="payload_leak_in_audit"), None
        if set(obj) not in (_LEGACY, _CURRENT) or not _valid_audit_types(obj):
            return dict(failure, reason="invalid_audit_schema"), None
        if obj["seq"] != head["last_seq"] + 1 or obj["prev_sha"] != head["last_sha"]:
            return dict(failure, reason="hash_chain_break"), None
        if _entry_sha({k: v for k, v in obj.items() if k != "entry_sha"}) != obj["entry_sha"]:
            return dict(failure, reason="entry_sha_mismatch"), None
        if tenant is not None and obj["tenant"] != tenant:
            head["foreign_rows"] += 1
        head.update(count=obj["seq"], last_seq=obj["seq"], last_sha=obj["entry_sha"])
        if match and found is None and all(obj.get(k) == v for k, v in match.items()):
            found = obj
    return dict(head, state="ok" if head["count"] else "missing"), found


def inspect_audit(audit_path: pathlib.Path, *, expected_tenant: str | None = None) -> dict:
    """功能名：报告审计状态。适用条件：宿主选定本地文件，可指定租户。
    子功能：返回读到的位置、计数和失败原因。不适用条件：不交付单条审计或自动修复。"""
    return _scan(pathlib.Path(audit_path), expected_tenant)[0]


class PayloadFreeAuditLog:
    """只追加操作元数据及摘要。"""

    def __init__(self, audit_path: pathlib.Path):
        """功能名：绑定审计文件。适用条件：已选定路径。子功能：保存路径。不适用条件：不在构造时读写。"""
        self.path = pathlib.Path(audit_path)

    def append(self, *, writer_id: str, ts: int, tenant: str, principal: str, op: str, node_id: str,
               revision: int, payload_sha: str, transaction_id: str, durable: bool, fault_hook=None) -> dict:
        """功能名：追加审计或返回原回执。适用条件：上层已串行化写入并提供事务号。
        子功能：验证历史和新条目字段，二者均通过才交付回执。
        不适用条件：重复交易仍须核对格式，写入失败不保证撤销部分内容。"""
        fields = dict(writer_id=_name(writer_id), ts=ts, tenant=tenant, principal=principal, op=op,
                      node_id=node_id, revision=revision, payload_sha=payload_sha, transaction_id=transaction_id)
        info, existing = _scan(self.path, None, fields)
        if info["state"] not in ("ok", "missing"):
            raise ValueError("AUDIT_CORRUPTED:" + info["state"])
        entry = dict(fields, seq=info["last_seq"] + 1, prev_sha=info["last_sha"])
        entry["entry_sha"] = _entry_sha(entry)
        if not _valid_audit_types(entry):
            raise ValueError("INVALID_AUDIT_ENTRY")
        if existing is not None:
            return existing
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
        append_line_durable(self.path, line, durable=durable, fault_hook=fault_hook)
        if fault_hook is not None:
            fault_hook("audit:after_append", self.path)
        return entry
