"""Portable checklist data, independent replay and immutable local skill editions.

No scripts, model calls or callbacks are loaded from a recipe. A recipient must
supply its own labelled trials. Checksums identify bytes, not authors.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..kernel import Change, Horizon, Note, Rejected
from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key, text
from .learning import learn

FORMAT = "lingshu/checklist-1"


@dataclass(frozen=True)
class Recipe:
    name: str
    version: str
    fields: tuple[str, ...]
    required: tuple[str, ...]
    steps: tuple[str, ...]
    boundary: str

    def __post_init__(self):
        check(
            text(self.name, 80) and key(self.version) and text(self.boundary, 480),
            "recipe",
        )
        for items, n, size in (
            (self.fields, 8, 48),
            (self.required, 8, 48),
            (self.steps, 12, 240),
        ):
            check(
                type(items) is tuple
                and 1 <= len(items) <= n
                and all(text(x, size) for x in items)
                and len(set(items)) == len(items),
                "recipe",
            )
        check(set(self.required) <= set(self.fields), "schema")

    @property
    def id(self):
        # The journal also reserves old ids after a withdrawal.
        return "asset-" + digest([self.name, self.version])[:32]

    def pack(self):
        fields = asdict(self)
        return canonical(
            {"format": FORMAT, "recipe": fields, "checksum": digest([FORMAT, fields])}
        )


def unpack(blob):
    """Strict, non-executable import. Never import a source's validation or permissions."""
    check(text(blob, 16000), "recipe")
    data = loads(blob)
    check(
        type(data) is dict
        and set(data) == {"format", "recipe", "checksum"}
        and data["format"] == FORMAT,
        "format",
    )
    info = data["recipe"]
    check(
        type(info) is dict
        and set(info) == {"name", "version", "fields", "required", "steps", "boundary"},
        "recipe",
    )
    # Validate the declared field types and text before serializing them.
    recipe = Recipe(
        info["name"],
        info["version"],
        sequence(info["fields"]),
        sequence(info["required"]),
        sequence(info["steps"]),
        info["boundary"],
    )
    check(data["checksum"] == digest([FORMAT, info]), "checksum")
    return recipe


@dataclass(frozen=True)
class Replay:
    status: str
    passed: int
    failures: tuple[str, ...]
    missing: tuple[str, ...]


def replay(recipe, cases):
    """Independent Boolean replay. Each Case is (source, complete inputs, expected outcome)."""
    check(type(recipe) is Recipe and type(cases) is tuple, "cases")
    seen = set()
    failed = []
    eliminated = set()
    positive = False
    for row in cases:
        check(type(row) is tuple and len(row) == 3, "cases")
        source, values, outcome = row
        check(key(source) and source not in seen, "same_source")
        seen.add(source)
        check(
            type(outcome) is bool
            and type(values) is dict
            and set(values) == set(recipe.fields)
            and all(type(v) is bool for v in values.values()),
            "schema",
        )
        off = [c for c in recipe.required if not values[c]]
        if outcome != (not off):
            failed.append(source)
        elif not off:
            positive = True
        elif len(off) == 1:
            eliminated.add(off[0])
    gaps = [c for c in recipe.required if c not in eliminated]
    if not positive:
        gaps.append("全部条件具备的成功例")
    status = "counterexample" if failed else "need_cases" if gaps else "covered"
    return Replay(status, len(cases) - len(failed), tuple(failed), tuple(gaps))


@dataclass(frozen=True)
class Audit:
    status: str
    local: Replay | None = None
    transfer: Replay | None = None
    basis: str | None = None
    fingerprint: str | None = None


def _skill(view, name, version):
    return next(
        (s for s in learn(view) if s.name == name and s.version == version), None
    )


def extract(view, *, name, version, steps, boundary):
    """Only learned, held-out candidates can seed a local checklist."""
    skill = _skill(view, name, version)
    check(skill and skill.status == "candidate", "need_check")
    fields = tuple(k for k, _ in view.live[skill.training[0]].trial.inputs)
    return Recipe(name, version, fields, skill.conditions, steps, boundary)


