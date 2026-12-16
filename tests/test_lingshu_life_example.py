"""The studio exposes a reversible index over original editions, never a cloned diary."""

import unittest
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from lingshu.adapters.journal import MemoryStore
from lingshu.demo import ZONE
from lingshu.kernel import Engine, Horizon, Rejected, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.life_example import load_example
from lingshu.plugins.search import builtins
from lingshu.studio.session import Session

NOW = datetime(2026, 1, 2, 22, 30, tzinfo=ZONE)
SCAN = "life-demo-scan"


class LifeExampleTests(unittest.TestCase):
    def setUp(self):
        self.app = Session.practice(clock=lambda: NOW)

    def context(self):
        return {"config": self.app.config, "head": self.app.store.read().head}

    def load(self, **kw):
        return self.app.request(
            {"op": "life_example", "token": "book", **self.context(), **kw}
        )

    def read(self, action, **fields):
        return self.app.request(
            {
                "op": "contact_read",
                **self.context(),
                "input": {"action": action, **fields},
            }
        )

    def configure(self, names, paused=False):
        self.app.request(
            {
                "op": "configure",
                "config": self.app.config,
                "enabled": list(names),
                "paused": paused,
            }
        )

    def test_one_batch_across_year_boundary_and_same_original_in_three_lives(self):
        before = self.app.store.read()
        result = self.load()
        self.assertEqual(result["revision"], len(before.commits) + 1)
        # Catalog slips share the same commit but are not new originals.
        slips = [k for k in result["ids"] if k.startswith("filing-")]
        self.assertEqual(len(slips), 7)
        self.assertEqual(len(result["ids"]) - len(slips), 4 + 9 + 15 + 3 + 2)
        self.assertEqual(result["ids"].count(SCAN), 1)
        directory = self.read("contact_directory")["people"]
        self.assertEqual([p["name"] for p in directory], ["沈青", "许禾", "沈青", "我"])
        a, b, c, d = (p["id"] for p in directory)
        self.assertNotEqual(a, c)
        lives = [self.read("person_life", person=k) for k in [a, b, c, d]]
        self.assertEqual(
            [(q["total"], q["days"], q["inferences"]) for q in lives],
            [(7, 5, 1), (3, 3, 0), (2, 2, 0), (4, 4, 0)],
        )
        self.assertEqual(lives[0]["first"], "2025-11-20")
        self.assertEqual(lives[0]["last"], "2026-01-02")
        self.assertEqual(lives[0]["topic_counts"], {"修复": 5, "授课": 1, "承诺": 1})
        related = self.read("life_people", source=SCAN)
        self.assertEqual(
            [(p["person"]["id"], p["topic"], p["role"]) for p in related["people"]],
            [(a, "修复", "校核人"), (c, "影像", "摄影人"), (d, "记录", "记录人")],
        )
        self.assertNotIn("交接簿", canonical(lives))
        found = self.read("life_sources", query="缺页影像")
        self.assertEqual([row["source"] for row in found["rows"]], [SCAN])
        detail = self.app.request({"op": "detail", "id": SCAN, **self.context()})
        self.assertIn("交接簿", detail["body"])
        self.assertEqual(self.app.store.read().head, result["digest"])

    def test_no_import_outside_demo_or_with_unknown_fields_and_no_duplicate_commit(
        self,
    ):
        first = self.context()
        for extra in [{"at": "2026-01-02"}, {"extra": False}]:
            with self.assertRaisesRegex(Rejected, "request"):
                self.load(**extra)
        self.assertEqual(self.context(), first)
        self.load()
        end = self.context()
        for k in ["again", "book"]:
            with self.assertRaisesRegex(Rejected, "example_loaded"):
                self.load(token=k)
        self.assertEqual(self.context(), end)
        self.app = Session(MemoryStore(Scope("real", "owner")), clock=lambda: NOW)
        with self.assertRaisesRegex(Rejected, "request"):
            self.load()
        self.assertFalse(self.app.store.read().commits)

    def test_early_import_does_not_record_scenes_in_the_future(self):
        scope = Scope("local", "workshop")
        store = MemoryStore(scope)
        early = datetime(2026, 1, 1, 0, 1, tzinfo=UTC)
        engine = Engine(store, scope, builtins())
        load_example(engine, expected=store.read().head, token="start", now=early)
        view = engine.snapshot(Horizon(early, early))
        self.assertEqual(len(view.live), 9)
        self.assertEqual(view.live[SCAN].occurred.date().isoformat(), "2025-12-31")
        self.assertTrue(all(r.note.occurred <= early for r in view.history))
        self.assertTrue(all(r.known == early for r in view.history))

    def test_pause_and_shelf_changes_cannot_reuse_cached_labels(self):
        names = self.app.enabled
        initial = self.context()
        for name in names:
            self.configure([k for k in names if k != name])
            with self.assertRaisesRegex(Rejected, "unavailable"):
                self.load()
        self.assertEqual(self.context()["head"], initial["head"])
        self.configure(names)
        owner = self.load()["ids"][0]
        self.assertEqual(self.read("person_life", person=owner)["total"], 7)
        self.configure(["contacts", "library"])
        partial = self.read("person_life", person=owner, include_inferences=True)
        self.assertEqual(
            (partial["total"], partial["inferences"], partial["pending"]), (1, 0, 0)
        )
        self.assertEqual(partial["matters"], ["书坊义课"])
        self.assertNotIn("旧书修复", canonical(partial))
        self.configure(["diary", "library"])
        self.assertFalse(self.app.summary()["life"])
        with self.assertRaisesRegex(Rejected, "unavailable"):
            self.read("person_life", person=owner)
        self.configure(names, paused=True)
        self.assertFalse(self.app.summary()["life"])
        with self.assertRaisesRegex(Rejected, "paused"):
            self.read("life_people", source=SCAN)
        self.configure(names)
        with self.assertRaisesRegex(Rejected, "stale_settings"):
            self.app.request(
                {
                    "op": "contact_read",
                    **initial,
                    "input": {"action": "life_people", "source": SCAN},
                }
            )
        self.assertEqual(self.read("life_people", source=SCAN)["total"], 3)

    def test_normal_writes_cannot_manufacture_controls_and_past_views_are_read_only(
        self,
    ):
        self.load()
        start = self.context()
        state = self.app.request({"op": "state"})
        self.assertTrue(state["life"])
        self.assertNotIn("experience", {r["kind"] for r in state["records"]})
        self.assertNotIn(
            "experience",
            next(p["kinds"] for p in state["plugins"] if p["id"] == "contacts"),
        )
        view = self.app.engine().snapshot(Horizon(NOW, NOW))
        annotation = next(c.note for c in view.controls if c.note.kind == "experience")
        with self.assertRaisesRegex(Rejected, "control"):
            self.app.request(
                {
                    "op": "write",
                    "expected": start["head"],
                    "config": start["config"],
                    "token": "forged",
                    "change": {
                        "op": "add",
                        "note": loads(canonical(asdict(annotation))),
                    },
                }
            )
        yesterday = str((NOW - timedelta(days=1)).date())
        for name in ("at", "known"):
            req = {**start, name: yesterday}
            self.assertEqual(
                self.app.request(
                    {
                        "op": "contact_read",
                        **req,
                        "input": {"action": "contact_directory"},
                    }
                )["people"],
                [],
            )
            with self.assertRaisesRegex(Rejected, "historical"):
                self.app.request(
                    {
                        "op": "work",
                        **req,
                        "input": {
                            "action": "remove_contact",
                            "edition": annotation.id,
                            "token": "old",
                        },
                    }
                )
        self.assertEqual(self.context(), start)

    def test_existing_network_fixture_is_read_without_a_new_annotation(self):
        people = self.app.request(
            {"op": "contact_example", "token": "network", **self.context()}
        )["ids"]
        start = self.context()
        data = self.read("person_life", person=people[0])
        self.assertEqual(data["inferences"], 1)
        self.assertEqual(
            {r["source"] for r in data["rows"]},
            {
                "contact-demo-invite",
                "contact-demo-layout",
                "contact-demo-review",
                "contact-demo-profile",
                "contact-demo-promise",
            },
        )
        expected = {
            "contact-demo-profile": ["自述关联人"],
            "contact-demo-promise": ["承诺关联人"],
            "contact-demo-review": ["资料关联人", "审稿 · 发起方"],
        }
        for source, roles in expected.items():
            row = next(r for r in data["rows"] if r["source"] == source)
            back = self.read("life_people", source=source)["people"]
            self.assertEqual(row["roles"], roles)
            self.assertEqual(
                next(p["roles"] for p in back if p["person"]["id"] == people[0]), roles
            )
        review = next(r for r in data["rows"] if r["source"] == "contact-demo-review")
        self.assertEqual(
            (review["role"], review["pinned"], len(review["links"])), (None, True, 1)
        )
        self.assertEqual(self.context(), start)
