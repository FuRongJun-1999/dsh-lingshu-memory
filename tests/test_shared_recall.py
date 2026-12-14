"""One lexical pass per task. Key confirmation and final reads stay independent."""

import unittest

from test_sandbox_controller import loop, task
from test_sandbox_store import record

from framework.ranking import bm25_rank_visible


def two_keys(calls=64):
    value = task(budget={"calls": calls, "bytes": 20000, "retries": 1})
    value["requirements"].append(dict(value["requirements"][0], key="widget.size"))
    return value


class SharedRecallTests(unittest.TestCase):
    def setUp(self):
        self.rows = [record(), record("size", key="widget.size", body="blue widget size 2")]

    def test_shared_pass_exact_budget_and_revalidation(self):
        controller, probe, *_ = loop(self.rows)
        result = controller.run(two_keys(calls=9))
        self.assertEqual(result["status"], "ready")
        self.assertEqual([r["citation"]["id"] for r in result["records"]], ["target", "size"])
        self.assertEqual(
            [e.get("mode", e["operation"]) for e in probe.events],
            ["text", "get", "get", "key", "get", "key", "get", "get", "get"],
        )
        self.assertEqual(controller.usage, {"calls": 9, "bytes": 3 * (19 + 18)})
        controller, *_ = loop(self.rows)
        self.assertEqual(controller.run(two_keys(calls=8)), {"status": "blocked", "reason": "BUDGET"})

    def test_conflicting_second_key_outside_text_hits(self):
        controller, *_ = loop(self.rows + [record("other", key="widget.size", body="different")])
        self.assertEqual(controller.run(two_keys()), {"status": "blocked", "reason": "AMBIGUOUS"})

    def test_eight_keys_with_four_text_hits(self):
        rows = [record(f"k{i}", key=f"k{i}") for i in range(8)]
        request = task()
        template = request["requirements"][0]
        request["requirements"] = [dict(template, key=r["key"]) for r in rows]
        controller, *_ = loop(rows)
        result = controller.run(request)
        self.assertEqual([r["citation"]["id"] for r in result["records"]], [r["id"] for r in rows])
        self.assertEqual(controller.usage, {"calls": 29, "bytes": 380})

    def test_late_change_to_second_key_discards_first_too(self):
        controller, *_ = loop(self.rows)
        request = two_keys()
        ticket = controller.prepare(request)
        controller.store._records["size"]["body"] = "changed"
        self.assertEqual(
            controller.emit(ticket, request), {"status": "blocked", "reason": "EVIDENCE_CHANGED"}
        )


class RankingTests(unittest.TestCase):
    def test_frequency_document_length_unseen_terms_and_ties(self):
        records = {
            "short": {"body": "灵"},
            "long": {"body": "灵 " + "x " * 20},
            "twice": {"body": "灵灵"},
            "key": {"body": "", "key": "灵"},
            "hidden": {"body": "灵" * 100},
        }
        visible = ["long", "key", "short", "twice"]
        self.assertEqual(
            bm25_rank_visible(visible, "灵灵 impossible", records, 4), ["twice", "key", "short", "long"]
        )
        self.assertEqual(
            bm25_rank_visible(visible, "灵", records, 2, tie_key=visible[::-1].index), ["twice", "short"]
        )
        self.assertEqual(bm25_rank_visible(visible, "!", records, 2), ["key", "long"])

    def test_rare_term_outweighs_repeated_common_term(self):
        rows = {"a": {"body": "t t t t"}, "b": {"body": "t"}, "c": {"body": "u"}}
        self.assertEqual(bm25_rank_visible(list(rows), "T U", rows, 3), ["c", "a", "b"])
