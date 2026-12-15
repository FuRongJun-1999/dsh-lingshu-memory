"""Offline evidence diagnostics for an operator-supplied synthetic chat benchmark.

No model calls, network, private workspaces or response grading. The optional
precomputed dense rankings must be independently supplied for the same prefixes.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Ledger, Note, Query, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.kernel.model import check, key, parse_time
from lingshu.plugins.importance import Review
from lingshu.plugins.search import builtins, hybrid, lexical
from lingshu.plugins.term_search import anchored, distinctive


def rows(path):
    return [
        loads(line)
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line
    ]


def keyed(path):
    data = rows(path)
    out = {r["id"]: r for r in data}
    check(len(out) == len(data), "duplicate_case")
    return out


def salt(person, turn):
    return sha256(f"draw-01|{person}|{turn}".encode()).digest()


def decisions(root, rankings=None):
    """Read histories and questions only. Lock selections before opening references."""
    exam = keyed(root / "exam-inputs.jsonl")
    routes = keyed(rankings) if rankings is not None else {}
    groups = defaultdict(list)
    for q in exam.values():
        person = q["persona"]
        check(key(person), "persona")
        groups[person].append(q)
    choices = {}
    daily = defaultdict(list)
    novelty = {}
    legacy = {}
    days = {}
    for person, questions in sorted(groups.items()):
        scope = Scope("synthetic", person)
        store = MemoryStore(scope)
        readers = builtins()
        base = readers.readers["diary"]
        engine = Engine(store, scope, readers)
        path = root / "histories" / (person + ".jsonl")
        fingerprint = sha256(path.read_bytes()).hexdigest()
        history = rows(path)
        seen = []
        offset = 0
        # Advance the ledger only as far as the trusted cutoff, even for equal timestamps.
        for q in [*sorted(questions, key=lambda z: z["cutoff_turn"]), None]:
            stop = q["cutoff_turn"] if q is not None else len(history)
            check(type(stop) is int and offset <= stop <= len(history), "prefix")
            while offset < stop:
                msg = history[offset]
                offset += 1
                check(msg["轮次"] == offset, "turn")
                body = msg["用户消息"]
                ts = parse_time(msg["逻辑时间"])
                n = Note(
                    str(offset), "diary", "message", "原话", body, "对话", ts, "self"
                )
                engine.submit(
                    (Change("add", note=n),),
                    expected=store.read().head,
                    token=str(offset),
                    known=ts,
                )
                # A separate full scan tests the indexed scorer and fixes the tie policy.
                raw = "".join(c for c in body if not c.isspace())
                pairs = set(pairwise(raw)) or {(raw, "")}
                overlap = max((len(s & pairs) for s in seen), default=0)
                seen.append(pairs)
                name = (person, offset)
                novelty[name] = Fraction(len(pairs) - overlap, len(pairs))
                legacy[name] = round(
                    0.5 * round(1 - overlap / len(pairs), 4)
                    + 0.3
                    + 0.2 * min(1, len(body) / 200),
                    4,
                )
                days[name] = ts.date()
                daily[person, ts.date()].append(offset)
            if q is None:
                continue
            check(q["history_sha256"] == fingerprint, "history")
            now = parse_time(q["now"])
            h = Horizon(now, now)
            v = engine.snapshot(h)
            check(len(v.live) == stop, "future")
            modes = {
                "overlap": lexical,
                "distinctive": distinctive,
                "anchored": anchored,
            }
            if routes:
                source = routes[q["id"]]
                check((source["persona"], source["cutoff"]) == (person, stop), "route")
                frozen = tuple(map(str, source["orders"]["dense"]))
                modes["fused"] = hybrid(lambda *args, order=frozen: order)
                modes["weighted_fusion"] = hybrid(
                    lambda *args, order=frozen: order, base=anchored
                )
            outputs = {}
            for mode, scorer in modes.items():
                e = Engine(store, scope, readers.replace(replace(base, scorer=scorer)))
                response = e.in_view("diary", Query(q["question"], 10, 3600), v)
                check(response.status not in ("invalid", "unavailable"), "reader")
                picked = [int(x.document.id) for x in response.hits]
                check(
                    all(0 < n <= stop for n in picked)
                    and len(picked) <= 10
                    and response.bytes_used <= 3600,
                    "budget",
                )
                outputs[mode] = [picked, response.bytes_used]
            choices[q["id"]] = outputs
        check(offset > 0, "empty")
        log = store.read()
        check(Ledger.load(log.dump(), scope) == log, "replay")
        report = Review(engine.snapshot(Horizon(ts, ts)))
        for i in range(1, offset + 1):
            score = report.scores[str(i)]
            check(
                score.deviation is None
                and abs(score.novelty - float(novelty[person, i])) < 1e-12
                and score.low == round(70 * score.novelty, 6)
                and abs(score.high - score.low - 30) < 1e-5,
                "impression",
            )
    orders = {}
    for (p, day), ids in daily.items():
        for field, values in (("new", novelty), ("old", legacy)):
            orders[p, day.isoformat(), field] = sorted(
                ids,
                key=lambda i, p=p, values=values: (values[p, i], salt(p, i)),
                reverse=True,
            )
    fixed = sha256(canonical([choices, sorted(orders.items())]).encode()).hexdigest()
    return fixed, (exam, choices, orders, days)


def evaluate(snapshot, answers, evidence):
    """Only user-cited turns for each scored fact. Never count a blank reference as success."""
    exam, choices, orders, days = snapshot
    key_rows = keyed(answers)
    sources = keyed(evidence)
    check(exam.keys() == key_rows.keys() == sources.keys(), "cases")
    later = defaultdict(set)
    sums = defaultdict(Counter)
    counts = Counter()
    for qid, q in exam.items():
        p = q["persona"]
        date = parse_time(q["now"]).date()
        wanted = set(key_rows[qid]["scored_fact_ids"])
        info = sources[qid]
        groups = {f["fact_id"]: set() for f in info["facts"] if f["fact_id"] in wanted}
        allowed = {
            f["fact_id"]: set(f["evidence_turns"])
            for f in info["facts"]
            if f["fact_id"] in wanted
        }
        for s in info["sources"]:
            turn = s["turn"]
            if s["speaker"] != "user" or turn not in allowed.get(s["fact_id"], ()):
                continue
            check(1 <= turn <= q["cutoff_turn"], "evidence")
            groups[s["fact_id"]].add(turn)
            day = days[p, turn]
            if day < date:
                later[p, day].add(turn)
        if not wanted or set(groups) != wanted or not all(groups.values()):
            counts["insufficient_user_sources"] += 1
            continue
        counts["eligible"] += 1
        for mode, (ids, cost) in choices[qid].items():
            totals = sums[mode]
            totals["bytes"] += cost
            totals["turns"] += len(ids)
            for k in (1, 3, 10):
                totals["complete_at_" + str(k)] += int(
                    all(set(ids[:k]) & g for g in groups.values())
                )
    daily = Counter()
    for (p, d), targets in later.items():
        if len(orders[p, d.isoformat(), "new"]) < 2:
            continue
        daily["days"] += 1
        for kind in ("old", "new"):
            daily[kind] += int(orders[p, d.isoformat(), kind][0] in targets)
    return {
        "questions": len(exam),
        "messages": len(days),
        "persona_days": len(orders) // 2,
        "daily": dict(daily),
        "coverage": {m: dict(r) for m, r in sums.items()},
        **counts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--dense", type=Path)
    args = parser.parse_args()
    digest, fixed = decisions(args.dataset, args.dense)
    print(canonical({"choices_sha256": digest}), flush=True)
    print(
        canonical(
            evaluate(
                fixed, args.dataset / "review-only" / "answer-key.jsonl", args.evidence
            )
        )
    )


if __name__ == "__main__":
    main()
