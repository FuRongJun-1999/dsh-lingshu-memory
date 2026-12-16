import tempfile
import unittest
from dataclasses import asdict, replace
from itertools import combinations
from unittest.mock import patch

from test_review_bundle import HANDOFF
from test_shadow_runtime import A, Q, cspace, ctx, write_req

from framework.evidence_review import Claim, Rule
from framework.review_bundle import Budget
from shadow_runtime.review_port import Request, confirm_file, review_file
from shadow_runtime.store import InjectedCrash, ShadowMarkdownStore

LATE = "2024-01-07T00:00:00Z"
METHOD = Claim("library", "procedure")
RESULT = Claim("diary", "readback")
GOAL = Claim("diary", "delivered")
SCOPE = {"project": "demo", "subject": "team", "object": "report", "audience": "team", "purpose": "review"}
FULL = Budget(3, 4, 1, 2)


def request(**changes):
    return replace(
        Request(
            "delivery",
            7,
            dict(cspace(), attributes=dict(SCOPE)),
            Q,
            Q,
            ("library", "diary", "contacts"),
            HANDOFF,
            GOAL,
            (Rule("verify", (METHOD, RESULT)),),
            3,
            complete=True,
        ),
        **changes,
    )


def annotated(
    token,
    claim,
    *,
    learned=A,
    stance="support",
    version=7,
    scope=SCOPE,
    readers=("alice", "bob"),
    clock="learned",
):
    record = write_req(token, "synthetic content " + token, readers=readers)
    record["bitemporal"]["observed"]["start"]["value"] = learned
    labels = {
        "review.unit": claim.unit,
        "review.event": "delivery",
        "review.version": str(version),
        "review.claim": claim.name,
        "review.clock": clock,
        "review.stance": stance,
    }
    record["condition_space"]["attributes"] = [
        {"key": k, "value": v} for k, v in sorted((scope | labels).items())
    ]
    record["source_attribution"]["source_id"] = "source-" + token
    return record


class FileReviewTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = ShadowMarkdownStore(tmp.name, synthetic=True)
        self.actor = ctx("bob")
        self.request = request()
        self.options = {"binding_provider": lambda: (self.actor, self.request), "clock": lambda: 10}

    def save(self, record):
        result = self.store.execute(record, ctx(), 1)
        self.assertEqual(result["outcome"], "ok", result.get("error_code"))

    def review(self, budget=FULL):
        return review_file(self.store, **self.options, budget=budget)

    def confirm(self, draft, budget=FULL):
        return confirm_file(self.store, draft, **self.options, budget=budget)

    def populate(self):
        self.save(annotated("method", METHOD))
        self.save(annotated("read", RESULT))
        self.save(annotated("author", Claim("contacts", "proposed")))

    def test_file_read_pinned_citations_and_reuse(self):
        self.populate()
        draft = self.review()
        self.assertNotIn("synthetic content", repr(draft))
        self.assertEqual((draft.parts[0].state, draft.assessment.status, draft.reads), ("found", "ready", 3))
        self.assertEqual((draft.context.hits, draft.context.excluded), (3, 1))
        decision = self.confirm(draft)
        self.assertEqual((decision.status, decision.reads), ("eligible", 3))
        self.assertEqual([ref.id for ref in decision.sources], ["node-1", "node-2"])
        for ref in decision.sources:
            self.read_back(ref)
        self.request = replace(self.request, present=decision.sources)
        self.assertEqual(self.review().context.status, "reused")

    def read_back(self, ref):
        response = self.store.execute(
            {
                "kind": "Read.get",
                "node_id": ref.id,
                "include_provenance": True,
                "condition_query": cspace(),
                "time_axis": "effective",
                "time_point": Q,
            },
            self.actor,
            10,
        )
        self.assertEqual(response["outcome"], "ok")
        record = response["records"][0]
        self.assertEqual(record["locator"], asdict(ref))
        return record["body"]

    def test_preloaded_pairs_survive_a_tighter_context_budget(self):
        self.save(annotated("method", METHOD))
        for key in ("r1", "r2", "r3", "r4"):
            self.save(annotated(key, RESULT))
        self.request = request(limit=5)
        initial = self.confirm(self.review())
        self.assertEqual(initial.status, "eligible")
        self.assertEqual(len(initial.sources), 5)
        method, *reports = initial.sources
        self.assertEqual(method.id, "node-1")
        new_refs = new_bytes = readbacks = 0
        for pair in combinations(reports, 2):
            present = (method, *pair)
            self.request = request(limit=3, present=present)
            draft = self.review()
            decision = self.confirm(draft)
            self.assertEqual((decision.status, len(set(decision.sources))), ("eligible", 3))
            self.assertIn(method, decision.sources)
            for ref in decision.sources:
                body = self.read_back(ref)
                readbacks += 1
                if ref not in present:
                    new_refs += 1
                    new_bytes += len(body.encode("utf-8"))
        self.assertEqual((readbacks, new_refs, new_bytes), (18, 0, 0))

    def test_hit_is_not_proof_and_read_limits_are_distinct(self):
        self.save(annotated("method", METHOD))
        self.save(annotated("queue", Claim("diary", "queued")))
        draft = self.review()
        self.assertEqual(
            (draft.parts[0].state, draft.assessment.status, draft.assessment.next_check),
            ("partial", "resume", RESULT),
        )
        self.assertEqual(self.confirm(draft).status, "blocked")
        self.request = request(units=("library", "diary"))
        self.assertEqual(self.review().parts[-1].state, "unavailable")
        partial = self.review(Budget(1, 2, 1, 2))
        self.assertEqual((partial.parts[3].state, partial.assessment.status), ("budget", "coverage-unknown"))
        with patch.object(self.store, "_lock", side_effect=AssertionError("unexpected storage access")):
            self.assertEqual(self.review(Budget(0, 1, 1, 2)).reads, 0)

    def test_cutoffs_reassessment_and_expiry(self):
        self.populate()
        self.save(annotated("correction", GOAL, learned=LATE, stance="refute"))
        early = self.review()
        self.assertTrue(early.ready)
        self.request = request(known_at=LATE)
        later = self.review()
        self.assertEqual((later.assessment.status, later.assessment.belief), ("review", "conflict"))
        self.assertEqual([ref.id for ref in later.assessment.counter], ["node-4"])
        self.assertEqual(self.confirm(early).status, "refresh")
        self.assertEqual(self.confirm(later).sources, ())
        self.request = request(known_at=LATE, valid_at="2024-01-10T00:00:00Z")
        self.assertEqual(self.review().context.hits, 0)

    def test_version_scope_visibility_then_limit(self):
        self.save(annotated("method", METHOD))
        self.save(annotated("owner", RESULT, readers=("alice",)))
        self.save(annotated("wrong", RESULT, version=6))
        for field in SCOPE:
            self.save(annotated(field, RESULT, scope=dict(SCOPE, **{field: "other"})))
        missing = self.review()
        self.assertEqual(missing.parts[3].state, "unknown")
        self.assertEqual(missing.context.hits, 1)
        self.assertNotIn("source-owner", repr(missing))
        self.save(annotated("right", RESULT))
        self.request = request(limit=2)
        self.assertTrue(self.review().ready)
        self.request = request(limit=1)
        short = self.review()
        self.assertEqual(
            (short.assessment.status, short.context.status, short.ready), ("ready", "blocked", False)
        )
        self.assertEqual(self.confirm(short).sources, ())

    def test_invalid_clock_or_unchecked_condition_rejects_entire_unit(self):
        self.populate()
        self.save(annotated("old", RESULT, clock="observed"))
        draft = self.review()
        self.assertEqual((draft.parts[3].state, draft.parts[3].items), ("invalid", ()))
        self.assertEqual(draft.assessment.status, "coverage-unknown")
        self.assertNotIn("source-read", repr(draft))

    def test_extra_condition_cannot_be_silently_ignored(self):
        self.save(annotated("procedure", METHOD))
        self.save(annotated("limited", RESULT, scope=dict(SCOPE, region="east")))
        self.assertEqual(self.review().parts[3].state, "invalid")
        self.assertFalse(self.review().ready)

    def test_early_expiry_and_newer_valid_time_are_separate(self):
        self.populate()
        record = annotated("temporary", RESULT, stance="refute")
        record["bitemporal"]["effective"]["end"]["value"] = LATE
        self.save(record)
        self.request = request(known_at=LATE)
        self.assertEqual(self.review().assessment.status, "review")
        self.request = request(known_at=LATE, valid_at=LATE)
        self.assertTrue(self.review().ready)

    def test_changed_revision_even_with_same_body_invalidates_draft(self):
        self.populate()
        self.request = request(present=self.confirm(self.review()).sources)
        draft = self.review()
        self.assertEqual(draft.context.status, "reused")
        updated = annotated("new", RESULT)
        updated.update(
            kind="Write.modify", node_id="node-2", expected_revision=1, content="synthetic content read"
        )
        self.save(updated)
        self.assertEqual(self.confirm(draft).status, "refresh")
        self.assertEqual(self.review().context.added[-1].revision, 2)

    def test_stale_clock_empty_budget_and_incomplete_coverage(self):
        self.populate()
        draft = self.review()
        self.assertEqual(self.confirm(draft, Budget(0, 1, 1, 2)).status, "blocked")
        self.options["clock"] = lambda: 9
        self.assertEqual(self.confirm(draft).status, "blocked")
        self.options["clock"] = lambda: 10
        self.request = request(complete=False)
        self.assertEqual(self.review().assessment.status, "coverage-unknown")
        self.assertFalse(self.review().ready)

    def test_invalid_request_never_opens_store(self):
        with patch.object(self.store, "_lock", side_effect=AssertionError("unexpected read")):
            for change in (
                {"version": True},
                {"limit": -1},
                {"complete": 1},
                {"condition": dict(cspace(), attributes={"project": "demo"})},
                {"known_at": "2024-02-30T00:00:00Z"},
                {"valid_at": "2024-01-01"},
            ):
                self.request = request(**change)
                with self.assertRaises(ValueError):
                    self.review()

    def test_changed_binding_new_objection_and_revocation(self):
        self.populate()
        draft = self.review()
        self.request = request(rules=(Rule("updated", (METHOD, RESULT)),))
        self.assertEqual(self.confirm(draft).status, "refresh")
        self.request = request()
        self.save(annotated("contrary", RESULT, stance="refute"))
        self.assertEqual(self.confirm(draft).status, "refresh")
        self.assertEqual(self.review().context.disputed, (RESULT,))
        change = {
            "kind": "Govern.change_policy",
            "node_id": "node-2",
            "expected_revision": 1,
            "caller_token": "tighten",
            "reason": "fixture",
            "declared_sensitivity": 1,
            "reader_ceiling": ["alice"],
        }
        self.save(change)
        self.assertEqual(self.confirm(draft).status, "blocked")
        self.actor = ctx("bob", policy_generation=2)
        self.assertNotIn("source-read", repr(self.review()))
        self.assertEqual(self.confirm(draft).sources, ())

    def test_terminal_check_on_actor_time_and_scope(self):
        self.populate()
        draft = self.review()
        for second in [(ctx("alice"), request()), (ctx("bob"), request(known_at=LATE)), (ctx("bob"), None)]:
            sequence = iter([(ctx("bob"), request()), second])
            self.options["binding_provider"] = sequence.__next__
            decision = self.confirm(draft)
            self.assertEqual((decision.status, decision.reads, decision.sources), ("blocked", 3, ()))
        self.options["binding_provider"] = lambda: (self.actor, self.request)
        for end in (9, 1000):
            self.options["clock"] = iter([10, end]).__next__
            self.assertEqual(self.confirm(draft).status, "blocked")

    def test_pending_write_cannot_be_completed_by_review(self):
        self.populate()
        draft = self.review()

        def crash(stage, path):
            if stage == "manifest:after_replace":
                raise InjectedCrash(stage)

        with self.assertRaises(InjectedCrash):
            self.store.execute(annotated("pending", GOAL, stance="refute"), ctx(), 3, fault_hook=crash)
        pending = self.store.root / "intents" / "pending"
        before = list(pending.glob("*.json"))
        self.assertTrue(before)
        self.assertEqual(self.confirm(draft).status, "blocked")
        self.assertEqual(list(pending.glob("*.json")), before)
