"""Request builders shared by the command line and the MCP adapter.

Keeping these in one place means the two entry points cannot drift apart in the
shape of the requests they send, nor in how they report a preview that had to be
cut short, nor in which error codes a caller is allowed to see.
"""
import datetime
import os
import hashlib
import json
import pathlib
import tomllib

from framework.spec import parse
from shadow_runtime.durability import ExclusiveFileLock, LockBusyError, atomic_write_text, check_local_file
from shadow_runtime.store import (ShadowMarkdownStore, _sha_obj, chain_verdict, index_state as store_index_state,
                                   manifest_from_bytes, node_directory, validate_meta_record,
                                   validated_manifest)

FAR = "2030-01-01T00:00:00Z"
EARLIEST = "1970-01-01T00:00:00Z"
FAR_SECONDS = 1893456000   # 2030-01-01T00:00:00Z; the store's far edge
MAX_CONTENT_LENGTH = 65536
REQUEST_BYTE_LIMIT = 131072   # framework/api.py refuses canonical requests above this
STORE_MARKER = "store.json"


def product_version():
    """Report this checkout's product version, independent of installed wheels."""
    metadata = pathlib.Path(__file__).resolve().parents[1] / "pyproject.toml"
    with metadata.open("rb") as stream:
        return tomllib.load(stream)["project"]["version"]


