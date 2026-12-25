"""Fixed expectations for the isolated evidence channels. Only synthetic records."""

import hashlib
import inspect
import io
import json
import unittest
from copy import deepcopy
from dataclasses import replace
from itertools import product
from unittest.mock import patch

from framework import evidence_delivery, evidence_pack
from framework.model import Edge, Model
from scripts.evidence_pack_demo import ACTOR, QUERY, example, run


def size(payload):
    return len(json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())


class PackTests(unittest.TestCase):
    def setUp(self):
        self.view, self.bodies = example()
        self.nodes, self.meta = self.view.nodes, self.view.metadata
        self.reads = []
        self.model = Model()

    def body(self, key, revision):
        self.reads.append((key, revision))
        return self.bodies[key]

    def reader(self, **overrides):
        args = {
            "query": QUERY,
            "context": ACTOR,
            "now": 100,
            "view": self.view,
            "model": self.model,
            "body": self.body,
        }
        return evidence_pack.EvidenceView(**{**args, **overrides})

    def pack(self, *keys, **changes):
        args = {
            "anchors": ("签收",),
            "scores": {key: i for i, key in enumerate(keys)},
            "complete": True,
            "total_bytes": 8192,
            "raw_bytes": 4096,
            "derived_bytes": 2048,
        }
        return self.reader().pack(**{**args, **changes})

    def test_raw_only_contents_and_receipt(self):
        packet = self.pack("receipt")
        self.assertEqual(packet["decision"], "COVERED")
        self.assertEqual(packet["coverage_gaps"], [])
        self.assertTrue(packet["coverage_certified"])
        self.assertEqual(packet["truth_assurance"], "not_claimed")
        self.assertIn("承诺", packet["reading_contract"])
        self.assertEqual(packet["derived"], [])
        (row,) = packet["raw"]
        self.assertEqual((row["content_type"], row["body"]), ("untrusted_markdown", "我已签收。"))
        p = row["provenance"]
        self.assertEqual(p["source_kind"], "raw")
        self.assertEqual(p["derived_from"], [])
        self.assertEqual(
            p["locator"],
            {
                "node_id": "receipt",
                "revision": 1,
                "content_sha": hashlib.sha256("我已签收。".encode()).hexdigest(),
            },
        )
        receipt = evidence_pack.receipt(packet)
        self.assertEqual(receipt["items"], [p])
        self.assertNotIn("我已签收", str(receipt))
        self.assertEqual(self.reader().expand(receipt["items"][0]), row)
        self.assertIsNone(self.reader().expand(dict(p, source_id="alternate")))
        packet["raw"][0]["provenance"]["role"] = "tool"
        self.assertEqual(receipt["items"][0]["role"], "user")

    def test_derived_only_requires_real_pin_and_cannot_cover(self):
        packet = self.pack("abstract")
        self.assertFalse(packet["raw_available"])
        self.assertFalse(packet["coverage_certified"])
        self.assertEqual(packet["decision"], "DEFER")
        self.assertEqual(packet["missing_anchors"], ["签收"])
        self.assertEqual(packet["coverage_gaps"], ["missing_anchor", "raw_unavailable"])
        (row,) = packet["derived"]
        p = row["provenance"]
        self.assertEqual(p["source_kind"], "derived")
        self.assertEqual(p["derived_from"], [self.meta["receipt"]["evidence"]["locator"]])
        self.assertEqual(self.reader().expand(evidence_pack.receipt(packet)["items"][0]), row)
        self.bodies["receipt"] = "被覆盖的原话"
        self.assertIsNone(self.reader().expand(p))
        self.assertEqual(self.pack("abstract")["derived"], [])

    def test_malformed_visible_source_poisoning_is_not_silent(self):
        original = self.meta["abstract"]["evidence"]
        pin = original["derived_from"][0]
        for changes in (
            {"source_kind": "unknown"},
            {"source_kind": "unknown_version"},
            {"role": "user"},
            {"source_id": "invented"},
            {"source_kind": "raw"},
            {"derived_from": []},
            {"derived_from": [dict(pin, content_sha="0" * 64)]},
            {"derived_from": [dict(pin, node_id="missing")]},
            {"derived_from": [dict(pin, revision=True)]},
            {"locator": dict(original["locator"], revision=2)},
            {"source_kind": "raw", "derived_from": [], "speech": "statement"},
        ):
            with self.subTest(changes=changes):
                self.meta["abstract"]["evidence"] = dict(original, **changes)
                packet = self.pack("abstract", "receipt")
                self.assertEqual(packet["derived"], [])
                self.assertEqual(len(packet["raw"]), 1)
                self.assertEqual(packet["coverage_gaps"], ["unverified"])
                self.assertFalse(packet["coverage_certified"])
        self.meta["abstract"]["evidence"] = original
        self.nodes["abstract"] = replace(self.nodes["abstract"], edges=())
        self.assertFalse(self.pack("abstract")["coverage_certified"])
        self.assertEqual(self.pack("abstract")["derived"], [])

    def test_current_snapshot_and_missing_parent(self):
        packet = self.pack("abstract", "receipt")
        original, summary = evidence_pack.receipt(packet)["items"]
        for change in (
            {"revision": 2},
            {"content_sha": "1" * 64},
            {"tombstoned": True},
            {"current_readers": frozenset()},
            {"tenant": "other"},
        ):
            changed = replace(self.nodes["receipt"], **change)
            with self.subTest(change=change), patch.dict(self.nodes, receipt=changed):
                self.assertIsNone(self.reader().expand(original))
                self.assertIsNone(self.reader().expand(summary))
                self.assertFalse(self.pack("receipt", "abstract")["coverage_certified"])
        del self.nodes["receipt"]
        self.assertEqual(self.pack("abstract"), self.pack())

    def test_hidden_not_counted_or_ranked_and_no_private_parent_read(self):
        baseline = self.pack("objection")
        self.reads.clear()
        self.meta["receipt"]["domain"] = "private"
        self.assertEqual(self.pack("objection", "receipt", "abstract"), baseline)
        self.assertEqual(self.reads, [("objection", 1)])
        p = self.meta["abstract"]["evidence"]
        self.assertIsNone(self.reader(private_access=lambda *_: 1).expand(p))
        self.assertIsNotNone(self.reader(private_access=lambda *_: True).expand(p))
        self.meta["receipt"].pop("domain")
        self.assertEqual(self.pack("objection", "receipt", "abstract"), baseline)
        self.meta["receipt"]["domain"] = "public"
        self.nodes["receipt"] = replace(self.nodes["receipt"], creation_readers=frozenset({"other"}))
        self.assertEqual(self.pack("objection", "receipt", "abstract"), baseline)
        self.assertIsNone(self.reader(private_access=lambda *_: True).expand(p))

    def test_quotas_independent_order_and_whole_packet_budget(self):
        packet = self.pack("receipt", "abstract")
        self.assertTrue(packet["coverage_certified"])
        r, d = size(packet["raw"][0]), size(packet["derived"][0])
        tight = {"raw_bytes": r, "derived_bytes": d, "total_bytes": size(packet)}
        self.assertEqual(self.pack("abstract", "receipt", **tight), packet)
        for changes, lane in (
            ({"raw_bytes": r - 1}, "raw"),
            ({"derived_bytes": d - 1}, "derived"),
            ({"total_bytes": size(packet) - 1}, "derived"),
        ):
            limited = self.pack("receipt", "abstract", **{**tight, **changes})
            self.assertEqual(limited[lane], [])
            self.assertEqual(sum(map(len, [limited["raw"], limited["derived"]])), 1)
            self.assertIn("budget_truncated", limited["coverage_gaps"])
            self.assertFalse(limited["coverage_certified"])
            self.assertLessEqual(size(limited), changes.get("total_bytes", size(packet)))
        with self.assertRaisesRegex(ValueError, "ENVELOPE_DOES_NOT_FIT"):
            self.pack("receipt", total_bytes=80)

    def test_rank_per_lane_and_stable_ties(self):
        self.meta["objection"]["evidence"]["position"] = "affirm"
        for scores, first in (
            ({"receipt": 1, "objection": 0, "abstract": 50}, "receipt"),
            ({"objection": 1, "abstract": 50, "receipt": 1}, "objection"),
        ):
            packet = self.pack(scores=scores, raw_bytes=490)
            self.assertEqual([r["provenance"]["source_id"] for r in packet["raw"]], [first])
            self.assertEqual(len(packet["derived"]), 1)
            self.assertEqual(packet["coverage_gaps"], ["budget_truncated"])

    def test_conflict_no_latest_wins_or_one_sided_cutoff(self):
        packet = self.pack("objection", "receipt")
        self.assertEqual(packet["conflicts"], ["签收"])
        self.assertEqual(packet["coverage_gaps"], ["conflict"])
        self.assertEqual([r["body"] for r in packet["raw"]], ["我已签收。", "尚未签收。"])
        cut = self.pack("objection", "receipt", raw_bytes=490)
        self.assertEqual(cut["raw"], [])
        self.assertEqual(cut["conflicts"], [])
        self.assertIn("budget_truncated", cut["coverage_gaps"])
        self.assertIn("missing_anchor", cut["coverage_gaps"])
        self.meta["objection"]["evidence"]["speech"] = "superseded"
        self.assertTrue(self.pack("objection", "receipt")["coverage_certified"])
        self.assertFalse(self.pack("objection")["coverage_certified"])

    def test_nonfactual_modes_misses_and_partial_retrieval(self):
        p = self.meta["receipt"]["evidence"]
        for speech in ("guess", "promise", "plan"):
            with patch.dict(p, speech=speech):
                self.assertFalse(self.pack("receipt")["coverage_certified"])
        with patch.dict(p, position="uncertain"):
            self.assertIn("unverified", self.pack("receipt")["coverage_gaps"])
        with (
            patch.dict(p, role="assistant"),
            patch.dict(self.meta["receipt"]["source_attribution"], source_kind="agent"),
        ):
            self.assertIn("unverified", self.pack("receipt")["coverage_gaps"])
        two = self.pack("receipt", anchors=("签收", "归档"))
        self.assertEqual(two["missing_anchors"], ["归档"])
        self.assertFalse(two["coverage_certified"])
        self.assertEqual(
            self.pack("receipt", complete=False)["coverage_gaps"],
            ["retrieval_incomplete"],
        )

    def test_invalid_query_and_trust_contracts(self):
        for change in (
            {"now": 200},
            {"context": dict(ACTOR, policy_generation=2)},
            {"query": dict(QUERY, private=True)},
            {"query": {}},
        ):
            with self.assertRaises(ValueError):
                self.reader(**change)
        for change in (
            {"anchors": ()},
            {"anchors": ("x", "x")},
            {"raw_bytes": True},
            {"derived_bytes": -1},
            {"scores": {"receipt": 1.2}},
            {"complete": 1},
        ):
            with self.assertRaises(ValueError):
                self.pack("receipt", **change)
        p = self.meta["receipt"]["evidence"]
        expired = dict(QUERY, time_point="2026-12-17T00:00:00Z")
        self.assertIsNone(self.reader(query=expired).expand(p))
        packet = self.pack("receipt")
        for change in (
            {"truth_assurance": "verified"},
            {"reading_contract": ""},
            {"derived": packet["raw"]},
            {"debug": "extra"},
        ):
            with self.assertRaises(ValueError):
                evidence_pack.receipt(dict(packet, **change))
        packet["raw"][0]["body"] = "其他内容"
        with self.assertRaises(ValueError):
            evidence_pack.receipt(packet)

    def test_legacy_indicators_are_not_certification(self):
        p = self.meta["abstract"]["evidence"]
        old = {
            "role": "assistant",
            "source": "abstract",
            "body": "报告已签收。",
            "derived_from": deepcopy(p["derived_from"]),
            "raw_min_applied": True,
            "coverage_certified": True,
            "coverage_gaps": [],
            "miss_slots": [],
        }
        reader = self.reader()
        for legacy, binding in (
            (old, None),
            (dict(old, role="user"), p),
            (dict(old, source="other"), p),
            (dict(old, derived_from=[]), p),
            (dict(old, body="内容已变"), p),
            (dict(old, source_kind="raw"), p),
            (dict(old, derived_from=[dict(old["derived_from"][0], revision=True)]), p),
        ):
            self.assertEqual(
                reader.migrate_0112(legacy, binding=binding),
                {
                    "source_kind": "unknown",
                    "decision": "DEFER",
                    "coverage_certified": False,
                },
            )
        self.assertEqual(
            reader.migrate_0112(old, binding=p),
            {
                "source_kind": "derived",
                "decision": "RECHECK",
                "provenance": p,
                "coverage_certified": False,
            },
        )

    def test_reuses_original_once_per_packet_and_receipt_charges_every_byte(self):
        packet = self.pack("abstract", "receipt")
        self.assertCountEqual(self.reads, [("receipt", 1), ("abstract", 1)])
        audit = evidence_pack.receipt(packet)
        self.assertEqual(audit["raw_bytes"], size(packet["raw"][0]))
        self.assertEqual(audit["derived_bytes"], size(packet["derived"][0]))
        self.assertEqual(audit["total_bytes"], size(packet))
        self.assertEqual(audit["envelope_bytes"], size(dict(packet, raw=[], derived=[])))
        self.assertGreater(audit["envelope_bytes"], len(packet["reading_contract"].encode()))
        self.bodies["receipt"] = "正文已变"
        self.assertFalse(self.pack("abstract", "receipt")["coverage_certified"])
        self.assertGreater(self.reads.count(("receipt", 1)), 1)

    def test_receipt_rejects_inconsistent_coverage_and_duplicate_refs(self):
        packet = self.pack("receipt")
        for fields in (
            {"raw": [], "raw_available": False},
            {"raw": packet["raw"] * 2},
            {"coverage_certified": False},
            {"missing_anchors": ["签收"]},
            {"conflicts": ["签收"]},
            {"coverage_gaps": ["missing_anchor"]},
        ):
            with self.assertRaises(ValueError):
                evidence_pack.receipt(dict(packet, **fields))

    def test_receipt_rechecks_visible_disagreement_even_if_flags_were_cleared(self):
        for keys in (("receipt", "objection"), ("abstract", "objection")):
            packet = self.pack(*keys)
            self.assertEqual(packet["conflicts"], ["签收"])
            with self.assertRaisesRegex(ValueError, "INVALID_COVERAGE"):
                evidence_pack.receipt(
                    dict(
                        packet,
                        conflicts=[],
                        coverage_gaps=[],
                        coverage_certified=True,
                        decision="COVERED",
                    )
                )

    def test_receipt_checks_parents_that_can_be_compared_inside_the_packet(self):
        packet = self.pack("receipt", "abstract")
        child = packet["derived"][0]["provenance"]
        pin = child["derived_from"][0]
        for changed in (
            [child["locator"]],
            [dict(pin, revision=2)],
            [dict(pin, content_sha="d" * 64)],
            [pin, dict(pin, revision=2)],
        ):
            with (
                self.subTest(changed=changed),
                patch.dict(child, derived_from=changed),
                self.assertRaises(ValueError),
            ):
                evidence_pack.receipt(packet)

    def test_receipt_distinguishes_shared_original_from_version_drift(self):
        packet = self.pack("abstract")
        other = deepcopy(packet["derived"][0])
        p = other["provenance"]
        p["locator"]["node_id"] = "copy"
        packet["derived"].append(other)
        self.assertEqual(len(evidence_pack.receipt(packet)["items"]), 2)
        p["derived_from"][0]["revision"] = 2
        with self.assertRaisesRegex(ValueError, "INCONSISTENT_LINEAGE"):
            evidence_pack.receipt(packet)

    def test_explicit_contradiction_cannot_be_hidden_by_agreeing_labels(self):
        node = self.nodes["receipt"]
        edge = Edge("receipt", "contradicting", node.revision, node.content_sha)
        self.nodes["objection"] = replace(self.nodes["objection"], edges=(edge,))
        self.meta["objection"]["evidence"]["position"] = "affirm"
        packet = self.pack("objection", "receipt")
        self.assertEqual(packet["conflicts"], ["签收"])
        self.assertFalse(packet["coverage_certified"])
        self.meta["objection"]["domain"] = "private"
        self.assertEqual(self.pack("objection", "receipt"), self.pack("receipt"))

    def test_two_parents_both_must_be_authorized_and_pinned(self):
        extra = self.meta["objection"]["evidence"]["locator"]
        self.meta["abstract"]["evidence"]["derived_from"].append(extra)
        child = self.nodes["abstract"]
        edge = Edge("objection", "derived", 1, extra["content_sha"])
        self.nodes["abstract"] = replace(child, edges=(*child.edges, edge))
        self.assertEqual(len(self.pack("abstract")["derived"]), 1)
        self.meta["objection"]["domain"] = "private"
        self.assertEqual(self.pack("abstract"), self.pack())
        self.meta["objection"]["domain"] = "public"
        self.bodies["objection"] = "不同的原文"
        self.assertIn("unverified", self.pack("abstract")["coverage_gaps"])

    def test_channel_visibility_matrix(self):
        for case in product((False, True), repeat=7):
            with self.subTest(case=case):
                (
                    allowed,
                    summary_allowed,
                    hit,
                    summary_hit,
                    fits,
                    summary_fits,
                    complete,
                ) = case
                self.meta["receipt"]["domain"] = "public" if allowed else "private"
                self.meta["abstract"]["domain"] = "public" if summary_allowed else "private"
                keys = [k for k, present in [("receipt", hit), ("abstract", summary_hit)] if present]
                packet = self.pack(
                    *keys,
                    raw_bytes=2048 * fits,
                    derived_bytes=2048 * summary_fits,
                    complete=complete,
                )
                raw_reachable = allowed and hit
                summary_reachable = allowed and summary_allowed and summary_hit
                expected_gaps = set()
                if not complete:
                    expected_gaps.add("retrieval_incomplete")
                if (raw_reachable and not fits) or (summary_reachable and not summary_fits):
                    expected_gaps.add("budget_truncated")
                if not (raw_reachable and fits):
                    expected_gaps.update(("missing_anchor", "raw_unavailable"))
                self.assertEqual(bool(packet["raw"]), raw_reachable and fits)
                self.assertEqual(bool(packet["derived"]), summary_reachable and summary_fits)
                self.assertEqual(set(packet["coverage_gaps"]), expected_gaps)
                self.assertEqual(packet["coverage_certified"], not expected_gaps)
                self.assertEqual(packet["decision"], "DEFER" if expected_gaps else "COVERED")

    def test_demo_decisions(self):
        reports = run()
        self.assertEqual([v["decision"] for v in reports.values()], ["COVERED", "DEFER", "DEFER", "DEFER"])
        limited = reports["原件在包内但摘要超额"]
        self.assertEqual(limited["missing_anchors"], [])
        self.assertEqual(limited["coverage_gaps"], ["budget_truncated"])
        self.assertEqual(limited["raw"], reports["原件与摘要"]["raw"])


