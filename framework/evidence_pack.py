"""Two-channel Read projection for a single trusted, stable snapshot.

The host owns the search, private-domain policy, revision-bound labels and
snapshot lifetime. No caller-supplied role or score can authorize a read.
"""

from copy import deepcopy

from framework.api import _json_domain, _validate
from framework.contracts import (
    _load_cached_schema,
    build_untrusted_record,
    validate_v2_request,
)
from framework.read_edges import read_edges
from framework.review_bundle import identifier
from framework.security import context_shape, integer
from framework.spec import canonical, digest

ROLES = {"human": "user", "agent": "assistant", "document": "document", "tool": "tool"}
DERIVED = ("summary", "profile", "status")
CHANNELS = ("raw", "derived")


def _pin(locator):
    return {
        "node_id": locator["id"],
        "revision": locator["revision"],
        "content_sha": locator["content_sha"],
    }


def _provenance(value, schema):
    _json_domain(value)
    _validate(value, schema["$defs"]["provenance"], schema)
    kind, sources = value["source_kind"], value["derived_from"]
    if (
        kind not in CHANNELS
        or (kind == "derived") != bool(sources)
        or len({pin["node_id"] for pin in sources}) != len(sources)
        or any(pin["node_id"] == value["locator"]["node_id"] for pin in sources)
        or (kind == "derived") != (value["speech"] in DERIVED)
        or not all(identifier(value[k]) for k in ("anchor", "source_id"))
        or not all(identifier(p["node_id"]) for p in [value["locator"], *sources])
    ):
        raise ValueError("UNVERIFIED_SOURCE")


def _statement(p):
    return p["position"] != "uncertain" and p["speech"] == "statement" and p["role"] != "assistant"


def _unverified(p):
    return p["position"] == "uncertain" or (
        p["source_kind"] == "raw" and not _statement(p) and p["speech"] != "superseded"
    )


def _conflicts(rows, nodes=None):
    positions = {}
    active = {}
    for row in rows:
        p = row["provenance"]
        if _statement(p) or (p["source_kind"] == "derived" and p["position"] != "uncertain"):
            positions.setdefault(p["anchor"], set()).add(p["position"])
            active[p["locator"]["node_id"]] = p["anchor"]
    # Preserve a registered contradiction even if both labels predict the same side.
    edges = {
        anchor
        for key, anchor in active.items()
        if nodes is not None
        for e in nodes[key].edges
        if e.relation == "contradicting" and active.get(e.target) == anchor
    }
    return edges | {key for key, sides in positions.items() if len(sides) > 1}


def _take(records, limit):
    """Independent canonical UTF-8 allotment per lane, including its separators."""
    chosen = []
    for row in records:
        cost = len(canonical(row)) + bool(chosen)
        if cost <= limit and len(chosen) < 64:
            chosen.append(row)
            limit -= cost
    return chosen


def _project(schema, nodes, anchors, raw, derived, gaps, disputed):
    # If a cutoff would suppress one side, withhold both. Keep the truncation gap.
    conflicts = _conflicts(raw + derived, nodes)
    incomplete = disputed - conflicts
    raw = [r for r in raw if r["provenance"]["anchor"] not in incomplete]
    derived = [r for r in derived if r["provenance"]["anchor"] not in incomplete]
    covered = {r["provenance"]["anchor"] for r in raw if _statement(r["provenance"])}
    missing = [key for key in anchors if key not in covered]
    gaps = set(gaps)
    if not raw:
        gaps.add("raw_unavailable")
    if missing:
        gaps.add("missing_anchor")
    if conflicts:
        gaps.add("conflict")
    props = schema["properties"]
    packet = {k: props[k]["const"] for k in ("version", "truth_assurance", "reading_contract")}
    return dict(
        packet,
        anchors=list(anchors),
        raw=raw,
        derived=derived,
        raw_available=bool(raw),
        missing_anchors=missing,
        conflicts=[k for k in anchors if k in conflicts],
        coverage_gaps=sorted(gaps),
        coverage_certified=not gaps,
        decision="DEFER" if gaps else "COVERED",
    )


