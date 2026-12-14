"""隔离合成原型：三类记忆逻辑视图与预算组合；无持久化、无网络、无真实身份。"""
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from types import MappingProxyType
from math import isfinite
import json
from typing import Any, Mapping, Sequence

STATUSES = {"found", "unknown", "unavailable", "invalid", "budget", "partial", "blocked", "conflict"}
_ROLE_SPECIFIC_FIELDS = {
    "library": frozenset({"claim", "conditions", "method", "evidence_refs", "counterexample_refs", "non_applicable"}),
    "diary": frozenset({"observed", "occurred_at", "observed_at", "effective_at", "payload", "supersedes", "planned_cost", "actual_cost", "incomplete_items"}),
    "contacts": frozenset({"proposal", "source", "subject_ref", "statement", "responsibility_scope", "fulfillment_evidence_refs", "correction_of"}),
}
_ROLE_RECORD_KINDS = {
    "library": frozenset({"reusable_claim"}),
    "diary": frozenset({"observation", "inference", "plan", "action", "result", "correction", "handoff"}),
    "contacts": frozenset({"self_report", "interaction", "proposal", "commitment", "fulfillment", "correction"}),
}
_SCHEMA_PATH = Path(__file__).with_name("记忆记录_schema_v0.1.json")


@cache
def _candidate_validator():
    """Keep ordinary synthetic reads independent of the optional schema adapter."""
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise RuntimeError("candidate schema requires the isolated-memory extra") from exc
    checker = FormatChecker()
    if "date-time" not in checker.checkers:
        raise RuntimeError("date-time validation requires the isolated-memory extra")
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=checker)

@dataclass(frozen=True)
class AdaptedRecord:
    record: Mapping[str, Any]
    legacy_keys: Mapping[str, Any]
    unmapped_fields: tuple[str, ...]

def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value

def _normalize_json(value: Any, path: str = "$") -> Any:
    if value is None or type(value) in (str, bool, int):
        return value
    if type(value) is float:
        if not isfinite(value):
            raise ValueError(f"candidate record contains non-finite number at {path}")
        return value
    if isinstance(value, Mapping):
        result = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError(f"candidate record contains non-string object key at {path}")
            result[key] = _normalize_json(item, f"{path}.{key}")
        return result
    if isinstance(value, (list, tuple)):
        return [_normalize_json(item, f"{path}[{index}]") for index, item in enumerate(value)]
    raise ValueError(f"candidate record contains non-JSON value at {path}: {type(value).__name__}")

def adapt_candidate_record(record: Mapping[str, Any]) -> AdaptedRecord:
    """Validate one stable snapshot; preserve semantics and return read-only projections."""
    snapshot = _normalize_json(dict(record))
    errors = sorted(_candidate_validator().iter_errors(snapshot), key=lambda e: list(e.absolute_path))
    if errors:
        path = ".".join(str(part) for part in errors[0].absolute_path) or "$"
        raise ValueError(f"candidate record invalid at {path}: {errors[0].message}")
    copied = json.loads(json.dumps(snapshot, ensure_ascii=False))
    legacy = {"id": copied["record_id"], "component": copied["memory_role"], "version": copied["version"]}
    if "event_id" in copied:
        legacy["event_id"] = copied["event_id"]
    unmapped = tuple(sorted(set(copied) - {"record_id", "memory_role", "version", "event_id"}))
    return AdaptedRecord(_freeze(copied), MappingProxyType(legacy), unmapped)

def independent_source_ids(records: Sequence[Mapping[str, Any]]) -> tuple[str, ...]:
    """Return distinct explicit source ids in first-seen order; missing sources stay unknown."""
    seen = set()
    result = []
    for row in records:
        source = row.get("source")
        if "source_attribution" in row:
            attribution = row["source_attribution"]
            if not isinstance(attribution, Mapping):
                raise ValueError("source_attribution must be a mapping")
            if "source_id" in attribution:
                attributed = attribution["source_id"]
                if isinstance(source, str) and source and isinstance(attributed, str) and attributed and source != attributed:
                    raise ValueError("conflicting source identifiers")
                source = attributed
        if not isinstance(source, str) or not source:
            continue
        if source not in seen:
            seen.add(source)
            result.append(source)
    return tuple(result)

