"""Public biography contracts over synthetic owner records and independent clocks."""

import unittest
from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from itertools import count

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope, Trial
from lingshu.plugins.search import builtins
from lingshu.workflow import run

T = datetime(2026, 2, 27, 16, 1, tzinfo=UTC)
ONE = T + timedelta(days=1)
TWO = T + timedelta(days=2)
THREE = T + timedelta(days=3)
MATTER = "标本巡检"
BODY = "台账正文仅在单独打开原文时读取。"


def original(key, **fields):
    note = Note(
        key, "diary", "event", "巡检表", BODY, MATTER, T, key, origin="observed"
    )
    return replace(note, **fields)


class BiographyTests(unittest.TestCase):
    def setUp(self):
        scope = Scope("practice", "local")
        self.store = MemoryStore(scope)
        self.engine = Engine(self.store, scope, builtins())
        self.clock = T
        self.tokens = count()
        self.a = self.write("save_person", name="陶宁", caption="记录")[0]
        self.b = self.write("save_person", name="陶宁", caption="复核")[0]
        self.c = self.write("save_person", name="辛雨")[0]
        self.event = {
            "title": "巡检表",
            "body": BODY,
            "matter": MATTER,
            "occurred": T.isoformat(),
            "origin": "stated",
            "topic": "巡查",
            "participants": [
                {"person": self.a, "role": "记录人"},
                {"person": self.b, "role": "复核人"},
            ],
        }

    @property
    def head(self):
        return self.store.read().head

    def submit(self, *changes):
        self.engine.submit(
            changes,
            expected=self.head,
            known=self.clock,
            token=f"raw-{next(self.tokens)}",
        )

    def add(self, *notes):
        self.submit(*(Change("add", note=n) for n in notes))

    def write(self, action, *, engine=None, **args):
        request = {"action": action, "token": f"owner-{next(self.tokens)}", **args}
        return run(engine or self.engine, request, expected=self.head, now=self.clock)[
            "ids"
        ]

    def read(self, action, *, engine=None, **args):
        head = self.head
        try:
            return run(
                engine or self.engine,
                {"action": action, **args},
                expected=head,
                now=self.clock,
            )
        finally:
            self.assertEqual(self.head, head)

    def life(self, **args):
        return self.read("person_life", **({"person": self.a} | args))

    def mark(self, source, **args):
        params = {"source": source, "person": self.a, "topic": "巡查", "role": "记录人"}
        return self.write("save_experience", **(params | args))[0]

    def link(self, *evidence, **args):
        params = {
            "left": self.a,
            "right": self.b,
            "matter": MATTER,
            "label": "交付",
            "symmetric": False,
            "evidence": list(evidence),
        }
        return self.write("save_relation", **(params | args))[0]

    def subset(self, *parts):
        return Engine(self.store, self.engine.scope, self.engine.registry.subset(parts))

    @contextmanager
    def rejected(self, reason):
        before = self.store.read()
        with self.assertRaisesRegex(Rejected, f"^{reason}$"):
            yield
        self.assertIs(self.store.read(), before)

    def test_late_report_is_one_commit_and_does_not_backdate_knowledge(self):
        self.clock = TWO
        original_count = len(self.store.read().commits)
        source, first, second = self.write("record_experience", **self.event)
        self.assertEqual(len(self.store.read().commits), original_count + 1)
        self.assertEqual(self.life(known_by=ONE.isoformat())["total"], 0)
        result = self.life(since="2026-02-28", through="2026-02-28")
        (row,) = result["rows"]
        self.assertEqual(
            (row["source"], row["edition"], row["time"], row["known"]),
            (source, first, "00:01", TWO.isoformat()),
        )
        self.assertEqual(row["origin"], "stated")
        self.assertEqual(self.life(person=self.b)["rows"][0]["edition"], second)
        self.assertNotIn(BODY, str(result))
        self.assertEqual(self.read("life_sources", query=BODY)["total"], 0)
        picker = self.read("life_sources", query="巡检", matter=MATTER)
        self.assertEqual([r["source"] for r in picker["rows"]], [source])
        self.assertNotIn(BODY, str(picker))
        self.assertEqual(self.read("contact_references", source=source)["links"], [])
        self.assertEqual(
            self.read("contact_network", start=self.a, target=self.b, matter=MATTER)[
                "status"
            ],
            "disconnected",
        )

    def test_bad_last_participant_or_invalid_request_never_writes_part_of_a_batch(self):
        valid = self.event["participants"][0]
        for changes, reason in (
            ({"participants": []}, "participants"),
            ({"participants": [valid] * 17}, "participants"),
            ({"participants": [valid, valid]}, "participants"),
            ({"participants": [valid, {"person": self.b}]}, "participants"),
            (
                {"participants": [valid, {"person": "unknown", "role": "复核"}]},
                "missing_target",
            ),
            ({"participants": [valid, {"person": self.b, "role": "角" * 25}]}, "role"),
            ({"topic": "待核推断"}, "topic"),
            ({"topic": "空\u200b白"}, "topic"),
            ({"origin": "inferred"}, "origin"),
            ({"body": ""}, "content"),
            ({"occurred": ONE.isoformat()}, "future_observation"),
            ({"valid_at": T.isoformat()}, "fields"),
        ):
            with self.subTest(case=changes), self.rejected(reason):
                self.write(
                    "record_experience", token="atomic", **(self.event | changes)
                )
        self.assertEqual(self.read("life_sources")["rows"], [])
        self.assertEqual(
            len(self.write("record_experience", token="atomic", **self.event)), 3
        )

    def test_reverse_pages_cover_a_large_group_but_peer_preview_is_bounded(self):
        people = [self.a, self.b, self.c] + [
            self.write("save_person", name=f"学员{i}")[0] for i in range(15)
        ]
        group = [{"person": p, "role": "观察员"} for p in people[:16]]
        oversized = [*group, {"person": people[16], "role": "登记人"}]
        with self.rejected("participants"):
            self.write(
                "record_experience", **(self.event | {"participants": oversized})
            )
        (source, *editions) = self.write(
            "record_experience", **(self.event | {"participants": group})
        )
        self.assertEqual(len(set(editions)), 16)
        for p in people[16:]:
            self.mark(source, person=p)
        (entry,) = self.life()["rows"]
        self.assertEqual((entry["peer_count"], len(entry["peers"])), (17, 16))
        self.assertNotIn(self.a, [p["id"] for p in entry["peers"]])
        found = []
        for offset in (0, 7, 14):
            batch = self.read("life_people", source=source, offset=offset, limit=7)
            self.assertTrue(batch["assignable"])
            self.assertEqual((batch["total"], batch["more"]), (18, offset < 14))
            found.extend(r["person"]["id"] for r in batch["people"])
        self.assertCountEqual(found, people)

    def test_removing_a_namesake_masks_only_their_participation_in_both_directions(
        self,
    ):
        source, _, other = self.write("record_experience", **self.event)
        self.clock = ONE
        self.write("remove_contact", edition=self.a)
        fresh = self.write("save_person", name="陶宁", caption="记录")[0]
        self.assertEqual(self.life(person=fresh)["total"], 0)
        with self.rejected("missing_target"):
            self.life(known_by=T.isoformat())
        for known in (T, ONE):
            (visible,) = self.read(
                "life_people", source=source, known_by=known.isoformat()
            )["people"]
            self.assertEqual(
                (visible["person"]["id"], visible["edition"]), (self.b, other)
            )
            (row,) = self.life(person=self.b, known_by=known.isoformat())["rows"]
            self.assertEqual(
                (row["source"], row["peer_count"], row["peers"]), (source, 0, [])
            )

    def test_same_text_distinct_sources_and_parallel_links_do_not_inflate_counts(self):
        self.add(original("first"), original("copy"))
        edition = self.mark("first", role="资料关联人")
        with self.rejected("missing_reference"):
            self.link(edition)
        self.mark("copy")
        self.write("pin_contact", person=self.a, source="first")
        left = self.link("first")
        both = self.link("first", label="合作", symmetric=True)
        detail = self.life()
        self.assertEqual(detail["total"], 2)
        rows = {r["source"]: r for r in detail["rows"]}
        self.assertEqual(set(rows), {"first", "copy"})
        one = rows["first"]
        self.assertEqual(
            (one["edition"], one["topic"], one["peer_count"]), (edition, "巡查", 1)
        )
        self.assertTrue(one["pinned"])
        self.assertCountEqual([e["id"] for e in one["links"]], [left, both])
        self.assertCountEqual(
            one["roles"], ["资料关联人", "交付 · 发起方", "合作 · 双方"]
        )
        self.assertEqual(rows["copy"]["peer_count"], 0)
        (other,) = self.life(person=self.b)["rows"]
        self.assertIsNone(other["edition"])
        self.assertIn("交付 · 指向方", other["roles"])
        self.assertEqual(self.read("life_people", source="first")["total"], 2)
        self.assertEqual(self.life(person=self.c)["total"], 0)

    def test_change_rebinds_only_by_explicit_same_person_same_matter_revision(self):
        source = original("old")
        self.add(source, original("other", event="借阅"))
        old = self.mark("old")
        with self.rejected("duplicate_experience"):
            self.mark("old")
        with self.rejected("wrong_lineage"):
            self.mark("other", previous=old)
        with self.rejected("wrong_lineage"):
            self.mark("old", previous=old, person=self.b)
        self.clock = TWO
        self.submit(Change("change", "old", replace(source, id="new", occurred=ONE)))
        self.assertEqual(self.life()["pending"], 1)
        self.assertEqual(self.life()["available"], 0)
        (pending,) = self.read("life_review", person=self.a)["rows"]
        self.assertEqual((pending["edition"], pending["reason"]), (old, "changed"))
        self.assertEqual(self.read("life_people", source="new")["total"], 0)
        self.clock = THREE
        new = self.mark("new", previous=old, role="采样人")
        with self.rejected("stale_target"):
            self.mark("new", previous=old)
        self.assertEqual(
            self.life(known_by=ONE.isoformat())["rows"][0]["source"], "old"
        )
        self.assertEqual(self.life(valid_at=T.isoformat())["rows"][0]["edition"], old)
        self.assertEqual(self.life(known_by=TWO.isoformat())["pending"], 1)
        self.assertEqual(self.life()["rows"][0]["edition"], new)
        self.write("remove_contact", edition=new)
        self.assertEqual(self.life(known_by=T.isoformat())["total"], 0)
        self.assertEqual(
            self.read("life_review", person=self.a, known_by=TWO.isoformat())["total"],
            0,
        )
        self.assertIn("new", self.engine.snapshot(Horizon(THREE, THREE)).live)

    def test_dispute_survives_disabling_the_objecting_reader_but_not_withdrawal(self):
        self.add(original("proof"))
        self.mark("proof")
        self.add(
            original("objection", part="library", kind="claim", against=("proof",))
        )
        without_library = self.subset("contacts", "diary")
        for engine in (self.engine, without_library):
            detail = self.life(engine=engine)
            self.assertEqual((detail["pending"], detail["total"]), (1, 0))
            review = self.read("life_review", person=self.a, engine=engine)
            self.assertEqual(review["rows"][0]["reason"], "disputed")
            self.assertNotIn("objection", str(review))
            with self.rejected("missing_reference"):
                self.read("life_people", source="proof", engine=engine)
        self.submit(Change("archive", "proof"))
        self.assertEqual(self.read("life_review", person=self.a)["total"], 0)
        self.submit(Change("restore", "proof"), Change("withdraw", "objection"))
        self.assertEqual(self.life()["total"], 1)
        self.clock = ONE
        self.submit(Change("withdraw", "proof"))
        self.assertEqual(self.life(known_by=T.isoformat())["total"], 0)
        self.assertEqual(self.life()["pending"], 0)
        self.assertEqual(self.read("life_sources")["total"], 0)

    def test_across_plugin_boundaries_the_network_keeps_its_own_contract(self):
        self.add(original("proof"))
        self.mark("proof")
        self.link("proof")
        no_diary = self.subset("contacts", "library")
        self.assertEqual(self.life(engine=no_diary)["available"], 0)
        self.assertEqual(
            self.read("life_review", person=self.a, engine=no_diary)["total"], 0
        )
        with self.rejected("unavailable"):
            self.write("record_experience", engine=no_diary, **self.event)
        registry = self.engine.registry
        contacts = registry.readers["contacts"]
        legacy = replace(
            contacts, kinds=tuple(k for k in contacts.kinds if k != "experience")
        )
        net_only = Engine(self.store, self.engine.scope, registry.replace(legacy))
        for engine in (net_only, self.subset("diary", "library")):
            with self.rejected("unavailable"):
                self.life(engine=engine)
            with self.rejected("unavailable"):
                self.write("record_experience", engine=engine, **self.event)
        path = self.read(
            "contact_network",
            engine=net_only,
            start=self.a,
            target=self.b,
            matter=MATTER,
        )
        self.assertEqual(path["status"], "found")
        self.assertEqual(self.life()["total"], 1)

    def test_diary_only_sources_never_gain_relationship_authority(self):
        trial = Trial("校样", "v1", "check", (("收到", True),), True)
        self.add(
            original("mood", kind="feeling", until=ONE),
            original("trial", kind="trial", trial=trial),
        )
        for k in ("mood", "trial"):
            self.mark(k, topic="排查")
            with self.rejected("missing_reference"):
                self.link(k)
        self.assertEqual(self.life()["next_expiry"], ONE.isoformat())
        self.clock = ONE
        result = self.life()
        self.assertEqual([r["source"] for r in result["rows"]], ["trial"])
        self.assertIsNone(result["next_expiry"])
        self.assertEqual(result["pending"], 1)
        self.assertEqual(
            self.read("life_review", person=self.a)["rows"][0]["source"], "mood"
        )

    def test_peer_visibility_depends_on_the_earliest_visible_relationship_evidence(
        self,
    ):
        self.add(
            original("shared"),
            original("second", part="library", kind="claim", until=ONE),
        )
        self.mark("shared")
        self.link("shared", "second", left=self.b, right=self.c, until=TWO.isoformat())
        result = self.life()
        self.assertEqual(result["rows"][0]["peer_count"], 2)
        self.assertEqual(result["next_expiry"], ONE.isoformat())
        hidden = self.life(engine=self.subset("contacts", "diary"))
        self.assertEqual(hidden["rows"][0]["peers"], [])
        self.assertIsNone(hidden["next_expiry"])
        self.clock = ONE
        result = self.life()
        self.assertEqual(result["rows"][0]["peer_count"], 0)
        self.assertIsNone(result["next_expiry"])

    def test_inference_requires_opt_in_and_cannot_be_relabelled_as_participation(self):
        self.add(
            original("basis", until=ONE),
            original(
                "guess",
                part="library",
                kind="hypothesis",
                origin="inferred",
                paths=(("basis",),),
            ),
        )
        self.write("pin_contact", person=self.a, source="guess")
        hidden = self.life(locate="guess")
        self.assertEqual(
            (hidden["available"], hidden["inferences"], hidden["located"]),
            (0, 1, False),
        )
        self.assertIsNone(hidden["next_expiry"])
        shown = self.life(include_inferences=True, locate="guess")
        self.assertEqual(shown["next_expiry"], ONE.isoformat())
        self.assertEqual(shown["rows"][0]["topic"], "待核推断")
        self.assertFalse(self.read("life_people", source="guess")["assignable"])
        with self.rejected("missing_reference"):
            self.mark("guess")
        with self.rejected("topic"):
            self.mark("basis", topic="待核推断")
        self.clock = ONE
        self.assertEqual(self.life(include_inferences=True)["total"], 0)

    def test_malformed_read_selectors_fail_without_writes(self):
        self.add(original("source"))
        for action, args, reason in (
            ("person_life", {"person": self.a, "include_inferences": 1}, "fields"),
            ("person_life", {"person": self.a, "show_body": True}, "fields"),
            ("person_life", {"person": "陶宁"}, "missing_target"),
            ("life_people", {"source": "source", "offset": False}, "budget"),
            ("life_sources", {"limit": 101}, "budget"),
            ("life_sources", {"query": False}, "query"),
            ("life_review", {"person": self.a, "limit": 0}, "budget"),
            ("life_review", {"person": self.a, "known_by": ONE.isoformat()}, "time"),
        ):
            with self.subTest(action=action, args=args), self.rejected(reason):
                self.read(action, **args)

    def test_one_original_with_many_links_has_bounded_preview_and_exact_totals(self):
        source, _, _ = self.write("record_experience", **self.event)
        links = []
        for j in range(33):
            (edge,) = self.write(
                "save_relation",
                left=self.a,
                right=self.b,
                symmetric=False,
                label=f"职责{j}",
                matter=MATTER,
                evidence=[source],
            )
            links.append(edge)
        (entry,) = self.life()["rows"]
        self.assertEqual(
            (entry["link_count"], entry["role_count"], entry["peer_count"]), (33, 34, 1)
        )
        self.assertEqual([e["id"] for e in entry["links"]], links[:16])
        self.assertEqual(
            entry["roles"], ["记录人", *[f"职责{i} · 发起方" for i in range(15)]]
        )
        [back] = self.read("life_people", source=source, limit=1)["people"]
        self.assertEqual(back["roles"], entry["roles"])
        self.assertEqual(back["role_count"], 34)
        found = []
        for offset in range(0, 33, 16):
            part = self.read(
                "contact_references", source=source, offset=offset, limit=16
            )
            self.assertEqual(part["more"], offset < 32)
            found.extend(row["id"] for row in part["links"])
        self.assertEqual(found, links)

    def test_archiving_changes_historical_navigation_but_not_the_old_observation(self):
        source, _, _ = self.write("record_experience", **self.event)
        then = {"valid_at": T.isoformat(), "known_by": T.isoformat()}
        self.clock = ONE
        self.submit(Change("archive", source))
        self.assertIn(source, self.engine.snapshot(Horizon(T, T)).ready)
        for bounds in ({}, then):
            self.assertEqual(self.life(**bounds)["total"], 0)
            self.assertEqual(
                self.read("life_review", person=self.a, **bounds)["total"], 0
            )
            self.assertEqual(self.read("life_sources", **bounds)["total"], 0)
            with self.rejected("missing_reference"):
                self.read("life_people", source=source, **bounds)
        self.clock = TWO
        self.submit(Change("restore", source))
        self.assertEqual(self.life(**then)["rows"][0]["source"], source)
        self.assertEqual(self.read("life_people", source=source, **then)["total"], 2)
