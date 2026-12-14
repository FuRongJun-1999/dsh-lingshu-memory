import unittest
from itertools import combinations, permutations

from framework.evidence_review import Claim, Evidence, Ref, Rule, assess, pack

DELIVERED = Claim("diary", "delivered")
READ = Claim("diary", "read")
MATCH = Claim("diary", "match")
CONFIRM = Claim("contacts", "confirmed")
RULES = (Rule("read-back", (READ, MATCH)), Rule("confirmation", (CONFIRM,)))


def item(key, claim, source, positive=True):
    return Evidence(Ref(key, 1, "a" * 64), source, claim, positive, "whole")


class AssessmentTests(unittest.TestCase):
    def test_alternative_path_and_target_objection(self):
        facts = [item("r", READ, "log"), item("m", MATCH, "log"), item("x", MATCH, "check", False)]
        result = assess(DELIVERED, RULES, facts, complete=True, remaining=1)
        self.assertEqual((result.belief, result.status), ("supported", "review"))
        self.assertEqual(result.paths[0].roots, ("log",))
        self.assertEqual(result.paths[0].challenged, (MATCH,))
        self.assertEqual(result.paths[1].missing, (CONFIRM,))
        facts.append(item("c", CONFIRM, "log"))
        result = assess(DELIVERED, RULES, facts, complete=True, remaining=1)
        self.assertEqual(result.status, "ready")
        self.assertEqual(result.paths[1].roots, ("log",))
        facts.append(item("n", DELIVERED, "recipient", False))
        result = assess(DELIVERED, RULES, facts, complete=True, remaining=1)
        self.assertEqual((result.belief, result.status), ("conflict", "review"))
        self.assertEqual(result.counter, (facts[-1].ref,))
        negative = assess(DELIVERED, RULES, facts[-1:], complete=True, remaining=1)
        self.assertEqual(negative.belief, "refuted")

    def test_wrong_role_is_not_evidence_and_unmeasured_coverage_cannot_pass(self):
        proposed = [item("p", Claim("contacts", "read"), "person"), item("m", MATCH, "check")]
        for budget, status in [(1, "ask"), (0, "resume")]:
            result = assess(DELIVERED, RULES, proposed, complete=True, remaining=budget)
            self.assertEqual((result.belief, result.status, result.next_check), ("unknown", status, READ))
        result = assess(DELIVERED, RULES, [item("c", CONFIRM, "log")], complete=False, remaining=1)
        self.assertEqual((result.belief, result.status), ("supported", "coverage-unknown"))

    def test_no_self_support_empty_rule_or_duplicate_key(self):
        with self.assertRaises(ValueError):
            Rule("empty", ())
        for rules in [(Rule("self", (DELIVERED,)),), RULES * 2, ()]:
            with self.assertRaises(ValueError):
                assess(DELIVERED, rules, [], complete=True, remaining=1)

    def test_same_source_two_claims_and_unrelated_hits_all_orders(self):
        general = Claim("library", "coffee.sugar")
        exception = Claim("library", "latte.exception")
        for source in ("general", "separate"):
            candidates = [
                item("cola", Claim("library", "cola.sugar"), "other"),
                item("rule", general, "general"),
                item("retold", general, "general"),
                item("exception", exception, source),
                item("milk", Claim("library", "milk"), "milk"),
            ]
            for rows in permutations(candidates):
                result = pack(rows, {general, exception}, present=(), limit=2)
                ids = {ref.id for ref in result.added}
                self.assertIn(ids, ({"rule", "exception"}, {"retold", "exception"}))
                self.assertEqual((result.hits, result.excluded, result.usage), (5, 3, "unknown"))

    def test_spare_slots_minimize_new_references_after_coverage(self):
        positives = [item(key, READ, key) for key in ("a", "b", "c")]
        negative = item("n", READ, "challenge", False)
        facts = positives + [negative]
        refs = [row.ref for row in facts]
        for limit in (2, 3, 4):
            # Every admissible subset must cover both sides of the dispute.
            options = [set(group) for group in combinations(refs, limit) if negative.ref in group]
            for count in range(len(refs) + 1):
                for present in combinations(refs, count):
                    best = min(len(group.difference(present)) for group in options)
                    for rows in permutations(facts):
                        result = pack(rows, {READ}, present=present, limit=limit)
                        selected = set(result.present + result.added)
                        self.assertIn(selected, options)
                        self.assertEqual(set(result.present), selected.intersection(present))
                        self.assertEqual(set(result.added), selected.difference(present))
                        self.assertEqual(len(result.added), best)
                        self.assertEqual(result.disputed, (READ,))

    def test_spare_slot_rechecks_identity_and_deduplicates_retellings(self):
        first, second, third = [item(k, READ, k) for k in ("a", "b", "c")]
        retold = item("copy", READ, "c")
        present = (Ref("a", 2, "a" * 64), Ref("b", 1, "b" * 64), third.ref, retold.ref)
        result = pack([first, second, third, retold], {READ}, present=present, limit=2)
        self.assertEqual(len(result.present), 1)
        self.assertIn(result.present[0], (third.ref, retold.ref))
        self.assertEqual(result.added, (first.ref,))

    def test_counter_evidence_survives_even_when_no_pair_fits(self):
        yes = item("yes", READ, "report")
        no = item("no", READ, "report", False)
        small = pack([yes, no], {READ}, present=(yes.ref,), limit=1)
        self.assertEqual(
            (small.status, small.present, small.added, small.disputed), ("blocked", (), (), (READ,))
        )
        full = pack([yes, no], {READ}, present=(yes.ref, no.ref), limit=2)
        self.assertEqual((full.status, full.added, full.disputed), ("reused", (), (READ,)))
