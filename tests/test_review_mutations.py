"""Each single change must break a behavioral assertion, not just file validation."""

import inspect
import io
import unittest
from unittest.mock import patch

import test_evidence_review
import test_review_bundle
import test_review_port

from framework import evidence_review, review_bundle
from shadow_runtime import review_port


class ReviewMutationTests(unittest.TestCase):
    def test_independent_examples_reject_semantic_mutations(self):
        mutations = [
            (
                review_bundle,
                test_review_bundle,
                "read_bundle",
                "left = budget.available",
                "left = budget.reads",
            ),
            (
                evidence_review,
                test_evidence_review,
                "pack",
                "row.source, row.claim, row.positive, row.window",
                "row.source, None, row.positive, row.window",
            ),
            (
                evidence_review,
                test_evidence_review,
                "pack",
                "if (ref in existing) == reuse:",
                "if True:",
            ),
            (
                evidence_review,
                test_evidence_review,
                "assess",
                "elif counter or not clean:",
                "elif not clean:",
            ),
            (review_port, test_review_port, "_project", '"observed": request.known_at, ', ""),
            (
                review_port,
                test_review_port,
                "confirm_file",
                "if current.binding != draft.binding:",
                "if False:",
            ),
        ]
        for module, checks, entry, original, changed in mutations:
            with self.subTest(original=original):
                source = inspect.getsource(getattr(module, entry))
                self.assertEqual(source.count(original), 1)
                namespace = vars(module).copy()
                # Only local functions and the literal substitutions above enter this test.
                exec(compile(source.replace(original, changed), module.__file__, "exec"), namespace)  # noqa: S102
                target = checks if hasattr(checks, entry) else module
                with patch.object(target, entry, namespace[entry]):
                    suite = unittest.defaultTestLoader.loadTestsFromModule(checks)
                    result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
                self.assertFalse(result.errors, result.errors)
                self.assertTrue(result.failures, "mutant survived")
