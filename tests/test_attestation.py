"""共享判据的独立真值表。每个开关单独破坏一项必要条件。"""

from itertools import product
import unittest

from framework.attestation import verification_eligible
from framework.verification import issue_proof


class AttestationTests(unittest.TestCase):
    def test_independent_requirements(self):
        for flags in product((False, True), repeat=8):
            revision, content, identity, scope, method, credential, time, typed = flags
            with self.subTest(flags=flags):
                actual = verification_eligible(
                    subject_revision=1,
                    subject_sha="body",
                    proof_revision=(1 if revision else 2) if typed else True,
                    proof_sha="body" if content else "other",
                    verifier_id="bob" if identity else "alice",
                    source_id="alice",
                    scope_covers=scope,
                    method_allowed=method,
                    credential_exists=credential,
                    credential_time=1,
                    verified_at=2 if time else 1,
                )
                self.assertIs(actual, all(flags))

    def test_old_proof_still_needs_independent_identity(self):
        args = dict(
            node_id="doc",
            revision=1,
            content_sha="original",
            source_id="alice",
            scope="restore",
            method_allowed=True,
            credential_exists=True,
            credential_time=1,
            verified_at=2,
        )
        self.assertIsNone(issue_proof(verifier_id="alice", **args))
        self.assertIsNotNone(issue_proof(verifier_id="bob", **args))
