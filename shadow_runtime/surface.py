"""Request builders shared by the command line and the MCP adapter.

Keeping these in one place means the two entry points cannot drift apart in the
shape of the requests they send into the runtime, nor in how they report a
preview that had to be cut short.
"""
import datetime
import json
import re

from shadow_runtime.store import ShadowMarkdownStore

FAR = "2030-01-01T00:00:00Z"
MAX_CONTENT_LENGTH = 65536
CODE_PATTERN = re.compile(r"[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*")


def condition_space():
    return {"carrier": {"state": "declared", "text": "md"},
            "method": {"state": "declared", "text": "exact"},
            "existence": {"state": "declared", "text": "present"},
            "attributes": []}


def context(principal, tenant, clearance):
    return {"tenant": tenant, "principal": principal, "clearance": clearance,
            "auth_epoch": 1, "policy_generation": 1, "expires_at": 4000000000}


def interval(start, end):
    return {"start": {"state": "instant", "value": start}, "end": {"state": "instant", "value": end}}


def parse_instant(text):
    if text is None:
        text = ""
    if type(text) is not str:
        raise ValueError("INVALID_INSTANT")
    value = text.strip()
    if not value:
        value = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        moment = datetime.datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        return value, int(moment.timestamp())
    except (ValueError, OverflowError) as exc:
        raise ValueError("INVALID_INSTANT") from exc


def write_request(token, content, at, readers, sensitivity, source_id="adapter"):
    if len(content) > MAX_CONTENT_LENGTH or len(content.encode("utf-8")) > REQUEST_BYTE_LIMIT:
        # Two independent ceilings; whichever is hit first is the one reported.
        raise ValueError("CONTENT_TOO_LONG")
    return {"kind": "Write.create", "caller_token": token, "content": content,
            "declared_sensitivity": sensitivity, "reader_ceiling": sorted(set(readers)),
            "source_edges": [], "condition_space": condition_space(),
            "bitemporal": {"observed": interval(at, FAR), "effective": interval(at, FAR)},
            "source_attribution": {"source_kind": "human", "source_id": source_id},
            "durability_request": "process"}


def read_request(query, at, limit, include_provenance=False):
    return {"kind": "Read.search", "query": query, "limit": limit,
            "include_provenance": include_provenance, "condition_query": condition_space(),
            "time_axis": "effective", "time_point": at}


def get_request(node_id, at):
    return {"kind": "Read.get", "node_id": node_id, "include_provenance": False,
            "condition_query": condition_space(), "time_axis": "effective", "time_point": at}


def open_store(root):
    return ShadowMarkdownStore(root, synthetic=True)


def store_status(root, tenant):
    """Count only this tenant's revisions; the audit log is store-wide and says so."""
    import json
    import pathlib
    root = pathlib.Path(root)
    revisions = 0
    foreign = 0
    for meta in sorted((root / "nodes").glob("*/rev_*.meta.json")) if (root / "nodes").exists() else []:
        try:
            meta_tenant = json.loads(meta.read_text(encoding="utf-8")).get("tenant")
        except (OSError, ValueError):
            meta_tenant = None
        if meta_tenant == tenant:
            revisions += 1
        else:
            foreign += 1
    audit = root / "audit" / "audit.jsonl"
    rows = 0
    if audit.exists():
        rows = sum(1 for line in audit.read_text(encoding="utf-8").splitlines() if line.strip())
    return {"root": str(root), "exists": root.exists(), "node_revisions": revisions,
            "other_tenant_revisions": foreign, "audit_rows": rows,
            "audit_scope": "store-wide", "manifest": (root / "manifest.json").exists(), "tenant": tenant}


KNOWN_CODES = frozenset({
    "INVALID_ARGUMENT", "INVALID_INSTANT", "CONTENT_TOO_LONG", "NOT_FOUND_OR_DENIED",
    "TOKEN_PAYLOAD_CONFLICT", "POLICY_UNSUPPORTED", "POWER_UNSUPPORTED",
    "RECOVERY_UNCERTAIN", "POLICY_CHANGED", "AUTH_REQUIRED", "INTEGRITY_FAILURE",
    "READ_SEARCH_REQUIRED", "VALIDATED_CURSOR_OFFSET_REQUIRED", "LOCK_BUSY",
    "LOCK_UNAVAILABLE", "STORE_NOT_INITIALISED",
})
# The framework raises "CODE: detail"; only the code travels back to the caller.
REQUEST_BYTE_LIMIT = 131072  # framework/api.py refuses canonical requests above this
SAFE_DETAIL = re.compile(r"[a-z0-9/ ._-]{1,40}")


def failure(exc):
    """Take the code before the colon, keep it only when it is a known code."""
    message = str(exc)
    code, separator, detail = message.partition(":")
    code = code.strip()
    if code not in KNOWN_CODES:
        return {"error_code": "INTEGRITY_FAILURE"}
    payload = {"error_code": code}
    if code == "CONTENT_TOO_LONG":
        payload.update({"limit_chars": MAX_CONTENT_LENGTH, "limit_bytes": REQUEST_BYTE_LIMIT})
        return payload
    if code == "INVALID_ARGUMENT" and separator and detail.strip() == "request bytes":
        # The framework limit is bytes on the canonical request, not characters.
        return {"error_code": "CONTENT_TOO_LONG",
                "limit_chars": MAX_CONTENT_LENGTH, "limit_bytes": REQUEST_BYTE_LIMIT}
    if separator and SAFE_DETAIL.fullmatch(detail.strip()):
        payload["detail"] = detail.strip()   # e.g. variant / integer range / string length
    return payload


def refusal(result):
    payload = {"outcome": result.get("outcome"), "error_code": result.get("error_code"),
               "next_action": result.get("next_action")}
    if payload["error_code"] == "CONTENT_TOO_LONG":
        payload["limit"] = MAX_CONTENT_LENGTH
    return payload


def body_preview(body, limit):
    """Return a preview together with the numbers needed to notice it was cut."""
    text = body or ""
    length = len(text)
    return {"body": text[:limit], "body_length": length,
            "truncated": length > limit, "limit": limit}


def json_line(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("\u2028", " ").replace("\u2029", " ")