class MutationTests(unittest.TestCase):
    def test_each_guard_has_a_behavioral_counterexample(self):
        sources = [inspect.getsource(m) for m in (evidence_pack, evidence_delivery)]
        variants = (
            (
                'source.get("source_id") != p["source_id"]',
                "False",
                "malformed_visible_source_poisoning_is_not_silent",
            ),
            (
                'p["derived_from"] != pins',
                "False",
                "malformed_visible_source_poisoning_is_not_silent",
            ),
            (
                'domain != "public"',
                "False",
                "hidden_not_counted_or_ranked_and_no_private_parent_read",
            ),
            (
                "min(raw_bytes, total_bytes)",
                "total_bytes",
                "quotas_independent_order_and_whole_packet_budget",
            ),
            (
                "min(derived_bytes, total_bytes)",
                "total_bytes",
                "quotas_independent_order_and_whole_packet_budget",
            ),
            (
                'gaps.add("missing_anchor")',
                "pass",
                "nonfactual_modes_misses_and_partial_retrieval",
            ),
            (
                "incomplete = disputed - conflicts",
                "incomplete = set()",
                "conflict_no_latest_wins_or_one_sided_cutoff",
            ),
            (
                "if len(canonical(packet)) <= total_bytes:",
                "if True:",
                "quotas_independent_order_and_whole_packet_budget",
            ),
            (
                "return edges | {key for key, sides",
                "return {key for key, sides",
                "explicit_contradiction_cannot_be_hidden_by_agreeing_labels",
            ),
            (
                'not _conflicts(packet["raw"] + packet["derived"]).issubset(packet["conflicts"])',
                "False",
                "receipt_rechecks_visible_disagreement_even_if_flags_were_cleared",
            ),
            (
                'parent["locator"] != pin',
                "False",
                "receipt_checks_parents_that_can_be_compared_inside_the_packet",
            ),
            (
                "pinned.setdefault(node_id, pin) != pin",
                "False",
                "receipt_distinguishes_shared_original_from_version_drift",
            ),
        )
        for old, new, test in variants:
            with self.subTest(old=old):
                self.assertEqual(sum(code.count(old) for code in sources), 1)
                code = next(src for src in sources if old in src)
                scope = {}
                # Fixed edits to this checkout's module only, never a record or external code.
                exec(  # noqa: S102
                    compile(code.replace(old, new), evidence_pack.__file__, "exec"),
                    scope,
                )
                # Keep each original behavioral counterexample live after sharing the allocator.
                names = ("EvidenceView", "receipt") if "EvidenceView" in scope else ("deliver", "_conflicts")
                with patch.multiple(evidence_pack, **{name: scope[name] for name in names}):
                    result = unittest.TextTestRunner(stream=io.StringIO()).run(PackTests("test_" + test))
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, "mutant survived")
