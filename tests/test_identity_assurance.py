"""Negative cases for the isolated identity proposal, with synthetic labels only."""
from dataclasses import replace
import inspect
import unittest
from unittest.mock import Mock

from sandbox_runtime import identity_assurance as policy


MATCH = ("fixture-a", "fixture-a")
CONFLICT = ("fixture-a", "fixture-b")


class AssuranceTests(unittest.TestCase):
    def setUp(self):
        self.binding = policy.Binding("tenant-a", "actor-a", "session-a", 4, 9,
                                      "ordinary_read", "a" * 64)
        self.session = policy.VerifiedSession(self.binding, "password", 50)
        self.signals = policy.Signals(self.binding, 45, MATCH, MATCH)
        self.verify = Mock(return_value=self.session)
        self.load = Mock(return_value=self.signals)
        self.consume = Mock(return_value=False)

    def run_check(self, binding=None, assess=policy.assess):
        return assess(binding or self.binding, 20, verify_session=self.verify,
                      load_signals=self.load, consume_step_up=self.consume)

    def test_familiar_impostor_cannot_even_probe_the_profile(self):
        for evidence in (None, True, {"method": "password"}, replace(self.session, method="profile"),
                         replace(self.session, method="api_key"), replace(self.session, expires_at=20)):
            with self.subTest(evidence=evidence):
                self.verify.return_value = evidence
                self.assertEqual(self.run_check(), "DENY")
        self.load.assert_not_called()
        self.consume.assert_not_called()

    def test_no_profile_and_matching_traits_have_same_authority(self):
        for method in ("password", "public_key"):
            self.verify.return_value = replace(self.session, method=method)
            for pair in (MATCH, None):
                self.load.return_value = replace(self.signals, declaration=pair, observation=pair)
                self.assertEqual(self.run_check(), "CONTINUE")
        self.consume.assert_not_called()

    def test_either_conflict_requires_an_independent_check(self):
        for left, right in ((MATCH, CONFLICT), (CONFLICT, MATCH), (CONFLICT, None)):
            self.load.return_value = replace(self.signals, declaration=left, observation=right)
            for result, expected in ((False, "STEP_UP"), (1, "STEP_UP"), (True, "CONTINUE")):
                self.consume.return_value = result
                self.assertEqual(self.run_check(), expected)
                self.consume.assert_called_with(self.binding, 20)

    def test_matching_profile_never_waives_sensitive_challenge(self):
        for operation in ("private_read", "profile_change", "export"):
            binding = replace(self.binding, operation=operation)
            self.verify.return_value = replace(self.session, binding=binding, method="public_key")
            self.load.return_value = replace(self.signals, binding=binding)
            # Simulate a trusted verifier that atomically removes one approved challenge.
            tickets = {binding}
            def consume_once(target, now):
                if target not in tickets:
                    return False
                tickets.remove(target)
                return True

            self.consume.side_effect = consume_once
            self.assertEqual(self.run_check(binding), "CONTINUE")
            self.assertEqual(self.run_check(binding), "STEP_UP")

    def test_stale_and_foreign_evidence_fails_closed(self):
        for field, value in (("tenant", "other"), ("principal", "other"), ("session", "other"),
                             ("auth_epoch", 5), ("policy_generation", 10), ("request_sha", "b" * 64),
                             ("operation", "export")):
            with self.subTest(field=field):
                foreign = replace(self.binding, **{field: value})
                self.verify.return_value = replace(self.session, binding=foreign)
                self.load.reset_mock()
                self.assertEqual(self.run_check(), "DENY")
                self.load.assert_not_called()
                self.verify.return_value = self.session
                self.load.return_value = replace(self.signals, binding=foreign)
                self.assertEqual(self.run_check(), "DENY")
        self.consume.assert_not_called()

    def test_malformed_evidence_and_port_failure_are_not_cold_start(self):
        for bad in (None, replace(self.signals, expires_at=20),
                    replace(self.signals, declaration=("x", True)),
                    replace(self.signals, observation=("", ""))):
            self.load.return_value = bad
            self.assertEqual(self.run_check(), "DENY")
        self.load.side_effect = RuntimeError("sensitive fixture")
        self.assertEqual(self.run_check(), "DENY")
        self.verify.reset_mock()
        for bad in (replace(self.binding, operation="unknown"), replace(self.binding, auth_epoch=True)):
            self.assertEqual(self.run_check(bad), "DENY")
        self.verify.assert_not_called()

    def test_mutant_ignoring_profile_conflict_is_detectable(self):
        source = inspect.getsource(policy.assess)
        guard = ' or "conflict" in results'
        self.assertEqual(source.count(guard), 1)
        scope = dict(vars(policy))
        exec(compile(source.replace(guard, "", 1), "<ignore-conflict>", "exec"), scope)
        self.load.return_value = replace(self.signals, observation=CONFLICT)
        self.assertEqual(self.run_check(), "STEP_UP")
        self.assertEqual(self.run_check(assess=scope["assess"]), "CONTINUE")
