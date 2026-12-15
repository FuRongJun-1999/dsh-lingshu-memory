"""Three disjoint promises. The cheapest global source can be foreign."""

import json
import unittest
from dataclasses import replace
from datetime import UTC, datetime

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins import context, levels
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 4, 1, tzinfo=UTC)
EVENT = "放映"


class LevelTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("local", "tester")
        self.e = Engine(MemoryStore(scope), scope, builtins())

        def row(k, body, **opts):
            return Note(k, "diary", "message", "票务", body, EVENT, T, "host", **opts)

        self.e.submit(
            tuple(
                Change("add", note=n)
                for n in (
                    replace(row("f", "外"), event="其他"),
                    row("a", "场地已落实。\n票价 20 元。"),
                    row("b", "影片确认。\t晚上七点"),
                    row("c", "初步结论", paths=(("a", "b"),)),
                    row("g", "可以开场", paths=(("f",), ("c",))),
                    row("x", "无法独立核对", paths=(("f",),)),
                    row("big", "很长" * 2000),
                )
            ),
            expected=self.e.store.read().head,
            token="start",
            known=T,
        )
        self.v = self.e.snapshot(Horizon(T, T))
        self.q = levels.Request(EVENT, ("g",), "evidence")

    def packet(self, **kwargs):
        return levels.collect(self.v, replace(self.q, **kwargs))

    def decode(self, p):
        self.assertEqual(len(p.payload.encode()), p.bytes_used)
        return [
            json.loads(line)
            for line in levels.expand(p.encoding, p.payload).splitlines()
        ]

    def test_address_only_has_revision_original_only_contains_target(self):
        a = self.packet(level="address")
        self.assertEqual(a.reached, "address")
        self.assertEqual(
            self.decode(a),
            [
                {
                    "scope": {"project": "local", "owner": "tester"},
                    "event": "放映",
                    "id": "g",
                    "revision": 1,
                    "part": "diary",
                }
            ],
        )
        b = self.packet(level="original")
        self.assertEqual(b.reached, "original")
        rows = self.decode(b)
        self.assertEqual(
            [(r["id"], r["body"], r["basis"]) for r in rows], [("g", "可以开场", ["c"])]
        )
        self.assertNotIn("初步结论", b.payload)
        self.assertFalse(levels.verify(self.e, self.q, b, now=T, present=b.payload))

    def test_evidence_is_grounded_in_actual_same_event_rows(self):
        e = self.packet()
        self.assertEqual((e.reached, e.status), ("evidence", "ready"))
        self.assertEqual(
            [(r["id"], r["body"], r["basis"]) for r in self.decode(e)],
            [
                ("a", "场地已落实。\n票价 20 元。", []),
                ("b", "影片确认。\t晚上七点", []),
                ("c", "初步结论", ["a", "b"]),
                ("g", "可以开场", ["c"]),
            ],
        )
        self.assertTrue(levels.verify(self.e, self.q, e, present=e.payload, now=T))
        self.assertFalse(levels.verify(self.e, self.q, e, present="", now=T))
        fake = replace(e, payload=e.payload.replace("20 元", "80 元"))
        self.assertFalse(
            levels.verify(self.e, self.q, fake, present=fake.payload, now=T)
        )
        self.e.submit((Change("archive", "a"),), expected=e.head, token="hide", known=T)
        self.assertFalse(levels.verify(self.e, self.q, e, present=e.payload, now=T))
        current = self.e.snapshot(Horizon(T, T))
        self.assertEqual(levels.collect(current, self.q).status, "blocked")
        self.assertIn("g", current.ready)

    def test_owner_address_is_not_a_route_or_a_disclosure(self):
        self.assertEqual(self.packet(level="address", targets=("x",)).status, "ready")
        for level in ("original", "evidence"):
            self.assertEqual(self.packet(level=level, targets=("x",)).status, "blocked")
        self.assertEqual(self.packet(level="address", targets=("f",)).ids, ())
        self.assertEqual(self.packet(targets=("missing",)).payload, "")

    def test_budget_for_complete_wire_form_no_silent_downgrade(self):
        e = self.packet()
        boundary = self.packet(max_bytes=e.bytes_used)
        self.assertEqual(boundary.payload, e.payload)
        self.assertNotEqual(boundary.request_digest, e.request_digest)
        for opts, expected in (
            ({"max_bytes": e.bytes_used - 1}, "budget"),
            ({"max_items": 3}, "budget"),
            ({"max_states": 1}, "limit"),
            ({"max_tokens": 500}, "meter_unavailable"),
        ):
            p = self.packet(**opts)
            self.assertEqual((p.status, p.reached, p.payload), (expected, "none", ""))
        meter = lambda s: len(s) + 7
        p = levels.collect(self.v, self.q, count_tokens=meter)
        self.assertEqual(p.tokens_used, meter(p.payload))
        self.assertFalse(
            levels.collect(
                self.v,
                replace(self.q, max_tokens=p.tokens_used - 1),
                count_tokens=meter,
            ).ids
        )
        with self.assertRaisesRegex(Rejected, "meter"):
            levels.collect(self.v, self.q, count_tokens=lambda s: False)

    def test_preserve_plain_subset_and_unpack_exact_lines(self):
        q = levels.Request(
            EVENT,
            ("a",),
            "original",
            optional=("big", "b", "c", "g", "f"),
            max_bytes=1100,
        )
        baseline = context.prepare(
            self.e,
            context.Request(
                self.e.scope, EVENT, q.targets, q.optional, max_bytes=q.max_bytes
            ),
            now=T,
        )
        p = levels.collect(self.v, q)
        self.assertEqual(
            (p.status, p.oversized, p.excluded), ("partial", ("big",), ("f",))
        )
        self.assertTrue(set(baseline.added) < set(p.ids))
        self.assertEqual(p.ids, ("a", "b", "c", "g"))
        self.assertEqual(p.encoding, "shared")
        raw = context.prepare(
            self.e, context.Request(self.e.scope, EVENT, p.ids), now=T
        )
        self.assertEqual(levels.expand(p.encoding, p.payload), raw.append)
        self.assertEqual(
            self.packet(level="original", targets=("a",)).encoding, "lines"
        )
        bad = '{"common":{"body":"原件"},"rows":[{"body":"替换"}]}'
        with self.assertRaises(Rejected):
            levels.expand("shared", bad)

    def test_workflow_selection_and_freshness(self):
        args = {
            "action": "collect",
            "event": EVENT,
            "targets": ["g"],
            "level": "evidence",
        }
        result = run(self.e, args, expected=self.v.head, now=T)
        self.assertEqual(result["ids"], ("a", "b", "c", "g"))
        for patch in (
            {"targets": "g"},
            {"scope": "other"},
            {"optional": ["a"]},
            {"level": "guess"},
        ):
            with self.assertRaises(Rejected):
                run(self.e, args | patch, expected=self.v.head, now=T)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            run(self.e, args, expected="old", now=T)

    def test_replan_when_cheapest_bodies_have_expensive_provenance(self):
        # Two bytes of source text can require a larger package than nine
        # when the original has a long title and an unrelated source label.
        base = self.v.live["a"]
        variants = (
            replace(
                base,
                id="first",
                title="很长的出处" * 18,
                body="ab",
                source="foreign_title",
            ),
            replace(base, id="second", body="alternate"),
            replace(base, id="target", body="G", paths=(("first",), ("second",))),
        )
        self.e.submit(
            tuple(Change("add", note=n) for n in variants),
            expected=self.v.head,
            token="alternates",
            known=T,
        )
        view = self.e.snapshot(Horizon(T, T))
        req = levels.Request(EVENT, ("target",), "evidence")
        first = levels.collect(view, req)
        self.assertEqual(first.ids, ("first", "target"))
        tight = replace(req, max_bytes=first.bytes_used - 1)
        packet = levels.collect(view, tight)
        self.assertEqual((packet.status, packet.ids), ("ready", ("second", "target")))
        self.assertNotIn("foreign_title", packet.payload)
        self.assertTrue(
            levels.verify(self.e, tight, packet, present=packet.payload, now=T)
        )
        self.assertEqual(packet.packages_checked, 2)
        self.assertEqual(
            levels.collect(view, replace(tight, max_states=2)).status, "limit"
        )
        # Token and byte constraints can disagree. The meter sees the entire wire string.
        measured = levels.collect(
            view,
            replace(req, max_tokens=1),
            count_tokens=lambda payload: 2 if "foreign_title" in payload else 1,
        )
        self.assertEqual(
            (measured.ids, measured.tokens_used), (("second", "target"), 1)
        )
        for k in ("first", "second"):
            self.assertEqual(
                measured.payload.count('"id":"' + k + '"'), int(k == "second")
            )

    def test_payload_trial_cap_is_not_reported_as_impossible(self):
        basis = self.v.live["a"]
        candidates = []
        targets = []
        for i in range(3):
            path = []
            for j in range(5):
                k = f"root{i}_{j}"
                candidates.append(replace(basis, id=k, body="a"))
                path.append((k,))
            targets.append(f"result{i}")
            candidates.append(replace(basis, id=targets[-1], paths=tuple(path)))
        self.e.submit(
            tuple(Change("add", note=n) for n in candidates),
            expected=self.v.head,
            token="many",
            known=T,
        )
        view = self.e.snapshot(Horizon(T, T))
        req = levels.Request(EVENT, tuple(targets), "evidence", max_tokens=1)
        p = levels.collect(view, req, count_tokens=lambda _: 2)
        self.assertEqual(
            (p.status, p.packages_checked, p.ids, p.payload), ("limit", 64, (), "")
        )
        self.assertGreater(p.examined, p.packages_checked)