def _require_nonnegative_int(value: Any, field_name: str) -> None:
    if type(value) is not int or value < 0:
        raise ValueError(f"{field_name} must be a non-negative int")


def _snapshot_string_sequence(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"receipt {field_name} must be a list or tuple")
    if any(type(item) is not str for item in value):
        raise ValueError(f"receipt {field_name} must contain strings")
    return tuple(value)


def _snapshot_sequence(value: Any, field_name: str) -> tuple[Any, ...]:
    if not isinstance(value, (list, tuple)):
        raise ValueError(f"receipt {field_name} must be a list or tuple")
    return tuple(_freeze(_normalize_json(item)) for item in value)


@dataclass(frozen=True)
class Request:
    goal: str
    component: str
    scope: Mapping[str, Any]
    required: bool = True
    budget: int = 1
    subject_id: str = "tester"
    event_id: str | None = None

    def __post_init__(self):
        _require_nonnegative_int(self.budget, "request budget")
        object.__setattr__(self, "scope", _freeze(_normalize_json(dict(self.scope))))

@dataclass(frozen=True)
class Receipt:
    component: str
    status: str
    used_budget: int = 0
    evidence_refs: tuple[str, ...] = ()
    coverage: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    items: tuple[Mapping[str, Any], ...] = ()
    verification_state: str = "unverified"

    def __post_init__(self):
        if self.status not in STATUSES:
            raise ValueError("unknown receipt status")
        _require_nonnegative_int(self.used_budget, "receipt used_budget")
        object.__setattr__(self, "evidence_refs", _snapshot_string_sequence(self.evidence_refs, "evidence_refs"))
        object.__setattr__(self, "coverage", _snapshot_string_sequence(self.coverage, "coverage"))
        object.__setattr__(self, "missing", _snapshot_string_sequence(self.missing, "missing"))
        if not isinstance(self.items, (list, tuple)):
            raise ValueError("receipt items must be a list or tuple")
        frozen_items = []
        for item in self.items:
            if not isinstance(item, Mapping):
                raise ValueError("receipt items must contain mappings")
            frozen_items.append(_freeze(_normalize_json(dict(item))))
        object.__setattr__(self, "items", tuple(frozen_items))

def _scope_equal(left: Any, right: Any) -> bool:
    """Compare frozen JSON subtrees, preserving the distinction between booleans and numbers."""
    if isinstance(left, Mapping) and isinstance(right, Mapping):
        return left.keys() == right.keys() and all(_scope_equal(left[k], right[k]) for k in left)
    if isinstance(left, tuple) and isinstance(right, tuple):
        return len(left) == len(right) and all(_scope_equal(x, y) for x, y in zip(left, right))
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    return left == right