# Only these framework detail words may travel with a code; data-shaped text never does.
SAFE_DETAILS = frozenset({
    "JSON complexity", "JSON domain", "variant", "type", "constant", "enumeration",
    "unknown/missing field", "array length", "duplicate item", "string length",
    "string format", "integer range", "encoding/depth",
    "reader_ceiling must include the writing principal",
    "words mode requires the word-search extra",
    "words mode requires Han or ASCII terms",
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


READ_TIME_SCOPE = ("Filter the current revision by effective time (UTC). "
                   "An empty result does not prove historical absence.")
WRITE_TIME_SCOPE = ("UTC instant, e.g. 2026-12-07T10:00:00Z. Omit for now on first write or "
                    "to reuse the original time on a committed retry. Changing it conflicts.")


def at_was_explicit(text):
    """Whether the caller named an instant, as opposed to letting the server pick now."""
    return type(text) is str and bool(text.strip())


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
        stamp = int(moment.timestamp())
    except (ValueError, OverflowError) as exc:
        raise ValueError("INVALID_INSTANT") from exc
    if not 0 <= stamp <= FAR_SECONDS:
        # Outside the store's time domain. Say so here: letting the interval check
        # see a reversed range used to surface as an integrity failure.
        raise ValueError("INVALID_INSTANT")
    return value, stamp


def write_request(token, content, at, readers, sensitivity, source_id=None, principal=None):
    # CLI and MCP supply the same writer identity. Direct callers can name a
    # separate origin. Never treat a literal source called "mcp" as a wildcard.
    if source_id is None:
        source_id = principal if principal is not None else "adapter"
    if len(content) > MAX_CONTENT_LENGTH or len(content.encode("utf-8")) > REQUEST_BYTE_LIMIT:
        # Two ceilings; whichever is hit first is the one reported.
        raise ValueError("CONTENT_TOO_LONG")
    if principal is not None and principal not in set(readers):
        # A writer outside its own reader ceiling is a policy mistake in the call,
        # not an authentication problem; say which one it is.
        raise ValueError("INVALID_ARGUMENT: reader_ceiling must include the writing principal")
    return {"kind": "Write.create", "caller_token": token, "content": content,
            "declared_sensitivity": sensitivity, "reader_ceiling": sorted(set(readers)),
            "source_edges": [], "condition_space": condition_space(),
            "bitemporal": {"observed": interval(at, FAR), "effective": interval(at, FAR)},
            "source_attribution": {"source_kind": "human", "source_id": source_id},
            "durability_request": "process"}


def read_request(query, at, limit, include_provenance=False, cursor=None):
    request = {"kind": "Read.search", "query": query, "limit": limit,
               "include_provenance": include_provenance, "condition_query": condition_space(),
               "time_axis": "effective", "time_point": at}
    if cursor is not None:
        request["cursor"] = cursor
    return request


def get_request(node_id, at):
    return {"kind": "Read.get", "node_id": node_id, "include_provenance": False,
            "condition_query": condition_space(), "time_axis": "effective", "time_point": at}


MATCH_HELP = ("legacy (default) uses broad lexical recall. words requires the word-search extra "
              "and matches all Han and ASCII query terms as whole words in the body.")


def open_store(root, *, hosted_search=False, match_mode="legacy"):
    if match_mode not in ("legacy", "words"):
        raise ValueError("INVALID_ARGUMENT: enumeration")
    matcher = None
    if match_mode == "words":
        from shadow_runtime.word_boundary import word_filter
        matcher = word_filter
    return ShadowMarkdownStore(root, synthetic=True, hosted_search=hosted_search, word_filter=matcher)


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


def _marker_target(root):
    path = pathlib.Path(root) / STORE_MARKER
    try:
        check_local_file(path)
    except OSError:
        raise ValueError("INTEGRITY_FAILURE") from None
    return path


def write_marker(root, tenant):
    path = _marker_target(root)
    text = json.dumps({"format": 1, "tenant": tenant}, sort_keys=True) + "\n"
    atomic_write_text(path, text, durable=False)


def refresh_marker(root, tenant):
    """init may adopt an older store; a different tenant is reported, never silently adopted."""
    path = _marker_target(root)
    if not marker_present(root):
        write_marker(root, tenant)
        return {"written": True, "tenant": tenant, "tenant_conflict": False}
    record = json.loads(path.read_text(encoding="utf-8"))
    stored = record.get("tenant")
    conflict = stored != tenant
    if conflict:
        write_marker(root, tenant)   # explicit: the caller asked for this tenant
    return {"written": True, "tenant": tenant, "tenant_conflict": conflict,
            "previous_tenant": stored if conflict else tenant}


def legacy_store(root):
    """An older store has no marker but carries a manifest the loader itself would accept."""
    return validated_manifest(root) is not None


def marker_symlinked(root):
    """A marker that is a symlink is neither trusted nor silently ignored."""
    try:
        return (pathlib.Path(root) / STORE_MARKER).is_symlink()
    except OSError:
        return False


def store_ready(root):
    if any(os.path.lexists(pathlib.Path(root) / name) for name in ("journal.json", "journal.lock")):
        return False
    if marker_symlinked(root):
        return False
    return marker_present(root) or legacy_store(root)


def _scan_nodes(root_path):
    """One explicit enumeration of nodes/*; None means the walk did not finish.

    Opening the directory and consuming it are separate steps: an ENOENT that
    arrives after entries were already seen is a failed walk, not an empty one.
    A link whose target is gone is "cannot tell", never "nothing there".
    """
    nodes = pathlib.Path(root_path) / "nodes"
    try:
        handle = os.scandir(str(nodes))
    except FileNotFoundError:
        if nodes.is_symlink():
            return None, "BrokenLinkError"
        return [], None
    except OSError as exc:
        return None, type(exc).__name__
    found = []
    try:
        for entry in handle:
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                names = os.listdir(entry.path)
            except OSError as exc:
                return None, type(exc).__name__
            found.append({"name": entry.name, "path": entry.path,
                          "metas": [n for n in names if n.startswith("rev_") and n.endswith(".meta.json")],
                          "bodies": [n for n in names if n.startswith("rev_") and n.endswith(".md")]})
    except OSError as exc:
        # Entries already yielded are discarded: a partial walk cannot be a count.
        return None, type(exc).__name__
    finally:
        handle.close()
    return found, None


def _meta_digest_ok(record):
    """The loader refuses a record whose meta_sha does not match; status must agree."""
    if not isinstance(record.get("meta_sha"), str):
        return False
    body = {k: v for k, v in record.items() if k != "meta_sha"}
    try:
        return _sha_obj(body) == record["meta_sha"]
    except (TypeError, ValueError, RecursionError):
        return False


def _declares_tenant(item, tenant):
    """Only a directory whose metadata names this tenant can contribute to this-tenant counts."""
    declared = False
    for meta_name in item["metas"]:
        try:
            record = json.loads((pathlib.Path(item["path"]) / meta_name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and record.get("tenant") == tenant:
            declared = True
            break
    return declared


def _index_state(root_path, manifest_body):
    """missing / invalid / present, using the same validation the read path uses."""
    return store_index_state(root_path, manifest_body, False)


def _read_manifest(root_path):
    """One read decides both presence and validity: (state, body)."""
    path = pathlib.Path(root_path) / "manifest.json"
    try:
        raw_bytes = path.read_bytes()
    except FileNotFoundError:
        if path.is_symlink():
            return "broken_link", None
        return "absent", None
    except PermissionError:
        return "unreadable", None
    except OSError:
        return "unknown", None
    body = manifest_from_bytes(raw_bytes)
    if body is None:
        return "invalid", None
    return "present", body


def _exists_quietly(path):
    """A stat that may itself fail: an unreadable directory must not raise here."""
    try:
        return path.exists()
    except OSError:
        return False


def _policy_metadata_intact(record):
    """A record without usable reader metadata cannot enforce its own policy.
    """
    readers = record.get("creating_readers", record.get("creation_readers"))
    current = record.get("current_readers")
    sensitivity = record.get("declared_sensitivity")
    for value in (readers, current):
        if not isinstance(value, list) or not value:
            return False
        if any(not isinstance(item, str) or not item for item in value):
            return False
    if not isinstance(sensitivity, int) or isinstance(sensitivity, bool) or not 0 <= sensitivity <= 3:
        return False
    return True


def _integrity_state(root_path, manifest, manifest_state, scan_error, on_disk, verified, expected_revisions, expected_nodes, broken_revisions, index_state=None):
    """Pick one of empty, healthy, corrupt, indeterminate, plus a short reason."""
    if scan_error is not None:
        return "indeterminate", "scan_error:" + scan_error
    if marker_symlinked(root_path):
        return "indeterminate", "marker_is_symlink"
    marker = marker_present(root_path)
    if index_state in ("missing", "invalid"):
        # Reads go through the index; without it the store cannot answer a query.
        return "indeterminate", "index_unavailable"
    if manifest is None:
        if manifest_state == "unknown":
            # We could not even ask whether the manifest is there.
            return "indeterminate", "manifest_state_unknown"
        if manifest_state == "broken_link":
            return "indeterminate", "manifest_broken_link"
        if manifest_state == "unreadable":
            # It exists but our view of it is blocked: that is not corruption evidence.
            return "indeterminate", "manifest_unreadable"
        if manifest_state == "invalid":
            # The manifest exists and does not validate: never call that empty.
            if on_disk is not None and on_disk > 0:
                return "corrupt", "manifest_invalid_with_data"
            return "corrupt", "manifest_invalid"
        if on_disk is not None and on_disk > 0:
            return "corrupt", "manifest_missing_with_data"
        if not marker:
            return "indeterminate", "no_store_marker"
        return "empty", "initialised_without_records"
    if broken_revisions:
        return "corrupt", "broken_revisions"
    if expected_nodes == 0:
        return "empty", "valid_empty_manifest"
    if verified != expected_revisions:
        return "corrupt", "revision_count_mismatch"
    return "healthy", "verified"

def store_status(root, tenant):
    """Report the store state as a machine-readable four-state verdict.

    The scan runs under the store's write lock: a status built from several reads
    taken at different moments could otherwise report "empty" while a revision was
    published in between. When the lock is busy we say so instead of guessing.
    """
    root_path = pathlib.Path(root)
    if marker_symlinked(root_path):
        return _status_without_view(root_path, "marker_is_symlink", tenant)
    if not store_ready(root_path):
        # Neither a marker nor a manifest: report without touching the disk at all.
        return _status_without_view(root_path, "no_store_marker", tenant)
    lock_path = root_path / "locks" / "write.lock"
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        holder = ExclusiveFileLock(lock_path, timeout_s=2.0)
        holder.__enter__()
    except LockBusyError:
        return _status_without_view(root_path, "lock_busy_view")
    except OSError as exc:
        return _status_without_view(root_path, "scan_error:" + type(exc).__name__)
    try:
        return _status_scan(root_path, tenant)
    finally:
        holder.__exit__(None, None, None)


def _intent_set_map(intent_paths):
    """Same per-file shape the store bookmarks: size, mtime, ctime."""
    items = {}
    for path in sorted(intent_paths):
        try:
            stat = path.stat()
        except OSError:
            items[path.name] = None
            continue
        items[path.name] = [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
    return items


def _pending_transaction_count(root_path):
    """Return (unresolved marker count, intents that do not parse at all).

    A marker whose intent we cannot read still says a transaction was in flight;
    skipping it would report "nothing pending" on the word of the very file we could
    not read. An intent with no marker that does not parse is not counted as pending
    (nothing will roll it back), but it is reported separately: it must not let the
    store call itself healthy either.
    """
    root = pathlib.Path(root_path)
    marker_dir = root / "intents" / "pending"
    pending = 0
    marked = set()
    for marker in sorted(marker_dir.glob("*.json")):
        if marker.name == "watermark.json":
            continue
        marked.add(marker.stem)
        intent_path = root / "intents" / (marker.stem + ".json")
        try:
            obj = json.loads(intent_path.read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            pending += 1
            continue
        if isinstance(obj, dict) and obj.get("state") not in ("complete", "aborted"):
            pending += 1
    # Scanning every intent costs 210 ms at 800 records (74 MB), and status is a
    # snapshot people poll. The write path already parses the same set while it
    # indexes unfinished transactions, so it records the count; status reuses that
    # when the intent set has not changed behind the store's back, and only pays the
    # scan when it has.
    intent_paths = sorted((root / "intents").glob("*.json"))
    try:
        recorded = json.loads((root / "index" / "pending_scan.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        recorded = None
    if isinstance(recorded, dict):
        unreadable = recorded.get("unreadable")
        scanned = recorded.get("intent_set")
        if recorded.get("checked_paths") is True and isinstance(unreadable, list) and isinstance(scanned, dict):
            if scanned == _intent_set_map(intent_paths):
                return pending, len(unreadable)
    unreadable = 0
    for intent_path in intent_paths:
        if intent_path.stem in marked:
            continue
        try:
            obj = parse(intent_path.read_text(encoding="utf-8"))
            if isinstance(obj, dict) and obj.get("state") == "prepared":
                pending += 1
        except (OSError, ValueError, RecursionError):
            unreadable += 1
    return pending, unreadable


def _status_without_view(root_path, detail, tenant=None):
    """No consistent view was obtained; every count stays unknown rather than zero."""
    return {"root": str(root_path), "tenant": tenant, "counts_scope": "this-tenant",
            "marker": marker_present(root_path), "manifest_valid": None,
            "node_revisions": None, "expected_nodes": None, "expected_revisions": None,
            "broken_count": None, "broken_node_ids": [], "orphan_revisions": None,
            "store_wide": {"scope": "all-tenants", "unreadable_revisions": None, "manifest": None},
            "index_state": None,
            "audit_state": None, "audit_entries": None, "pending_transactions": None,
            "unreadable_intents": None, "audit_ledger_unreadable": None,
            "integrity_state": "indeterminate", "integrity_detail": detail, "status_schema": 7}


def _status_scan(root_path, tenant):
    """Build the four-state verdict from one consistent view of the store."""
    root_path = pathlib.Path(root_path)
    verified = 0
    expected_revisions = 0
    expected_nodes = 0
    broken_revisions = 0
    broken_nodes = []
    shared_unreadable = 0
    known = set()
    unattributed = 0
    scan_error = None
    manifest_state, manifest = _read_manifest(root_path)
    if manifest is None and not marker_present(root_path):
        return _status_without_view(root_path, "no_store_marker", tenant)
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
                except FileNotFoundError:
                    # Confirmed missing is corruption, not an unreadable view.
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                except (OSError, ValueError) as exc:
                    if _exists_quietly(meta):
                        shared_unreadable += 1
                    if isinstance(exc, OSError):
                        scan_error = scan_error or type(exc).__name__
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                if (not isinstance(record, dict) or record.get("node_id") != node_id
                        or record.get("revision") != revision or record.get("tenant") != tenant):
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                if not _policy_metadata_intact(record):
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                if validate_meta_record(dict(record)) is None:
                    # The record's own digest is what the loader checks first; a status
                    # that skipped it would call a store healthy that cannot be read.
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                try:
                    digest = hashlib.sha256(body.read_bytes()).hexdigest()
                except FileNotFoundError:
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                except OSError as exc:
                    scan_error = scan_error or type(exc).__name__
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                recorded = record.get("content_sha")
                if not isinstance(recorded, str) or digest != recorded:
                    broken_revisions += 1
                    broken_nodes.append(node_id)
                    continue
                verified += 1
    entries = None
    if scan_error is None:
        entries, enum_error = _scan_nodes(root_path)
        if enum_error is not None:
            scan_error = scan_error or enum_error
    on_disk = None if entries is None else sum(len(item["bodies"]) for item in entries)
    orphans = None
    if manifest is not None and entries is not None:
        known_dirs = set()
        for node_id in known:
            known_dirs.add(node_directory(root_path, node_id).name)
        orphans = 0
        unattributed = 0
        for item in entries:
            unclaimed = item["name"] not in known_dirs
            if unclaimed:
                if _declares_tenant(item, tenant):
                    # Only bodies this tenant owns may be counted on a this-tenant field,
                    # and each orphan directory contributes exactly once.
                    orphans += len(item["bodies"])
                else:
                    unattributed += len(item["bodies"])
                continue
            for meta_name in item["metas"]:
                try:
                    record = json.loads((pathlib.Path(item["path"]) / meta_name).read_text(encoding="utf-8"))
                except (OSError, ValueError) as exc:
                    shared_unreadable += 1
                    if isinstance(exc, OSError):
                        scan_error = scan_error or type(exc).__name__
                    continue
                if (isinstance(record, dict) and record.get("tenant") == tenant
                        and record.get("node_id") not in known):
                    orphans += 1
    if scan_error is not None:
        # A partly enumerated store cannot claim a count; say unknown, not zero.
        orphans = None
        on_disk = None
    index_state = _index_state(root_path, manifest) if manifest is not None else None
    state, detail = _integrity_state(root_path, manifest, manifest_state, scan_error, on_disk,
                                     verified, expected_revisions, expected_nodes, broken_revisions,
                                     index_state)
    # The audit chain is the record of what happened, so status must not stay silent when
    # it is shorter than the transactions it is supposed to describe.
    audit_state, audit_info = chain_verdict(root_path, tenant)
    if audit_state == "missing" and manifest and manifest["nodes"] and state == "healthy":
        state, detail = "indeterminate", "audit_chain_missing"
    if audit_state == "failed" and state in ("healthy", "empty"):
        if audit_info.get("reason") in ("ledger_unreadable", "unreadable_audit"):
            # We could not read the ledger, so we cannot claim the store is damaged
            # either; indeterminate is the honest answer for both directions.
            state, detail = "indeterminate", "audit_ledger_unreadable"
        elif audit_info["state"] in ("degraded", "integrity_failure"):
            state, detail = "corrupt", "audit_chain_invalid"
        else:
            state, detail = "corrupt", "audit_chain_reset"
    # A transaction that never finished leaves the manifest and the revision metadata
    # disagreeing until the next real operation rolls it back. Status must not call
    # that healthy: the graph a reader would build is rejected.
    pending, unreadable_intents = _pending_transaction_count(root_path)
    if pending and state in ("healthy", "empty"):
        state, detail = "indeterminate", "recovery_pending"
    elif unreadable_intents and state in ("healthy", "empty"):
        # Nothing will roll this transaction back, so "recovery pending" would be the
        # wrong advice; calling the store healthy would be worse than either.
        state, detail = "indeterminate", "intent_ledger_unreadable"
    payload = {"root": str(root_path), "status_schema": 7,
            "pending_transactions": pending,
            "unreadable_intents": unreadable_intents,
            "audit_ledger_unreadable": audit_info.get("unreadable_tokens", 0),
            "integrity_state": state, "integrity_detail": detail,
            "marker": marker_present(root_path), "manifest_valid": manifest is not None,
            "tenant": tenant, "node_revisions": verified,
            "counts_scope": "this-tenant",
            "expected_nodes": expected_nodes if manifest is not None else None,
            "expected_revisions": expected_revisions if manifest is not None else None,
            "broken_count": broken_revisions,
            "broken_node_ids": sorted(set(broken_nodes))[:10],
            "orphan_revisions": orphans,
            "index_state": index_state,
            "audit_state": audit_state,
            "audit_entries": audit_info["count"],
            "store_wide": {"scope": "all-tenants",
                           "unreadable_revisions": shared_unreadable,
                           "orphan_unattributed": unattributed,
                           "manifest": (root_path / "manifest.json").is_file()}}
    if index_state in ("missing", "invalid"):
        # The index is derived, not truth: say how to rebuild it instead of leaving
        # the operator to remember that refresh-index is the way out.
        payload["next_action"] = "refresh_snapshot"
    return payload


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
    if code == "INVALID_ARGUMENT" and detail.strip() == "variant":
        # "variant" is the framework's word for a shape mismatch; it tells the
        # caller nothing actionable, so name the contract instead.
        payload["detail"] = "argument rejected by the request contract"
    elif separator and detail.strip() in SAFE_DETAILS:
        payload["detail"] = detail.strip()
    elif code == "INVALID_ARGUMENT" and separator and detail.strip():
        # Framework wording such as "variant" tells the caller nothing; say what
        # the caller can act on instead.
        payload["detail"] = "argument rejected by the request contract"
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
