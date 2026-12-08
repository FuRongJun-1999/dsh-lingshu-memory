"""Request builders shared by the command line and the MCP adapter.

Keeping these in one place means the two entry points cannot drift apart in the
shape of the requests they send, nor in how they report a preview that had to be
cut short, nor in which error codes a caller is allowed to see.
"""
import datetime
import hashlib
import json
import pathlib
import re

from shadow_runtime.store import ShadowMarkdownStore, validated_manifest, node_directory

FAR = "2030-01-01T00:00:00Z"
MAX_CONTENT_LENGTH = 65536
REQUEST_BYTE_LIMIT = 131072   # framework/api.py refuses canonical requests above this
STORE_MARKER = "store.json"

# Only these framework detail words may travel with a code; data-shaped text never does.
SAFE_DETAILS = frozenset({
    "JSON complexity", "JSON domain", "variant", "type", "constant", "enumeration",
    "unknown/missing field", "array length", "duplicate item", "string length",
    "string format", "integer range", "encoding/depth",
})

KNOWN_CODES = frozenset({
    "INVALID_ARGUMENT", "INVALID_INSTANT", "CONTENT_TOO_LONG", "NOT_FOUND_OR_DENIED",
    "TOKEN_PAYLOAD_CONFLICT", "POLICY_UNSUPPORTED", "POWER_UNSUPPORTED",
    "RECOVERY_UNCERTAIN", "POLICY_CHANGED", "AUTH_REQUIRED", "INTEGRITY_FAILURE",
    "READ_SEARCH_REQUIRED", "VALIDATED_CURSOR_OFFSET_REQUIRED", "LOCK_BUSY",
    "LOCK_UNAVAILABLE", "STORE_NOT_INITIALISED", "CONTENT_NOT_ENCODABLE",
})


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
        # Two ceilings; whichever is hit first is the one reported.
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


def marker_present(root):
    """Valid only when the marker is a regular file carrying a well-formed record."""
    path = pathlib.Path(root) / STORE_MARKER
    if path.is_symlink() or not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(record, dict) and record.get("format") == 1 and isinstance(record.get("tenant"), str)


def write_marker(root, tenant):
    path = pathlib.Path(root) / STORE_MARKER
    path.write_text(json.dumps({"format": 1, "tenant": tenant}, sort_keys=True) + "\n",
                    encoding="utf-8", newline="\n")


def refresh_marker(root, tenant):
    """init may adopt an older store; a different tenant is reported, never silently adopted."""
    if not marker_present(root):
        write_marker(root, tenant)
        return {"written": True, "tenant": tenant, "tenant_conflict": False}
    record = json.loads((pathlib.Path(root) / STORE_MARKER).read_text(encoding="utf-8"))
    stored = record.get("tenant")
    conflict = stored != tenant
    if conflict:
        write_marker(root, tenant)   # explicit: the caller asked for this tenant
    return {"written": True, "tenant": tenant, "tenant_conflict": conflict,
            "previous_tenant": stored if conflict else tenant}


def legacy_store(root):
    """An older store has no marker but carries a manifest the loader itself would accept."""
    return validated_manifest(root) is not None


def store_ready(root):
    return marker_present(root) or legacy_store(root)


