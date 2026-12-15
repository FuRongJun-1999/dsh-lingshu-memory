"""Untrusted similarity, missing links, competition, budgets and owner masks."""

import unittest
from dataclasses import asdict, replace
from datetime import UTC, datetime

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.inquiry import Condition, Request, trace
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 6, 1, tzinfo=UTC)


def item(k, event="交接", title="说明", body="记录", **kw):
    return Note(k, "diary", "event", title, body, event, T, k, origin="observed", **kw)


class InquiryTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("local", "example")
        self.e = Engine(MemoryStore(scope), scope, builtins())
        self.write(
            *(
                Change("add", note=n)
                for n in (
                    item("goal", paths=(("a", "b"), ("c",))),
                    item("a", tags=("快递",)),
                    item("b", title="同意"),
                    item("c", title="验收单"),
                    item("no", against=("c",)),
                    item("foreign", "外部", "签收原件"),
                    item("link", "快递", tags=("收货", "交接")),
                    item("got", "收货", "签收原件"),
                    item("guess", title="签收原件", complete=False),
                    item("d", paths=(("e",),)),
                    item("e", paths=(("d",),)),
                    item("cross", paths=(("foreign",),)),
                    Note(
                        "plan",
                        "library",
                        "goal",
                        "签收原件",
                        "仅是目标",
                        "交接",
                        T,
                        "plan",
                    ),
                )
            )
        )

    def write(self, *changes):
        log = self.e.store.read()
        self.e.submit(
            changes, expected=log.head, token=f"batch-{len(log.commits)}", known=T
        )
        self.v = self.e.snapshot(Horizon(T, T))

    def test_current_proof_prefers_an_intact_route(self):
        t = trace(self.v, Request("交接", ("goal",)))
        self.assertEqual(t.status, "located")
        self.assertEqual([a.id for a in t.addresses], ["goal", "a", "b"])
        self.assertEqual(t.addresses[0].via, ("a", "b"))
        self.assertNotIn("记录", str(asdict(t)))

    def test_gap_traces_revision_chain_and_objection_without_replacing(self):
        self.write(Change("correct", "b", item("next")))
        self.write(Change("change", "next", item("new")))
        t = trace(self.v, Request("交接", ("goal",)))
        self.assertEqual(t.status, "gaps")
        self.assertEqual(
            [(g.reason, g.route, g.leads) for g in t.gaps],
            [
                ("no_route", None, ()),
                ("superseded", 1, ("new",)),
                ("challenged", 2, ("no",)),
            ],
        )
        self.assertNotIn("goal", self.v.ready)
        self.assertEqual(self.v.live["goal"].paths, (("a", "b"), ("c",)))

    def test_two_hops_only_via_permitted_bridges(self):
        q = Request(
            "交接",
            conditions=(Condition("签收原件", origin="observed"),),
            related=("快递", "收货", "外部"),
        )
        t = trace(self.v, q)
        self.assertEqual(t.status, "leads")
        self.assertEqual(
            [(s.event, s.via, s.leads) for s in t.searches],
            [("交接", (), ()), ("快递", ("a",), ()), ("收货", ("a", "link"), ("got",))],
        )
        self.assertEqual(trace(self.v, replace(q, related=("收货",))).status, "gaps")
        self.assertEqual(trace(self.v, replace(q, max_depth=1)).status, "limit")
        self.assertEqual(trace(self.v, replace(q, max_steps=2)).steps, 2)
        self.assertEqual(trace(self.v, replace(q, max_steps=2)).status, "limit")
        self.assertEqual(trace(self.v, replace(q, max_hits=0)).status, "limit")
        self.write(Change("archive", "link"))
        self.assertEqual(trace(self.v, q).status, "gaps")

    def test_foreign_reference_is_a_lead_only_on_explicit_request(self):
        q = Request("交接", ("cross",), (Condition("原件", part="diary"),))
        t = trace(self.v, q)
        self.assertNotIn("foreign", str(asdict(t)))
        allowed = trace(self.v, replace(q, related=("外部",)))
        self.assertEqual(allowed.searches[-1].leads, ("foreign",))
        self.assertEqual(allowed.status, "gaps")
        self.assertFalse(allowed.addresses)

    def test_no_leak_from_withdrawn_or_disabled_source(self):
        self.write(Change("withdraw", "b"))
        t = trace(self.v, Request("交接", ("goal",)))
        gap = next(g for g in t.gaps if g.reason == "unavailable")
        self.assertIsNone(gap.reference)
        self.assertFalse(t.searches)
        other = Engine(self.e.store, self.e.scope, builtins().subset(("library",)))
        result = run(
            other,
            {
                "action": "trace",
                "event": "交接",
                "targets": ["goal"],
                "conditions": [{"term": "原件", "origin": "observed"}],
            },
            expected=self.v.head,
            now=T,
        )
        self.assertEqual(result["status"], "gaps")
        self.assertEqual(result["steps"], 2)
        self.assertNotIn("got", str(result))

    def test_cycle_unknown_distinct_from_budget(self):
        q = Request("交接", ("d",))
        self.assertEqual((trace(self.v, q).status, trace(self.v, q).steps), ("gaps", 3))
        self.assertEqual(trace(self.v, replace(q, max_steps=0)).status, "limit")
        self.assertEqual(
            trace(self.v, Request("交接", conditions=(Condition("不存在"),))).status,
            "gaps",
        )
        for kwargs in (
            {"max_steps": True},
            {"max_depth": 7},
            {"related": ("交接",)},
            {"targets": ("d", "d")},
        ):
            with self.assertRaises(Rejected):
                replace(q, **kwargs)

    def test_archived_reference_and_chain_are_opaque_to_the_walk(self):
        self.write(Change("archive", "b"))
        result = trace(self.v, Request("交接", ("goal",)))
        self.assertEqual(result.status, "gaps")
        self.assertEqual(
            [(g.reason, g.reference, g.leads) for g in result.gaps if g.route == 1],
            [("unavailable", None, ())],
        )
        self.assertFalse(result.searches)
        self.assertIn("goal", self.v.ready)
        self.assertNotIn("goal", self.v.readable())
        self.write(Change("restore", "b"))
        self.assertEqual(trace(self.v, Request("交接", ("goal",))).status, "located")
        self.write(Change("change", "b", item("middle", title="另补")))
        self.write(Change("change", "middle", item("new", title="后续版")))
        self.write(Change("archive", "middle"))
        cut = trace(self.v, Request("交接", ("goal",)))
        self.assertEqual([g.leads for g in cut.gaps if g.reason == "superseded"], [()])
        self.assertNotIn("middle", str(asdict(cut)))
        self.assertNotIn("new", str(asdict(cut)))