def audit(view, recipe, *, mode):
    """A transfer requires a second, locally recorded split with full boundary coverage."""
    check(type(recipe) is Recipe and mode in ("local", "transfer"), "recipe")
    if ("library", "asset") not in view.enabled:
        return Audit("unavailable")
    return _audit(view, recipe, mode, _skill(view, recipe.name, recipe.version))


def _audit(view, recipe, mode, s):
    if not s or s.status != "candidate":
        return Audit(s.status if s else "need_examples")
    fields = dict(view.live[s.training[0]].trial.inputs)
    if set(recipe.required) != set(s.conditions) or set(recipe.fields) != set(fields):
        return Audit("rule_changed")

    def run(ids):
        return replay(
            recipe,
            tuple(
                (n.source, dict(n.trial.inputs), n.trial.passed)
                for n in (view.live[k] for k in ids)
            ),
        )

    local = run(s.held)
    moved = (
        run(s.transfer)
        if not s.transfer_unverified
        else Replay("unverified", 0, (), ())
    )
    if local.status != "covered" or mode == "transfer" and moved.status != "covered":
        return Audit(
            "need_transfer" if local.status == "covered" else "need_check", local, moved
        )
    ids = s.training + s.held + (s.transfer if mode == "transfer" else ())
    basis = digest([[k, view.editions[k].revision, asdict(view.live[k])] for k in ids])
    stamp = digest([view.head, sorted(view.enabled), mode, recipe.pack(), basis])
    return Audit("review", local, moved, basis, stamp)


@dataclass(frozen=True)
class Asset:
    id: str
    previous: str | None
    name: str
    version: str
    mode: str
    status: str
    recipe: Recipe | None
    audit: Audit | None


def _approval_id(recipe, basis, source):
    # The same trial set can recur after a withdrawal. Keep each approval
    # distinct by including its pre-decision head, even with an identical basis.
    return recipe.id + "." + digest([basis, source])[:24]


def _stored(n):
    """Read one approved checklist without fitting the trial set a second time."""
    data = loads(n.body)
    check(type(data) is dict and set(data) == {"recipe", "basis", "mode"}, "format")
    recipe = unpack(data["recipe"])
    check(
        key(data["basis"])
        and n.id in (recipe.id, _approval_id(recipe, data["basis"], n.source))
        and recipe.name == n.event
        and data["mode"] in ("local", "transfer"),
        "recipe",
    )
    return recipe, data["mode"], data["basis"]


def _open(view, row, *, skills=None):
    n = row.note
    previous = row.predecessor
    try:
        recipe, mode, basis = _stored(n)
    except Rejected:
        return Asset(n.id, previous, n.event, "", "", "invalid", None, None)
    report = None
    status = "archived" if row.archived else row.state
    if status == "live":
        report = (
            audit(view, recipe, mode=mode)
            if skills is None
            else _audit(view, recipe, mode, skills.get((recipe.name, recipe.version)))
        )
        status = (
            "ready"
            if report.status == "review" and report.basis == basis
            else "recheck"
        )
    return Asset(
        n.id,
        previous,
        recipe.name,
        recipe.version,
        mode,
        status,
        recipe,
        report,
    )


def _catalog(view, *, current_only=False, learned=None):
    rows = [
        row
        for row in reversed(view.controls)
        if (row.note.part, row.note.kind) == ("library", "asset")
        and (not current_only or (row.state == "live" and not row.archived))
    ]
    if not rows:
        return ()
    # Fit the current trials once, not again for every saved skill.
    trials = learn(view) if learned is None else learned
    index = {(s.name, s.version): s for s in trials}
    return tuple(_open(view, row, skills=index) for row in rows)


def catalog(view):
    return _catalog(view)


