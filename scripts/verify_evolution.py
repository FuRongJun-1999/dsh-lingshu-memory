"""Reproducible synthetic checks for the installed owner workflow.

python -B scripts/verify_evolution.py
python -I -B scripts/verify_evolution.py  # from an installed wheel

Only small synthetic examples and temporary workspaces. No models or network.
The byte oracle spells out the wire fields independently. It enumerates direct
alternatives only; the separate reading oracle covers recursive graphs.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory

if not __debug__:
    raise SystemExit("Assertions must be enabled")
if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins import knowledge, levels
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

T = datetime(2025, 1, 1, 9, tzinfo=UTC)
S = Scope("example", "owner")
EVENT = "画册校样"


def line(data):
    return (
        json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        + "\n"
    )


def units(data):
    # A deterministic second, non-byte meter for this test, not a tokenizer.
    return len(data.encode("utf-16-le")) // 2


def wire_row(n, revision, learned, basis=()):
    return {
        "id": n.id,
        "title": n.title,
        "body": n.body,
        "event": n.event,
        "revision": revision,
        "scope": {"project": "example", "owner": "owner"},
        "part": n.part,
        "kind": n.kind,
        "source": n.source,
        "origin": n.origin,
        "occurred": n.occurred.isoformat(),
        "learned": learned.isoformat(),
        "due": None,
        "until": None,
        "basis": list(basis),
    }


def options(notes, path):
    rows = [wire_row(notes[k], 1, T) for k in sorted(path)]
    rows.append(wire_row(notes["g"], 1, T, path))
    exact = "".join(map(line, rows))
    common = set(rows[0]) - {"body"}
    for row in rows[1:]:
        common -= {k for k in common if row[k] != rows[0][k]}
    compact = line(
        {
            "common": {k: rows[0][k] for k in common},
            "rows": [{k: v for k, v in row.items() if k not in common} for row in rows],
        }
    )
    return [exact, compact]


def compare(rng, counter):
    # Distinct direct alternatives, each internally an AND. The first and
    # second have deliberately different body/provenance costs.
    paths = (("a",), ("b",), ("e", "d"), ("f", "c"))
    notes = {}
    for k in "abcdef":
        size = {"a": 1, "b": rng.randint(4, 42)}.get(k, rng.randint(2, 26))
        title = ("校样" + "证" * rng.randrange(32, 84)) if k == "a" else "校样"
        notes[k] = Note(
            k,
            "diary",
            "message",
            title,
            rng.choice(["字", "A", '"\n', "🖋"]) * size,
            EVENT,
            T,
            "source" if k == "a" else "owner",
        )
    notes["g"] = Note(
        "g",
        "library",
        "claim",
        "校样",
        "原件和版式已核对。",
        EVENT,
        T,
        "owner",
        paths=paths,
    )
    engine = Engine(MemoryStore(S), S, builtins())
    engine.submit(
        tuple(Change("add", note=n) for n in notes.values()),
        expected=engine.store.read().head,
        token="seed",
        known=T,
    )
    view = engine.snapshot(Horizon(T, T))

    def key(path):
        return sum(len(notes[x].body.encode()) for x in path), len(path), sorted(path)

    orders = [(p, options(notes, p)) for p in sorted(paths, key=key)]
    smallest = min(len(o.encode()) for _, variants in orders for o in variants)
    unit_floor = min(units(o) for _, variants in orders for o in variants)
    for size, cap in (
        (smallest - 1, None),
        (smallest, None),
        (8192, None),
        (8192, unit_floor - 1),
        (8192, unit_floor),
        (smallest + 32, unit_floor + 4),
    ):
        oracle = None
        for path, variants in orders:
            can = [
                s
                for s in variants
                if len(s.encode()) <= size and (cap is None or units(s) <= cap)
            ]
            if can:
                chosen = min(
                    can, key=lambda s: (0 if cap is None else units(s), len(s.encode()))
                )
                oracle = path, chosen, variants[0]
                break
        req = levels.Request(EVENT, ("g",), "evidence", max_bytes=size, max_tokens=cap)
        result = levels.collect(
            view, req, count_tokens=units if cap is not None else None
        )
        if oracle is None:
            assert (result.status, result.reached, result.payload, result.ids) == (
                "budget",
                "none",
                "",
                (),
            )
            counter["over_budget"] += 1
        else:
            path, chosen, plain = oracle
            assert (result.status, result.reached, result.ids) == (
                "ready",
                "evidence",
                (*sorted(path), "g"),
            )
            assert result.payload == chosen and result.bytes_used == len(
                chosen.encode()
            )
            assert result.tokens_used == (None if cap is None else units(chosen))
            assert levels.expand(result.encoding, result.payload) == plain
            if path != orders[0][0]:
                assert result.packages_checked > 1
                counter["alternate_fits"] += 1
            else:
                counter["first_fits"] += 1
        counter["packets"] += 1


def original_series(seed, late, counter):
    """Compare three encodings to an independent plain-line selection.

    Pair the exact same data and limits with and without a delayed observation.
    Only losslessness, bounds and preservation are required, not optimal packing.
    """
    rng = Random(seed)
    engine = Engine(MemoryStore(S), S, builtins())
    lines = {}
    for i in range(1, 10):
        k = f"proof-{i}"
        learned = T + timedelta(minutes=i)
        note = Note(
            k,
            "diary",
            "message",
            f"第 {i} 张校样",
            rng.choice(["图", "Y", '"\n', "🖋"]) * rng.randint(1, 42),
            EVENT,
            learned - timedelta(minutes=21 if late and i == 1 else 0),
            rng.choice(["author", "host"]),
            origin=rng.choice(["observed", "stated"]),
        )
        engine.submit(
            (Change("add", note=note),),
            expected=engine.store.read().head,
            token=k,
            known=learned,
        )
        lines[k] = line(wire_row(note, i, learned))
    view = engine.snapshot(Horizon(learned, learned))
    ids = tuple(lines)
    optional = tuple(rng.sample(ids[1:], len(ids) - 1))
    max_items = rng.randint(2, 9)
    size = rng.randint(550, 3050)
    for tokens in (None, rng.randint(480, 2140)):
        meter = None if tokens is None else units
        # Replay the greedy plain-line baseline without using any planner.
        plain = ""
        previous = []
        for k in (ids[0], *optional):
            trial = plain + lines[k]
            if len(previous) == max_items or len(trial.encode()) > size:
                continue
            if tokens is not None and units(trial) > tokens:
                continue
            previous.append(k)
            plain = trial
        assert previous[0] == ids[0]
        for packing in ("standard", "compact", "conserve"):
            request = levels.Request(
                EVENT,
                ids[:1],
                "original",
                optional=optional,
                packing=packing,
                max_items=max_items,
                max_bytes=size,
                max_tokens=tokens,
            )
            packet = levels.collect(view, request, count_tokens=meter)
            used = packet.ids
            assert len(used) <= max_items and set(previous) <= set(used)
            assert used == tuple(k for k in (ids[0], *optional) if k in used)
            assert not packet.excluded
            assert packet.oversized == tuple(k for k in optional if k not in used)
            assert packet.status == ("partial" if packet.oversized else "ready")
            assert packet.baseline == levels.Usage(
                len(previous), len(plain.encode()), meter(plain) if meter else None
            )
            expected = "".join(lines[k] for k in used)
            assert packet.plain_bytes == len(expected.encode())
            assert levels.expand(packet.encoding, packet.payload) == expected
            assert packet.bytes_used == len(packet.payload.encode()) <= size
            if meter:
                assert packet.tokens_used == meter(packet.payload) <= tokens
            else:
                assert packet.tokens_used is None
            if packing == "standard":
                initial = used
            elif packing == "compact":
                assert set(initial) <= set(used)
            else:
                if meter:
                    assert packet.tokens_used <= meter(plain)
                else:
                    assert packet.bytes_used <= len(plain.encode())
                if len(used) > len(previous):
                    counter["more_within_spend"] += 1
            if packet.encoding == "columns":
                table = json.loads(packet.payload)
                assert ("same_as" in table) == (not late)
                counter["two_clocks" if late else "same_clock"] += 1
            counter["original_packets"] += 1


def graph(rng, counter):
    """Independent synchronous fixed point with no objections or future roots.

    Random cycles and cross-event links are allowed. Disable arbitrary originals
    by archiving, vary completeness, then ask which previously usable records
    lose their last support and which lose their last retrievable route.
    """
    ids = list("abcdefghij")
    rows = {}
    saved = set()
    removed = frozenset(rng.sample(ids, rng.randint(1, 3)))
    for k in ids:
        others = [m for m in ids if m != k]
        paths = ()
        if k not in "ab" and rng.random() < 0.84:
            paths = tuple(
                dict.fromkeys(
                    tuple(sorted(rng.sample(others, rng.randint(1, 3))))
                    for _ in range(rng.randint(1, 3))
                )
            )
        rows[k] = Note(
            k,
            "library",
            "claim",
            k,
            "图例",
            rng.choice(("甲", "乙")),
            T,
            "owner",
            paths=paths,
            role="review" if paths else "normal",
            complete=rng.random() > 0.1,
        )
        if rng.random() < 0.23:
            saved.add(k)
    engine = Engine(MemoryStore(S), S, builtins())
    head = engine.submit(
        tuple(Change("add", note=n) for n in rows.values()),
        expected=engine.store.read().head,
        token="seed",
        known=T,
    ).digest
    if saved:
        engine.submit(
            tuple(Change("archive", k) for k in sorted(saved)),
            expected=head,
            token="file",
            known=T,
        )
    v = engine.snapshot(Horizon(T, T))

    def derive(skip, event=None):
        available = {
            k
            for k, n in rows.items()
            if n.complete and k not in skip and (event is None or n.event == event)
        }
        grounded = set()
        for _ in ids:
            fresh = {
                k
                for k in available
                if not rows[k].paths or any(set(p) <= grounded for p in rows[k].paths)
            }
            if fresh == grounded:
                break
            grounded = fresh
        return grounded

    for retrievable, mask in ((False, set()), (True, saved)):
        before = derive(mask)
        assert before == (v.readable() if retrievable else v.ready)
        loss = before - derive(mask | removed)
        assert loss == v.lost(removed, require_readable=retrievable)
        counter["removals"] += 1
    pending = {}
    for event in ("甲", "乙"):
        local = derive(saved, event)
        assert local == v.readable(event)
        for k, n in rows.items():
            if n.event != event or not n.paths or k in saved:
                continue
            count = sum(set(p) <= local for p in n.paths)
            if k not in local or count != len(n.paths):
                pending[k] = (
                    "review" if k not in local else "alternative",
                    count,
                    len(n.paths),
                )
    assert pending == {
        item.id: (item.status, item.usable, item.total) for item in knowledge.pending(v)
    }
    counter["graphs"] += 1


def cli(workspace, counter):
    """Every call starts a fresh process. Do not pass any owner text as arguments."""
    here = Path(__file__).resolve().parents[1]
    base = (
        [sys.executable]
        + (["-I"] if sys.flags.isolated else [])
        + ["-B", "-X", "utf8", "-m", "lingshu"]
    )

    def call(operation, *args, data=None, fail=None):
        result = subprocess.run(
            [*base, operation, "--workspace", str(workspace), *args],
            input=None if data is None else line(data).encode("utf8"),
            shell=False,
            timeout=30,
            cwd=here,
            capture_output=True,
            check=False,
        )
        counter["processes"] += 1
        if fail:
            assert result.returncode == 2 and not result.stdout
            assert json.loads(result.stderr) == {"error": fail}
            return None
        assert result.returncode == 0, (operation, result.stderr[:96])
        return json.loads(result.stdout)

    start = call("init")
    head = start["head"]

    def request(action, *, fail=None, **args):
        nonlocal head
        response = call(
            "work", "--expected", head, data=dict(action=action, **args), fail=fail
        )
        if response and "digest" in response:
            head = response["digest"]
        return response

    def original(k, title, body):
        return {
            "op": "add",
            "note": {
                "id": k,
                "part": "diary",
                "kind": "message",
                "title": title,
                "body": body,
                "event": EVENT,
                "occurred": T.isoformat(),
                "source": "owner",
            },
        }

    rows = [
        original("time", "校样时间", "周二下午交付。"),
        original("place", "交付地点", "东厅见。"),
    ]
    for split in ("learn", "check", "transfer"):
        for result in (False, True):
            k = split + str(int(result))
            n = original(k, "独立实验", "请对照实际记录。")
            n["note"].update(
                kind="trial",
                source=k,
                origin="observed",
                trial={
                    "method": "核对原件",
                    "version": "v1",
                    "split": split,
                    "inputs": [["已读回", result]],
                    "passed": result,
                },
            )
            rows.append(n)
    head = call("submit", "--expected", head, "--token", "seed", data=rows)["digest"]
    item = {
        "event": EVENT,
        "title": "交付时间与地点",
        "body": "周二下午在东厅交付。",
        "paths": [["time", "place"]],
    }
    review = request("preview_entry", **item)
    assert review["status"] == "review" and review["packet"]["reached"] == "evidence"
    entry = request(
        "publish_entry", **item, token="entry", fingerprint=review["fingerprint"]
    )["ids"][0]
    assert request("page", event=EVENT)["entries"][0]["status"] == "grounded"
    attention = request(
        "set_attention",
        target=entry,
        days=7,
        preference=1,
        deviation=0.75,
        token="signal",
    )
    assert request("attention")["signals"][0]["id"] == attention["ids"][0]
    msg = {"event": EVENT, "message": "交付时间改到周五。"}
    proposal = request("suggest", **msg)["candidates"][0]
    assert (proposal["target"], proposal["relation"], proposal["affected"]) == (
        "time",
        "reschedule",
        [entry],
    )
    held = head
    ack = request(
        "confirm_change",
        **msg,
        target="time",
        title="新时间",
        body="周五下午交付。",
        token="move",
        fingerprint=proposal["fingerprint"],
    )
    new = ack["ids"][0]
    assert call("lookup", "--token", "move")["head"] == head
    call(
        "work", "--expected", held, data={"action": "attention"}, fail="stale_snapshot"
    )
    assert not request("attention")["signals"]
    assert request("page", event=EVENT)["entries"][0]["status"] == "review"
    missing = request("trace", event=EVENT, targets=[entry])
    assert [g["leads"] for g in missing["gaps"] if g["reason"] == "superseded"] == [
        [new]
    ]
    for depth, expected in (
        ("address", "ready"),
        ("original", "blocked"),
        ("evidence", "blocked"),
    ):
        result = request("collect", event=EVENT, targets=[entry], level=depth)
        assert result["status"] == expected and "周二" not in result["payload"]
    revised = dict(
        item, body="周五下午在东厅交付。", previous=entry, paths=[[new, "place"]]
    )
    review = request("preview_entry", **revised)
    current = request(
        "publish_entry", **revised, token="v2", fingerprint=review["fingerprint"]
    )["ids"][0]
    assert not request("attention")["signals"]
    page = request("page", event=EVENT)["entries"]
    assert [x["status"] for x in page] == ["grounded", "superseded"]
    assert (
        page[0]["id"] == current
        and page[0]["removed"] == ["time"]
        and page[0]["added"] == [new]
    )
    complete = request("collect", event=EVENT, targets=[current], level="evidence")
    assert complete["status"] == "ready" and set(complete["ids"]) == {
        current,
        new,
        "place",
    }
    assert "周五" in complete["payload"] and "周二" not in complete["payload"]

    def preview(version):
        return request(
            "extract_skill",
            name="核对原件",
            version=version,
            steps=["确认原件已读回。"],
            boundary="只检查读回。",
        )

    def pin(proposal, token, fail=None):
        return request(
            "pin_skill",
            token=token,
            previous=proposal["placement"]["previous"],
            mode=proposal["mode"],
            package=proposal["package"],
            fingerprint=proposal["audit"]["fingerprint"],
            fail=fail,
        )

    plan = preview("v1")
    assert plan["audit"]["status"] == "review"
    assert plan["placement"] == {
        "action": "create",
        "previous": None,
        "current_version": None,
    }
    checked = request("review_transfer", package=plan["package"])
    assert checked["audit"]["transfer"]["status"] == "covered"
    asset = pin(plan, "pin")["ids"][0]
    assert preview("v1")["placement"]["action"] == "already_saved"
    # Replaying the same recipe under another mode needs a different edition.
    switched = request("review_transfer", package=plan["package"])
    assert switched["audit"]["status"] == "review"
    assert switched["placement"]["action"] == "new_version_required"
    pin(switched, "switch", fail="new_version_required")
    assert request("export_skill", id=asset)["package"] == plan["package"]
    for val, want in ((None, "unknown"), (False, "missing"), (True, "conditions_met")):
        trial = request("use_skill", id=asset, version="v1", values={"已读回": val})
        assert (
            trial["status"] == want
            and not trial["executed"]
            and bool(trial["steps"]) == bool(val)
        )
    head = call(
        "submit",
        "--expected",
        head,
        "--token",
        "revoke",
        data=[
            {"op": "withdraw", "target": "check0"},
            {"op": "withdraw", "target": "place"},
        ],
    )["digest"]
    assert request("page", event=EVENT)["entries"][0]["status"] == "review"
    assert request("catalog")["assets"][0]["status"] == "recheck"
    request(
        "use_skill", id=asset, version="v1", values={"已读回": True}, fail="recheck"
    )
    assert request("reevaluate_skill", id=asset)["placement"] is None
    # Independent fixtures for another version and a new source for the missing case.
    additions = []
    for sample in rows[2:]:
        n = sample["note"]
        for version in ("v1", "v2") if n["id"] == "check0" else ("v2",):
            k = version + "-" + n["id"]
            note = dict(n, id=k, source=k, trial=dict(n["trial"], version=version))
            additions.append({"op": "add", "note": note})
    head = call("submit", "--expected", head, "--token", "more", data=additions)[
        "digest"
    ]
    renew = request("reevaluate_skill", id=asset)
    assert renew["placement"] == {
        "action": "renew",
        "previous": asset,
        "current_version": "v1",
    }
    updated = pin(renew, "confirm")["ids"][0]
    assert asset != updated
    fresh = preview("v2")
    assert fresh["placement"] == {
        "action": "replace",
        "previous": updated,
        "current_version": "v1",
    }
    latest = pin(fresh, "replace")["ids"][0]
    past = preview("v1")
    assert past["audit"]["status"] == "review"
    assert past["placement"] == {
        "action": "past_version",
        "previous": latest,
        "current_version": "v2",
    }
    pin(past, "rollback", fail="new_version_required")
    assert request("export_skill", id=latest)["package"] == fresh["package"]
    assert call("status")["head"] == head


def settings(counter, scenario):
    """Exercise all three optional readers against one unchanged journal.

    The same disabled reader can hide a needed original but must never lift
    an existing objection. Turning a reader back on is not a new decision.
    """
    session = Session.practice(clock=lambda: T)
    engine = session.engine()
    event = "周报交接"

    def work(action, **args):
        return session.request(
            {
                "op": "work",
                "config": session.config,
                "head": engine.store.read().head,
                "input": {"action": action, **args},
            }
        )

    def configure(parts, *, paused=False):
        session.request(
            {
                "op": "configure",
                "config": session.config,
                "enabled": parts,
                "paused": paused,
            }
        )

    draft = {
        "event": event,
        "title": "本版交付",
        "body": "只认这一版周报。",
        "paths": [["rule", "readback", "same"], ["rule", "signed"]],
    }
    preview = work("preview_entry", **draft)
    entry = work(
        "publish_entry", token="note", fingerprint=preview["fingerprint"], **draft
    )["ids"][0]
    candidate = work(
        "extract_skill",
        name="文件交付核验",
        version="v1",
        steps=["读回原件", "核对内容"],
        boundary="只看本版",
    )
    work(
        "pin_skill",
        token="pin",
        previous=None,
        mode="local",
        package=candidate["package"],
        fingerprint=candidate["audit"]["fingerprint"],
    )
    for target in (entry, "rule"):
        work(
            "set_attention",
            target=target,
            preference=1,
            deviation=0.4,
            days=2,
            token="like-" + target,
        )
    if scenario != "normal":
        if scenario == "challenge":
            note = Note(
                "concern",
                "contacts",
                "agreement",
                "异议",
                "收件人说版本不符",
                event,
                session.now(),
                "observer",
                against=(entry,),
            )
            changes = (Change("add", note=note),)
        else:
            changes = (Change("archive", "signed"), Change("archive", "test-5"))
        engine.submit(
            changes,
            expected=engine.store.read().head,
            known=session.now(),
            token="intervene",
        )
    before = session.request({"op": "state"})
    journal = engine.store.read().dump()
    readers = ["diary", "library", "contacts"]
    for flags in product((False, True), repeat=3):
        diary, library, contacts = flags
        enabled = [name for name, flag in zip(readers, flags, strict=True) if flag]
        configure(enabled)
        state = session.request({"op": "state"})
        assert all(r["part"] in enabled for r in state["records"])
        todo = work("followups")
        assert state["followups"] == todo
        assert len(todo["entries"]) == int(
            library and (not diary or scenario != "normal")
        )
        assert len(todo["skills"]) == int(
            library and (not diary or scenario == "archive")
        )
        usable = diary and library and scenario != "challenge"
        items = work("page", event=event)["entries"]
        found = [x["status"] for x in items if x["id"] == entry]
        wanted = (
            "review"
            if not usable
            else "alternative"
            if scenario == "archive"
            else "grounded"
        )
        assert found == ([wanted] if library else [])
        assets = work("catalog")["assets"]
        status = "ready" if diary and scenario != "archive" else "recheck"
        assert [x["status"] for x in assets] == ([status] if library else [])
        signals = {s["target"] for s in work("attention")["signals"]}
        assert ("rule" in signals) == (library and contacts)
        assert (entry in signals) == (usable and contacts)
        for depth in ("address", "original", "evidence"):
            result = work("collect", event=event, targets=[entry], level=depth)
            want = library if depth == "address" else usable
            assert (result["status"] == "ready") == want and bool(
                result["payload"]
            ) == want
        trail = work("trace", event=event, targets=[entry])
        assert (trail["status"] == "located") == usable
        changes_found = work(
            "suggest", event="读书会", message="开场调整到周五。", focus="club"
        )
        assert bool(changes_found["candidates"]) == diary
        configure(enabled, paused=True)
        assert "records" not in session.request({"op": "state"})
        try:
            work("followups")
        except Rejected as exc:
            assert str(exc) == "paused"
        else:
            raise AssertionError("paused review")
        configure(readers)
        restored = session.request({"op": "state"})
        assert restored == {**before, "config": session.config}
        assert engine.store.read().dump() == journal
        counter["reader_combinations"] += 1


def main():
    counter = Counter()
    rng = Random(291310)
    for _ in range(200):
        compare(rng, counter)
    assert (
        counter["alternate_fits"] > 0
        and counter["first_fits"] > 0
        and counter["over_budget"] > 0
    )
    for seed, late in product(range(64), (False, True)):
        original_series(seed, late, counter)
    assert (
        counter["same_clock"] and counter["two_clocks"] and counter["more_within_spend"]
    )
    for _ in range(400):
        graph(rng, counter)
    with TemporaryDirectory() as folder:
        cli(Path(folder) / "practice", counter)
    for scenario in ("normal", "challenge", "archive"):
        settings(counter, scenario)
    print("EVOLUTION PASS", dict(counter))


if __name__ == "__main__":
    main()