class EvidenceView:
    """Use only inside one host read section. Reopen on every expansion or policy change."""

    def __init__(self, query, *, context, now, view, model, body, private_access=None):
        self.actor = context_shape(context)
        if not integer(now) or now >= self.actor["expires_at"]:
            raise ValueError("AUTH_REQUIRED")
        if self.actor["policy_generation"] != view.policy_generation:
            raise ValueError("POLICY_CHANGED")
        if type(query) is not dict or set(query) != {
            "condition_query",
            "time_axis",
            "time_point",
        }:
            raise ValueError("INVALID_EVIDENCE_QUERY")
        self.request = validate_v2_request(
            dict(query, kind="Read.get", node_id="selector", include_provenance=False)
        )
        self.view, self.body, self.private_access = view, body, private_access
        self.args = {"context": self.actor, "now": now, "view": view, "model": model}
        self.schema = _load_cached_schema("spec/evidence_pack.schema.json")

    def _read(self, key, originals, *, parent=False):
        """Return None for a suppressed row. Invalid *visible* material must block coverage."""
        if key in originals:
            return originals[key]
        meta = self.view.metadata.get(key, {})
        domain = meta.get("domain")
        if domain != "public" and not (
            domain == "private"
            and self.private_access is not None
            and self.private_access(deepcopy(self.actor), key) is True
        ):
            return None
        result = read_edges(dict(self.request, node_id=key), **self.args)
        if result.get("error") == "CONDITION_DEFERRED":
            raise ValueError("UNVERIFIED_CONDITION")
        if "locator" not in result:
            return None
        source = meta.get("source_attribution")
        p = meta.get("evidence")
        _provenance(p, self.schema)
        if (
            p["locator"] != _pin(result["locator"])
            or type(source) is not dict
            or source.get("source_id") != p["source_id"]
            or ROLES.get(source.get("source_kind")) != p["role"]
        ):
            raise ValueError("UNBOUND_SOURCE")

        edges = self.view.nodes[key].edges
        pins = [
            {"node_id": e.target, "revision": e.revision, "content_sha": e.content_sha}
            for e in edges
            if e.relation == "derived"
        ]
        if p["derived_from"] != pins or (parent and pins) or any(e.relation == "unknown" for e in edges):
            raise ValueError("UNBOUND_LINEAGE")
        # Validate each pinned original, even when it isn't a search hit. A
        # filtered parent suppresses the derivative without disclosing its id.
        for pin in pins:
            original = self._read(pin["node_id"], originals, parent=True)
            if original is None:
                return None
            if original["provenance"]["locator"] != pin:
                raise ValueError("STALE_LINEAGE")
        locator = result["locator"]
        record = build_untrusted_record(locator, self.body(key, locator["revision"]), p)
        row = {k: record[k] for k in ("provenance", "body", "content_type")}
        if not pins:
            originals[key] = row
        return row

    def pack(self, anchors, scores, *, complete, total_bytes, raw_bytes, derived_bytes):
        """Rank authorized hits in separate lanes. The entire wire packet counts."""
        if (
            type(anchors) is not tuple
            or not 1 <= len(anchors) <= 32
            or not all(map(identifier, anchors))
            or len(set(anchors)) != len(anchors)
            or type(scores) is not dict
            or not all(map(identifier, scores))
            or not all(map(integer, scores.values()))
            or type(complete) is not bool
            or not all(map(integer, (total_bytes, raw_bytes, derived_bytes)))
        ):
            raise ValueError("INVALID_EVIDENCE_PLAN")
        # Shared only within this call. No previous body can authorize a fresh request.
        originals = {}
        lanes = {k: [] for k in CHANNELS}
        gaps = set() if complete else {"retrieval_incomplete"}
        for key, score in scores.items():
            try:
                row = self._read(key, originals)
            except (ValueError, OSError, KeyError, TypeError):
                gaps.add("unverified")
                continue
            if row is None:
                continue
            p = row["provenance"]
            if p["anchor"] not in anchors:
                continue
            if _unverified(p):
                gaps.add("unverified")
            lanes[p["source_kind"]].append((-score, key, row))

        raw, derived = ([r for _, _, r in sorted(lanes[k])] for k in CHANNELS)
        disputed = _conflicts(raw + derived, self.view.nodes)
        left = _take(raw, min(raw_bytes, total_bytes))
        right = _take(derived, min(derived_bytes, total_bytes))
        if len(left) < len(raw) or len(right) < len(derived):
            gaps.add("budget_truncated")
        while True:
            packet = _project(self.schema, self.view.nodes, anchors, left, right, gaps, disputed)
            if len(canonical(packet)) <= total_bytes:
                _json_domain(packet)
                _validate(packet, self.schema, self.schema)
                return packet
            # Even the reading contract, provenance, gaps and separators cost bytes.
            if not left and not right:
                raise ValueError("ENVELOPE_DOES_NOT_FIT")
            (right or left).pop()
            gaps.add("budget_truncated")

    def expand(self, provenance):
        """A receipt grants no access. Match all provenance fields on a fresh view."""
        try:
            _provenance(provenance, self.schema)
            row = self._read(provenance["locator"]["node_id"], {})
            if row is not None and row["provenance"] == provenance:
                return row
        except (ValueError, OSError, KeyError, TypeError):
            pass
        return None

    def migrate_0112(self, legacy, *, binding=None):
        """Only an independently supplied current binding may suggest a new candidate."""
        defer = {
            "source_kind": "unknown",
            "decision": "DEFER",
            "coverage_certified": False,
        }
        if type(legacy) is not dict:
            return defer
        try:
            _json_domain(legacy)
        except ValueError:
            return defer
        current = self.expand(binding)
        if current is None:
            return defer
        p = current["provenance"]
        if (
            legacy.get("role") != p["role"]
            or legacy.get("source") != p["source_id"]
            or legacy.get("body") != current["body"]
            or legacy.get("source_kind", p["source_kind"]) != p["source_kind"]
            or canonical(legacy.get("derived_from")) != canonical(p["derived_from"])
        ):
            return defer
        return {
            "source_kind": p["source_kind"],
            "decision": "RECHECK",
            "provenance": p,
            "coverage_certified": False,
        }


