"""Current, synthetic Read.get evidence for a host-reviewed plain-text reply.

The host maps source IDs to immutable locators, certifies coverage for the
specified store snapshot and provides a live actor, listener set and clock.
The adapter neither extracts truth from bodies nor authenticates the host.
"""

from dataclasses import asdict, dataclass
from datetime import UTC, datetime

from framework.evidence_review import Ref
from framework.memory_use import Request, Review, Snapshot, review
from framework.review_bundle import identifier
from framework.security import context_shape, integer
from shadow_runtime.store import ShadowMarkdownStore
from shadow_runtime.surface import get_request


@dataclass(frozen=True)
class Sources:
    request: Request
    snapshot: Snapshot
    snapshot_ref: str
    pins: tuple[tuple[str, Ref], ...]

    def __post_init__(self):
        if (
            type(self.request) is not Request
            or type(self.snapshot) is not Snapshot
            or not identifier(self.snapshot_ref)
            or type(self.pins) is not tuple
            or any(
                type(p) is not tuple
                or len(p) != 2
                or not identifier(p[0])
                or type(p[1]) is not Ref
                for p in self.pins
            )
            or len(dict(self.pins)) != len(self.pins)
            or {source for source, _ in self.pins}
            != {r.source for r in self.snapshot.records}
            or any(r.scope != self.request.scope for r in self.snapshot.records)
        ):
            raise ValueError("INVALID_USE_SOURCES")


def _now(clock, request, actor, earliest):
    now = clock()
    if not integer(now) or not earliest <= now < actor["expires_at"]:
        raise ValueError("UNAVAILABLE")
    moment = datetime.fromtimestamp(now, UTC)
    if moment.date() != request.today:
        raise ValueError("UNAVAILABLE")
    return now, moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(store, actor, bundle, provider, clock):
    last = 0

    def live_actor():
        current, fresh = provider()
        if (
            fresh != bundle
            or type(fresh) is not Sources
            or context_shape(current) != actor
        ):
            raise ValueError("UNAVAILABLE")
        return actor

    def live_now():
        nonlocal last
        last, _ = _now(clock, bundle.request, actor, last)
        return last

    for source, ref in bundle.pins:
        last, at = _now(clock, bundle.request, actor, last)
        query = get_request(ref.id, at)
        query["include_provenance"] = True
        result = store.execute(
            query,
            actor,
            last,
            current_context_provider=live_actor,
            current_now_provider=live_now,
        )
        if (
            result["outcome"] != "ok"
            or result["snapshot_ref"] != bundle.snapshot_ref
            or len(result["records"] or ()) != 1
        ):
            return False
        row = result["records"][0]
        if (
            row["locator"] != asdict(ref)
            or row["body_sha"] != ref.content_sha
            or row["provenance"]["source_id"] != source
        ):
            return False
    live_actor()
    live_now()
    return True


def review_file(store, *, binding_provider, clock, max_reads):
    """Owner-only review. Budget counts unique source reads per invocation."""
    if type(store) is not ShadowMarkdownStore or not store.synthetic:
        raise ValueError("SYNTHETIC_FILE_STORE_REQUIRED")
    if not integer(max_reads):
        raise ValueError("INVALID_READ_BUDGET")
    try:
        actor, bundle = binding_provider()
        actor = context_shape(actor)
        if type(bundle) is not Sources:
            return Review("unavailable")
        req = bundle.request
        if (actor["tenant"], actor["principal"]) != (
            req.scope.project,
            req.scope.subject,
        ):
            return Review("unavailable")
        # Reject missing consent and incomplete coverage before spending a read.
        decision = review(req, bundle.snapshot)
        if decision.status != "ready":
            # Do not reveal source identifiers or evidence details before reauthorization.
            return Review("unavailable")
        if len(bundle.pins) > max_reads:
            return Review("read_budget")
        if not bundle.pins or not _read(store, actor, bundle, binding_provider, clock):
            return Review("unavailable")
        return decision
    except (OSError, ValueError, TypeError, KeyError, OverflowError):
        return Review("unavailable")


def release_file(store, candidate, *, binding_provider, clock, max_reads):
    """Fresh point-in-time check only. Does not send, enqueue or perform an action."""
    if type(candidate) is not str:
        return None
    decision = review_file(
        store, binding_provider=binding_provider, clock=clock, max_reads=max_reads
    )
    if decision.status == "ready" and decision.text == candidate:
        return decision.text
    return None
