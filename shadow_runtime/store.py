"""Plain-text Markdown truth + JSON structured index/WAL/fencing shadow runtime (NO binary DB)."""
from __future__ import annotations
import copy
import hashlib
import json
import os
import pathlib
import re
import uuid
from datetime import datetime
from shadow_runtime.writer_status import WriterStatus, _name
from shadow_runtime.bucket_index import build_bucket_maps, candidate_ids, explicit_query_dates, local_day, _tenant_bucket_key
from framework.api import receipt_scope_allowed
from framework.govern import decide_govern
from framework.recovery_plan import decide_recovery
from framework.conditions import bitemporal_match, condition_match
from framework.contracts import build_untrusted_record, extract_condition_space, validate_full_response, validate_v2_request
from framework.migration import time_bundle
from framework.model import Edge, EpochDecisionCache, Model, Node, can_read_with_epoch_cache, request_fingerprint
from framework.responses import absence_basis
from framework.read_get import ReadSnapshot, read_get
from framework.security import binding_shape, context_shape, emit_allowed
from framework.spec import canonical, parse
from framework.verification import issue_proof, proof_applies
from framework.read_search import read_search
from framework.write_token import WriteDecision, decide_write
from framework.ranking import early_intent, bucket_query_terms, wordset
from shadow_runtime.audit import PayloadFreeAuditLog, inspect_audit
from shadow_runtime.durability import (ExclusiveFileLock, LockBusyError, atomic_write_text,
                                        check_directory, ensure_dir_durable, probe_platform_durability)


_EVIDENCE_WORDS = re.compile(r"[\u3400-\u9fff\uf900-\ufaff]+|[^\W_\u3400-\u9fff\uf900-\ufaff]+")
_STORE_DIRS = ("nodes", "tokens", "intents", "audit", "index", "locks", "verifications")


def _evidence_tokens(text):
    """Frozen md_cg.bm25.tokenize: Han unigrams plus adjacent bigrams."""
    for word in _EVIDENCE_WORDS.findall(text.lower()):
        if "\u3400" <= word[0] <= "\u9fff" or "\uf900" <= word[0] <= "\ufaff":
            yield from word
            yield from (word[index:index + 2] for index in range(len(word) - 1))
        else:
            yield word


def _allocation_order(key):
    # node-9 precedes node-10. Lexical ties would expose digit boundaries.
    return len(key), key


def _bucket_member_ids(bucket_maps):
    """Return node IDs indexed in at least one active day or attributed-session bucket."""
    return ({node_id for rows in bucket_maps.get("days", {}).values()
             for members in rows.values() for node_id in members}
            | {node_id for members in bucket_maps.get("sessions", {}).values()
               for node_id in members})


def _visible_day_evidence(bucket_maps, metadata, nodes, model, context, request, postings):
    """Score query terms only from readable nodes in the current condition/time scope."""
    if type(postings) is not dict:
        return {}
    condition = extract_condition_space(request["condition_query"])
    points = {request["time_axis"]: request["time_point"]}
    query_terms = set(bucket_query_terms(request["query"]))
    day_map = bucket_maps.get("days", {}).get(_tenant_bucket_key(context["tenant"]), {})
    evidence = {}
    for day, members in day_map.items():
        visible = set()
        for node_id in members:
            node = nodes.get(node_id)
            if node is None or not model.can_read(
                    node_id, nodes, tenant=context["tenant"],
                    principal=context["principal"], clearance=context["clearance"]):
                continue
            meta = metadata.get(node_id)
            if type(meta) is not dict:
                continue
            if condition_match(meta["condition_space"], condition) != "MATCH":
                continue
            if bitemporal_match(meta["bitemporal"], points) != "MATCH":
                continue
            visible.add(node_id)
        evidence[day] = sum(
            1 for term in query_terms
            if any(node_id in visible for node_id in postings.get(term, ())))
    return evidence


class InjectedCrash(BaseException):
    """Simulated SIGKILL / power cut at an explicit transaction boundary."""


class _AuditBlocked(Exception):
    """Ordinary content access cannot establish an intact audit chain."""