class MemoryPrototype:
    """The caller supplies already-authorized synthetic records and view availability."""
    def __init__(self, records: Sequence[Mapping[str, Any]], unavailable=(), reader_views=None):
        self._records = tuple(_freeze(_normalize_json(dict(r))) for r in records)
        self._unavailable = frozenset(unavailable)
        self._reader_views = {k: frozenset(v) for k, v in (reader_views or {}).items()}

    def read(self, req: Request) -> Receipt:
        if req.component not in {"library", "diary", "contacts"}:
            return Receipt(req.component, "invalid", missing=("unknown_component",))
        # Scope/authorization is checked before touching the supplied view.
        if req.component not in self._reader_views.get(req.subject_id, frozenset()):
            return Receipt(req.component, "unavailable", missing=("not_authorized",))
        if req.budget <= 0:
            return Receipt(req.component, "budget", missing=("read_budget",))
        if req.component in self._unavailable:
            return Receipt(req.component, "unavailable", used_budget=1, missing=("view_unavailable",))
        matching = []
        invalid = []
        for row in self._records:
            if row.get("component") != req.component:
                continue
            if req.event_id is not None and row.get("event_id") != req.event_id:
                continue
            if any(k not in row or not _scope_equal(row[k], v) for k, v in req.scope.items()):
                continue
            required = {"id", "version"}
            required |= {"claim", "conditions"} if req.component == "library" else set()
            required |= {"observed", "occurred_at", "recorded_at"} if req.component == "diary" else set()
            required |= {"proposal", "source"} if req.component == "contacts" else set()
            foreign_fields = set().union(*(_ROLE_SPECIFIC_FIELDS[role] for role in _ROLE_SPECIFIC_FIELDS if role != req.component))
            role_conflict = "memory_role" in row and row["memory_role"] != req.component
            kind_conflict = "record_kind" in row and (
                type(row["record_kind"]) is not str or row["record_kind"] not in _ROLE_RECORD_KINDS[req.component]
            )
            malformed = foreign_fields.intersection(row) or role_conflict or kind_conflict or not required.issubset(row) or not isinstance(row.get("id"), str)
            malformed = malformed or type(row.get("version")) is not int or row["version"] <= 0
            if req.component == "diary":
                malformed = malformed or not isinstance(row.get("observed"), str)
                malformed = malformed or any(type(row[field]) not in (int, float) or not isfinite(row[field]) for field in ("occurred_at", "recorded_at"))
            elif req.component == "contacts":
                malformed = malformed or not isinstance(row.get("proposal"), str) or not isinstance(row.get("source"), str)
            if malformed:
                invalid.append(row)
            else:
                matching.append(row)
        if invalid:
            return Receipt(req.component, "invalid", used_budget=1, coverage=tuple(req.scope),
                           missing=("malformed_record",))
        if not matching:
            return Receipt(req.component, "unknown", used_budget=1, coverage=tuple(req.scope), missing=("no_matching_record",))
        refs = tuple(str(r["id"]) for r in matching)
        # Only the requested semantic view is returned; one view never substitutes for another.
        return Receipt(req.component, "found", used_budget=1, evidence_refs=refs,
                       coverage=tuple(req.scope), items=tuple(matching),
                       verification_state="unverified")

@dataclass(frozen=True)
class Child:
    request: Request
    cost: int = 1

    def __post_init__(self):
        if type(self.cost) is not int or self.cost <= 0:
            raise ValueError("child cost must be a positive int")

@dataclass(frozen=True)
class CompositionReceipt:
    status: str
    used_budget: int
    remaining_budget: int
    children: tuple[Receipt, ...]
    missing_required: tuple[str, ...]
    missing_optional: tuple[str, ...]

def compose(store: MemoryPrototype, children: Sequence[Child], budget: int) -> CompositionReceipt:
    _require_nonnegative_int(budget, "composition budget")
    left = budget
    receipts = []
    missing_required, missing_optional = [], []
    for child in children:
        # A skipped read costs nothing. An attempted read costs its declared cost, including unavailable.
        if left < child.cost:
            rec = Receipt(child.request.component, "budget", missing=("insufficient_budget",))
        else:
            subreq = Request(goal=child.request.goal, component=child.request.component,
                             scope=child.request.scope, required=child.request.required,
                             budget=min(child.request.budget, left),
                             subject_id=child.request.subject_id,
                             event_id=child.request.event_id)
            rec = store.read(subreq)
            if rec.used_budget:
                if rec.used_budget > left or rec.used_budget > child.cost:
                    raise ValueError("child receipt violates budget contract")
                left -= child.cost
        receipts.append(rec)
        if rec.status != "found":
            (missing_required if child.request.required else missing_optional).append(child.request.component)
    status = "blocked" if missing_required else "partial" if missing_optional else "found"
    return CompositionReceipt(status, budget-left, left, tuple(receipts),
                              tuple(missing_required), tuple(missing_optional))

@dataclass(frozen=True)
class WriteReceipt:
    status: str
    written: tuple[str, ...]
    failed: tuple[str, ...]
    not_attempted: tuple[str, ...] = ()
    error: str | None = None


def compose_write(writes: Sequence[tuple[str, Any]], writer) -> WriteReceipt:
    """Call injected writer sequentially; disclose completed, failed, and skipped writes."""
    written = []
    for index, (component, payload) in enumerate(writes):
        try:
            ok = writer(component, payload)
        except Exception as exc:
            remaining = tuple(name for name, _ in writes[index + 1:])
            return WriteReceipt("partial" if written else "blocked", tuple(written),
                                (component,), remaining, type(exc).__name__)
        if ok is not True:
            remaining = tuple(name for name, _ in writes[index + 1:])
            return WriteReceipt("partial" if written else "blocked", tuple(written),
                                (component,), remaining, "writer_returned_false")
        written.append(component)
    return WriteReceipt("succeeded", tuple(written), tuple())


