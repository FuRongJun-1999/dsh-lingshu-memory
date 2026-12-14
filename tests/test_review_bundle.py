import unittest
from unittest.mock import Mock

from framework.review_bundle import Budget, Node, read_bundle

HANDOFF = (
    Node("handoff", "group"),
    Node("review", "group", "handoff"),
    Node("method", "library", "review"),
    Node("result", "diary", "review"),
    Node("author", "contacts", "handoff", False),
)


def found(unit):
    return "found", (unit,)


class BundleTests(unittest.TestCase):
    def test_nested_receipts_conserve_reads(self):
        for allowance, outer, inner in [
            (0, "blocked", "blocked"),
            (1, "blocked", "blocked"),
            (2, "partial", "found"),
            (3, "found", "found"),
        ]:
            with self.subTest(reads=allowance):
                calls = Mock(side_effect=found)
                parts = read_bundle(HANDOFF, Budget(allowance, 4, 1, 2), calls)
                self.assertEqual((parts[0].state, parts[0].reads), (outer, allowance))
                self.assertEqual((parts[1].state, parts[1].reads), (inner, min(2, allowance)))
                self.assertEqual(
                    [call.args[0] for call in calls.call_args_list],
                    ["library", "diary", "contacts"][:allowance],
                )
                solo = (Node("review", "group"), *HANDOFF[2:4])
                self.assertEqual(parts[1:4], read_bundle(solo, Budget(allowance, 4, 1, 1), found))

    def test_optional_blocked_group_and_required_partial_group(self):
        nodes = (Node("a", "group"), Node("b", "group", "a", False), Node("c", "diary", "b"))
        missing = Mock(return_value=("unavailable", ()))
        parts = read_bundle(nodes, Budget(3, 2, 1, 2), missing)
        self.assertEqual([part.state for part in parts], ["partial", "blocked", "unavailable"])
        self.assertEqual(parts[0].reads, 1)
        nodes = (nodes[0], Node("b", "group", "a"), Node("c", "diary", "b", False))
        parts = read_bundle(nodes, Budget(1, 1, 0, 2), missing)
        self.assertEqual([p.state for p in parts], ["partial", "partial", "unavailable"])

    def test_reserve_protected_and_unattempted_is_distinct(self):
        parts = read_bundle(HANDOFF, Budget(3, 3, 2, 2), lambda unit: ("unknown", ()))
        self.assertEqual([p.state for p in parts[2:]], ["unknown", "budget", "budget"])
        self.assertEqual(parts[0].reads, 1)
        parts = read_bundle((Node("one", "diary"),), Budget(1, 1, 0, 0), found)
        self.assertEqual((parts[0].state, parts[0].reads), ("found", 1))

    def test_reject_entire_malformed_tree_before_first_read(self):
        reader = Mock(side_effect=found)
        for tree in [
            (),
            (Node("r", "group"),),
            (Node("r", "diary", required=False),),
            HANDOFF + (Node("new", "diary", "review"),),
            HANDOFF + (Node("loop", "diary", "loop"),),
            HANDOFF + (Node("new", "library", "author"),),
            HANDOFF + (Node("result", "contacts", "handoff"),),
        ]:
            with self.assertRaises(ValueError):
                read_bundle(tree, Budget(3, 3, 0, 2), reader)
        with self.assertRaisesRegex(ValueError, "DEPTH"):
            read_bundle(HANDOFF, Budget(3, 3, 0, 1), reader)
        reader.assert_not_called()

    def test_bad_budget_or_inconsistent_receipt(self):
        for field in range(4):
            for bad in (True, -1, 1.0, "1"):
                args = [3, 3, 1, 2]
                args[field] = bad
                with self.assertRaises(ValueError):
                    Budget(*args)
        with self.assertRaises(ValueError):
            Budget(3, 1, 2, 2)
        for row in [("found", ()), ("unknown", ("payload",)), ("bad", ())]:
            with self.assertRaisesRegex(ValueError, "RECEIPT"):
                read_bundle(HANDOFF, Budget(3, 3, 0, 2), Mock(return_value=row))