def audited_commit_stats(tokens_dir) -> tuple:
    """Return (count, unreadable) for the token ledger.

    The intent's receipt is written before the audit append, so it cannot say whether
    that append succeeded. The token ledger is the record that can: a committed token
    whose receipt says "ok" asserts that a row exists, and an append that failed is
    recorded as "failed" and is rightly absent from the log. Counting intents instead
    reported healthy stores as corrupt.

    Every file is parsed. A byte prefilter cannot stand in for the parse: JSON allows
    an escaped spelling of the same value ("committed"), and skipping the file then
    undercounts, which is the one direction this anchor must not fail in.

    A file we cannot parse is reported rather than skipped: an unreadable ledger entry
    may be the committed transaction whose row is missing, and RecursionError (deep
    nesting) is not a ValueError, so it used to escape the whole verdict.
    """
    import json as _json
    count = 0
    unreadable = 0
    # glob may silently skip a directory it cannot enumerate.
    try:
        paths = list(pathlib.Path(tokens_dir).iterdir())
    except FileNotFoundError:
        return 0, 0
    except OSError:
        return 0, 1
    for path in paths:
        if not path.name.endswith(".json"):
            continue
        try:
            obj = _json.loads(path.read_bytes().decode("utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            unreadable += 1
            continue
        if type(obj) is not dict or obj.get("commit_status") != "committed":
            continue
        receipt = obj.get("receipt")
        if type(receipt) is dict and receipt.get("audit_state") == "ok":
            count += 1
    return count, unreadable


def count_audited_commits(tokens_dir) -> int:
    """The count alone, for callers that do not need the unreadable tally."""
    return audited_commit_stats(tokens_dir)[0]


def chain_verdict(root, tenant) -> tuple:
    """Return (verdict, inspection) for the audit chain under root.

    The chain is anchored only by its own first row, so deleting the log lets the
    next append restart at seq 1 and nothing in the log remembers what is gone.
    The token ledger independently records which committed transactions
    assert a successful audit append.
    """
    root = pathlib.Path(root)
    info = inspect_audit(root / "audit" / "audit.jsonl", expected_tenant=tenant)
    state = info["state"]
    count, unreadable = audited_commit_stats(root / "tokens")
    info = dict(info, unreadable_tokens=unreadable)
    if state in ("ok", "missing") and count > info["count"]:
        # The shortfall is proven by rows we could read, so the chain really is shorter.
        # The unreadable tally travels with the verdict: an operator reconciling the log
        # needs both facts, and attributing this to the reset alone hides the other.
        return "failed", info
    if unreadable:
        # Cannot certify a chain against a ledger we could not read.
        return "failed", dict(info, reason="ledger_unreadable")
    if state not in ("ok", "missing"):
        return "failed", info
    return state, info


def _sha_obj(obj: object) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()
EXPECTED_MANIFEST_KEYS = {"schema_version", "node_seq", "content_generation", "policy_generation", "graph_epoch", "nodes", "manifest_sha"}


def node_directory(root, node_id):
    """The one directory that holds this node's revisions (same key the store writes)."""
    return pathlib.Path(root) / "nodes" / _node_dir_key(node_id)


def manifest_from_bytes(raw_bytes):
    """Validate one read of manifest.json. None means invalid, never "cannot tell"."""
    import json as _json
    try:
        raw = _json.loads(raw_bytes.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None
    if type(raw) is not dict or set(raw) != EXPECTED_MANIFEST_KEYS:
        return None
    body = {k: v for k, v in raw.items() if k != "manifest_sha"}
    try:
        digest = _sha_obj(body)
    except (ValueError, TypeError, RecursionError):
        return None
    if digest != raw["manifest_sha"]:
        return None
    if not isinstance(body.get("nodes"), dict):
        return None
    return body


def validate_meta_record(meta):
    """One record-level check shared by the loader and by status.

    Schema shape, digest, created_at/session_id types and the state vocabulary all
    come from here, so a status that says healthy cannot disagree with a read that
    refuses the same record.
    """
    if type(meta) is not dict or set(meta) not in (_META_FIELDS | {"meta_sha"},
                                                  (_META_FIELDS - {"created_at", "session_id"}) | {"meta_sha"}):
        return None
    body = {k: v for k, v in meta.items() if k != "meta_sha"}
    if type(meta["meta_sha"]) is not str or _sha_obj(body) != meta["meta_sha"]:
        return None
    meta.setdefault("created_at", None)
    meta.setdefault("session_id", None)
    if meta["created_at"] is not None and (type(meta["created_at"]) is not int or meta["created_at"] < 0):
        return None
    if meta["session_id"] is not None and (type(meta["session_id"]) is not str or not 1 <= len(meta["session_id"]) <= 128):
        return None
    if "state" in meta and type(meta["state"]) is not str:
        return None
    return meta


def validate_index(idx, manifest_body, evidence_with_content):
    """The index check the read path uses; status reuses it instead of its own half."""
    expected = {"schema_version", "evidence_with_content", "content_generation", "policy_generation",
                "manifest_sha", "inverted", "evidence_inverted", "index_sha"}
    if type(idx) is not dict or set(idx) != expected:
        return False
    if idx.get("schema_version") != 3 or idx.get("evidence_with_content") is not evidence_with_content:
        return False
    body = {k: v for k, v in idx.items() if k != "index_sha"}
    if _sha_obj(body) != idx["index_sha"]:
        return False
    if idx["manifest_sha"] != _sha_obj(manifest_body):
        return False
    if idx["content_generation"] != manifest_body["content_generation"] or idx["policy_generation"] != manifest_body["policy_generation"]:
        return False
    return True


CURSOR_FIELDS = ("tenant", "principal", "read_kind", "query_sha", "snapshot", "policy_generation")


def encode_cursor(binding, offset, expires_at):
    """Pack the page offset, its binding, and the expiry it was issued under.

    The token has to survive a process boundary: every CLI call is a new process,
    so a process-local cursor table made page two unreachable. The expiry travels
    inside the token because it belongs to the issuance, not to the page-two request:
    rebuilding it from the later request would silently extend the cursor forever.
    """
    body = {field: binding[field] for field in CURSOR_FIELDS if field in binding}
    body["offset"] = offset
    body["expires_at"] = expires_at
    return "cur-" + _sha_obj(body)[:32] + "." + str(expires_at) + "." + str(offset)


def decode_cursor(token, binding, now):
    """Return the page offset, or None when the token is expired or foreign."""
    if type(token) is not str or not token.startswith("cur-") or token.count(".") != 2:
        return None
    prefix, expiry_raw, offset_raw = token.split(".", 2)
    try:
        expires_at, offset = int(expiry_raw), int(offset_raw)
    except ValueError:
        return None
    if offset < 1 or offset > 9007199254740991 or expires_at < 0:
        return None
    if not isinstance(now, int) or not now < expires_at:
        return None
    return offset if encode_cursor(binding, offset, expires_at) == token else None


def index_state(root, manifest_body, evidence_with_content):
    """missing / invalid / present for status, derived from the same validation."""
    import json as _json
    import pathlib as _pathlib
    path = _pathlib.Path(root) / "index/inverted.json"
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return "missing"
    except (OSError, UnicodeDecodeError):
        # A file that is not valid UTF-8 is not a JSON index either; without this
        # the status scan raised instead of reporting `invalid`.
        return "invalid"
    try:
        idx = _json.loads(raw)
    except ValueError:
        return "invalid"
    return "present" if validate_index(idx, manifest_body, evidence_with_content) else "invalid"


def validated_manifest(root):
    """Return the manifest body when the file is a well-formed committed manifest.

    Shared by the loader and by the store guard so that the two cannot disagree
    about what counts as an initialised store.
    """
    import pathlib
    path = pathlib.Path(root) / "manifest.json"
    if not path.is_file():
        return None
    try:
        raw_bytes = path.read_bytes()
    except (OSError, ValueError):
        return None
    return manifest_from_bytes(raw_bytes)




def _sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


_META_FIELDS = frozenset({
    "node_id", "revision", "tenant", "content_sha", "declared_sensitivity",
    "creation_readers", "current_readers", "source_edges", "condition_space",
    "bitemporal", "source_attribution", "created_at", "session_id", "state",
})


def _seal_meta(value: dict) -> dict:
    body = {k: copy.deepcopy(v) for k, v in value.items() if k != "meta_sha"}
    # Explicit v1-to-v2 synthetic projection upgrade: old nodes remain unbucketed.
    body.setdefault("created_at", None)
    body.setdefault("session_id", None)
    if set(body) != _META_FIELDS:
        raise ValueError("INTEGRITY_FAILURE: invalid meta fields")
    body["meta_sha"] = _sha_obj(body)
    return body


def _node_dir_key(node_id: str) -> str:
    return hashlib.sha256(node_id.encode("utf-8")).hexdigest()[:32]


def _token_key_sha(tenant: str, principal: str, operation: str, token: str) -> str:
    return hashlib.sha256(canonical([tenant, principal, operation, token])).hexdigest()


class ShadowMarkdownStore:
    """Plain-text MD + JSON shadow runtime implementing M4/M5 transaction, recovery, and R01-R09 contracts.

    Truth source: nodes/<sha32>/rev_NNNNNN.md (immutable verbatim UTF-8 markdown) + rev_NNNNNN.meta.json
    Idempotency & Fencing: tokens/<key_sha>.json + intents/<tx_id>.json
    Derived projections: manifest.json (atomically swapped), index/inverted.json (rebuildable)
    Audit: audit/audit.jsonl (payload-free hash-chained JSONL)
    """

    def __init__(self, root_dir: str | pathlib.Path, *, synthetic: bool,
                 durability_probe_fn=probe_platform_durability, lock_timeout_s: float = 5.0,
                 writer_handle=None, evidence_with_content: bool = False, hosted_search: bool = False,
                 word_filter=None):
        if synthetic is not True:
            raise ValueError("EXPLICIT_SYNTHETIC_REQUIRED")
        if type(evidence_with_content) is not bool:
            raise ValueError("INVALID_EVIDENCE_CONTENT_MODE")
        self.root = pathlib.Path(root_dir).resolve()
        if any(os.path.lexists(self.root / name) for name in ("journal.json", "journal.lock")):
            raise ValueError("WORKSPACE_REQUIRES_LINGSHU")
        self.synthetic = True
        self.evidence_with_content = evidence_with_content
        self._hosted_search = hosted_search
        self._word_filter = word_filter
        self._writer_id = ("shadow-" + uuid.uuid4().hex if writer_handle is None else
                           WriterStatus(self.root, synthetic=True).identify(writer_handle))
        self._durability_probe_fn = durability_probe_fn
        self._lock_timeout_s = float(lock_timeout_s)
        self.model = Model()
        self.cache = EpochDecisionCache()
        self.audit = PayloadFreeAuditLog(self.root / "audit/audit.jsonl")
        self._lock_path = self.root / "locks/write.lock"
        self._cursors: dict[str, dict] = {}
        self._cursor_offsets: dict[str, int] = {}
        self.root.mkdir(parents=True, exist_ok=True)
        for sub in _STORE_DIRS:
            (self.root / sub).mkdir(parents=True, exist_ok=True)

    def _lock(self) -> ExclusiveFileLock:
        for sub in _STORE_DIRS:
            check_directory(self.root / sub)
        check_directory(self.root / "intents" / "pending", missing_ok=True)
        return ExclusiveFileLock(self._lock_path, timeout_s=self._lock_timeout_s)

    def _probe_power(self) -> dict:
        return self._durability_probe_fn(self.root)

    def _md_path(self, node_id: str, rev: int) -> pathlib.Path:
        directory = node_directory(self.root, node_id)
        check_directory(directory, missing_ok=True)
        return directory / f"rev_{rev:06d}.md"

    def _meta_path(self, node_id: str, rev: int) -> pathlib.Path:
        return self._md_path(node_id, rev).with_suffix(".meta.json")

    def _token_path(self, tenant: str, principal: str, operation: str, token: str) -> pathlib.Path:
        return self.root / "tokens" / (_token_key_sha(tenant, principal, operation, token) + ".json")

    def _pending_marker_path(self, tx_id: str) -> pathlib.Path:
        """A marker that exists only while a transaction may still need recovery."""
        if type(tx_id) is not str or not re.fullmatch(r"[0-9a-f]{16}", tx_id):
            raise OSError("invalid transaction marker")
        return self.root / "intents" / "pending" / (tx_id + ".json")

    def _intent_path(self, tx_id: str) -> pathlib.Path:
        return self.root / "intents" / f"{tx_id}.json"

    def _manifest_path(self) -> pathlib.Path:
        return self.root / "manifest.json"

    def _index_path(self) -> pathlib.Path:
        return self.root / "index/inverted.json"

    def _bucket_index_path(self) -> pathlib.Path:
        return self.root / "index/buckets.json"

    def _read_json_strict(self, path: pathlib.Path) -> dict:
        return parse(path.read_text(encoding="utf-8"))

    def _read_meta_verified(self, path: pathlib.Path) -> dict:
        meta = self._read_json_strict(path)
        checked = validate_meta_record(meta)
        if checked is None:
            raise ValueError("INTEGRITY_FAILURE: meta")
        return checked

    def _write_json_atomic(self, path: pathlib.Path, obj: dict, *, durable: bool, fault_hook=None, stage: str = "json") -> None:
        text = json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
        atomic_write_text(path, text, durable=durable, fault_hook=fault_hook, stage_prefix=stage)

    @staticmethod
    def _transaction_audit(chain_state, receipt_state):
        """A healthy chain alone cannot establish this transaction's audit result."""
        if "failed" in (chain_state, receipt_state):
            return "failed"
        if "missing" in (chain_state, receipt_state):
            return "missing"
        return "ok" if chain_state == receipt_state == "ok" else "failed"

    def _finalize_audit(self, ctx, req, receipt, now, *, durable, fault_hook, writer_id=None):
        try:
            self.audit.append(
                writer_id=self._writer_id if writer_id is None else writer_id, ts=now, tenant=ctx["tenant"], principal=ctx["principal"],
                op=req["kind"], node_id=receipt["node_id"], revision=receipt["revision"],
                payload_sha=receipt["content_sha"],
                transaction_id=_token_key_sha(ctx["tenant"], ctx["principal"], req["kind"], req["caller_token"]),
                durable=durable, fault_hook=fault_hook,
            )
        except Exception:
            receipt["audit_state"] = "failed"
        else:
            receipt["audit_state"] = "ok"
        # Receipt persistence errors propagate independently from audit I/O.
        self._save_token_record(
            ctx["tenant"], ctx["principal"], req["kind"], req["caller_token"],
            {"commit_status": "committed", "fingerprint": receipt["fingerprint"], "history_complete": True,
             "negative_basis": "unassessed", "fencing_epoch": 0, "node_id": receipt["node_id"],
             "revision": receipt["revision"], "content_sha": receipt["content_sha"], "receipt": receipt},
            durable=durable, fault_hook=fault_hook,
        )
        return receipt["audit_state"] == "ok"

    def _audit_status_norm(self, tenant: str, receipt: dict) -> str:
        st, _info = chain_verdict(self.root, tenant)
        return self._transaction_audit(st, receipt["audit_state"])

    def _require_content_audit(self, tenant):
        # Missing is normal before the first write, never for a populated store.
        state, _ = chain_verdict(self.root, tenant)
        if state == "missing" and not self._load_manifest_or_init()["nodes"]:
            return
        if state != "ok":
            raise _AuditBlocked

    def _intent_matches(self, path: pathlib.Path) -> tuple[dict | None, bool]:
        try:
            obj = self._read_json_strict(path)
            if type(obj) is not dict or obj.get("schema_version") != 2:
                return None, type(obj) is dict and obj.get("state") == "prepared"
            required = {"schema_version", "state", "tx_id", "scope", "fingerprint", "node_id", "revision", "content_sha", "before_manifest", "before_manifest_sha", "after_manifest", "after_manifest_sha", "meta_changes", "new_md", "receipt", "timestamp", "durable", "intent_sha"}
            if set(obj) != required or type(obj["intent_sha"]) is not str:
                return None, True
            body = {k: v for k, v in obj.items() if k != "intent_sha"}
            if _sha_obj(body) != obj["intent_sha"]:
                return None, True
            if _sha_obj(obj["before_manifest"]) != obj["before_manifest_sha"] or _sha_obj(obj["after_manifest"]) != obj["after_manifest_sha"]:
                return None, True
            if obj["state"] not in ("prepared", "complete", "aborted") or type(obj["durable"]) is not bool:
                return None, True
            scope = obj["scope"]
            if type(scope) is not dict or set(scope) != {"tenant", "principal", "operation", "token"}:
                return None, True
            expected_id = _token_key_sha(scope["tenant"], scope["principal"], scope["operation"], scope["token"])[:16]
            if expected_id != obj["tx_id"] or path.name != expected_id + ".json":
                return None, True
            return obj, False
        except Exception:
            return None, True

    def _save_intent(self, intent: dict, *, fault_hook=None, stage: str = "intent") -> dict:
        sealed = copy.deepcopy(intent)
        sealed.pop("intent_sha", None)
        sealed["intent_sha"] = _sha_obj(sealed)
        tx_id = sealed["tx_id"]
        # The marker is written before the intent and removed after it is finished.
        # A marker without an intent is harmless (the transaction never started);
        # an intent without a marker cannot happen, so recovery never misses one.
        if sealed["state"] == "prepared":
            self._write_json_atomic(self._pending_marker_path(tx_id), {"tx_id": tx_id},
                                    durable=sealed["durable"], stage="pending_marker")
        self._write_json_atomic(self._intent_path(tx_id), sealed, durable=sealed["durable"], fault_hook=fault_hook, stage=stage)
        # The indexer runs at the start of an operation, before this intent exists, so
        # without a refresh here the bookmark always trails by one and status would
        # re-parse every intent on each snapshot. Only the fingerprint moves: the
        # unreadable tally stays as of the last real scan, and an intent we just wrote
        # is readable by construction.
        self._refresh_scan_bookmark(tx_id, sealed.get("intent_sha"))
        if sealed["state"] in ("complete", "aborted"):
            self._clear_pending_marker(tx_id)
        intent.clear()
        intent.update(sealed)
        return sealed

    def _refresh_scan_bookmark(self, tx_id: str, sealed_sha: str | None = None) -> None:
        """Move the bookmark forward by exactly our own write, or not at all.

        The tally belongs to the set that was scanned. Stamping that tally onto a
        fingerprint of some other set would launder files the scan never saw, so this
        advances only when the directory grew by exactly the one intent we just wrote.
        """
        path = self.root / "index" / "pending_scan.json"
        try:
            recorded = json.loads(path.read_text(encoding="utf-8"))
            if type(recorded) is not dict:
                return
            scanned = recorded.get("intent_set")
            unreadable = recorded.get("unreadable")
        except (OSError, ValueError):
            return
        if (recorded.get("checked_paths") is not True
                or not isinstance(scanned, dict) or not isinstance(unreadable, list)):
            return
        current = self._intent_set_map()
        ours = self._intent_path(tx_id).name
        changed = [name for name in current if scanned.get(name) != current[name]]
        gone = [name for name in scanned if name not in current]
        # The one changed entry must be the file this call wrote. "Exactly one entry
        # differs" would also match another writer's edit landing between our write and
        # this refresh, which would stamp the old tally onto content nobody scanned.
        if changed != [ours] or gone:
            return
        # The name is not enough: our file must still hold what this call wrote. A
        # writer that replaced it in between made it content nobody scanned, and the
        # tally would then speak about a file that no longer exists in that shape.
        try:
            on_disk = self._read_json_strict(self._intent_path(tx_id))
            if (type(on_disk) is not dict or not sealed_sha or on_disk.pop("intent_sha", None) != sealed_sha
                    or _sha_obj(on_disk) != sealed_sha):
                return
        except (OSError, UnicodeDecodeError, ValueError, RecursionError):
            return
        # We wrote this file, so whatever the scan had failed to read under this name is
        # resolved now; leaving it in the list would keep a stale count forever.
        unreadable = [name for name in unreadable if name != ours]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._write_json_atomic(path, {"intent_set": current, "unreadable": unreadable, "checked_paths": True},
                                    durable=False, stage="pending_watermark")
        except OSError:
            pass

    def _clear_pending_marker(self, tx_id: str) -> None:
        marker = self._pending_marker_path(tx_id)
        try:
            marker.unlink()
        except FileNotFoundError:
            return
        except OSError:
            # A stale marker only costs one extra recovery check next time.
            return

    def _prepare_transaction(self, *, req: dict, ctx: dict, now: int, fp: str,
                             before_manifest: dict, after_manifest: dict, meta_changes: list,
                             new_md: dict | None, receipt: dict, durable: bool,
                             fault_hook=None) -> dict:
        if not self._manifest_path().exists():
            self._save_manifest(before_manifest, durable=durable, fault_hook=None)
        token, operation = req["caller_token"], req["kind"]
        tx_id = _token_key_sha(ctx["tenant"], ctx["principal"], operation, token)[:16]
        intent = {
            "schema_version": 2, "state": "prepared", "tx_id": tx_id,
            "scope": {"tenant": ctx["tenant"], "principal": ctx["principal"], "operation": operation, "token": token},
            "fingerprint": fp, "node_id": receipt["node_id"], "revision": receipt["revision"],
            "content_sha": receipt["content_sha"], "before_manifest": copy.deepcopy(before_manifest),
            "before_manifest_sha": _sha_obj(before_manifest), "after_manifest": copy.deepcopy(after_manifest),
            "after_manifest_sha": _sha_obj(after_manifest), "meta_changes": copy.deepcopy(meta_changes),
            "new_md": copy.deepcopy(new_md), "receipt": copy.deepcopy(receipt), "timestamp": now,
            "durable": durable,
        }
        self._save_intent(intent, fault_hook=fault_hook, stage="intent")
        self._save_token_record(
            ctx["tenant"], ctx["principal"], operation, token,
            {"commit_status": "unknown", "fingerprint": fp, "history_complete": False,
             "negative_basis": "unassessed", "fencing_epoch": 0, "node_id": receipt["node_id"],
             "revision": receipt["revision"], "content_sha": receipt["content_sha"], "receipt": None},
            durable=durable, fault_hook=fault_hook,
        )
        return intent

    def _rollback_transaction(self, intent: dict) -> None:
        scope = intent["scope"]
        token, corrupt = self._load_token_record(scope["tenant"], scope["principal"], scope["operation"], scope["token"])
        pending = {"commit_status": "unknown", "fingerprint": intent["fingerprint"], "history_complete": False,
                   "negative_basis": "unassessed", "fencing_epoch": 0, "node_id": intent["node_id"],
                   "revision": intent["revision"], "content_sha": intent["content_sha"], "receipt": None}
        if corrupt or (token is not None and canonical({k: token[k] for k in pending}) != canonical(pending)):
            raise ValueError("INTEGRITY_FAILURE: token contradicts uncommitted transaction")
        # Validate all rollback inputs before the first disk mutation.
        changes = []
        for change in reversed(intent["meta_changes"]):
            path = self._meta_path(intent["node_id"], change["revision"])
            before, after = change["before"], change["after"]
            current = self._read_meta_verified(path) if path.exists() else None
            if before is None:
                if current is not None:
                    if current != after:
                        raise ValueError("INTEGRITY_FAILURE: unexpected metadata during rollback")
                    changes.append((path, None))
            elif current == before:
                continue
            elif current is None or current == after:
                changes.append((path, before))
            else:
                raise ValueError("INTEGRITY_FAILURE: metadata cannot be rolled back")
        new_md = intent["new_md"]
        if new_md is not None:
            path = self._md_path(intent["node_id"], new_md["revision"])
            if path.exists():
                if _sha_bytes(path.read_bytes()) != new_md["content_sha"]:
                    raise ValueError("INTEGRITY_FAILURE: body cannot be rolled back")
                changes.append((path, None))
        for path, before in changes:
            if before is None:
                path.unlink()
            else:
                self._write_json_atomic(path, before, durable=False, stage="rollback_meta")
        intent["state"] = "aborted"
        self._save_intent(intent, stage="intent_abort")

    def _verify_transaction_files(self, intent: dict) -> None:
        for change in intent["meta_changes"]:
            path = self._meta_path(intent["node_id"], change["revision"])
            if not path.exists() or self._read_meta_verified(path) != change["after"]:
                raise ValueError("INTEGRITY_FAILURE: committed metadata mismatch")
        new_md = intent["new_md"]
        if new_md is not None:
            path = self._md_path(intent["node_id"], new_md["revision"])
            if not path.exists() or _sha_bytes(path.read_bytes()) != new_md["content_sha"]:
                raise ValueError("INTEGRITY_FAILURE: committed body mismatch")

    def _finish_transaction(self, intent: dict, *, fault_hook=None) -> tuple[dict, bool]:
        manifest = self._load_manifest_or_init()
        if _sha_obj(manifest) != intent["after_manifest_sha"]:
            raise ValueError("INTEGRITY_FAILURE: transaction manifest is not committed")
        self._verify_transaction_files(intent)
        self._rebuild_index_locked(manifest, durable=intent["durable"], fault_hook=fault_hook)
        scope = intent["scope"]
        receipt = copy.deepcopy(intent["receipt"])
        audit_ok = self._finalize_audit(
            {"tenant": scope["tenant"], "principal": scope["principal"]},
            {"kind": scope["operation"], "caller_token": scope["token"]},
            receipt, intent["timestamp"], durable=intent["durable"], fault_hook=fault_hook, writer_id=receipt["writer_id"],
        )
        intent["state"] = "complete"
        self._save_intent(intent, fault_hook=fault_hook, stage="intent_complete")
        return receipt, audit_ok

    def _run_prepared_transaction(self, intent: dict, new_md_content: dict | None, *, fault_hook=None) -> tuple[dict, bool]:
        if intent["new_md"] is not None:
            if type(new_md_content) is not dict or new_md_content.get("revision") != intent["new_md"]["revision"]:
                raise ValueError("INTEGRITY_FAILURE: missing new revision content")
            content = new_md_content["content"]
            if _sha_bytes(content.encode("utf-8")) != intent["new_md"]["content_sha"]:
                raise ValueError("INTEGRITY_FAILURE: new revision content mismatch")
            target = self._md_path(intent["node_id"], intent["new_md"]["revision"])
            ensure_dir_durable(target.parent, durable=intent["durable"])
            atomic_write_text(target, content, durable=intent["durable"], fault_hook=fault_hook, stage_prefix="md")
        for change in intent["meta_changes"]:
            self._write_json_atomic(self._meta_path(intent["node_id"], change["revision"]), change["after"], durable=intent["durable"], fault_hook=fault_hook, stage="meta")
        self._save_manifest(intent["after_manifest"], durable=intent["durable"], fault_hook=fault_hook)
        return self._finish_transaction(intent, fault_hook=fault_hook)

    def _intent_set_map(self):
        """Per-file {name: [size, mtime, ctime]} for the intent set.

        A digest of the whole set hides which file moved; a map does not, so the
        bookmark can be advanced by exactly the file this store just wrote. ctime is
        included because mtime is settable from userspace: a rewrite that restores the
        old mtime still moves ctime. On Windows ctime is creation time and never
        moves, so drift detection there rests on size and mtime.
        """
        items = {}
        for path in sorted((self.root / "intents").glob("*.json")):
            try:
                stat = path.stat()
            except OSError:
                items[path.name] = None
                continue
            items[path.name] = [stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns]
        return items

    def _index_unfinished_intents(self) -> None:
        """Give every unfinished intent a marker.

        A marker is written before its intent and removed when the transaction
        finishes, so in steady state no prepared intent lacks one. The scan exists
        for the cases that break that pairing: a store restored from a backup, a
        crash between the two writes, or an older version's layout.

        Recheck changed sets, including same-count replacements. A prepared
        transaction must match its seal, scope and filename before it can
        cause a marker write. Legacy scan bookmarks predate this validation.
        """
        pending_dir = self.root / "intents" / "pending"
        # The scan bookmark lives outside `intents/`: a stray file there makes the
        # loader think the store has records but no manifest.
        watermark_path = self.root / "index" / "pending_scan.json"
        try:
            intent_paths = list((self.root / "intents").glob("*.json"))
        except OSError:
            return
        try:
            recorded = json.loads(watermark_path.read_text(encoding="utf-8"))
            known_set = recorded.get("intent_set") if recorded.get("checked_paths") is True else None
        except (OSError, ValueError, AttributeError):
            known_set = None
        current_set = self._intent_set_map()
        if isinstance(known_set, dict) and known_set == current_set:
            return
        marked = set()
        try:
            marked = {path.stem for path in pending_dir.glob("*.json")}
        except OSError:
            pass
        unreadable = []
        for path in sorted(intent_paths):
            if path.stem in marked:
                continue
            try:
                obj = self._read_json_strict(path)
            except (OSError, UnicodeDecodeError, ValueError, RecursionError):
                unreadable.append(path.name)
                continue
            # The state is read from the parsed value, never from the bytes: a
            # differently spaced or escaped spelling of the same intent made a
            # prepared transaction invisible here. Validate before publishing a marker.
            if type(obj) is not dict or obj.get("state") != "prepared":
                continue
            intent, _ = self._intent_matches(path)
            if intent is None or intent["state"] != "prepared":
                raise OSError("invalid prepared transaction")
            tx_id = path.stem
            self._write_json_atomic(self._pending_marker_path(tx_id),
                                    {"tx_id": tx_id}, durable=False, stage="pending_marker")
        try:
            watermark_path.parent.mkdir(parents=True, exist_ok=True)
            # status reuses this count instead of re-parsing every intent on each
            # snapshot; an intent we could not parse is recorded, never rounded to 0.
            self._write_json_atomic(watermark_path,
                                    {"intent_set": current_set, "unreadable": unreadable, "checked_paths": True},
                                    durable=False, stage="pending_watermark")
        except OSError:
            pass

    def _recover_pending_transactions(self) -> None:
        self._load_manifest_or_init()
        self._index_unfinished_intents()
        for marker in sorted((self.root / "intents" / "pending").glob("*.json")):
            if marker.name == "watermark.json":
                # The watermark is bookkeeping for this scan, not a transaction marker;
                # treating it as one deleted it on the next recovery pass.
                continue
            tx_id = marker.stem
            if not re.fullmatch(r"[0-9a-f]{16}", tx_id):
                raise OSError("invalid transaction marker")
            path = self._intent_path(tx_id)
            if not path.exists():
                self._clear_pending_marker(tx_id)
                continue
            intent, corrupt = self._intent_matches(path)
            if intent is None:
                if corrupt:
                    raise OSError("corrupt transaction intent")
                self._clear_pending_marker(tx_id)
                continue
            if intent["state"] in ("complete", "aborted"):
                self._clear_pending_marker(tx_id)
                continue
            direction = decide_recovery(intent, self._load_manifest_or_init())
            if direction == "rollback":
                self._rollback_transaction(intent)
            elif direction == "rollforward":
                self._finish_transaction(intent)
            self._clear_pending_marker(tx_id)

    def _load_intent_for_scope(self, tenant: str, principal: str, operation: str, token: str) -> tuple[dict | None, bool]:
        tx_id = _token_key_sha(tenant, principal, operation, token)[:16]
        ip = self._intent_path(tx_id)
        if not ip.exists():
            return None, False
        intent, corrupt = self._intent_matches(ip)
        if intent is not None:
            if intent["scope"] != {"tenant": tenant, "principal": principal, "operation": operation, "token": token}:
                return None, True
            return intent, False
        try:
            obj = self._read_json_strict(ip)
            req_keys = {"tx_id", "scope", "fingerprint", "node_id", "revision", "content_sha", "state"}
            if type(obj) is not dict or set(obj) != req_keys:
                return None, True
            if obj["scope"] != {"tenant": tenant, "principal": principal, "operation": operation, "token": token}:
                return None, True
            return obj, False
        except Exception:
            return None, True

    def _load_manifest_or_init(self) -> dict:
        mp = self._manifest_path()
        if not mp.exists():
            data_dirs = ("nodes", "intents", "verifications")
            if any((self.root / name).exists() and any(path.is_file() for path in (self.root / name).rglob("*")) for name in data_dirs):
                raise ValueError("INTEGRITY_FAILURE: missing manifest with stored records")
            return {
                "schema_version": 1,
                "node_seq": 0,
                "content_generation": 1,
                "policy_generation": 1,
                "graph_epoch": 1,
                "nodes": {},
            }
        m = self._read_json_strict(mp)
        if type(m) is not dict or set(m) != EXPECTED_MANIFEST_KEYS:
            raise ValueError("INTEGRITY_FAILURE: manifest schema")
        body = {k: v for k, v in m.items() if k != "manifest_sha"}
        if _sha_obj(body) != m["manifest_sha"]:
            raise ValueError("INTEGRITY_FAILURE: manifest sha")
        return body

    def _save_manifest(self, manifest_body: dict, *, durable: bool, fault_hook=None) -> dict:
        out = copy.deepcopy(manifest_body)
        out["manifest_sha"] = _sha_obj(manifest_body)
        self._write_json_atomic(self._manifest_path(), out, durable=durable, fault_hook=fault_hook, stage="manifest")
        return out

    def _load_token_record(self, tenant: str, principal: str, operation: str, token: str) -> tuple[dict | None, bool]:
        """Load token ledger; returns (record, corrupted_flag)."""
        tp = self._token_path(tenant, principal, operation, token)
        if not tp.exists():
            return None, False
        try:
            obj = self._read_json_strict(tp)
            req_keys = {"scope", "key_sha", "commit_status", "fingerprint", "history_complete", "negative_basis", "fencing_epoch", "node_id", "revision", "content_sha", "receipt", "checksum"}
            if type(obj) is not dict or set(obj) != req_keys:
                return None, True
            expected_sha = _token_key_sha(tenant, principal, operation, token)
            if obj["key_sha"] != expected_sha or obj["scope"] != {"tenant": tenant, "principal": principal, "operation": operation, "token": token}:
                return None, True
            body = {k: v for k, v in obj.items() if k != "checksum"}
            if obj["commit_status"] == "committed":
                _name(obj["receipt"]["writer_id"])  # never attribute legacy receipts to the replayer
            if _sha_obj(body) != obj["checksum"]:
                return None, True
            return obj, False
        except Exception:
            return None, True

    def _save_token_record(self, tenant: str, principal: str, operation: str, token: str, fields: dict, *, durable: bool, fault_hook=None) -> dict:
        rec = {
            "scope": {"tenant": tenant, "principal": principal, "operation": operation, "token": token},
            "key_sha": _token_key_sha(tenant, principal, operation, token),
            **fields,
        }
        rec["checksum"] = _sha_obj(rec)
        self._write_json_atomic(self._token_path(tenant, principal, operation, token), rec, durable=durable, fault_hook=fault_hook, stage="token")
        return rec

    def _build_graph_nodes(self, manifest_body: dict) -> tuple[dict[str, Node], dict[str, dict]]:
        nodes: dict[str, Node] = {}
        metas: dict[str, dict] = {}
        for nid, entry in manifest_body["nodes"].items():
            if (type(entry) is not dict or set(entry) != {"active_revision", "tenant", "state"}
                    or type(entry["active_revision"]) is not int or entry["active_revision"] < 1
                    or type(entry["tenant"]) is not str or not entry["tenant"]
                    or type(entry["state"]) is not str or entry["state"] not in ("active", "tombstoned")):
                raise ValueError("INTEGRITY_FAILURE: manifest node entry")
            rev = entry["active_revision"]
            mp = self._meta_path(nid, rev)
            mdp = self._md_path(nid, rev)
            if not mp.exists() or not mdp.exists():
                raise ValueError("INTEGRITY_FAILURE: missing truth revision for " + nid)
            meta = self._read_meta_verified(mp)
            raw_md = mdp.read_bytes()
            if (_sha_bytes(raw_md) != meta["content_sha"] or meta["node_id"] != nid
                    or meta["revision"] != rev or meta["tenant"] != entry["tenant"]
                    or meta["state"] != entry["state"]):
                raise ValueError("INTEGRITY_FAILURE: meta/manifest mismatch for " + nid)
            edges = tuple(Edge(e["node_id"], e["relation"], e["revision"], e["content_sha"]) for e in meta["source_edges"])
            nodes[nid] = Node(
                meta["tenant"], rev, meta["content_sha"], meta["declared_sensitivity"],
                frozenset(meta["creation_readers"]), frozenset(meta["current_readers"]),
                edges, meta["state"] == "tombstoned",
            )
            metas[nid] = meta
        return nodes, metas

    def _rebuild_index_locked(self, manifest_body: dict, *, durable: bool, fault_hook=None) -> dict:
        _, metas = self._build_graph_nodes(manifest_body)
        bucket_maps = build_bucket_maps(metas)
        bucket_members = _bucket_member_ids(bucket_maps)
        inverted: dict[str, list[str]] = {}
        evidence_inverted: dict[str, list[str]] = {}
        for nid in sorted(metas):
            body_text = self._md_path(nid, metas[nid]["revision"]).read_text(encoding="utf-8")
            for tok in wordset(body_text + " " + nid):
                inverted.setdefault(tok, []).append(nid)
            if self.evidence_with_content and nid in bucket_members:
                # Frozen bucketindex.build(with_content=True, content_limit=400):
                # body prefix is 400*8 characters, then token stream is capped at 400.
                terms = set(list(_evidence_tokens(body_text[:3200]))[:400])
                for tok in terms:
                    evidence_inverted.setdefault(tok, []).append(nid)
        for table in (inverted, evidence_inverted):
            for tok in table:
                table[tok].sort()
        idx_body = {
            "schema_version": 3,
            "evidence_with_content": self.evidence_with_content,
            "content_generation": manifest_body["content_generation"],
            "policy_generation": manifest_body["policy_generation"],
            "manifest_sha": _sha_obj(manifest_body),
            "inverted": inverted,
            "evidence_inverted": evidence_inverted,
        }
        idx_body["index_sha"] = _sha_obj(idx_body)
        self._write_json_atomic(self._index_path(), idx_body, durable=durable, fault_hook=fault_hook, stage="index")
        bucket_body = {
            "schema_version": 1,
            "content_generation": manifest_body["content_generation"],
            "policy_generation": manifest_body["policy_generation"],
            "manifest_sha": _sha_obj(manifest_body),
            "buckets": build_bucket_maps(metas),
        }
        bucket_body["bucket_sha"] = _sha_obj(bucket_body)
        self._write_json_atomic(self._bucket_index_path(), bucket_body, durable=durable, fault_hook=fault_hook, stage="bucket_index")
        return idx_body

    def rebuild_index(self, *, durable: bool = False) -> dict:
        """Rebuild the derived JSON inverted index strictly from immutable MD + meta truth."""
        with self._lock():
            self._recover_pending_transactions()
            manifest_body = self._load_manifest_or_init()
            return self._rebuild_index_locked(manifest_body, durable=durable)

    def _load_valid_index(self, manifest_body: dict) -> dict | None:
        if not self._index_path().exists():
            return None
        try:
            idx = self._read_json_strict(self._index_path())
        except Exception:
            return None
        return idx if validate_index(idx, manifest_body, self.evidence_with_content) else None

    def _load_valid_bucket_maps(self, manifest_body):
        path = self._bucket_index_path()
        expected_manifest = _sha_obj(manifest_body)
        try:
            value = self._read_json_strict(path)
            expected = {"schema_version", "content_generation", "policy_generation", "manifest_sha", "buckets", "bucket_sha"}
            if type(value) is not dict or set(value) != expected:
                return None
            sealed = {k: v for k, v in value.items() if k != "bucket_sha"}
            if _sha_obj(sealed) != value["bucket_sha"]:
                return None
            if value["schema_version"] != 1 or value["manifest_sha"] != expected_manifest:
                return None
            if value["content_generation"] != manifest_body["content_generation"] or value["policy_generation"] != manifest_body["policy_generation"]:
                return None
            buckets = value["buckets"]
            if type(buckets) is not dict or set(buckets) != {"format_version", "days", "sessions"}:
                return None
            if type(buckets["format_version"]) is not int or buckets["format_version"] != 1:
                return None
            days, sessions = buckets["days"], buckets["sessions"]
            if type(days) is not dict or type(sessions) is not dict:
                return None
            if any(type(key) is not str or len(key) != 64 or any(ch not in "0123456789abcdef" for ch in key)
                   for key in list(days) + list(sessions)):
                return None
            for day_map in days.values():
                if type(day_map) is not dict:
                    return None
                for day, ids in day_map.items():
                    if type(day) is not str or type(ids) is not list or any(type(nid) is not str for nid in ids):
                        return None
                    if datetime.fromisoformat(day).date().isoformat() != day:
                        return None
            if any(type(ids) is not list or any(type(nid) is not str for nid in ids)
                   for ids in sessions.values()):
                return None
            return buckets
        except (OSError, ValueError, TypeError):
            return None

    def recover_token_state(self, *, tenant: str, principal: str, operation: str, caller_token: str) -> dict:
        """Strictly recover historical state for a token scope without ever fabricating absent on empty disk."""
        with self._lock():
            self._recover_pending_transactions()
            return self.recover_token_state_unlocked(
                tenant=tenant, principal=principal, operation=operation, caller_token=caller_token,
            )

    def execute(self, request: dict, context: dict, now: int, *, request_id: str = "req-1",
                trusted_session_id: str | None = None, fault_hook=None, current_context_provider=None,
                current_now_provider=None, reuse_create_time=False) -> dict:
        """Translate recoverable infrastructure failures into the response shape.

        A lock contention and an I/O failure are both facts the caller can act on, so
        they must arrive as an error_code, not as an exception the adapter can only
        flatten into an internal error.
        """
        try:
            return self._execute_core(request, context, now, request_id=request_id,
                                      reuse_create_time=reuse_create_time,
                                      trusted_session_id=trusted_session_id, fault_hook=fault_hook,
                                      current_context_provider=current_context_provider,
                                      current_now_provider=current_now_provider)
        except _AuditBlocked:
            return self._infrastructure_failure(request, request_id, "INTEGRITY_FAILURE", "reconcile_audit")
        except LockBusyError:
            # The store is busy, not broken: the caller can query the same token later.
            return self._infrastructure_failure(request, request_id, "RESOURCE_EXHAUSTED", "query_same_token")
        except OSError:
            # An I/O failure may have landed after the manifest replace, so the commit
            # state is genuinely unknown; querying the same token is the safe next step.
            return self._infrastructure_failure(request, request_id, "INTEGRITY_FAILURE", "query_same_token")

    def _infrastructure_failure(self, request, request_id, code, next_action):
        kind = request.get("kind") if isinstance(request, dict) else None
        scope = "read" if isinstance(kind, str) and kind.startswith("Read.") else "mutation"
        return validate_full_response({
            "version": "0.2-full", "request_id": request_id, "scope": scope, "outcome": "error",
            "error_code": code, "next_action": next_action,
            "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
            "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
        })

    def _execute_core(self, request: dict, context: dict, now: int, *, request_id: str = "req-1",
                trusted_session_id: str | None = None, fault_hook=None, current_context_provider=None,
                current_now_provider=None, reuse_create_time=False) -> dict:
        if type(request) is dict and request.get("kind") == "Read.get":
            return self._read_get(request, context, now, request_id, current_context_provider, current_now_provider)
        req = validate_v2_request(request)
        try:
            ctx = context_shape(context)
        except ValueError:
            # A malformed identity claim (clearance out of range, missing field) is a
            # caller mistake, not a failed authentication: telling the caller to
            # authenticate sends them back with the same bad argument.
            scope = "read" if req["kind"].startswith("Read.") and req["kind"] != "Read.receipt" else ("receipt" if req["kind"] == "Read.receipt" else ("cancel" if req["kind"] == "Operation.cancel" else ("selfcheck" if req["kind"] == "SelfCheck" else "mutation")))
            return validate_full_response({
                "version": "0.2-full", "request_id": request_id, "scope": scope, "outcome": "error",
                "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })
        try:
            if type(now) is not int or not 0 <= now < ctx["expires_at"]:
                raise ValueError("AUTH_REQUIRED")
        except ValueError:
            scope = "read" if req["kind"].startswith("Read.") and req["kind"] != "Read.receipt" else ("receipt" if req["kind"] == "Read.receipt" else ("cancel" if req["kind"] == "Operation.cancel" else ("selfcheck" if req["kind"] == "SelfCheck" else "mutation")))
            return validate_full_response({
                "version": "0.2-full", "request_id": request_id, "scope": scope, "outcome": "error",
                "error_code": "AUTH_REQUIRED", "next_action": "authenticate",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })

        if trusted_session_id is not None and (type(trusted_session_id) is not str or not 1 <= len(trusted_session_id) <= 128):
            return validate_full_response({
                "version": "0.2-full", "request_id": request_id, "scope": "mutation" if not req["kind"].startswith("Read.") else "read",
                "outcome": "error", "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })
        kind = req["kind"]
        with self._lock():
            self._recover_pending_transactions()
            if kind in ("Write.create", "Write.modify"):
                return self._write_locked(req, ctx, now, request_id, trusted_session_id=trusted_session_id,
                                          fault_hook=fault_hook, reuse_create_time=reuse_create_time)
            if kind == "Operation.cancel":
                return self._cancel_locked(req, ctx, now, request_id, fault_hook=fault_hook)
            if kind == "Read.receipt":
                return self._receipt_locked(req, ctx, request_id)
            if kind.startswith("Govern."):
                return self._govern_locked(req, ctx, now, request_id, fault_hook=fault_hook)
            if kind == "SelfCheck":
                return self._selfcheck_locked(req, request_id)
            return self._read_locked(
                req, ctx, now, request_id, trusted_session_id=trusted_session_id,
                current_context_provider=current_context_provider,
                current_now_provider=current_now_provider,
            )

    def _write_history_response(self, decision, tok_rec, manifest_body, ctx, rid):
        base = dict(version="0.2-full", request_id=rid, scope="mutation", snapshot_ref=None,
                    policy_generation=None, records=None, next_cursor=None, historical_receipt=None,
                    selfcheck_aggregate=None, target=None)
        action = decision.action
        if action == "return_original":
            nid = tok_rec["node_id"]
            nodes, metas = self._build_graph_nodes(manifest_body)
            can_r = can_read_with_epoch_cache(self.model, nid, nodes, tenant=ctx["tenant"], principal=ctx["principal"], clearance=ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache)
            proj = metas[nid]["state"] if can_r else "unknown"
            audit = self._audit_status_norm(ctx["tenant"], tok_rec["receipt"])
            base.update(outcome="ok" if audit == "ok" else "error",
                        error_code=None if audit == "ok" else ("AUDIT_INCOMPLETE" if audit == "missing" else "AUDIT_FAILED"),
                        next_action="return_original" if audit == "ok" else "reconcile_audit",
                        policy_generation=manifest_body["policy_generation"],
                        target=dict(commit_status="committed", audit=audit, projection=proj, negative_basis="unassessed"),
                        historical_receipt=copy.deepcopy(tok_rec["receipt"]))
        elif action == "return_original_cancel":
            base.update(outcome="error", error_code="CANCELLED", next_action="return_original_cancel",
                        target=dict(commit_status="absent", audit="unknown", projection="unknown", negative_basis="durable_cancel"))
        elif action == "conflict":
            base.update(outcome="error", error_code="TOKEN_PAYLOAD_CONFLICT", next_action="fix_input")
        else:
            base.update(outcome="unknown", error_code="INTEGRITY_FAILURE" if action == "integrity_failure" else "RECOVERY_UNCERTAIN",
                        next_action="query_same_token", target=dict(commit_status="unknown", audit="unknown", projection="unknown", negative_basis="unassessed"))
        return validate_full_response(base)

    def _committed_write_meta(self, req, ctx, token):
        """Resolve a scoped receipt to the original verified revision under the writer lock."""
        receipt = token["receipt"]
        if (type(receipt) is not dict or receipt.get("commit_status") != "committed"
                or type(token["node_id"]) is not str or type(token["revision"]) is not int
                or token["revision"] < 1
                or any(receipt.get(k) != token[k] for k in ("node_id", "revision", "content_sha", "fingerprint"))):
            return None
        state = self.recover_token_state_unlocked(
            tenant=ctx["tenant"], principal=ctx["principal"], operation=req["kind"],
            caller_token=req["caller_token"])
        if state["integrity_failure"] or state["commit_status"] != "committed":
            return None
        try:
            meta = self._read_meta_verified(self._meta_path(token["node_id"], token["revision"]))
        except (ValueError, OSError):
            return None
        if (meta["tenant"] != ctx["tenant"] or meta["node_id"] != token["node_id"]
                or meta["revision"] != token["revision"] or meta["content_sha"] != token["content_sha"]):
            return None
        return meta

    def _legacy_write_replay(self, req, ctx, token, conflict):
        """Match old source-blind hashes only against the original sealed revision."""
        old = request_fingerprint({k: v for k, v in req.items() if k != "source_attribution"})
        if old != token["fingerprint"]:
            return conflict
        meta = self._committed_write_meta(req, ctx, token)
        if meta is None or token["content_sha"] != _sha_bytes(req["content"].encode("utf-8")):
            return WriteDecision("integrity_failure", old)
        if meta["source_attribution"] != req["source_attribution"]:
            return conflict
        return WriteDecision("return_original", old)

    def _write_locked(self, req: dict, ctx: dict, now: int, rid: str, *, trusted_session_id=None,
                      fault_hook=None, reuse_create_time=False) -> dict:
        kind = req["kind"]
        scope = (ctx["tenant"], ctx["principal"], kind, req["caller_token"])
        tok_rec, tok_corrupt = self._load_token_record(*scope)
        intent, intent_corrupt = None, False
        if tok_rec is None and not tok_corrupt:
            intent, intent_corrupt = self._load_intent_for_scope(*scope)
        # Only the trusted adapters know that the caller omitted the instant.
        # Never replace explicit times, the authentication clock, or interval ends.
        if (reuse_create_time is True and kind == "Write.create" and tok_rec is not None
                and tok_rec["commit_status"] == "committed" and tok_rec["history_complete"] is True):
            meta = self._committed_write_meta(req, ctx, tok_rec)
            if meta is None:
                return self._infrastructure_failure(req, rid, "INTEGRITY_FAILURE", "query_same_token")
            try:
                original = time_bundle(meta["bitemporal"])
            except (TypeError, ValueError):
                return self._infrastructure_failure(req, rid, "INTEGRITY_FAILURE", "query_same_token")
            start = original["effective"]["start"]
            if start["state"] == "instant" and original["observed"]["start"] == start:
                req = copy.deepcopy(req)
                for axis in ("observed", "effective"):
                    req["bitemporal"][axis]["start"] = start
        decision = decide_write(req, token=tok_rec, token_corrupt=tok_corrupt, intent=intent, intent_corrupt=intent_corrupt)
        if (decision.action == "conflict" and tok_rec is not None
                and tok_rec["commit_status"] == "committed" and tok_rec["history_complete"] is True):
            decision = self._legacy_write_replay(req, ctx, tok_rec, decision)
        manifest_body = self._load_manifest_or_init() if decision.action in ("return_original", "first_apply_candidate") else None
        if decision.action != "first_apply_candidate":
            return self._write_history_response(decision, tok_rec, manifest_body, ctx, rid)
        self._require_content_audit(ctx["tenant"])
        fp = decision.fingerprint

        durable = req["durability_request"] == "power"
        if durable:
            probe = self._probe_power()
            if not probe.get("supported"):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "POWER_UNSUPPORTED", "next_action": "fix_input",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })

        readers = frozenset(req["reader_ceiling"])
        if ctx["principal"] not in readers:
            # A writer outside its own reader ceiling is an inconsistent request, not
            # an authorization failure: the caller knows its own request, so naming
            # the mistake leaks nothing, and "authenticate" would be advice that
            # cannot help. Direct store calls bypass the adapter's own check, so
            # this has to hold here too.
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if ctx["clearance"] < req["declared_sensitivity"]:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                "error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })

        nodes, metas = self._build_graph_nodes(manifest_body)
        if kind == "Write.create":
            new_seq = manifest_body["node_seq"] + 1
            node_id = f"node-{new_seq}"
            rev = 1
            creation_readers = readers
            created_at = now
            session_id = trusted_session_id
        else:
            node_id = req["node_id"]
            if node_id not in metas or metas[node_id]["tenant"] != ctx["tenant"]:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            cur_meta = metas[node_id]
            if not can_read_with_epoch_cache(self.model, node_id, nodes, tenant=ctx["tenant"], principal=ctx["principal"], clearance=ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if cur_meta["revision"] != req["expected_revision"]:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "REVISION_CONFLICT", "next_action": "refresh_snapshot",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if cur_meta["state"] != "active":
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "STATE_CONFLICT", "next_action": "refresh_snapshot",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if req["declared_sensitivity"] < cur_meta["declared_sensitivity"] or not readers <= frozenset(cur_meta["creation_readers"]):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "POLICY_WIDENING_UNSUPPORTED", "next_action": "fix_input",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            new_seq = manifest_body["node_seq"]
            rev = cur_meta["revision"] + 1
            creation_readers = frozenset(cur_meta["creation_readers"])
            created_at = cur_meta["created_at"]
            session_id = cur_meta["session_id"]

        body_bytes = req["content"].encode("utf-8")
        content_sha = _sha_bytes(body_bytes)
        edges = tuple(Edge(e["node_id"], e["relation"], e["revision"], e["content_sha"]) for e in req["source_edges"])
        if edges:
            cand = dict(nodes)
            cand[node_id] = Node(ctx["tenant"], rev, content_sha, req["declared_sensitivity"], creation_readers, readers, edges, False)
            if self.model.decision(node_id, cand).quarantined:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })

        # Refuse to overwrite an existing immutable revision MD file
        md_target = self._md_path(node_id, rev)
        meta_target = self._meta_path(node_id, rev)
        if md_target.exists() or meta_target.exists():
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "unknown",
                "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })

        cond = extract_condition_space(req["condition_space"])
        bitemp = time_bundle(req["bitemporal"])
        meta_after = _seal_meta({
            "node_id": node_id, "revision": rev, "tenant": ctx["tenant"], "content_sha": content_sha,
            "declared_sensitivity": req["declared_sensitivity"], "creation_readers": sorted(creation_readers),
            "current_readers": sorted(readers), "source_edges": copy.deepcopy(req["source_edges"]),
            "condition_space": cond, "bitemporal": bitemp,
            "source_attribution": copy.deepcopy(req["source_attribution"]),
            "created_at": created_at, "session_id": session_id, "state": "active",
        })
        before_manifest = copy.deepcopy(manifest_body)
        after_manifest = copy.deepcopy(manifest_body)
        if kind == "Write.create":
            after_manifest["node_seq"] = new_seq
        after_manifest["content_generation"] += 1
        after_manifest["graph_epoch"] += 1
        after_manifest["nodes"][node_id] = {"active_revision": rev, "tenant": ctx["tenant"], "state": "active"}
        receipt = {"writer_id": self._writer_id, "commit_status": "committed", "fingerprint": fp,
                   "node_id": node_id, "revision": rev, "content_sha": content_sha,
                   "durability_actual": "power" if durable else "process", "audit_state": "missing"}
        changes = [{"revision": rev, "before": None, "after": meta_after}]
        if kind == "Write.modify":
            # A new revision replaces the old one, exactly as correct_revision does;
            # leaving the replaced revision labelled "active" made the on-disk
            # lifecycle disagree with the manifest, which names one active revision.
            replaced = copy.deepcopy(cur_meta)
            replaced["state"] = "superseded"
            changes.append({"revision": cur_meta["revision"], "before": copy.deepcopy(cur_meta),
                            "after": _seal_meta(replaced)})
        intent = self._prepare_transaction(
            req=req, ctx=ctx, now=now, fp=fp, before_manifest=before_manifest,
            after_manifest=after_manifest,
            meta_changes=changes,
            new_md={"revision": rev, "content_sha": content_sha}, receipt=receipt,
            durable=durable, fault_hook=fault_hook,
        )
        receipt, audit_ok = self._run_prepared_transaction(intent, {"revision": rev, "content": req["content"]}, fault_hook=fault_hook)
        return validate_full_response({
            "version": "0.2-full", "request_id": rid, "scope": "mutation",
            "outcome": "ok" if audit_ok else "error", "error_code": None if audit_ok else "AUDIT_FAILED",
            "next_action": "return_original" if audit_ok else "reconcile_audit",
            "snapshot_ref": None, "policy_generation": after_manifest["policy_generation"],
            "records": None, "next_cursor": None,
            "target": {"commit_status": "committed", "audit": "ok" if audit_ok else "failed", "projection": "active", "negative_basis": "unassessed"},
            "historical_receipt": receipt, "selfcheck_aggregate": None,
        })

    def _cancel_locked(self, req: dict, ctx: dict, now: int, rid: str, *, fault_hook=None) -> dict:
        tok_rec, tok_corrupt = self._load_token_record(ctx["tenant"], ctx["principal"], req["target_operation"], req["caller_token"])
        if tok_corrupt:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "unknown",
                "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        manifest_body = self._load_manifest_or_init()
        if tok_rec is None:
            intent_rec, intent_corrupt = self._load_intent_for_scope(ctx["tenant"], ctx["principal"], req["target_operation"], req["caller_token"])
            if intent_corrupt:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "unknown",
                    "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                    "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if intent_rec is not None:
                nid, rev = intent_rec["node_id"], intent_rec["revision"]
                if self._md_path(nid, rev).exists() or self._meta_path(nid, rev).exists():
                    return validate_full_response({
                        "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "unknown",
                        "error_code": "RECOVERY_UNCERTAIN", "next_action": "query_same_token",
                        "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                        "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                        "historical_receipt": None, "selfcheck_aggregate": None,
                    })
            # Sealing durable_cancel requires verified platform durability (never claim durable absent with durable=False)
            probe = self._probe_power()
            if not probe.get("supported"):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                    "error_code": "POWER_UNSUPPORTED", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            basis = absence_basis(True, True, False, True, False)
            self._save_token_record(
                ctx["tenant"], ctx["principal"], req["target_operation"], req["caller_token"],
                {
                    "commit_status": "absent", "fingerprint": None, "history_complete": True,
                    "negative_basis": basis, "fencing_epoch": req["fencing_epoch"],
                    "node_id": None, "revision": None, "content_sha": None, "receipt": None,
                },
                durable=True, fault_hook=fault_hook,
            )
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                "error_code": "CANCELLED", "next_action": "return_original_cancel",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "absent", "audit": "unknown", "projection": "unknown", "negative_basis": basis},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if tok_rec["commit_status"] == "committed":
            nid = tok_rec["node_id"]
            nodes, metas = self._build_graph_nodes(manifest_body)
            can_r = can_read_with_epoch_cache(self.model, nid, nodes, tenant=ctx["tenant"], principal=ctx["principal"], clearance=ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache)
            proj = metas[nid]["state"] if can_r else "unknown"
            audit_norm = self._audit_status_norm(ctx["tenant"], tok_rec["receipt"])
            # Nothing to cancel: the write already committed, so the honest answer is the
            # receipt itself. The envelope allows a historical_receipt on "mutation" and
            # "receipt" only; between those, "receipt" is the one that says what this is,
            # and outcome=ok describes the receipt lookup, not a successful cancellation.
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "receipt",
                "outcome": "ok" if audit_norm == "ok" else "error",
                "error_code": None if audit_norm == "ok" else ("AUDIT_INCOMPLETE" if audit_norm == "missing" else "AUDIT_FAILED"),
                "next_action": "return_original" if audit_norm == "ok" else "reconcile_audit",
                "snapshot_ref": None, "policy_generation": manifest_body["policy_generation"], "records": None, "next_cursor": None,
                "target": {"commit_status": "committed", "audit": audit_norm, "projection": proj, "negative_basis": "unassessed"},
                "historical_receipt": copy.deepcopy(tok_rec["receipt"]), "selfcheck_aggregate": None,
            })
        if tok_rec.get("negative_basis") == "durable_cancel":
            if req["fencing_epoch"] < tok_rec.get("fencing_epoch", 0):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                    "error_code": "STATE_CONFLICT", "next_action": "return_original_cancel",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": {"commit_status": "absent", "audit": "unknown", "projection": "unknown", "negative_basis": "durable_cancel"},
                    "historical_receipt": None, "selfcheck_aggregate": None,
                })
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                "error_code": "CANCELLED", "next_action": "return_original_cancel",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "absent", "audit": "unknown", "projection": "unknown", "negative_basis": "durable_cancel"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if tok_rec["commit_status"] == "unknown":
            # A crash leaves the token at unknown, which never advances on its own.
            # An explicit cancel is the operator saying "close this out"; it may
            # seal absent once the rollback has provably removed every file, and
            # must refuse while the transaction is still unresolved.
            intent_rec, intent_corrupt = self._load_intent_for_scope(
                ctx["tenant"], ctx["principal"], req["target_operation"], req["caller_token"])
            if intent_corrupt or intent_rec is None or intent_rec.get("state") != "aborted":
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "unknown",
                    "error_code": "RECOVERY_UNCERTAIN", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                    "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if req["fencing_epoch"] < tok_rec.get("fencing_epoch", 0):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                    "error_code": "STATE_CONFLICT", "next_action": "return_original_cancel",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            probe = self._probe_power()
            if not probe.get("supported"):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                    "error_code": "POWER_UNSUPPORTED", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            basis = absence_basis(True, True, False, True, False)
            self._save_token_record(
                ctx["tenant"], ctx["principal"], req["target_operation"], req["caller_token"],
                {"commit_status": "absent", "fingerprint": None, "history_complete": True,
                 "negative_basis": basis, "fencing_epoch": req["fencing_epoch"],
                 "node_id": None, "revision": None, "content_sha": None, "receipt": None},
                durable=True, fault_hook=fault_hook,
            )
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "error",
                "error_code": "CANCELLED", "next_action": "return_original_cancel",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "absent", "audit": "unknown", "projection": "unknown", "negative_basis": basis},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        return validate_full_response({
            "version": "0.2-full", "request_id": rid, "scope": "cancel", "outcome": "unknown",
            "error_code": "RECOVERY_UNCERTAIN", "next_action": "query_same_token",
            "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
            "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
            "historical_receipt": None, "selfcheck_aggregate": None,
        })

    def _receipt_locked(self, req: dict, ctx: dict, rid: str) -> dict:
        tok_key = (ctx["tenant"], ctx["principal"], req["operation"], req["caller_token"])
        if not receipt_scope_allowed({"tenant": ctx["tenant"], "principal": ctx["principal"]}, tok_key, req["operation"], req["caller_token"]):
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "receipt", "outcome": "error",
                "error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })
        rec_state = self.recover_token_state_unlocked(tenant=ctx["tenant"], principal=ctx["principal"], operation=req["operation"], caller_token=req["caller_token"])
        tok_rec, _ = self._load_token_record(ctx["tenant"], ctx["principal"], req["operation"], req["caller_token"])
        if rec_state["integrity_failure"]:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "receipt", "outcome": "unknown",
                "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if rec_state["commit_status"] == "unknown":
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "receipt", "outcome": "unknown",
                "error_code": "RECOVERY_UNCERTAIN", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if rec_state["commit_status"] == "absent":
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "receipt", "outcome": "error",
                "error_code": "CANCELLED", "next_action": "return_original_cancel",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "absent", "audit": "unknown", "projection": "unknown", "negative_basis": "durable_cancel"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        manifest_body = self._load_manifest_or_init()
        nodes, metas = self._build_graph_nodes(manifest_body)
        nid = tok_rec["node_id"]
        can_r = can_read_with_epoch_cache(self.model, nid, nodes, tenant=ctx["tenant"], principal=ctx["principal"], clearance=ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache)
        proj = metas[nid]["state"] if can_r else "unknown"
        audit_st = rec_state["audit_state"]
        return validate_full_response({
            "version": "0.2-full", "request_id": rid, "scope": "receipt",
            "outcome": "ok" if audit_st == "ok" else "error",
            "error_code": None if audit_st == "ok" else ("AUDIT_INCOMPLETE" if audit_st == "missing" else "AUDIT_FAILED"),
            "next_action": "return_original" if audit_st == "ok" else "reconcile_audit",
            "snapshot_ref": None, "policy_generation": manifest_body["policy_generation"], "records": None, "next_cursor": None,
            "target": {"commit_status": "committed", "audit": audit_st, "projection": proj, "negative_basis": "unassessed"},
            "historical_receipt": copy.deepcopy(tok_rec["receipt"]), "selfcheck_aggregate": None,
        })

    def recover_token_state_unlocked(self, *, tenant: str, principal: str, operation: str, caller_token: str) -> dict:
        tok_rec, tok_corrupt = self._load_token_record(tenant, principal, operation, caller_token)
        if tok_corrupt:
            return {"commit_status": "unknown", "audit_state": "failed", "integrity_failure": True}
        chain_state, audit_info = chain_verdict(self.root, tenant)
        audit_ok = chain_state == "ok"
        audit_missing = chain_state == "missing"
        audit_state = "ok" if audit_ok else ("missing" if audit_missing else "failed")
        if tok_rec is None:
            return {"commit_status": "unknown", "audit_state": audit_state, "integrity_failure": audit_info["state"] in ("degraded", "integrity_failure")}
        if tok_rec["commit_status"] == "absent":
            basis = tok_rec["negative_basis"]
            if basis == "durable_cancel":
                return {"commit_status": "absent", "audit_state": "unknown", "integrity_failure": False, "negative_basis": "durable_cancel"}
            return {"commit_status": "unknown", "audit_state": "failed", "integrity_failure": True}
        if tok_rec["commit_status"] == "committed":
            audit_state = self._transaction_audit(audit_state, tok_rec["receipt"]["audit_state"])
            nid, rev = tok_rec["node_id"], tok_rec["revision"]
            mdp, metap = self._md_path(nid, rev), self._meta_path(nid, rev)
            body_ok = mdp.exists() and metap.exists()
            matching = True
            if body_ok:
                try:
                    meta = self._read_meta_verified(metap)
                    if (_sha_bytes(mdp.read_bytes()) != tok_rec["content_sha"]
                            or meta["content_sha"] != tok_rec["content_sha"]
                            or meta["node_id"] != nid or meta["revision"] != rev):
                        matching = False
                    entry = self._load_manifest_or_init()["nodes"].get(nid)
                    if (type(entry) is not dict or type(entry.get("active_revision")) is not int
                            or entry.get("tenant") != meta["tenant"]
                            or entry["active_revision"] < rev
                            or (entry["active_revision"] == rev and entry.get("state") != meta["state"])):
                        matching = False
                except Exception:
                    matching = False
            if not matching:
                return {"commit_status": "unknown", "audit_state": audit_state, "integrity_failure": True}
            if not body_ok:
                return {"commit_status": "unknown", "audit_state": audit_state, "integrity_failure": False}
            # A receipt that says its own append failed is a recorded fact, not a sign
            # that the log was damaged. Only a chain that cannot account for an audited
            # transaction is an integrity failure, so the test uses the chain verdict,
            # not the transaction-level audit_state that line above just recomputed.
            chain_reset = chain_state == "failed" and audit_info["state"] in ("ok", "missing")
            return {"commit_status": "committed", "audit_state": audit_state,
                    "integrity_failure": chain_reset
                    or audit_info["state"] in ("degraded", "integrity_failure")}
        return {"commit_status": "unknown", "audit_state": audit_state, "integrity_failure": False}

    def verify_record(self, *, node_id: str, expected_revision: int, verifier_id: str,
                      scope: str, method_allowed: bool, credential_exists: bool,
                      credential_time: int, verified_at: int) -> bool:
        with self._lock():
            self._recover_pending_transactions()
            entry = self._load_manifest_or_init()["nodes"].get(node_id)
            if entry is None or entry["active_revision"] != expected_revision:
                return False
            metap = self._meta_path(node_id, expected_revision)
            if not metap.exists():
                raise ValueError("INTEGRITY_FAILURE: missing verification subject metadata")
            meta = self._read_meta_verified(metap)
            mdp = self._md_path(node_id, expected_revision)
            if (meta["node_id"] != node_id or meta["revision"] != expected_revision
                    or meta["tenant"] != entry["tenant"] or meta["state"] != entry["state"]
                    or not mdp.exists() or _sha_bytes(mdp.read_bytes()) != meta["content_sha"]):
                raise ValueError("INTEGRITY_FAILURE: verification subject mismatch")
            proof = issue_proof(node_id=node_id, revision=expected_revision, content_sha=meta["content_sha"],
                                source_id=meta["source_attribution"]["source_id"], verifier_id=verifier_id,
                                scope=scope, method_allowed=method_allowed, credential_exists=credential_exists,
                                credential_time=credential_time, verified_at=verified_at)
            if proof is None:
                return False
            vp = self.root / "verifications" / f"{_node_dir_key(node_id)}_rev_{expected_revision:06d}.json"
            self._write_json_atomic(vp, proof, durable=False)
            return True

    def _is_verified_locked(self, node_id: str, rev: int, content_sha: str, source_id: str, required_scope: str = "restore") -> bool:
        vp = self.root / "verifications" / f"{_node_dir_key(node_id)}_rev_{rev:06d}.json"
        if not vp.exists():
            return False
        try:
            return proof_applies(self._read_json_strict(vp), node_id=node_id, revision=rev,
                                 content_sha=content_sha, source_id=source_id, required_scope=required_scope)
        except Exception:
            return False

    def _govern_locked(self, req: dict, ctx: dict, now: int, rid: str, *, fault_hook=None) -> dict:
        kind = req["kind"]
        action = kind.split(".", 1)[1]
        node_id = req["node_id"]
        fp = request_fingerprint(req)
        tok_rec, tok_corrupt = self._load_token_record(ctx["tenant"], ctx["principal"], kind, req["caller_token"])
        if tok_corrupt:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "unknown",
                "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        manifest_body = self._load_manifest_or_init()
        nodes, metas = self._build_graph_nodes(manifest_body)
        if tok_rec is not None:
            if tok_rec["fingerprint"] != fp:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                    "error_code": "TOKEN_PAYLOAD_CONFLICT", "next_action": "fix_input",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            if tok_rec["commit_status"] != "committed":
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "unknown",
                    "error_code": "RECOVERY_UNCERTAIN", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                    "historical_receipt": None, "selfcheck_aggregate": None,
                })
            can_r = can_read_with_epoch_cache(self.model, node_id, nodes, tenant=ctx["tenant"], principal=ctx["principal"], clearance=ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache)
            proj = metas[node_id]["state"] if can_r else "unknown"
            audit_norm = self._audit_status_norm(ctx["tenant"], tok_rec["receipt"])
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation",
                "outcome": "ok" if audit_norm == "ok" else "error",
                "error_code": None if audit_norm == "ok" else ("AUDIT_INCOMPLETE" if audit_norm == "missing" else "AUDIT_FAILED"),
                "next_action": "return_original" if audit_norm == "ok" else "reconcile_audit",
                "snapshot_ref": None, "policy_generation": manifest_body["policy_generation"], "records": None, "next_cursor": None,
                "target": {"commit_status": "committed", "audit": audit_norm, "projection": proj, "negative_basis": "unassessed"},
                "historical_receipt": copy.deepcopy(tok_rec["receipt"]), "selfcheck_aggregate": None,
            })

        intent_rec, intent_corrupt = self._load_intent_for_scope(ctx["tenant"], ctx["principal"], kind, req["caller_token"])
        if intent_corrupt:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "unknown",
                "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        if intent_rec is not None:
            conflict = intent_rec.get("fingerprint") != fp
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation",
                "outcome": "error" if conflict else "unknown",
                "error_code": "TOKEN_PAYLOAD_CONFLICT" if conflict else "RECOVERY_UNCERTAIN",
                "next_action": "fix_input" if conflict else "query_same_token",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None if conflict else {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                "historical_receipt": None, "selfcheck_aggregate": None,
            })
        self._require_content_audit(ctx["tenant"])
        cur_meta = metas.get(node_id)
        def verify_restore():
            return self._is_verified_locked(node_id, cur_meta["revision"], cur_meta["content_sha"],
                                            cur_meta["source_attribution"]["source_id"], "restore")

        try:
            transition = decide_govern(req, context=ctx, metadata=cur_meta, verify_restore=verify_restore)
        except ValueError as exc:
            code = str(exc)
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                "error_code": code, "next_action": {"NOT_FOUND_OR_DENIED": "authenticate", "REVISION_CONFLICT": "refresh_snapshot",
                                "STATE_CONFLICT": "refresh_snapshot"}.get(code, "fix_input"),
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })

        before_manifest = copy.deepcopy(manifest_body)
        meta_changes = []
        new_md_content = None
        new_md = None
        if action in ("forget", "restore"):
            new_state = transition[0]
            updated_meta = copy.deepcopy(cur_meta)
            updated_meta["state"] = new_state
            meta_changes.append({"revision": cur_meta["revision"], "before": copy.deepcopy(cur_meta), "after": _seal_meta(updated_meta)})
            manifest_body["content_generation"] += 1
            manifest_body["graph_epoch"] += 1
            manifest_body["nodes"][node_id]["state"] = new_state
            new_rev = cur_meta["revision"]
            sha = cur_meta["content_sha"]
            proj = new_state
        elif action == "change_policy":
            updated_meta = copy.deepcopy(cur_meta)
            updated_meta["declared_sensitivity"] = req["declared_sensitivity"]
            updated_meta["current_readers"] = sorted(set(req["reader_ceiling"]))
            meta_changes.append({"revision": cur_meta["revision"], "before": copy.deepcopy(cur_meta), "after": _seal_meta(updated_meta)})
            manifest_body["policy_generation"] += 1
            manifest_body["graph_epoch"] += 1
            new_rev = cur_meta["revision"]
            sha = cur_meta["content_sha"]
            proj = "active"
        else:  # correct_revision
            rep = req["replacement"]
            old_rev = cur_meta["revision"]
            new_rev = old_rev + 1
            sha = _sha_bytes(rep["content"].encode("utf-8"))
            edges = tuple(Edge(e["node_id"], e["relation"], e["revision"], e["content_sha"]) for e in rep["source_edges"])
            if edges:
                cand = dict(nodes)
                cand[node_id] = Node(ctx["tenant"], new_rev, sha, rep["declared_sensitivity"], frozenset(cur_meta["creation_readers"]), frozenset(rep["reader_ceiling"]), edges, False)
                if self.model.decision(node_id, cand).quarantined:
                    return validate_full_response({
                        "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "error",
                        "error_code": "INVALID_ARGUMENT", "next_action": "fix_input",
                        "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                        "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                    })
            if self._md_path(node_id, new_rev).exists() or self._meta_path(node_id, new_rev).exists():
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "mutation", "outcome": "unknown",
                    "error_code": "INTEGRITY_FAILURE", "next_action": "query_same_token",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": {"commit_status": "unknown", "audit": "unknown", "projection": "unknown", "negative_basis": "unassessed"},
                    "historical_receipt": None, "selfcheck_aggregate": None,
                })
            cond = extract_condition_space(rep["condition_space"])
            bitemp = time_bundle(rep["bitemporal"])
            new_meta = _seal_meta({
                "node_id": node_id, "revision": new_rev, "tenant": ctx["tenant"], "content_sha": sha,
                "declared_sensitivity": rep["declared_sensitivity"], "creation_readers": list(cur_meta["creation_readers"]),
                "current_readers": sorted(set(rep["reader_ceiling"])), "source_edges": copy.deepcopy(rep["source_edges"]),
                "condition_space": cond, "bitemporal": bitemp, "source_attribution": copy.deepcopy(rep["source_attribution"]),
                "created_at": cur_meta["created_at"], "session_id": cur_meta["session_id"], "state": "active",
            })
            old_meta = copy.deepcopy(cur_meta)
            old_meta["state"] = "superseded"
            meta_changes.extend([
                {"revision": new_rev, "before": None, "after": new_meta},
                {"revision": old_rev, "before": copy.deepcopy(cur_meta), "after": _seal_meta(old_meta)},
            ])
            new_md = {"revision": new_rev, "content_sha": sha}
            new_md_content = {"revision": new_rev, "content": rep["content"]}
            manifest_body["content_generation"] += 1
            manifest_body["graph_epoch"] += 1
            manifest_body["nodes"][node_id]["active_revision"] = new_rev
            manifest_body["nodes"][node_id]["state"] = "active"
            proj = "active"

        receipt = {
            "writer_id": self._writer_id,
            "commit_status": "committed", "fingerprint": fp, "node_id": node_id,
            "revision": new_rev, "content_sha": sha, "durability_actual": "process", "audit_state": "missing",
        }
        intent = self._prepare_transaction(
            req=req, ctx=ctx, now=now, fp=fp, before_manifest=before_manifest,
            after_manifest=manifest_body, meta_changes=meta_changes, new_md=new_md,
            receipt=receipt, durable=False, fault_hook=fault_hook,
        )
        receipt, audit_ok = self._run_prepared_transaction(intent, new_md_content, fault_hook=fault_hook)
        return validate_full_response({
            "version": "0.2-full", "request_id": rid, "scope": "mutation",
            "outcome": "ok" if audit_ok else "error", "error_code": None if audit_ok else "AUDIT_FAILED",
            "next_action": "return_original" if audit_ok else "reconcile_audit",
            "snapshot_ref": None, "policy_generation": manifest_body["policy_generation"],
            "records": None, "next_cursor": None,
            "target": {"commit_status": "committed", "audit": "ok" if audit_ok else "failed", "projection": proj, "negative_basis": "unassessed"},
            "historical_receipt": receipt, "selfcheck_aggregate": None,
        })

    def _selfcheck_locked(self, req: dict, rid: str) -> dict:
        from framework.api import aggregate_checks
        checks = [{"id": cid, "status": "NOT_RUN"} for cid in req["check_ids"]]
        agg = aggregate_checks(req["check_ids"], checks)
        manifest_body = self._load_manifest_or_init()
        return validate_full_response({
            "version": "0.2-full", "request_id": rid, "scope": "selfcheck",
            "outcome": "unknown",
            "error_code": "CONDITION_DEFERRED",
            "next_action": "refresh_snapshot",
            "snapshot_ref": req["snapshot_ref"], "policy_generation": manifest_body["policy_generation"],
            "records": None, "next_cursor": None, "target": None, "historical_receipt": None,
            "selfcheck_aggregate": agg,
        })

    def _read_get(self, request, context, now, request_id, current_context, current_now):
        with self._lock():
            recovered = False
            def snapshot():
                nonlocal recovered
                if not recovered:
                    self._recover_pending_transactions()
                    self._require_content_audit(context["tenant"])
                    recovered = True
                manifest = self._load_manifest_or_init()
                nodes, metadata = self._build_graph_nodes(manifest)
                return ReadSnapshot(manifest['content_generation'], manifest['policy_generation'], nodes, metadata)

            result = read_get(request, context=context, now=now, request_id=request_id,
                            snapshot=snapshot, model=self.model,
                            body=lambda key, rev: self._md_path(key, rev).read_bytes().decode('utf-8'),
                            current_context=current_context if current_context is not None else lambda: context,
                            current_now=current_now if current_now is not None else lambda: now)
            if result["outcome"] == "ok":
                self._require_content_audit(context["tenant"])
            return result

    def _search_candidates(self, req, ctx, now, manifest, nodes, metas, offset, trusted_session_id=None,
                           *, visible=None, matches=None):
        idx = self._load_valid_index(manifest)
        tie_key = _allocation_order if visible is not None else None
        if visible is not None:
            # Scope before picking days or truncating a bucket. Keep the full
            # graph for all subsequent authorization and delivery checks.
            bucket_maps = build_bucket_maps(visible, tie_key=tie_key)
        else:
            indexed_bucket_maps = self._load_valid_bucket_maps(manifest)
            authoritative_bucket_maps = build_bucket_maps(metas)
            # Self-hash is not authentication: require the full projection to equal verified metadata.
            bucket_maps = (indexed_bucket_maps if indexed_bucket_maps == authoritative_bucket_maps
                           else authoritative_bucket_maps)
        day_evidence = (_visible_day_evidence(
            bucket_maps, metas, nodes, self.model, ctx, req,
            idx.get("evidence_inverted") if idx is not None else None)
            if early_intent(req["query"]) else {})
        bucket_rows = candidate_ids(
            bucket_maps, trusted_session_id, now, tenant=ctx["tenant"], metadata=metas,
            query=req["query"], day_evidence=day_evidence, tie_key=tie_key)
        # Self-hashed sidecars are not authenticated. Verify every membership against meta truth.
        bucket_rows = [(key, label) for key, label in bucket_rows
                       if key in metas and metas[key].get("tenant") == ctx["tenant"]
                       and metas[key].get("state") == "active"
                       and ((label == "session" and trusted_session_id is not None
                             and metas[key].get("session_id") == trusted_session_id)
                            or (label.startswith("day:")
                                and local_day(metas[key].get("created_at")) == label[4:]))]
        bodies = {}

        def ranking_body(key, revision):
            text = self._md_path(key, revision).read_bytes().decode("utf-8")
            bodies[key] = text
            return text

        view = ReadSnapshot(manifest["content_generation"], manifest["policy_generation"], nodes, metas)
        selected_fill_days = set()
        if early_intent(req["query"]):
            selected_fill_days = {label[4:] for _key, label in bucket_rows if label.startswith("day:")}
        else:
            selected_fill_days = {label[4:] for _key, label in bucket_rows
                                  if label.startswith("day:") and label[4:] in explicit_query_dates(req["query"], now)}
        if visible is not None and idx is not None:
            # An unresolved condition must not make a physical-ID probe
            # distinguishable from a miss. Never fetch that candidate's body.
            postings = {term: [key for key in idx["inverted"].get(term, ()) if key in visible]
                        for term in wordset(req["query"])}
            idx = dict(idx, inverted=postings)
        page = read_search(req, context=ctx, now=now, view=view, postings=None if idx is None else idx["inverted"],
                           body=ranking_body, model=self.model, offset=offset,
                           bucket_candidates=bucket_rows, selected_fill_days=selected_fill_days,
                           body_only=visible is not None or matches is not None, tie_key=tie_key,
                           matches=matches)
        return page, bodies

    def _read_locked(self, req: dict, ctx: dict, now: int, rid: str, *, trusted_session_id=None,
                     current_context_provider=None, current_now_provider=None) -> dict:
        self._require_content_audit(ctx["tenant"])
        manifest_body = self._load_manifest_or_init()
        if ctx["policy_generation"] != manifest_body["policy_generation"]:
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "error",
                "error_code": "POLICY_CHANGED", "next_action": "refresh_snapshot",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })

        nodes, metas = self._build_graph_nodes(manifest_body)
        kind = req["kind"]
        cond_q = extract_condition_space(req["condition_query"])
        time_q = {req["time_axis"]: req["time_point"]}
        snap_id = f"snap-{manifest_body['content_generation']}-{manifest_body['policy_generation']}"
        query_params = {k: v for k, v in req.items() if k != "cursor"}
        matches = None
        if kind == "Read.search" and self._word_filter is not None:
            matches = self._word_filter(req["query"])
            query_params["match_mode"] = "words-v1"
        if trusted_session_id is not None:
            query_params["trusted_session_id_sha"] = hashlib.sha256(trusted_session_id.encode("utf-8")).hexdigest()
        q_sha = _sha_obj(query_params)
        visible = None
        cursor_snapshot = snap_id
        if self._hosted_search and kind == "Read.search":
            visible = {
                key: meta for key, meta in metas.items()
                if self.model.can_read(key, nodes, tenant=ctx["tenant"], principal=ctx["principal"],
                                       clearance=ctx["clearance"])
                and condition_match(meta["condition_space"], cond_q) == "MATCH"
                and bitemporal_match(meta["bitemporal"], time_q) == "MATCH"
            }
            # Only the continuation binding changes. In-flight emission still
            # checks both complete snapshots under the store lock.
            cursor_snapshot = _sha_obj({key: [meta["revision"], meta["content_sha"]]
                                        for key, meta in visible.items()})
        cursor_sha = None

        if "cursor" in req:
            c_tok = req["cursor"]
            cursor_sha = hashlib.sha256(c_tok.encode("utf-8")).hexdigest()
            binding = {
                "tenant": ctx["tenant"], "principal": ctx["principal"], "read_kind": kind,
                "query_sha": q_sha, "snapshot": cursor_snapshot, "policy_generation": manifest_body["policy_generation"],
            }
            # Cursors are carried between processes (CLI runs one per call, and a
            # restarted adapter starts empty), so the page offset travels inside the
            # token instead of a process-local dict. The binding fields stay hashed
            # with it, so a token cannot be replayed against another query.
            offset = decode_cursor(c_tok, binding, now)
            if offset is None:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "error",
                    "error_code": "POLICY_CHANGED", "next_action": "refresh_snapshot",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
        else:
            offset = 0

        def _can_read(nid: str, c_ctx: dict) -> bool:
            return can_read_with_epoch_cache(
                self.model, nid, nodes, tenant=c_ctx["tenant"], principal=c_ctx["principal"],
                clearance=c_ctx["clearance"], graph_epoch=manifest_body["graph_epoch"], cache=self.cache,
            )

        if kind == "Read.search":
            page, bodies = self._search_candidates(req, ctx, now, manifest_body, nodes, metas, offset,
                                                   trusted_session_id=trusted_session_id, visible=visible,
                                                   matches=matches)
            if page.error is not None:
                action = "fix_input" if page.error == "CONDITION_DEFERRED" else "refresh_snapshot"
                return validate_full_response(dict(version="0.2-full", request_id=rid, scope="read", outcome="error",
                    error_code=page.error, next_action=action, snapshot_ref=None, policy_generation=None, records=None,
                    next_cursor=None, target=None, historical_receipt=None, selfcheck_aggregate=None))
            page_ids = [locator["id"] for locator in page.locators]
            has_more, limit = page.has_more, req["limit"]
        else:
            root_id = req["node_id"]
            if not _can_read(root_id, ctx):
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "error",
                    "error_code": "NOT_FOUND_OR_DENIED", "next_action": "authenticate",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })
            frontier = {root_id}
            collected = []
            for _ in range(req["depth"]):
                nxt = set()
                for cur_id in sorted(frontier):
                    for e in nodes[cur_id].edges:
                        if _can_read(e.target, ctx) and e.target not in collected:
                            collected.append(e.target)
                            nxt.add(e.target)
                frontier = nxt
            authorized_ids = collected
            limit = req["limit"]

            matched_ids = []
            saw_defer = False
            bodies: dict[str, str] = {}
            for nid in authorized_ids:
                meta = metas[nid]
                cv = condition_match(meta["condition_space"], cond_q)
                tv = bitemporal_match(meta["bitemporal"], time_q)
                if cv == "NO_MATCH" or tv == "NO_MATCH":
                    continue
                if cv == "DEFER" or tv == "DEFER":
                    saw_defer = True
                    continue
                matched_ids.append(nid)
                bodies[nid] = self._md_path(nid, meta["revision"]).read_text(encoding="utf-8")

            if saw_defer:
                return validate_full_response({
                    "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "error",
                    "error_code": "CONDITION_DEFERRED", "next_action": "fix_input",
                    "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                    "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
                })

            page_ids = matched_ids[offset:offset + limit]
            has_more = offset + limit < len(matched_ids)

        out_records = []
        for nid in page_ids:
            meta = metas[nid]
            loc = {"id": nid, "revision": meta["revision"], "content_sha": meta["content_sha"]}
            prov = None
            if req["include_provenance"]:
                redacted = sum(1 for e in nodes[nid].edges if not _can_read(e.target, ctx))
                prov = {
                    "source_kind": meta["source_attribution"]["source_kind"],
                    "source_id": meta["source_attribution"]["source_id"],
                    "redacted_edges": redacted,
                }
            out_records.append(build_untrusted_record(loc, bodies[nid], prov))

        next_cursor_tok = None
        if has_more and kind in ("Read.search", "Read.expand"):
            c_obj = {
                "tenant": ctx["tenant"], "principal": ctx["principal"], "read_kind": kind,
                "query_sha": q_sha, "snapshot": cursor_snapshot, "policy_generation": manifest_body["policy_generation"],
                "expires_at": ctx["expires_at"],
            }
            next_cursor_tok = encode_cursor(c_obj, offset + limit, ctx["expires_at"])

        prelim = {
            "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "ok",
            "error_code": None, "next_action": "none",
            "snapshot_ref": snap_id, "policy_generation": manifest_body["policy_generation"],
            "records": out_records, "next_cursor": next_cursor_tok,
            "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
        }
        resp_sha = _sha_obj(prelim)
        prepared_binding = binding_shape({
            "context": copy.deepcopy(ctx),
            "snapshot": {"id": snap_id, "content_generation": manifest_body["content_generation"], "policy_generation": manifest_body["policy_generation"], "expires_at": ctx["expires_at"]},
            "read_kind": kind, "query_sha": q_sha, "response_sha": resp_sha, "cursor_sha": cursor_sha,
        })
        live_manifest = self._load_manifest_or_init()
        live_nodes, _ = self._build_graph_nodes(live_manifest)
        live_ctx = context_shape(current_context_provider() if current_context_provider is not None else ctx)
        live_now = current_now_provider() if current_now_provider is not None else now
        live_binding = binding_shape({
            "context": live_ctx,
            "snapshot": {"id": f"snap-{live_manifest['content_generation']}-{live_manifest['policy_generation']}", "content_generation": live_manifest["content_generation"], "policy_generation": live_manifest["policy_generation"], "expires_at": live_ctx["expires_at"]},
            "read_kind": kind, "query_sha": q_sha, "response_sha": resp_sha, "cursor_sha": cursor_sha,
        })
        reauth_ok = all(
            can_read_with_epoch_cache(
                self.model, rec["locator"]["id"], live_nodes, tenant=live_ctx["tenant"],
                principal=live_ctx["principal"], clearance=live_ctx["clearance"],
                graph_epoch=live_manifest["graph_epoch"], cache=self.cache,
            )
            for rec in out_records
        )
        if not emit_allowed(prepared_binding, live_binding, live_now, True, reauth_ok, True):
            return validate_full_response({
                "version": "0.2-full", "request_id": rid, "scope": "read", "outcome": "error",
                "error_code": "POLICY_CHANGED", "next_action": "refresh_snapshot",
                "snapshot_ref": None, "policy_generation": None, "records": None, "next_cursor": None,
                "target": None, "historical_receipt": None, "selfcheck_aggregate": None,
            })
        self._require_content_audit(ctx["tenant"])
        return validate_full_response(prelim)