def pending(view, *, learned=None):
    """Status summaries only. Used by the shared owner workflow."""
    return [
        {
            "id": item.id,
            "name": item.name,
            "version": item.version,
            "reason": item.audit.status if item.audit else item.status,
        }
        for item in _catalog(view, current_only=True, learned=learned)
        if item.status != "ready"
    ]


@dataclass(frozen=True)
class Placement:
    """What a reviewed recipe would do to the visible edition history."""

    action: str
    previous: str | None = None
    current_version: str | None = None


def placement(view, recipe, report, *, mode):
    """Separate passing trials from eligibility to publish. Pin checks both again."""
    check(type(recipe) is Recipe and mode in ("local", "transfer"), "recipe")
    check(type(report) is Audit, "unreviewed")
    if report.status != "review":
        return None
    if ("library", "asset") not in view.enabled:
        return Placement("unavailable")
    rows = [
        row
        for row in view.controls
        if row.note.part == "library"
        and row.note.kind == "asset"
        and row.note.event == recipe.name
    ]
    active = [row for row in rows if row.state == "live"]
    if len(active) > 1 or (active and active[0].archived):
        return Placement("unavailable")
    # Version names are opaque. A past approved edition never becomes a new
    # replacement just because its checklist still passes the local trials.
    key_id = recipe.id
    used = any(
        row.note.id == key_id or row.note.id.startswith(key_id + ".") for row in rows
    )
    if not active:
        return Placement("past_version" if used else "create")
    current = active[0].note
    try:
        old, old_mode, old_basis = _stored(current)
    except Rejected:
        return Placement("unavailable")
    if old.version != recipe.version:
        action = "past_version" if used else "replace"
    elif old != recipe or old_mode != mode:
        action = "new_version_required"
    elif old_basis != report.basis:
        action = "renew"
    else:
        action = "already_saved"
    return Placement(action, current.id, old.version)


def pin(engine, recipe, *, mode, previous, fingerprint, expected, token, now):
    """Create or replace a reviewed edition. No published asset follows new trials silently."""
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    report = audit(view, recipe, mode=mode)
    check(report.status == "review" and report.fingerprint == fingerprint, "unreviewed")
    plan = placement(view, recipe, report, mode=mode)
    check(plan.action != "unavailable" and plan.previous == previous, "stale_target")
    check(plan.action in ("create", "replace", "renew"), "new_version_required")
    data = canonical({"recipe": recipe.pack(), "mode": mode, "basis": report.basis})
    edition = recipe.id
    source = recipe.id
    if plan.action == "renew":
        source = view.head
        edition = _approval_id(recipe, report.basis, source)
    note = Note(
        edition,
        "library",
        "asset",
        recipe.name,
        data,
        recipe.name,
        now,
        source,
        role="control",
        complete=False,
    )
    change = Change("change" if previous else "add", previous, note)
    return engine.submit((change,), expected=expected, token=token, known=now)


def edition(view, id):
    check(key(id), "target")
    row = next(
        (
            row
            for row in view.controls
            if row.note.id == id
            and row.note.part == "library"
            and row.note.kind == "asset"
        ),
        None,
    )
    check(row is not None, "missing_target")
    return _open(view, row)


def active(view, id):
    item = edition(view, id)
    check(item.status == "ready", "recheck")
    return item


def inspect(view, id, *, version, values):
    """Returns a checklist, never an action or an outcome."""
    selected = active(view, id)
    recipe = selected.recipe
    check(version == recipe.version, "version")
    check(
        type(values) is dict
        and values.keys() <= set(recipe.fields)
        and all(type(v) is bool or v is None for v in values.values()),
        "inputs",
    )
    missing = tuple(k for k in recipe.required if values.get(k) is False)
    unknown = tuple(k for k in recipe.required if values.get(k) is None)
    status = "missing" if missing else "unknown" if unknown else "conditions_met"
    return {
        "status": status,
        "missing": missing,
        "unknown": unknown,
        "boundary": recipe.boundary,
        "steps": recipe.steps if status == "conditions_met" else (),
        "executed": False,
    }