def receipt(packet):
    """Payload-free inventory, not a signature or a reusable authorization."""
    schema = _load_cached_schema("spec/evidence_pack.schema.json")
    _json_domain(packet)
    _validate(packet, schema, schema)
    if (
        not packet["anchors"]
        or packet["raw_available"] != bool(packet["raw"])
        or packet["coverage_certified"] != (not packet["coverage_gaps"])
        or packet["coverage_certified"] != (packet["decision"] == "COVERED")
    ):
        raise ValueError("INVALID_COVERAGE")
    items = []
    for lane in CHANNELS:
        for row in packet[lane]:
            p = row["provenance"]
            _provenance(p, schema)
            if lane != p["source_kind"] or p["anchor"] not in packet["anchors"]:
                raise ValueError("INVALID_CHANNEL")
            build_untrusted_record(p["locator"], row["body"])
            items.append(deepcopy(p))
    # Out-of-packet originals still require an authorized live view. The pins
    # inside one snapshot must agree even when the original was not selected.
    included = {p["locator"]["node_id"]: p for p in items}
    pinned = {}
    for p in items:
        for pin in p["derived_from"]:
            node_id = pin["node_id"]
            parent = included.get(node_id)
            if pinned.setdefault(node_id, pin) != pin or (
                parent and (parent["source_kind"] != "raw" or parent["locator"] != pin)
            ):
                raise ValueError("INCONSISTENT_LINEAGE")

    covered = {p["anchor"] for p in items if _statement(p)}
    missing = [k for k in packet["anchors"] if k not in covered]
    gaps = set(packet["coverage_gaps"])
    if (
        len(included) != len(items)
        or not _conflicts(packet["raw"] + packet["derived"]).issubset(packet["conflicts"])
        or packet["missing_anchors"] != missing
        or bool(missing) != ("missing_anchor" in gaps)
        or bool(packet["raw"]) == ("raw_unavailable" in gaps)
        or bool(packet["conflicts"]) != ("conflict" in gaps)
        or not set(packet["conflicts"]).issubset(packet["anchors"])
        or (any(map(_unverified, items)) and "unverified" not in gaps)
    ):
        raise ValueError("INVALID_COVERAGE")
    sizes = {k: len(canonical(packet[k])) - 2 for k in CHANNELS}
    total = len(canonical(packet))
    result = {
        "version": packet["version"],
        "truth_assurance": packet["truth_assurance"],
        "packet_sha": digest(packet),
        "items": items,
        "total_bytes": total,
        "raw_bytes": sizes["raw"],
        "derived_bytes": sizes["derived"],
        "envelope_bytes": total - sum(sizes.values()),
    }
    _validate(result, schema["$defs"]["receipt"], schema)
    return result
