"""Hand-written examples and an independent finite oracle for contact routes."""

import unittest
from itertools import combinations, permutations

from lingshu.kernel.model import Rejected
from lingshu.plugins.network_paths import Link, Walk, walk


class NetworkPathTests(unittest.TestCase):
    def test_reverse_walk_preserves_the_original_evidence(self):
        links = (Link("household", "a", "b", True), Link("reports-to", "b", "c"))
        people = ("a", "b", "c")
        reverse = Walk(
            "found", ("c", "b", "a"), ("reports-to", "household"), 2, False, (0, 1, 2)
        )
        for direction in ("both", "in"):
            self.assertEqual(
                walk(people, links, start="c", target="a", direction=direction), reverse
            )
        self.assertEqual(
            walk(people, links, start="c", target="a", direction="out"),
            Walk("disconnected", ("c",), (), 0, False, (0,)),
        )
        for direction in ("out", "in"):
            self.assertEqual(
                walk(people, links, start="b", target="a", direction=direction).edges,
                ("household",),
            )
        self.assertEqual(links[1], Link("reports-to", "b", "c"))

    def test_shortest_then_lexical_edge_sequence_even_if_input_is_reordered(self):
        people = ("s", "z", "a", "t")
        links = (
            Link("1", "s", "z"),
            Link("2", "s", "a"),
            Link("9", "z", "t"),
            Link("0", "a", "t"),
        )
        for order in permutations(links):
            result = walk(people[::-1], order, start="s", target="t")
            self.assertEqual(
                result, Walk("found", ("s", "z", "t"), ("1", "9"), 3, False, (0, 1, 2))
            )
        short = walk(people, links + (Link("99", "s", "t"),), start="s", target="t")
        self.assertEqual(short, Walk("found", ("s", "t"), ("99",), 3, False, (0, 1)))

    def test_neighborhood_keeps_parallel_links_cycles_and_last_layer_chords(self):
        links = (
            Link("4", "a", "b"),
            Link("1", "a", "c"),
            Link("2", "a", "c"),
            Link("3", "c", "b"),
            Link("5", "b", "a"),
        )
        people = ("a", "b", "c", "isolated")
        exact = {
            "start": "a",
            "max_depth": 1,
            "max_edges": 5,
            "max_steps": 5,
            "max_nodes": 3,
        }
        self.assertEqual(
            walk(people, links, **exact),
            Walk(
                "neighborhood",
                ("a", "c", "b"),
                ("1", "2", "4", "5", "3"),
                5,
                False,
                (0, 1, 1),
            ),
        )
        self.assertEqual(
            walk(people, links, target="isolated", **exact),
            Walk("disconnected", ("a",), (), 5, False, (0,)),
        )

    def test_target_budgets_never_return_a_side_branch(self):
        nodes = ("s", "a", "b", "t")
        links = (Link("1", "s", "a"), Link("2", "s", "b"), Link("3", "a", "t"))
        exact = {"max_depth": 2, "max_nodes": 4, "max_edges": 2, "max_steps": 3}
        self.assertEqual(
            walk(nodes, links, start="s", target="t", **exact),
            Walk("found", ("s", "a", "t"), ("1", "3"), 3, False, (0, 1, 2)),
        )
        for name, value in exact.items():
            with self.subTest(budget=name):
                options = {**exact, name: value - 1}
                missed = walk(nodes, links, start="s", target="t", **options)
                steps = 2 if name == "max_steps" else 3
                self.assertEqual(missed, Walk("limit", ("s",), (), steps, True, (0,)))

    def test_neighborhood_truncates_without_dangling_edges(self):
        people = ("s", "a", "b")
        links = (Link("1", "s", "b"), Link("2", "s", "a"), Link("3", "s", "b"))
        self.assertEqual(
            walk(people, links, start="s", max_nodes=2),
            Walk("neighborhood", ("s", "b"), ("1", "3"), 3, True, (0, 1)),
        )
        for option in ({"max_steps": 1}, {"max_edges": 1}):
            self.assertEqual(
                walk(people, links, start="s", **option),
                Walk("neighborhood", ("s", "b"), ("1",), 1, True, (0, 1)),
            )
        self.assertEqual(
            walk(people, links, start="s", max_depth=0),
            Walk("neighborhood", ("s",), (), 3, True, (0,)),
        )

    def test_zero_budget_and_empty_graph(self):
        budget = {"max_depth": 0, "max_nodes": 1, "max_edges": 0, "max_steps": 0}
        nodes = ("a", "b")
        links = (Link("1", "a", "b"),)
        self.assertEqual(
            walk(nodes, (), start="a", **budget),
            Walk("neighborhood", ("a",), (), 0, False, (0,)),
        )
        self.assertEqual(
            walk(nodes, (), start="a", target="b", **budget).status, "disconnected"
        )
        self.assertEqual(
            walk(nodes, links, start="a", target="b", **budget).status, "limit"
        )
        self.assertEqual(
            walk(nodes, links, start="a", target="a", **budget),
            Walk("found", ("a",), (), 0, False, (0,)),
        )
        with self.assertRaisesRegex(Rejected, "^missing_target$"):
            walk((), (), start="a")

    def test_removed_contact_drops_incident_links_before_charging(self):
        links = (Link("1", "a", "removed"), Link("2", "removed", "b"))
        self.assertEqual(
            walk(("a", "b"), links, start="a", target="b", max_steps=0),
            Walk("disconnected", ("a",), (), 0, False, (0,)),
        )
        with self.assertRaisesRegex(Rejected, "^missing_target$"):
            walk(("a", "b"), links, start="a", target="removed")
        with self.assertRaisesRegex(Rejected, "^missing_target$"):
            walk(("a", "b"), links, start="removed")

    def test_malformed_selection_links_and_limits(self):
        for args in (
            ("", "a", "b"),
            ("1", "a", "a"),
            ("1", "a", "b", 1),
            ("1", None, "b"),
        ):
            with self.assertRaisesRegex(Rejected, "^link$"):
                Link(*args)
        for links in ([], (None,), (Link("1", "a", "b"), Link("1", "b", "a"))):
            with self.assertRaisesRegex(Rejected, "^link$"):
                walk(("a", "b"), links, start="a")
        for nodes in (["a"], ("a", "a"), ("a", None)):
            with self.assertRaisesRegex(Rejected, "^selection$"):
                walk(nodes, (), start="a")
        with self.assertRaisesRegex(Rejected, "^selection$"):
            walk(("a",), (), start="a", target="")
        with self.assertRaisesRegex(Rejected, "^direction$"):
            walk(("a",), (), start="a", direction="all")
        for name, high in (
            ("max_nodes", 128),
            ("max_depth", 6),
            ("max_edges", 256),
            ("max_steps", 8192),
        ):
            walk(("a",), (), start="a", **{name: high})
            for invalid in (0 if name == "max_nodes" else -1, high + 1, True, 1.0):
                with self.assertRaisesRegex(Rejected, "^budget$"):
                    walk(("a",), (), start="a", **{name: invalid})

    def test_all_three_person_directed_graphs_against_one_or_two_hop_oracle(self):
        """All 64 graphs. The only possible intermediate is the third person."""
        people = ("a", "b", "c")
        pool = tuple(
            Link(str(i), x, y) for i, (x, y) in enumerate(permutations(people, 2))
        )
        for size in range(len(pool) + 1):
            for links in combinations(pool, size):
                for direction in ("both", "out", "in"):
                    arcs = {(r.left, r.right): r.id for r in links}
                    if direction == "in":
                        arcs = {(b, a): eid for (a, b), eid in arcs.items()}
                    elif direction == "both":
                        for r in links:
                            arcs[r.right, r.left] = min(
                                r.id, arcs.get((r.right, r.left), r.id)
                            )
                    for a, b, c in permutations(people):
                        result = walk(
                            people, links, start=a, target=b, direction=direction
                        )
                        if (a, b) in arcs:
                            expected = ("found", (a, b), (arcs[a, b],))
                        elif (a, c) in arcs and (c, b) in arcs:
                            expected = ("found", (a, c, b), (arcs[a, c], arcs[c, b]))
                        else:
                            expected = ("disconnected", (a,), ())
                        self.assertEqual(
                            (result.status, result.nodes, result.edges),
                            expected,
                            (links, direction, a, b),
                        )
