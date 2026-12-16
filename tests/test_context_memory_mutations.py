"""Exercise local semantic changes against independent assertions, not hashes."""

import inspect
import io
import unittest
from unittest.mock import patch

import test_context_memory
import test_context_recall_policy

from framework import context_recall_policy, memory_view


class ContextMutationTests(unittest.TestCase):
    def test_semantic_changes_fail_a_behavior_check(self):
        mutations = (
            (
                "_judge",
                "e.key not in superseded",
                "True",
                test_context_memory.HistoryTests,
            ),
            (
                "_judge",
                "at < e.until",
                "at <= e.until",
                test_context_memory.HistoryTests,
            ),
            ("_judge", "e.authoritative and", "", test_context_memory.HistoryTests),
            (
                "_route",
                "cue not in permission.allowed",
                "False",
                test_context_recall_policy.RouteTests,
            ),
            (
                "_route",
                "and child not in seen",
                "and child != k",
                test_context_recall_policy.RouteTests,
            ),
            (
                "_route",
                "int(bool(selected))",
                "0",
                test_context_recall_policy.RouteTests,
            ),
            (
                "_route",
                "if not strength.active and not policy.archive:",
                "if False:",
                test_context_recall_policy.RouteTests,
            ),
            (
                "_route",
                "short = True",
                "short = False",
                test_context_recall_policy.RouteTests,
            ),
        )
        for name, original, changed, case in mutations:
            with self.subTest(original=original):
                module = memory_view if name == "_judge" else context_recall_policy
                source = inspect.getsource(getattr(module, name))
                self.assertEqual(source.count(original), 1)
                local = vars(module).copy()
                # Both the functions and the substitutions are repository literals.
                exec(  # noqa: S102
                    compile(source.replace(original, changed), module.__file__, "exec"),
                    local,
                )
                with patch.object(module, name, local[name]):
                    suite = unittest.defaultTestLoader.loadTestsFromTestCase(case)
                    result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, "mutant survived")
