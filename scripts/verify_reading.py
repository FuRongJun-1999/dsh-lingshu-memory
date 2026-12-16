"""Synthetic differential tests for lingshu.plugins.reading.

Run from the checkout with python -B scripts/verify_reading.py.
No persistent data or network. The reference model never calls the solver or
its closure routine. check_bound additionally tests the heuristic by direct
comparison with both exact residual minima computed over feasible supersets.
"""

import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from random import Random
from unittest.mock import patch

if not __debug__:
    raise SystemExit("Assertions must be enabled")

if not sys.flags.isolated:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.__main__ import parser, run
from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.plugins import reading
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

S = Scope("space", "owner")
T = datetime(2026, 12, 15, 19, 0, tzinfo=UTC)
H = Horizon(T, T)


def submit(e, *changes):
    return e.submit(
        tuple(changes),
        expected=e.store.read().head,
        token=str(len(e.store.read().commits)),
        known=T,
    )


def seed(notes):
    e = Engine(MemoryStore(S), S, builtins())
    submit(e, *(Change("add", note=n) for n in notes))
    return e


def check_bound(names, rows, costs, feasible, counter):
    # If B and C both admit a topological ordering, so does their union.
    universe = max(feasible)
    assert all(mask | universe == universe for mask in feasible)

    def as_set(bits):
        return frozenset(k for j, k in enumerate(names) if bits & (1 << j))

    keys = as_set(universe)
    fees = dict(zip(names, costs, strict=True))
    allowed = {
        n.id: tuple(p for p in n.paths if keys.issuperset(p))
        for n in rows
        if n.id in keys
    }
    cheapest = feasible.copy()
    shortest = {bits: bits.bit_count() for bits in feasible}
    impossible = sum(costs) + len(names) + 1
    m = universe
    while True:
        # Propagate two different optima. Minimizing bytes can require more nodes.
        selected = as_set(m)
        best_cost = cheapest.get(m, impossible)
        best_count = shortest.get(m, impossible)
        for k in keys - selected:
            successor = m | (1 << names.index(k))
            best_cost = min(best_cost, cheapest[successor])
            best_count = min(best_count, shortest[successor])
        cheapest[m] = best_cost
        shortest[m] = best_count
        assert best_cost < impossible and best_count < impossible
        est_bytes, est_count = reading._estimate(selected, allowed, fees.__getitem__)
        assert 0 <= est_bytes <= best_cost - sum(fees[k] for k in selected)
        assert 0 <= est_count <= best_count - m.bit_count()
        counter["bounds_checked"] += 1
        if m == 0:
            break
        m = (m - 1) & universe


