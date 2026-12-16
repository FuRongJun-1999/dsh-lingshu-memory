"""Independent cases for owner assertions, visibility and exact-evidence links."""

from __future__ import annotations

import unittest
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from itertools import count, product

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Rejected, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.network import Network
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session
from lingshu.workflow import run

T = datetime(2026, 2, 3, 9, tzinfo=UTC)
MARKET = "春日市集"
NEXT = T + timedelta(minutes=1)


def source(k, **overrides):
    n = Note(k, "diary", "message", "合成材料", "原话" + k, MARKET, T, k)
    return Change("add", note=replace(n, **overrides))


class ContactTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("practice", "operator")
        self.store = MemoryStore(scope)
        self.engine = Engine(self.store, scope, builtins())
        self.tokens = count()
        self.clock = T
        self.submit(
            source("d1", origin="observed"),
            source("d2"),
            source("other", event="车站"),
            source("c", part="contacts", kind="profile"),
            source("p", part="contacts", kind="promise", role="duty"),
            source("l", part="library", kind="claim"),
        )
        self.a = self.write(
            "save_person", name="苏年", caption="插图", aliases=["小苏", "Su"]
        )["ids"][0]
        self.b = self.write(
            "save_person", name="苏年", caption="装订", aliases=["小苏"]
        )["ids"][0]
        self.link = {
            "left": self.a,
            "right": self.b,
            "matter": MARKET,
            "label": "交付",
            "evidence": ["d1"],
            "symmetric": False,
        }

    @property
    def head(self):
        return self.store.read().head

    def submit(self, *batch):
        return self.engine.submit(
            batch,
            expected=self.head,
            token=f"batch{next(self.tokens)}",
            known=self.clock,
        )

    def read(self, action, *, engine=None, **kw):
        return run(
            engine or self.engine,
            {"action": action, **kw},
            expected=self.head,
            now=self.clock,
        )

    def write(self, action, **kw):
        return self.read(action, token=f"owner{next(self.tokens)}", **kw)

    def connect(self, **changes):
        return self.write("save_relation", **(self.link | changes))["ids"][0]

    def detail(self, **opts):
        return self.read("contact_view", person=self.a, matter=MARKET, **opts)

    def graph(self, **opts):
        return self.read("contact_network", start=self.a, matter=MARKET, **opts)

    def test_names_and_aliases_are_only_selectors(self):
        before = self.head
        for query in ("苏年", "小苏"):
            people = self.read("contact_directory", query=query)["people"]
            self.assertEqual([p["id"] for p in people], [self.a, self.b])
            self.assertEqual(len({p["code"] for p in people}), 2)
        for query in ("插图", "ＳＵ", self.a[-6:]):
            [p] = self.read("contact_directory", query=query)["people"]
            self.assertEqual(p["id"], self.a)
        self.assertEqual(self.detail()["status"], "unknown")
        self.assertFalse(self.graph()["edges"])
        self.assertEqual(self.head, before)
        with self.assertRaisesRegex(Rejected, "missing_target"):
            self.connect(left="Su")

    def test_strict_input_is_atomic(self):
        before = self.head
        for payload in (
            {"name": "\u200b"},
            {"name": "有\ufeff别"},
            {"name": "\u202e假"},
            {"name": "\n换行"},
            {"name": "\u200d"},
            {"name": 1},
            {"name": "甲", "caption": "x" * 65},
            {"name": "甲", "aliases": ["甲"]},
            {"name": "甲", "aliases": ["A", "Ａ"]},
            {"name": "甲", "aliases": ["p"] * 13},
            {"name": "乙", "owner": "someone"},
            {"name": "人", "known_by": T.isoformat()},
        ):
            with self.subTest(payload=payload), self.assertRaises(Rejected):
                self.write("save_person", **payload)
        for changes in (
            {"symmetric": 1},
            {"left": self.b},
            {"label": " "},
            {"label": "a" * 33},
            {"evidence": ["d1"] * 2},
            {"evidence": []},
            {"evidence": None},
            {"evidence": ["other"]},
            {"evidence": [self.a]},
            {"evidence": ["missing"]},
            {"evidence": ["d1"], "observation": "不混用"},
            {"until": T.isoformat()},
            {"authorize": True},
            {"matter": None},
        ):
            with self.subTest(changes=changes), self.assertRaises(Rejected):
                self.connect(**changes)
        self.assertEqual(self.head, before)

    def test_inline_observation_commits_once_and_withdrawal_is_separate(self):
        initial = len(self.store.read().commits)
        receipt = self.write(
            "save_relation",
            **(self.link | {"observation": "交付了草稿", "evidence": []}),
        )
        edge, original = receipt["ids"]
        self.assertEqual(len(self.store.read().commits), initial + 1)
        [e] = self.graph()["edges"]
        self.assertEqual((e["id"], e["evidence"]), (edge, (original,)))
        self.assertNotIn("交付了草稿", canonical(e))
        self.write("remove_contact", edition=edge)
        self.assertFalse(self.graph()["edges"])
        self.assertEqual(
            self.engine.snapshot(Horizon(T, T)).live[original].body, "交付了草稿"
        )
        before = self.head
        with self.assertRaisesRegex(Rejected, "link"):
            self.connect(left=self.b, observation="不得留下原文", evidence=[])
        self.assertEqual(before, self.head)
        self.assertNotIn("不得留下", self.store.read().dump())

    def test_no_authority_or_evidence_from_graph_records(self):
        edge = self.connect()
        pin = self.write("pin_contact", person=self.a, source="p")["ids"][0]
        self.submit(
            source(
                "guess",
                part="library",
                kind="claim",
                paths=((self.a,), (edge,), (pin,)),
            )
        )
        view = self.engine.snapshot(Horizon(T, T))
        self.assertTrue({self.a, self.b, edge, pin}.isdisjoint(view.editions))
        self.assertEqual(view.proofs["guess"].use, "missing")
        self.assertNotIn("guess", view.readable())
        self.assertFalse(
            self.engine.search(
                "contacts", Query("苏年", inspect=True), Horizon(T, T)
            ).hits
        )
        self.assertNotIn("permission", canonical(self.graph()))
        self.write("remove_contact", edition=self.a)
        self.assertIn("p", self.engine.snapshot(Horizon(T, T)).readable())
        with self.assertRaisesRegex(Rejected, "protected"):
            self.submit(Change("archive", "p"))

    def test_duplicate_semantics_and_editions(self):
        first = self.connect(symmetric=True, evidence=["d1", "d2"])
        with self.assertRaisesRegex(Rejected, "duplicate_relation"):
            self.connect(
                left=self.b, right=self.a, symmetric=True, evidence=["d2", "d1"]
            )
        other = self.connect(label="协作", symmetric=True)
        with self.assertRaisesRegex(Rejected, "wrong_lineage"):
            self.connect(previous=first, left=self.b, right=self.a)
        with self.assertRaisesRegex(Rejected, "wrong_lineage"):
            self.connect(previous=first, matter="车站", evidence=["other"])
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.connect(previous=self.a)
        update = self.connect(previous=first, label="校对")
        self.assertNotEqual(update, first)
        self.assertEqual(
            {e["id"]: e["edition"] for e in self.graph()["edges"]},
            {first: update, other: other},
        )
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.write("remove_contact", edition=first)

    def test_independent_sources_survive_archive_and_restore(self):
        one = self.connect()
        self.submit(Change("archive", "d1"))
        self.assertFalse(self.graph()["edges"])
        self.assertFalse(self.detail()["review"])
        two = self.connect(evidence=["d2"])
        self.submit(Change("restore", "d1"))
        self.assertEqual({e["id"] for e in self.graph()["edges"]}, {one, two})
        self.write("remove_contact", edition=one)
        self.assertEqual([e["id"] for e in self.graph()["edges"]], [two])

    def test_every_required_original_must_be_available_before_traversal(self):
        hidden = self.connect(evidence=["d1", "l"])
        visible = self.connect(evidence=["c"], label="递交确认")
        for library, diary, contacts in product((True, False), repeat=3):
            names = tuple(
                p
                for p, on in zip(
                    ("library", "diary", "contacts"),
                    (library, diary, contacts),
                    strict=True,
                )
                if on
            )
            sub = Engine(self.store, self.store.scope, builtins().subset(names))
            if not contacts:
                with self.assertRaisesRegex(Rejected, "unavailable"):
                    self.graph(engine=sub)
                continue
            all_visible = diary and library
            result = self.graph(engine=sub)
            self.assertEqual(
                {e["id"] for e in result["edges"]},
                {hidden, visible} if all_visible else {visible},
            )
            self.assertEqual(result["steps"], 2 if all_visible else 1)
            if not all_visible:
                self.assertNotIn(hidden, canonical(result))
                self.assertNotIn("交付", canonical(result))
                self.assertNotIn("d1", str([e["evidence"] for e in result["edges"]]))
                self.assertEqual(
                    self.graph(engine=sub, max_steps=1, target=self.b)["status"],
                    "found",
                )
                self.assertFalse(self.detail(engine=sub)["review"])

    def test_visible_conflict_is_never_treated_as_a_simple_retraction(self):
        self.connect()
        self.submit(
            source(
                "challenge",
                part="library",
                kind="claim",
                title="另一种说法",
                against=("d1",),
            )
        )
        sub = Engine(
            self.store, self.store.scope, builtins().subset(("diary", "contacts"))
        )
        for op in [None, "archive", "restore"]:
            if op:
                self.submit(Change(op, "challenge"))
            for e in (sub, self.engine):
                displayed = self.detail(engine=e)
                self.assertFalse(self.graph(engine=e)["edges"])
                self.assertEqual(displayed["status"], "disputed")
                self.assertEqual(displayed["review"][0]["reason"], "disputed")
                self.assertNotIn("challenge", canonical(displayed))
                self.assertNotIn("另一种说法", canonical(displayed))
                self.assertEqual(
                    self.read("contact_directory", engine=e)["review_matters"], [MARKET]
                )
        self.submit(Change("withdraw", "challenge"))
        self.assertEqual(self.detail()["status"], "known")
        self.assertEqual(self.graph(target=self.b)["status"], "found")
        self.submit(Change("withdraw", "d1"))
        self.assertEqual(self.detail()["status"], "unknown")
        self.assertNotIn(MARKET, canonical(self.read("contact_directory")))

    def test_card_sections_are_explicit_scoped_and_do_not_convert_guess_to_fact(self):
        self.submit(
            source(
                "guess",
                part="library",
                kind="hypothesis",
                origin="inferred",
                paths=(("d1",),),
            ),
            source(
                "told",
                part="library",
                kind="hypothesis",
                origin="retold",
                paths=(("d1",),),
            ),
            source(
                "invented",
                part="library",
                kind="hypothesis",
                origin="imagined",
                paths=(("d1",),),
            ),
            source("derived", part="library", kind="claim", paths=(("c",),)),
            source(
                "wrong",
                part="library",
                kind="hypothesis",
                origin="inferred",
                paths=(("other",),),
            ),
        )
        refs = {
            "guess": "inference",
            "c": "profile",
            "d2": "interaction",
            "p": "promise",
        }
        self.write("pin_contact", person=self.a, source="guess")
        self.assertEqual(self.detail()["status"], "unknown")
        for k in ("c", "d2", "p", "other"):
            self.write("pin_contact", person=self.a, source=k)
        self.assertEqual(
            {i["source"]: i["category"] for i in self.detail()["items"]}, refs
        )
        self.assertFalse(
            self.read("contact_view", person=self.b, matter=MARKET)["items"]
        )
        self.assertFalse(self.read("contact_view", person=self.a, matter=None)["items"])
        with self.assertRaisesRegex(Rejected, "duplicate_item"):
            self.write("pin_contact", person=self.a, source="d2")
        for k in ("wrong", "told", "invented", "derived"):
            with self.assertRaisesRegex(Rejected, "missing_reference"):
                self.write("pin_contact", person=self.a, source=k)
        for k in ("guess", "told", "invented", "derived", "wrong"):
            with self.assertRaisesRegex(Rejected, "missing_reference"):
                self.connect(evidence=[k])
        self.assertFalse(
            set(refs)
            & {r["id"] for r in self.read("contact_sources", person=self.a)["sources"]}
        )
        self.submit(Change("archive", "d1"))
        self.assertNotIn("guess", canonical(self.detail()["items"]))

    def test_host_malformed_annotation_cannot_pollute_or_hide_other_cards(self):
        original = self.engine.snapshot(Horizon(T, T)).controls[0].note
        fake = replace(
            original,
            id="person-altered",
            event="person-altered",
            body='{"name":"捏造"}',
        )
        self.submit(Change("add", note=fake))
        self.assertNotIn("捏造", canonical(self.read("contact_directory")))
        self.assertEqual(len(self.read("contact_directory")["people"]), 2)
        scope = Scope("different", "owner")
        second = Engine(MemoryStore(scope), scope, builtins())
        second.submit(
            (Change("add", note=original),),
            expected=second.store.read().head,
            token="copy",
            known=T,
        )
        self.assertEqual(
            Network(second.snapshot(Horizon(T, T))).directory()["people"], []
        )
        for role in ("duty", "personal", "normal"):
            with self.assertRaisesRegex(Rejected, "control"):
                replace(original, role=role)
        self.assertTrue(
            replace(original, part="external", role="normal", complete=True).root
        )

    def test_stale_and_invalid_requests_fail_before_mutation(self):
        before = self.head
        self.connect()
        mark = self.head
        for query in (
            {"action": "save_person", "name": "旧", "token": "stale"},
            {"action": "contact_directory"},
        ):
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                run(self.engine, query, expected=before, now=T)
        for opts in (
            {"direction": "any"},
            {"max_nodes": 0},
            {"max_depth": 7},
            {"max_steps": False},
            {"max_edges": 3.5},
            {"known_by": NEXT.isoformat()},
            {"project": "other"},
            {"valid_at": "2026-01-01"},
        ):
            with self.assertRaises(Rejected):
                self.graph(**opts)
        with self.assertRaisesRegex(Rejected, "stale_target"):
            self.write("remove_contact", edition="p")
        self.assertEqual(self.head, mark)

    def test_expiring_evidence_rechecked_without_commit_or_config_change(self):
        self.submit(source("timed", until=NEXT))
        edge = self.connect(evidence=["timed"])
        app = Session(self.store, clock=lambda: self.clock)
        before = self.head

        def scene(**changes):
            return app.request(
                {
                    "op": "contact_read",
                    "config": app.config,
                    "head": before,
                    "input": {
                        "action": "contact_scene",
                        "start": self.a,
                        "matter": MARKET,
                        "selected": {"kind": "relation", "id": edge},
                        **changes,
                    },
                }
            )

        fresh = scene()
        self.assertEqual(fresh["selected"]["id"], edge)
        self.assertEqual(fresh["next_expiry"], NEXT.isoformat())
        fresh["graph"]["nodes"][0]["name"] = "本地返回值被改"
        self.assertEqual(scene()["graph"]["nodes"][0]["name"], "苏年")
        self.clock = NEXT
        later = scene()
        self.assertFalse(later["graph"]["edges"])
        self.assertEqual(later["selected"], {"kind": "person", "id": self.a})
        self.assertEqual(later["detail"]["status"], "unknown")
        self.assertFalse(later["next_expiry"])
        with self.assertRaisesRegex(Rejected, "selection"):
            scene(selected={"kind": "person", "id": self.b, "force": True})
        self.assertEqual(self.head, before)

    def test_scheduled_objection_from_disabled_part_rechecked_even_on_cache_hit(self):
        edge = self.connect()
        self.submit(
            source(
                "later",
                part="contacts",
                kind="agreement",
                against=("d1",),
                occurred=NEXT,
                until=NEXT + timedelta(hours=1),
            )
        )
        # The operator can use a custom subset of contact kinds. Its hidden
        # objection still changes the readable set at the scheduled instant.
        registry = builtins()
        contacts = registry.readers["contacts"]
        registry = registry.replace(
            replace(
                contacts, kinds=tuple(k for k in contacts.kinds if k != "agreement")
            )
        )
        app = Session(self.store, registry=registry, clock=lambda: self.clock)
        req = {
            "op": "contact_read",
            "config": app.config,
            "head": self.head,
            "input": {"action": "contact_network", "start": self.a, "matter": MARKET},
        }
        for stamp, ids in [
            (T, [edge]),
            (NEXT, []),
            (NEXT + timedelta(hours=1), [edge]),
        ]:
            self.clock = stamp
            answer = app.request(req)
            self.assertEqual([e["id"] for e in answer["edges"]], ids)
            self.assertNotIn("later", canonical(answer))

    def test_studio_operator_boundary_pause_and_history(self):
        app = Session(self.store, clock=lambda: self.clock)
        config = app.config
        summary = app.request({"op": "state"})
        kinds = next(p["kinds"] for p in summary["plugins"] if p["id"] == "contacts")
        self.assertTrue(set(kinds).isdisjoint({"person", "relation", "contact_item"}))
        self.assertNotIn(self.a, canonical(summary))
        annotation = self.engine.snapshot(Horizon(T, T)).controls[0].note
        with self.assertRaisesRegex(Rejected, "control"):
            app.request(
                {
                    "op": "write",
                    "config": config,
                    "expected": self.head,
                    "token": "raw",
                    "change": loads(
                        canonical({"op": "add", "note": asdict(annotation)})
                    ),
                }
            )
        with self.assertRaisesRegex(Rejected, "request"):
            app.request(
                {
                    "op": "contact_example",
                    "config": config,
                    "head": self.head,
                    "token": "example",
                }
            )
        request = {
            "op": "contact_read",
            "config": config,
            "head": self.head,
            "input": {"action": "contact_directory"},
        }
        self.assertEqual(len(app.request(request)["people"]), 2)
        self.assertEqual(app.request(request | {"at": "2026-02-02"})["people"], [])
        with self.assertRaisesRegex(Rejected, "action"):
            app.request(
                request
                | {"input": {"action": "save_person", "name": "甲", "token": "raw"}}
            )
        with self.assertRaisesRegex(Rejected, "historical"):
            app.request(
                request
                | {
                    "op": "work",
                    "at": "2026-02-02",
                    "input": {"action": "save_person", "name": "甲", "token": "raw"},
                }
            )
        enabled = list(app.enabled)

        def config_to(names, paused):
            return app.request(
                {
                    "op": "configure",
                    "config": app.config,
                    "enabled": names,
                    "paused": paused,
                }
            )

        config_to(["diary"], False)
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            app.request(request)
        with self.assertRaisesRegex(Rejected, "unavailable"):
            app.request(request | {"config": app.config})
        self.assertFalse(config_to(enabled, True)["network"])
        with self.assertRaisesRegex(Rejected, "paused"):
            app.request(request | {"config": app.config})
        config_to(enabled, False)
        self.assertEqual(
            len(app.request(request | {"config": app.config})["people"]), 2
        )
        self.assertEqual(request["head"], self.head)

    def test_backlinks_are_explicit_pageable_and_bound_to_one_edition(self):
        self.assertEqual(self.read("contact_references", source="d1")["links"], [])
        self.connect()
        self.write("pin_contact", person=self.b, source="d1")
        first = self.read("contact_references", source="d1", limit=1)
        self.assertTrue(first["more"])
        self.assertEqual(first["links"][0]["person"]["id"], self.b)
        last = self.read("contact_references", source="d1", offset=1, limit=1)
        self.assertFalse(last["more"])
        self.assertEqual(last["links"][0]["left"]["id"], self.a)
        self.assertEqual(last["links"][0]["right"]["id"], self.b)
        with self.assertRaisesRegex(Rejected, "budget"):
            self.read("contact_references", source="d1", offset=True)
        self.submit(Change("archive", "d1"))
        with self.assertRaisesRegex(Rejected, "missing_reference"):
            self.read("contact_references", source="d1")
        self.submit(Change("restore", "d1"))
        prior = self.engine.snapshot(Horizon(T, T)).live["d1"]
        self.submit(Change("correct", "d1", replace(prior, id="new")))
        for key in ("d1", "new"):
            self.assertFalse(self.read("contact_references", source=key)["links"])

    def test_only_explicit_review_can_repair_a_stale_attachment(self):
        pin = self.write("pin_contact", person=self.a, source="d1")["ids"][0]
        edge = self.connect()

        def inspect(edition, person=None):
            return self.read(
                "contact_review",
                person=person or self.a,
                matter=MARKET,
                edition=edition,
            )

        with self.assertRaisesRegex(Rejected, "missing_target"):
            inspect(edge)
        self.submit(source("opposing", part="library", kind="claim", against=("d1",)))
        self.assertFalse(self.graph()["edges"])
        self.assertNotIn("交付", canonical(self.detail()))
        self.assertEqual(inspect(edge)["label"], "交付")
        self.assertNotIn("opposing", canonical(inspect(edge)))
        self.assertEqual(inspect(pin)["source"], "d1")
        with self.assertRaisesRegex(Rejected, "missing_target"):
            inspect(pin, self.b)
        for person, k in [(self.b, "d2"), (self.a, "other")]:
            with self.assertRaisesRegex(Rejected, "wrong_lineage"):
                self.write("pin_contact", previous=pin, person=person, source=k)
        self.clock = NEXT
        new = self.write("pin_contact", previous=pin, person=self.a, source="d2")[
            "ids"
        ][0]
        self.assertNotEqual(new, pin)
        self.connect(previous=edge, evidence=["d2"])
        self.assertFalse(self.detail()["review"])
        self.assertEqual(self.detail()["status"], "known")
        self.assertEqual(self.detail()["items"][0]["source"], "d2")
        self.assertEqual(self.detail()["relations"][0]["evidence"], ("d2",))
        self.submit(Change("withdraw", "opposing"))
        self.assertFalse(self.read("contact_references", source="d1")["links"])
        self.write("remove_contact", edition=new)
        self.assertFalse(self.detail()["items"])

    def test_unavailable_material_has_no_review_backdoor(self):
        edge = self.connect()
        self.submit(source("dispute", part="library", kind="claim", against=("d1",)))
        sub = Engine(self.store, self.store.scope, builtins().subset(("contacts",)))
        for mode in ("off", "archived", "withdrawn"):
            if mode == "archived":
                self.submit(Change("archive", "d1"))
            if mode == "withdrawn":
                self.submit(Change("withdraw", "d1"))
            with (
                self.subTest(mode=mode),
                self.assertRaisesRegex(Rejected, "missing_target"),
            ):
                self.read(
                    "contact_review",
                    engine=sub if mode == "off" else self.engine,
                    edition=edge,
                    matter=MARKET,
                    person=self.a,
                )

    def test_one_challenged_conjunct_disables_exactly_its_own_route(self):
        shared = self.connect(evidence=["d1", "l"])
        alternative = self.connect(evidence=["d2"])
        self.submit(source("correction", part="library", kind="claim", against=("l",)))
        self.assertIn("d1", self.engine.snapshot(Horizon(T, T)).readable())
        self.assertEqual([e["id"] for e in self.graph()["edges"]], [alternative])
        self.assertEqual(self.graph(target=self.b)["status"], "found")
        self.assertEqual(self.detail()["status"], "disputed")
        self.assertEqual(
            self.detail()["review"],
            [{"edition": shared, "kind": "relation", "reason": "disputed"}],
        )
        self.assertEqual(self.read("contact_references", source="d1")["links"], [])
        self.assertEqual(
            self.read("contact_references", source="d2")["links"][0]["id"], alternative
        )
        self.submit(Change("withdraw", "correction"))
        self.assertEqual(
            {e["id"] for e in self.graph()["edges"]}, {shared, alternative}
        )

    def test_one_expired_conjunct_rechecks_before_a_cached_selection(self):
        self.submit(source("temp", until=NEXT))
        edge = self.connect(evidence=["temp", "c"])
        app = Session(self.store, clock=lambda: self.clock)
        args = {
            "op": "contact_read",
            "config": app.config,
            "head": self.head,
            "input": {"action": "contact_network", "start": self.a, "matter": MARKET},
        }
        self.assertEqual(app.request(args)["edges"][0]["id"], edge)
        self.clock = NEXT
        self.assertEqual(app.request(args)["edges"], [])
        self.assertEqual(self.detail()["status"], "unknown")
        self.assertEqual(self.detail()["review"][0]["reason"], "changed")

    def test_ended_relations_remain_reviewable_but_cost_no_search_steps(self):
        self.connect(until=NEXT.isoformat())
        self.clock = NEXT
        self.assertEqual(self.graph()["steps"], 0)
        self.assertEqual(len(self.detail()["ended"]), 1)
        self.assertFalse(self.detail()["relations"])
        self.assertEqual(self.read("contact_references", source="d1")["links"], [])
        self.assertEqual(self.read("contact_directory")["review_matters"], [MARKET])

    def test_ended_with_expired_original_still_allows_history_withdrawal(self):
        self.submit(source("temp", until=NEXT))
        edge = self.connect(evidence=["temp"])
        self.clock += timedelta(seconds=30)
        latest = self.write("end_relation", edition=edge)["ids"][0]
        self.assertEqual(self.detail()["ended"][0]["evidence_status"], "available")
        self.clock = NEXT
        self.assertEqual(self.detail()["ended"][0]["evidence_status"], "changed")
        self.assertEqual(self.read("contact_directory")["review_matters"], [MARKET])
        self.assertFalse(self.read("contact_references", source="temp")["links"])
        self.assertEqual(self.graph()["steps"], 0)
        self.assertEqual(len(self.graph(valid_at=T.isoformat())["edges"]), 1)
        self.write("remove_contact", edition=latest)
        self.assertFalse(self.graph(valid_at=T.isoformat())["edges"])
        self.assertFalse(self.detail()["ended"])
