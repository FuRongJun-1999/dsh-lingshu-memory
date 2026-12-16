"""Three disjoint promises. The cheapest global source can be foreign."""

import json
import unittest
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from unittest import mock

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

    def test_column_packets_preserve_both_clocks_and_earlier_selections(self):
        ids = tuple(f"receipt-{i}" for i in range(1, 14))
        for i, k in enumerate(ids, 1):
            occurred = T + timedelta(hours=i)
            now = occurred if k != ids[-1] else occurred + timedelta(minutes=21)
            n = Note(
                k,
                "diary",
                "message",
                "签收",
                f"票号 {i}  🎬\n已验票。",
                EVENT,
                occurred,
                "host",
            )
            self.e.submit(
                (Change("add", note=n),),
                expected=self.e.store.read().head,
                token=f"turn-{i}",
                known=now,
            )
        view = self.e.snapshot(Horizon(now, now))
        for chosen in (ids[:-1], ids):
            req = levels.Request(EVENT, chosen, "original")
            baseline = levels.collect(view, req)
            packet = levels.collect(view, replace(req, packing="compact"))
            self.assertEqual(baseline.encoding, "shared")
            self.assertEqual(packet.encoding, "columns")
            self.assertLess(packet.bytes_used, baseline.bytes_used)
            raw = context.prepare(
                self.e,
                context.Request(self.e.scope, EVENT, chosen, max_bytes=8192),
                now=now,
            )
            self.assertEqual(raw.status, "ready")
            self.assertEqual(packet.plain_bytes, len(raw.append.encode("utf8")))
            self.assertEqual(levels.expand(packet.encoding, packet.payload), raw.append)
            table = json.loads(packet.payload)
            if chosen == ids:
                self.assertNotIn("same_as", table)
                self.assertIn("learned", table["columns"])
                last = json.loads(raw.append.strip().split("\n")[-1])
                self.assertNotEqual(last["learned"], last["occurred"])
            else:
                self.assertEqual(table.get("same_as"), {"learned": "occurred"})
            tight = replace(
                req,
                targets=chosen[:1],
                optional=chosen[1:],
                max_bytes=packet.bytes_used,
            )
            old = levels.collect(view, tight)
            new = levels.collect(view, replace(tight, packing="compact"))
            self.assertTrue(set(old.ids) < set(new.ids))
            self.assertEqual((new.ids, new.payload), (chosen, packet.payload))
            self.assertTrue(
                levels.verify(
                    self.e,
                    replace(tight, packing="compact"),
                    new,
                    present=new.payload,
                    now=now,
                )
            )
            self.assertFalse(
                levels.verify(self.e, tight, new, present=new.payload, now=now)
            )
            wire = run(
                self.e,
                {
                    "action": "collect",
                    "event": EVENT,
                    "targets": list(chosen),
                    "level": "original",
                    "packing": "compact",
                },
                expected=view.head,
                now=now,
            )
            self.assertEqual(wire["payload"], packet.payload)

        def costly_table(s):
            return 100000 if '"columns":' in s else len(s.encode("utf8"))

        cheap = levels.collect(
            view,
            replace(req, packing="compact", max_tokens=baseline.bytes_used),
            count_tokens=costly_table,
        )
        self.assertEqual((cheap.ids, cheap.encoding), (ids, "shared"))
        for extra in [
            {"columns": [*table["columns"], "id"]},
            {"columns": [[]]},
            {"columns": list(reversed(table["columns"]))},
            {"rows": [*table["rows"][:-1], table["rows"][-1][1:]]},
            {"common": {**table["common"], "id": "hidden"}},
            {"same_as": {"learned": "occurred"}},
            {"same_as": {"body": "title"}},
            {"extra": True},
        ]:
            with self.subTest(keys=list(extra)), self.assertRaises(Rejected):
                levels.expand("columns", json.dumps(table | extra))
        for bad in (1, True, "yes", [], None):
            with self.assertRaises(Rejected):
                replace(req, packing=bad)
        with self.assertRaises(Rejected):
            replace(self.q, packing="compact")

    def test_conserve_measures_actual_spend_then_preserves_the_plain_selection(self):
        required = ("a",)
        optional = ("big", "c", "g", "b", "f")
        for meter in (None, lambda s: len(s.encode("utf8")) // 2 + int("🎬" in s)):
            for cap in (0, 150, 450, 730, 870, 930, 1250, 3200):
                with self.subTest(tokens=meter is not None, cap=cap):
                    limits = (
                        {"max_bytes": cap}
                        if meter is None
                        else {"max_bytes": 8192, "max_tokens": cap}
                    )
                    req = levels.Request(
                        EVENT,
                        required,
                        "original",
                        optional=optional,
                        packing="conserve",
                        **limits,
                    )
                    baseline = context.prepare(
                        self.e,
                        context.Request(
                            self.e.scope, EVENT, required, optional, **limits
                        ),
                        now=T,
                        count_tokens=meter,
                    )
                    got = levels.collect(self.v, req, count_tokens=meter)
                    if not baseline.added:
                        self.assertEqual((got.status, got.payload), ("budget", ""))
                        continue
                    self.assertTrue(set(baseline.added) <= set(got.ids))
                    self.assertEqual(got.baseline.items, len(baseline.added))
                    self.assertEqual(
                        got.baseline.bytes_used, len(baseline.append.encode("utf8"))
                    )
                    if meter is None:
                        self.assertIsNone(got.baseline.tokens_used)
                        self.assertLessEqual(got.bytes_used, got.baseline.bytes_used)
                    else:
                        self.assertEqual(
                            got.baseline.tokens_used, meter(baseline.append)
                        )
                        self.assertLessEqual(got.tokens_used, got.baseline.tokens_used)
                    self.assertLessEqual(got.bytes_used, req.max_bytes)
                    self.assertNotIn("f", got.ids)
        both = levels.Request(EVENT, ("a", "b"), "original", packing="compact")
        compact = levels.collect(self.v, both)
        self.assertLess(compact.bytes_used, compact.plain_bytes)
        strict = replace(both, packing="conserve", max_bytes=compact.bytes_used)
        self.assertEqual(levels.collect(self.v, strict).status, "budget")
        self.assertEqual(
            levels.collect(self.v, replace(strict, packing="compact")).status, "ready"
        )

    def test_do_not_serialize_a_known_oversize_optional_body_or_an_invisible_item(self):
        req = levels.Request(
            EVENT,
            ("a",),
            "original",
            optional=("big", "f", "b"),
            max_bytes=1000,
            packing="compact",
        )
        with mock.patch.object(context, "line", wraps=context.line) as render:
            p = levels.collect(self.v, req)
        self.assertEqual(p.ids, ("a", "b"))
        self.assertEqual((p.oversized, p.excluded), (("big",), ("f",)))
        self.assertEqual([call.args[1] for call in render.call_args_list], ["a", "b"])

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
