"""Host-only review of explicitly annotated synthetic records. No new wire contract."""

from contextlib import ExitStack
from dataclasses import asdict, dataclass, replace

from framework.conditions import bitemporal_match, condition_match, condition_space
from framework.evidence_review import (
    Assessment,
    Claim,
    Evidence,
    Ref,
    Rule,
    WorkingSet,
    assess,
    pack,
    validate_rules,
)
from framework.migration import instant
from framework.review_bundle import UNITS, Budget, Node, Part, identifier, read_bundle
from framework.security import context_shape, integer
from framework.spec import digest
from shadow_runtime.durability import LockBusyError
from shadow_runtime.store import ShadowMarkdownStore, _AuditBlocked
from shadow_runtime.surface import _pending_transaction_count

SCOPE_KEYS = frozenset(("project", "subject", "object", "audience", "purpose"))
LABELS = frozenset(
    ("review.unit", "review.event", "review.version", "review.clock", "review.claim", "review.stance")
)


@dataclass(frozen=True)
class Request:
    """Supplied by a trusted fixture, never parsed from a memory body."""

    event: str
    version: int
    condition: dict
    valid_at: str
    known_at: str
    units: tuple[str, ...]
    nodes: tuple[Node, ...]
    goal: Claim
    rules: tuple[Rule, ...]
    limit: int
    complete: bool = False
    present: tuple[Ref, ...] = ()


@dataclass(frozen=True)
class Draft:
    binding: str
    checked_at: int
    parts: tuple[Part, ...]
    assessment: Assessment
    context: WorkingSet

    @property
    def reads(self):
        return self.parts[0].reads

    @property
    def ready(self):
        return (
            self.parts[0].state in ("found", "partial")
            and self.assessment.status == "ready"
            and self.context.status != "blocked"
        )


@dataclass(frozen=True)
class Decision:
    status: str
    reads: int
    sources: tuple[Ref, ...] = ()


class ReviewUnavailable(PermissionError):
    """No references leave a failed review. Already attempted reads remain charged."""

    def __init__(self, reads):
        super().__init__("REVIEW_UNAVAILABLE")
        self.reads = reads


def _binding(provider, clock):
    actor, request = provider()
    actor = context_shape(actor)
    now = clock()
    if not integer(now) or now >= actor["expires_at"] or request is None:
        raise PermissionError("REVIEW_UNAVAILABLE")
    if (
        type(request) is not Request
        or not identifier(request.event)
        or not integer(request.version)
        or not request.version
        or not integer(request.limit)
        or type(request.units) is not tuple
        or any(u not in UNITS for u in request.units)
        or type(request.present) is not tuple
        or any(type(r) is not Ref for r in request.present)
    ):
        raise ValueError("INVALID_REVIEW")
    condition = condition_space(request.condition)
    attrs = condition["attributes"]
    if (
        not SCOPE_KEYS <= attrs.keys()
        or LABELS & attrs.keys()
        or any(not identifier(attrs[k]) for k in SCOPE_KEYS)
    ):
        raise ValueError("INVALID_REVIEW_SCOPE")
    instant(request.valid_at)
    instant(request.known_at)
    return actor, replace(request, condition=condition), now


def _project(unit, request, records):
    """Only sees current, authorized records for this unit and event version."""
    items = []
    query = request.condition
    points = {"observed": request.known_at, "effective": request.valid_at}
    for ref, meta in records:
        attrs = meta["condition_space"]["attributes"]
        if any(attrs.get(k) != query["attributes"][k] for k in SCOPE_KEYS):
            continue
        conditions = condition_match(meta["condition_space"], query)
        times = meta["bitemporal"]
        if conditions == "NO_MATCH":
            continue
        # Legacy observed times can describe an observation rather than acquisition.
        if attrs.get("review.clock") != "learned" or times["observed"]["start"]["state"] != "instant":
            return "invalid", ()
        when = bitemporal_match(times, points)
        if when == "NO_MATCH":
            continue
        source = meta["source_attribution"]["source_id"]
        name, stance = attrs.get("review.claim"), attrs.get("review.stance")
        if (
            when != "MATCH"
            or conditions != "MATCH"
            or not identifier(name)
            or not identifier(source)
            or stance not in ("support", "refute")
            or attrs.keys() != LABELS | query["attributes"].keys()
        ):
            return "invalid", ()
        items.append(Evidence(ref, source, Claim(unit, name), stance == "support", digest(times)))
    return ("found", tuple(items)) if items else ("unknown", ())


