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
    if len(content) > MAX_CONTENT_LENGTH:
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
    import pathlib
    root = pathlib.Path(root)
    nodes = sorted((root / "nodes").glob("*/rev_*.md")) if (root / "nodes").exists() else []
    audit = root / "audit" / "audit.jsonl"
    rows = 0
    if audit.exists():
        rows = sum(1 for line in audit.read_text(encoding="utf-8").splitlines() if line.strip())
    return {"root": str(root), "exists": root.exists(), "node_revisions": len(nodes),
            "audit_rows": rows, "manifest": (root / "manifest.json").exists(), "tenant": tenant}


def failure(exc):
    """Keep a bare error code; never echo arbitrary exception text to a caller."""
    code = str(exc)
    if CODE_PATTERN.fullmatch(code) is None:
        code = "INTEGRITY_FAILURE"
    payload = {"error_code": code}
    if code == "CONTENT_TOO_LONG":
        payload["limit"] = MAX_CONTENT_LENGTH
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