def _require_diary_time(value: Any, field_name: str) -> None:
    if type(value) not in (int, float) or (type(value) is float and not isfinite(value)):
        raise ValueError(f"diary {field_name} must be a finite number")


@dataclass
class AppendOnlyDiary:
    """Small in-memory event stream. Corrections append; they never overwrite."""
    _events: tuple[Mapping[str, Any], ...] = field(default_factory=tuple, init=False, repr=False)

    @property
    def events(self) -> tuple[Mapping[str, Any], ...]:
        return self._events

    def append(self, event: Mapping[str, Any]) -> None:
        event = _freeze(_normalize_json(dict(event)))
        required = {"id", "occurred_at", "recorded_at", "kind", "payload"}
        if not required.issubset(event):
            raise ValueError("diary event missing required fields")
        if type(event["id"]) is not str or not event["id"].strip():
            raise ValueError("diary event requires a non-empty id")
        if "supersedes" in event and event["kind"] != "correction":
            raise ValueError("only corrections can supersede an event")
        for field_name in ("occurred_at", "recorded_at"):
            _require_diary_time(event[field_name], field_name)
        if event.get("kind") == "correction":
            target = next((e for e in self.events if e["id"] == event.get("supersedes")), None)
            if target is None:
                raise ValueError("correction must reference an existing event")
            if event.get("recorded_at") < target["recorded_at"]:
                raise ValueError("correction cannot precede the target in recorded time")
            if any(e.get("supersedes") == target["id"] for e in self.events):
                raise ValueError("target already has a correction")
        if any(e["id"] == event["id"] for e in self._events):
            raise ValueError("duplicate event id")
        if self.events and event["recorded_at"] < self.events[-1]["recorded_at"]:
            raise ValueError("diary recorded_at must be monotonic")
        self._events = self._events + (event,)

    def correct(self, correction: Mapping[str, Any]) -> None:
        correction = dict(correction)
        if correction.get("kind") != "correction":
            raise ValueError("correction event must have kind=correction")
        self.append(correction)

    def as_known(self, cutoff_recorded_at: int | float) -> tuple[Mapping[str, Any], ...]:
        _require_diary_time(cutoff_recorded_at, "cutoff_recorded_at")
        return tuple(e for e in self.events if e["recorded_at"] <= cutoff_recorded_at)

    def _project(self, events: Sequence[Mapping[str, Any]]) -> tuple[Mapping[str, Any], ...]:
        active = {e["id"]: e for e in events}
        for e in events:
            target = e.get("supersedes")
            if target is not None:
                active.pop(target, None)
        return tuple(active[e["id"]] for e in events if e["id"] in active)

    def view_as_known(self, cutoff_recorded_at: int | float) -> tuple[Mapping[str, Any], ...]:
        """Effective point-in-time view; later corrections are not visible yet."""
        return self._project(self.as_known(cutoff_recorded_at))

    def current_view(self) -> tuple[Mapping[str, Any], ...]:
        """Latest as-known projection; raw append-only events remain available."""
        return self._project(self.events)


def synthetic_fixture():
    return MemoryPrototype([
        {"id":"L-1", "component":"library", "event_id":"E-7", "version":1,
         "claim":"independent 5% sampling detects a persistent anomaly with probability 1-0.95^n",
         "conditions":["independent samples", "persistent anomaly"], "evidence_refs":["formula:1-0.95^n"]},
        {"id":"D-1", "component":"diary", "event_id":"E-7", "version":1,
         "observed":"synthetic run: 60 steps, anomaly found", "occurred_at":60, "recorded_at":61},
        {"id":"C-1", "component":"contacts", "event_id":"E-7", "version":1,
         "proposal":"collaborator A proposed 5% sampling", "source":"synthetic-source-A"},
    ], reader_views={"tester": {"library", "diary", "contacts"}})