def _views_locked(store, actor, request):
    # Ordinary reads can recover interrupted writes. This side path must not do so.
    if any(_pending_transaction_count(store.root)):
        raise PermissionError("RECOVERY_REQUIRED")
    store._require_content_audit(actor["tenant"])
    manifest = store._load_manifest_or_init()
    if manifest["policy_generation"] != actor["policy_generation"]:
        raise PermissionError("REVIEW_UNAVAILABLE")
    nodes, metadata = store._build_graph_nodes(manifest)
    views = {u: [] for u in request.units}
    for key in sorted(nodes):
        if not store.model.can_read(
            key, nodes, tenant=actor["tenant"], principal=actor["principal"], clearance=actor["clearance"]
        ):
            continue
        meta = metadata[key]
        attrs = meta["condition_space"]["attributes"]
        role = attrs.get("review.unit")
        if (
            role in views
            and attrs.get("review.event") == request.event
            and attrs.get("review.version") == str(request.version)
        ):
            node = nodes[key]
            views[role].append((Ref(key, node.revision, node.content_sha), meta))
    return views


def review_file(store, *, binding_provider, clock, budget: Budget, earliest=0):
    """Return an internal draft. A fresh call is required before releasing citations."""
    if type(store) is not ShadowMarkdownStore or not store.synthetic:
        raise ValueError("SYNTHETIC_FILE_STORE_REQUIRED")
    try:
        actor, request, start = _binding(binding_provider, clock)
    except PermissionError:
        raise ReviewUnavailable(0) from None
    if not integer(earliest) or start < earliest:
        raise ReviewUnavailable(0)
    validate_rules(request.goal, request.rules, request.complete)
    with ExitStack() as stack:
        views = None
        reads = 0

        def read(unit):
            nonlocal views, reads
            reads += 1
            if unit not in request.units:
                return "unavailable", ()
            if views is None:
                try:
                    stack.enter_context(store._lock())
                    views = _views_locked(store, actor, request)
                except (OSError, ValueError, TypeError, KeyError, LockBusyError, _AuditBlocked):
                    raise ReviewUnavailable(reads) from None
            try:
                return _project(unit, request, views[unit])
            except (ValueError, TypeError, KeyError):
                return "invalid", ()

        parts = read_bundle(request.nodes, budget, read)
        items = tuple(dict.fromkeys(item for part in parts for item in part.items))
        relevant = {request.goal, *(c for rule in request.rules for c in rule.requires)}
        checked = {
            n.unit
            for n, part in zip(request.nodes, parts)
            if part.state in ("found", "unknown") and n.unit in UNITS
        }
        complete = request.complete and all(claim.unit in checked for claim in relevant)
        assessment = assess(
            request.goal, request.rules, items, complete=complete, remaining=budget.available - parts[0].reads
        )
        context = pack(items, relevant, present=request.present, limit=request.limit)
        try:
            current, live_request, end = _binding(binding_provider, clock)
        except PermissionError:
            raise ReviewUnavailable(reads) from None
        if current != actor or live_request != request or end < start:
            raise ReviewUnavailable(reads)
        binding = digest([actor, asdict(request), [asdict(p) for p in parts]])
        return Draft(binding, end, parts, assessment, context)


def confirm_file(store, draft, *, binding_provider, clock, budget: Budget):
    """Recompute under a separate read budget. No body, internal path or effect claim."""
    try:
        current = review_file(
            store, binding_provider=binding_provider, clock=clock, budget=budget, earliest=draft.checked_at
        )
    except ReviewUnavailable as exc:
        return Decision("blocked", exc.reads)
    if any(part.state == "budget" for part in current.parts) and not current.ready:
        return Decision("blocked", current.reads)
    if current.binding != draft.binding:
        return Decision("refresh", current.reads)
    if not current.ready:
        return Decision("blocked", current.reads)
    return Decision("eligible", current.reads, current.context.present + current.context.added)
