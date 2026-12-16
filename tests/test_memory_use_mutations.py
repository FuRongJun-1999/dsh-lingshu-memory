"""Small, local semantic mistakes must fail at least one independent expectation."""

import inspect
import io
import unittest
from unittest.mock import patch

import test_memory_use
import test_memory_use_port
import test_turn_window

from framework import memory_use, turn_window
from shadow_runtime import memory_use_port


class MutationTests(unittest.TestCase):
    def assert_detected(self, module, name, before, after, suite):
        source = inspect.getsource(getattr(module, name))
        self.assertEqual(source.count(before), 1)
        namespace = vars(module).copy()
        # The named functions and all substitutions are local repository literals.
        exec(  # noqa: S102
            compile(source.replace(before, after), module.__file__, "exec"),
            namespace,
        )
        with patch.object(module, name, namespace[name]):
            cases = unittest.defaultTestLoader.loadTestsFromTestCase(suite)
            run = unittest.TextTestRunner(stream=io.StringIO()).run(cases)
        self.assertFalse(run.errors, run.errors)
        self.assertTrue(run.failures, "mutant survived")

    def test_message_boundaries(self):
        for name, before, after in (
            ("_matches", "permit.audience == request.audience", "True"),
            ("_matches", "permit.purpose == request.purpose", "True"),
            (
                "_matches",
                "request.today < permit.until",
                "request.today <= permit.until",
            ),
            ("_check_inputs", "not snapshot.complete", "False"),
            ("_inspect_support", "field.key in blocked", "False"),
            ("_inspect_support", "!= support.records", "!= support.records and False"),
            ("review", "len(permit.text.encode())", "len(permit.text)"),
            ("release", "candidate != result.text", "False"),
        ):
            with self.subTest(before=before):
                self.assert_detected(
                    memory_use, name, before, after, test_memory_use.MessageTests
                )
        self.assert_detected(
            memory_use,
            "_inspect_support",
            'result.status != "today"',
            "False",
            test_memory_use.AgendaTests,
        )

    def test_snapshot_and_source_binding(self):
        for before in (
            'result["snapshot_ref"] != bundle.snapshot_ref',
            'row["provenance"]["source_id"] != source',
            'row["locator"] != asdict(ref)',
        ):
            with self.subTest(before=before):
                self.assert_detected(
                    memory_use_port,
                    "_read",
                    before,
                    "False",
                    test_memory_use_port.PortTests,
                )

    def test_window_boundaries(self):
        for before, after in (
            ("len(both) >= 2", "len(both) >= 1"),
            ("number > prefix.cutoff", "False"),
            ("probes >= budget.probes", "False"),
            ("row.thread != prefix.thread", "False"),
            ("row is not None and row.continues", "row is not None"),
            ("len(row.text.encode()) + sep", "len(row.text.encode())"),
        ):
            with self.subTest(before=before):
                self.assert_detected(
                    turn_window, "select", before, after, test_turn_window.TurnTests
                )