def trial(n, rng, counter, dense):
    names = "abcdefghijk"[:n]
    rows = []
    costs = []
    for i, k in enumerate(names):
        opts = [a for a in names if a != k]
        paths = tuple(
            dict.fromkeys(
                tuple(sorted(rng.sample(opts, rng.randint(1, 3))))
                for _ in range(
                    0
                    if (i < (3 if dense else 1) or rng.random() < 0.22)
                    else rng.randint(1, 4)
                )
            )
        )
        anti = () if rng.random() < (0.98 if dense else 0.91) else (rng.choice(opts),)
        kind = "event" if rng.random() < 0.88 else "claim"
        origin = "stated" if rng.random() < (0.99 if dense else 0.94) else "imagined"
        body = rng.choice(["纸", "ab", "X", "🐯", "1\nA", "I\t"]) * rng.randint(1, 3)
        row = Note(
            k,
            "diary" if kind == "event" else "library",
            kind,
            k,
            body,
            "job",
            T,
            k,
            paths=paths,
            against=anti,
            complete=rng.random() > (0.01 if dense else 0.06),
            origin=origin,
        )
        rows.append(row)
        costs.append(len(body.encode()))
    e = seed(rows)
    hidden = set(
        rng.sample(
            names, rng.choice([0, 0, 0, 0, 0, 1] if dense else [0, 0, 0, 1, 1, 2])
        )
    )
    archived = set(
        rng.sample(
            [k for k in names if k not in hidden],
            rng.choice([0, 0, 0, 0, 1] if dense else [0, 0, 1]),
        )
    )
    if hidden or archived:
        submit(
            e,
            *(
                [Change("withdraw", k) for k in sorted(hidden)]
                + [Change("archive", k) for k in sorted(archived)]
            ),
        )
    enabled = {"diary", "library"} if rng.random() < 0.85 else {"diary"}
    e = Engine(e.store, S, builtins().subset(tuple(sorted(enabled))))

    def mask(seq):
        return sum(1 << names.index(k) for k in seq)

    paths = [tuple(mask(p) for p in r.paths) or (0,) for r in rows]
    trusted = [r.id not in hidden and r.origin == "stated" and r.complete for r in rows]
    facts = 0
    for _ in range(n):
        for j in range(n):
            if trusted[j] and any((p & facts) == p for p in paths[j]):
                facts |= 1 << j
    conflict = {k for j, r in enumerate(rows) if facts & (1 << j) for k in r.against}
    usable = [
        trusted[j]
        and r.id not in archived
        and r.id not in conflict
        and r.part in enabled
        for j, r in enumerate(rows)
    ]
    # Exact reference set: every way of constructing a topologically justified subgraph, rooted in an empty prefix.
    feasible = {0: 0}
    for current in range(1 << n):
        if current not in feasible:
            continue
        for j, r in enumerate(rows):
            bit = 1 << j
            if (
                current & bit
                or not usable[j]
                or not any(q & current == q for q in paths[j])
            ):
                continue
            feasible[current | bit] = feasible[current] + costs[j]
    # Freeze the old, directional baseline as well. For current use remove
    # every feasible set containing a grounded challenger of a live target.
    # Grounding ignores archive and reader availability. A withdrawn target
    # leaves no live dispute. This oracle needs neither components nor View.
    counter["directional_subsets"] += len(feasible)
    challengers = mask(
        r.id
        for j, r in enumerate(rows)
        if facts & (1 << j) and any(k not in hidden for k in r.against)
    )
    if challengers & max(feasible):
        original = Counter()
        check_bound(names, rows, costs, feasible, original)
        counter["directional_bounds"] += original["bounds_checked"]
        counter["changed_graphs"] += 1
        feasible = {bits: c for bits, c in feasible.items() if not bits & challengers}
    else:
        counter["directional_bounds"] += 1 << max(feasible).bit_count()
    counter["subsets"] += len(feasible)
    check_bound(names, rows, costs, feasible, counter)
    # Check the entire accessible set as well as the optimally selected plan.
    universe = max(feasible)
    assert e.snapshot(H).readable() == {
        k for j, k in enumerate(names) if universe & (1 << j)
    }
    for h in range(4):
        targets = (
            tuple(rng.sample(names, rng.randint(1, min(n, 4))))
            if h < 3
            else tuple(rng.sample(names, 1))
        )
        goal = mask(targets)
        all_fit = [(c, k.bit_count()) for k, c in feasible.items() if k & goal == goal]
        count = n if h in (0, 3) else rng.randint(1, n)
        budget = 1000 if h in (0, 3) else rng.randint(1, 50)
        fit = [s for s in all_fit if s[0] <= budget and s[1] <= count]
        expected = "ready" if fit else "budget" if all_fit else "blocked"
        for cap in [2048, 1, 3]:
            request = reading.Request(targets, count, budget, cap)
            r = reading.plan(e, request, H)
            counter[r.status] += 1
            counter["evaluations"] += 1
            counter["examined"] += r.examined
            if cap == 2048:
                counter["full_" + r.status] += 1
            if r.status == "limit":
                assert cap in (1, 3) and r.examined == cap and not r.steps
                continue
            assert r.status == expected, (
                expected,
                r,
                rows,
                hidden,
                archived,
                enabled,
                request,
            )
            assert r.examined <= cap
            if fit:
                assert (r.body_bytes, len(r.steps)) == min(fit)
                visited = set()
                for s in r.steps:
                    idx = names.index(s.id)
                    valid = rows[idx].paths
                    assert (not s.via and not valid) or s.via in valid
                    assert set(s.via) <= visited and s.id not in visited and usable[idx]
                    assert not challengers & (1 << idx)
                    assert s.body_bytes == costs[idx]
                    visited.add(s.id)
                assert set(targets) <= visited
            else:
                assert not r.steps