def store_status(root, tenant):
    """Judge health from the manifest first, so a missing revision cannot look healthy.

    Both counts are revision counts: expected_revisions is the sum of the claimed
    active revisions, node_revisions is how many of those revision files verify, and
    broken_count is how many do not. A node with three revisions reports 3 / 3.
    """
    root_path = pathlib.Path(root)
    verified = 0
    expected_revisions = 0
    expected_nodes = 0
    broken_revisions = 0
    broken_nodes = []
    shared_unreadable = 0
    known = set()
    manifest = validated_manifest(root_path)
    if manifest is not None:
        for node_id, entry in sorted(manifest["nodes"].items()):
            if not isinstance(entry, dict) or entry.get("tenant") != tenant:
                continue
            expected_nodes += 1
            known.add(node_id)
            active = entry.get("active_revision")
            if not isinstance(active, int) or active < 1:
                broken_revisions += 1
                broken_nodes.append(node_id)
                continue
            expected_revisions += active
            directory = node_directory(root_path, node_id)
            for revision in range(1, active + 1):
                meta = directory / ("rev_%06d.meta.json" % revision)
                body = directory / ("rev_%06d.md" % revision)
                try:
                    record = json.loads(meta.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    if meta.exists():
                        shared_unreadable += 1
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                if (not isinstance(record, dict) or record.get("node_id") != node_id
                        or record.get("revision") != revision or record.get("tenant") != tenant):
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                try:
                    digest = hashlib.sha256(body.read_bytes()).hexdigest()
                except OSError:
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                recorded = record.get("content_sha")
                if not isinstance(recorded, str) or digest != recorded:
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                verified += 1
    orphans = None
    if manifest is not None and (root_path / "nodes").exists():
        orphans = 0
        for meta in sorted((root_path / "nodes").glob("*/rev_*.meta.json")):
            try:
                record = json.loads(meta.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                shared_unreadable += 1
                continue
            if (isinstance(record, dict) and record.get("tenant") == tenant
                    and record.get("node_id") not in known):
                orphans += 1
    return {"root": str(root_path), "status_schema": 2,
            "marker": marker_present(root_path), "manifest_valid": manifest is not None,
            "tenant": tenant, "node_revisions": verified,
            "counts_scope": "this-tenant",
            "expected_nodes": expected_nodes if manifest is not None else None,
            "expected_revisions": expected_revisions if manifest is not None else None,
            "broken_count": broken_revisions,
            "broken_node_ids": sorted(set(broken_nodes))[:10],
            "orphan_revisions": orphans,
            "store_wide": {"scope": "all-tenants",
                           "unreadable_revisions": shared_unreadable,
                           "manifest": (root_path / "manifest.json").is_file()}}

def failure(exc):
    """Take the code before the colon; keep it only when it is a known code."""
    message = str(exc)
    code, separator, detail = message.partition(":")
    code = code.strip()
    if code not in KNOWN_CODES:
        return {"error_code": "INTEGRITY_FAILURE"}
    if code == "INVALID_ARGUMENT" and separator and detail.strip() == "request bytes":
        # The framework limit is bytes on the canonical request, not characters.
        return {"error_code": "CONTENT_TOO_LONG", "limit_bytes": REQUEST_BYTE_LIMIT,
                "limit_scope": "canonical-request"}
    payload = {"error_code": code}
    if code == "STORE_NOT_INITIALISED":
        payload["next_action"] = "run scripts/lingshu_cli.py init --root <root> on this store"
        return payload
    if code == "CONTENT_TOO_LONG":
        payload.update({"limit_chars": MAX_CONTENT_LENGTH, "limit_bytes": REQUEST_BYTE_LIMIT,
                        "limit_scope": "content"})
        return payload
    if separator and detail.strip() in SAFE_DETAILS:
        payload["detail"] = detail.strip()
    return payload


def refusal(result):
    payload = {"outcome": result.get("outcome"), "error_code": result.get("error_code"),
               "next_action": result.get("next_action")}
    if payload["error_code"] == "CONTENT_TOO_LONG":
        payload.update({"limit": MAX_CONTENT_LENGTH, "limit_chars": MAX_CONTENT_LENGTH,
                        "limit_bytes": REQUEST_BYTE_LIMIT, "limit_scope": "content"})
    return payload


def body_preview(body, limit):
    """Return a preview together with the numbers needed to notice it was cut."""
    text = body or ""
    length = len(text)
    return {"body": text[:limit], "body_length": length,
            "truncated": length > limit, "limit": limit}


def json_line(payload):
    return json.dumps(payload, ensure_ascii=False, sort_keys=True).replace("\u2028", " ").replace("\u2029", " ")