def scaled():
    def make(k, paths=()):
        return Note(k, "diary", "event", k, "x", "job", T, k, paths=paths)

    goals = [f"g{i}" for i in range(16)]
    e = seed(
        [make(key + str(i)) for i in range(16) for key in "ab"]
        + [make(k, ((f"a{i}",), (f"b{i}",))) for i, k in enumerate(goals)]
    )
    for n in (10, 11, 12, 13, 16):
        q = reading.Request(tuple(goals[:n]), 2 * n, 2 * n, 2048)
        p = reading.plan(e, q, H)
        print("independent", n, p.status, p.body_bytes, p.examined)
        assert p.status == "ready" and len(p.ids) == p.body_bytes == 2 * n
        assert set(goals[:n]) <= set(p.ids)
        assert all(len({f"a{j}", f"b{j}"} & set(p.ids)) == 1 for j in range(n))
        if n == 16:
            for states in (1, 16, 17, 8192):
                req = reading.Request(tuple(goals), 2 * n, 2 * n, states)
                p = reading.plan(e, req, H)
                print(
                    "independent",
                    n,
                    "states",
                    states,
                    p.status,
                    p.body_bytes,
                    p.examined,
                )
                assert p.status == ("ready" if states >= 17 else "limit")
                assert p.examined <= states


def adapters():
    s = Session.practice(clock=lambda: T)
    d = s.request({"op": "state"})
    q = {
        "op": "reading",
        "targets": ["delivery"],
        "capacity": 4096,
        "items": 12,
        "head": d["head"],
        "config": d["config"],
    }
    for bound in (0, 1, 2, 5, 2048):
        with patch.object(s.store, "read", wraps=s.store.read) as access:
            p = s.request(dict(q, states=bound))
            print(
                "session",
                bound,
                p["status"],
                p["examined"],
                "ledger reads",
                access.call_count,
            )
            assert p["status"] == ("ready" if bound >= 2 else "limit")
            assert p["examined"] <= bound
            if not bound:
                assert access.call_count == 0
    for key, status in (
        ("--states", "limit"),
        ("--bytes", "budget"),
        ("--items", "budget"),
    ):
        a = parser().parse_args(
            [
                "reading",
                "--project",
                "space",
                "--owner",
                "owner",
                "--workspace",
                "synthetic-never-opened",
                key,
                "0",
                "G",
            ]
        )
        with patch("lingshu.__main__.FileStore", side_effect=AssertionError) as access:
            result = run(a)
            print(
                "cli",
                key,
                "0",
                result["status"],
                result["examined"],
                "opens",
                access.call_count,
            )
            assert (
                result["status"] == status
                and result["examined"] == access.call_count == 0
            )


def main():
    total = Counter()
    for seed_num, graphs, lo, hi, dense, old, current, changed in [
        (209342, 1250, 5, 10, False, 12673, 11009, 260),
        (410205, 1600, 8, 11, True, 154316, 146524, 213),
    ]:
        rng = Random(seed_num)
        counters = Counter()
        for _ in range(graphs):
            trial(rng.randint(lo, hi), rng, counters, dense)
        assert counters["directional_subsets"] == old
        assert counters["subsets"] == current
        assert counters["changed_graphs"] == changed
        print(seed_num, graphs, dict(counters), flush=True)
        total.update(counters)
    assert total["directional_bounds"] == 772831
    print("Total", dict(total), flush=True)
    scaled()
    adapters()
    print("All synthetic checks passed")


if __name__ == "__main__":
    main()
