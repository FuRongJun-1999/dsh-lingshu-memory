"""Synthetic owner confirmation, contamination, withdrawal and read-path regressions."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import inspect
import io
import json
from pathlib import Path
import secrets
import tempfile
from threading import Barrier
import unittest
from unittest import mock

if importlib.util.find_spec("cryptography") is None:
    raise unittest.SkipTest("host-auth missing; profile verification not exercised")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import lingshu_mcp as mcp
from shadow_runtime import host_profile, surface
from shadow_runtime.host_credentials import Authority
from shadow_runtime.host_session import HostReader, SessionDenied


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.password = secrets.token_bytes(32)
        self.key = Ed25519PrivateKey.generate()
        self.host, self.code = Authority.enroll("local", "alice", password=self.password,
                                                public_key=self.key.public_key(), clock=lambda: self.now)

    def login(self):
        attempt = self.host.begin()
        return self.host.login_key(attempt, self.key.sign(attempt.challenge))

    def prepare(self, session, action, value=None, purpose="identity_check", revision=None):
        if revision is None:
            revision = self.host.profile_revision(session)
        return self.host.prepare_profile(session, purpose=purpose, revision=revision, action=action, value=value)

    def edit(self, action, value=None, session=None):
        session = session or self.login()
        message = self.prepare(session, action, value)
        return self.host.confirm_profile(session, message, self.key.sign(message))

    def observe(self, value="interactive"):
        session = self.login()
        self.host.check_profile(session, source="host", value=value)
        return session

    def test_disabled_without_explicit_signed_identity_consent(self):
        session = self.login()
        self.assertFalse(self.edit("view", session=session).enabled)
        for action, purpose, value in (("declare", "identity_check", "zh"),
                                       ("enable", "personalization", None),
                                       ("enable", "identity_check", "yes")):
            with self.assertRaises(SessionDenied):
                self.prepare(session, action, value, purpose)
        with self.assertRaises(SessionDenied):
            self.host.check_profile(session, source="host", value="batch")
        self.assertFalse(self.edit("view").enabled)
        self.assertEqual(self.login()().clearance, 0)

    def test_forgery_replay_substitution_expiry_and_cross_session(self):
        first, second = self.login(), self.login()
        msg = self.prepare(first, "enable")
        proof = self.key.sign(msg)
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(second, msg, proof)
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(first, msg, Ed25519PrivateKey.generate().sign(msg))
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(first, msg, proof)
        msg = self.prepare(first, "enable")
        altered = msg.replace(b"enable", b"withdraw")
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(first, altered, self.key.sign(altered))
        msg = self.prepare(first, "enable")
        self.now += 60
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(first, msg, self.key.sign(msg))
        self.assertFalse(self.edit("view").enabled)

    def test_only_signed_owner_edits_publish_or_correct_a_declaration(self):
        self.edit("enable")
        self.edit("declare", "zh")
        session = self.login()
        baseline = self.edit("view", session=session)
        self.assertEqual((baseline.revision, baseline.declaration), (2, "zh"))
        with self.assertRaises(SessionDenied):
            self.prepare(session, "declare", "en", revision=1)
        with self.assertRaises(SessionDenied):
            self.prepare(session, "declare", "en", revision=True)
        with self.assertRaises(SessionDenied):
            self.prepare(session, "declare", "free text")
        self.edit("declare", "en", session)
        self.assertEqual(baseline.declaration, "zh")
        self.assertEqual(self.edit("view").declaration, "en")
        with self.assertRaises(SessionDenied):
            session()
        self.edit("forget_declaration")
        self.assertIsNone(self.edit("view").declaration)

    def test_model_web_and_third_party_cannot_become_owner_evidence(self):
        self.edit("enable")
        for source in ("inference", "web", "third_party", "tool"):
            session = self.login()
            with self.assertRaises(SessionDenied):
                self.host.check_profile(session, source=source, value="zh")
            with self.assertRaises(SessionDenied):
                session()
            with self.assertRaises(SessionDenied):
                self.prepare(self.login(), source, "zh")
        view = self.edit("view")
        self.assertIsNone(view.declaration)
        self.assertIsNone(view.observation)

    def test_observations_need_distinct_sessions_and_separate_owner_confirmation(self):
        self.edit("enable")
        one = self.observe()
        with self.assertRaises(SessionDenied):
            self.host.check_profile(one, source="host", value="interactive")
        with self.assertRaises(SessionDenied):
            self.prepare(self.login(), "confirm_observation", "interactive")
        two = self.observe()
        with self.assertRaises(SessionDenied):
            self.prepare(two, "confirm_observation", "interactive")
        self.assertIsNone(self.edit("view").observation)
        self.edit("confirm_observation", "interactive")
        self.assertEqual(self.edit("view").observation, "interactive")
        self.edit("forget_observation")
        with self.assertRaises(SessionDenied):
            self.prepare(self.login(), "confirm_observation", "interactive")

    def test_contradictory_session_cannot_leave_its_first_vote_behind(self):
        self.edit("enable")
        first = self.observe()
        self.observe()
        with self.assertRaises(SessionDenied):
            self.host.check_profile(first, source="host", value="batch")
        with self.assertRaises(SessionDenied):
            self.prepare(self.login(), "confirm_observation", "interactive")

    def test_other_authority_and_omitted_signature_verification_fail_closed(self):
        owner = self.login()
        other, _ = Authority.enroll("other", "alice", password=self.password,
                                    public_key=self.key.public_key(), clock=lambda: self.now)
        with self.assertRaises(SessionDenied):
            other.profile_revision(owner)
        message = self.prepare(owner, "enable")
        with mock.patch.object(self.host, "_verify", return_value=None), self.assertRaises(SessionDenied):
            self.host.confirm_profile(owner, message, self.key.sign(message))
        self.assertFalse(self.edit("view").enabled)

    def test_stale_disputed_or_changed_evidence_cannot_be_confirmed(self):
        self.edit("enable")
        self.observe()
        self.observe()
        owner = self.login()
        msg = self.prepare(owner, "confirm_observation", "interactive")
        self.observe()
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(owner, msg, self.key.sign(msg))
        self.observe("batch")
        with self.assertRaises(SessionDenied):
            self.prepare(owner, "confirm_observation", "interactive")
        self.now += 600
        with self.assertRaises(SessionDenied):
            self.prepare(self.login(), "confirm_observation", "interactive")
        self.assertIsNone(self.edit("view").observation)

    def test_conflict_freezes_baseline_until_separate_signed_review(self):
        self.edit("enable")
        self.edit("declare", "zh")
        stale, current = self.login(), self.login()
        old = self.prepare(stale, "declare", "en")
        with self.assertRaises(SessionDenied):
            self.host.check_profile(current, source="owner", value="en")
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(stale, old, self.key.sign(old))
        for session in (current, stale, self.login()):
            with self.assertRaises(SessionDenied):
                session()
        review = self.login()
        state = self.edit("view", session=review)
        self.assertTrue(state.review_required)
        self.assertEqual(state.declaration, "zh")
        with self.assertRaises(SessionDenied):
            self.prepare(review, "declare", "en")
        self.edit("review", session=review)
        with self.assertRaises(SessionDenied):
            review()
        fresh = self.login()
        before = fresh()
        self.host.check_profile(fresh, source="owner", value="zh")
        self.assertEqual(fresh(), before)
        self.assertEqual(fresh().clearance, 0)

    def test_observation_conflict_and_withdrawal_cannot_be_cancelled_by_matching_declaration(self):
        self.edit("enable")
        self.edit("declare", "en")
        self.observe()
        self.observe()
        self.edit("confirm_observation", "interactive")
        current = self.login()
        self.host.check_profile(current, source="owner", value="en")
        with self.assertRaises(SessionDenied):
            self.host.check_profile(current, source="host", value="batch")
        self.assertTrue(self.edit("view").review_required)
        self.edit("withdraw")
        state = self.edit("view")
        self.assertFalse(state.enabled or state.review_required)
        self.assertIsNone(state.declaration)
        self.assertIsNone(state.observation)
        password_session = self.host.login_password(self.host.begin(), self.password)
        self.assertEqual(password_session().principal, "alice")
        self.assertEqual(self.login()().clearance, 0)

    def test_competing_signed_edits_publish_only_one_revision(self):
        self.edit("enable")
        gate = Barrier(2, timeout=10)

        def change(value):
            session = self.login()
            msg = self.prepare(session, "declare", value)
            proof = self.key.sign(msg)
            gate.wait()
            try:
                self.host.confirm_profile(session, msg, proof)
                return value
            except SessionDenied:
                return None

        with ThreadPoolExecutor(2) as workers:
            winners = [x for x in workers.map(change, ["zh", "en"]) if x]
        self.assertEqual(len(winners), 1)
        state = self.edit("view")
        self.assertEqual((state.revision, state.declaration), (2, winners[0]))

    def test_recovery_clears_samples_baseline_and_pending_signatures(self):
        self.edit("enable")
        self.edit("declare", "zh")
        self.observe()
        owner = self.login()
        old = self.prepare(owner, "view")
        signature = self.key.sign(old)
        self.key = Ed25519PrivateKey.generate()
        self.host.recover(self.code, password=secrets.token_bytes(32), public_key=self.key.public_key())
        with self.assertRaises(SessionDenied):
            self.host.confirm_profile(owner, old, signature)
        self.assertEqual(self.edit("view"), host_profile.Baseline())

    def test_withdrawal_before_mcp_emit_discards_buffered_content(self):
        self.edit("enable")
        session = self.login()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            surface.write_marker(root, "local")
            at, stamp = surface.parse_instant("2026-01-01T00:00:00Z")
            result = surface.open_store(root).execute(
                surface.write_request("fixture", "orchid", at, ["alice"], 0),
                surface.context("alice", "local", 0), stamp, trusted_session_id="seed")
            self.assertEqual(result["outcome"], "ok")
            reader = HostReader(root, resolve=session, clock=lambda: self.now)
            server = mcp.HostedServer(reader)
            frame = json.dumps(dict(jsonrpc="2.0", id=1, method="tools/call",
                                    params=dict(name="memory_read", arguments=dict(query="orchid", at=at))))
            real = mcp.handle

            def withdraw(*args):
                reply = real(*args)
                self.assertIn("orchid", str(reply))
                self.edit("withdraw")
                return reply

            with mock.patch.object(mcp, "handle", withdraw), mock.patch.object(mcp, "emit") as emit:
                self.assertEqual(mcp._serve(server, io.BytesIO(frame.encode())), 1)
                emit.assert_called_once_with(mcp.error(None, -32603, "AUTH_REQUIRED"))

    def test_synthetic_owner_and_other_share_all_observable_cases(self):
        """B4.2. The label is for scoring only, never an input to the host."""
        # Order is deliberate. First five reproduce the old experiment, then
        # four cases isolate missingness. Expected blocks were fixed by hand.
        cases = (("zh", "interactive"), ("en", "interactive"), ("zh", "batch"),
                 ("en", "batch"), (None, None), ("zh", None), ("en", None),
                 (None, "interactive"), (None, "batch"))
        blocked = {"off": set(), "owner": {1, 3, 6}, "host": {2, 3, 8},
                   "both": {1, 2, 3, 6, 8}}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            surface.write_marker(root, "local")
            at, stamp = surface.parse_instant("2026-01-01T00:00:00Z")
            result = surface.open_store(root).execute(
                surface.write_request("trial", "orchid", at, ["alice"], 0),
                surface.context("alice", "local", 0), stamp, trusted_session_id="seed")
            self.assertEqual(result["outcome"], "ok")

            def read(session):
                reader = HostReader(root, resolve=session, clock=lambda: self.now)
                error, page = mcp.HostedServer(reader).call("memory_read", {"query": "orchid", "at": at})
                self.assertFalse(error)
                self.assertEqual([hit["body"] for hit in page["hits"]], ["orchid"])

            def attempt(method, inputs):
                active = self.login() if method == "key" else self.host.login_password(
                    self.host.begin(), self.password)
                sibling = self.login()
                try:
                    for source, value in inputs:
                        self.host.check_profile(active, source=source, value=value)
                except SessionDenied:
                    # A new valid login cannot lift the freeze. Signed review
                    # must not revive the old or the simultaneous connection.
                    for session in (active, sibling, self.login()):
                        with self.assertRaises(SessionDenied):
                            read(session)
                    self.edit("review")
                    for session in (active, sibling):
                        with self.assertRaises(SessionDenied):
                            read(session)
                    fresh = self.login()
                    read(fresh)
                    fresh.close()
                    return True
                read(active)
                active.close()
                sibling.close()
                return False

            for mode, expected in blocked.items():
                if mode != "off":
                    self.edit("enable")
                if mode in ("owner", "both"):
                    self.edit("declare", "zh")
                if mode in ("host", "both"):
                    self.observe()
                    self.observe()
                    self.edit("confirm_observation", "interactive")
                for method in ("key", "password"):
                    for label in ("owner", "other"):
                        actual = set()
                        for i, pair in enumerate(cases):
                            inputs = [(k, value) for k, value in zip(("owner", "host"), pair)
                                      if value is not None and mode in (k, "both")]
                            with self.subTest(mode=mode, method=method, label=label, case=i):
                                if attempt(method, inputs):
                                    actual.add(i)
                        self.assertEqual(actual, expected)
                if mode == "both":
                    # Reverse the arrival order independently of the actor labels.
                    for i, (declaration, observation) in enumerate(cases[:4]):
                        with self.subTest(order="observation first", case=i):
                            reverse = [("host", observation), ("owner", declaration)]
                            self.assertEqual(attempt("key", reverse), i in expected)
                if mode != "off":
                    self.edit("withdraw")

    def test_mutant_that_trains_on_current_input_silences_conflict(self):
        source = inspect.getsource(host_profile.ProfileState)
        old = "expected = state.declaration"
        self.assertIn(old, source)
        scope = dict(vars(host_profile))
        exec(compile(source.replace(old, "expected = value"), "<unfrozen>", "exec"), scope)
        self.host._profile = scope["ProfileState"]()
        self.edit("enable")
        self.edit("declare", "zh")
        current = self.login()
        self.host.check_profile(current, source="owner", value="en")
        self.assertEqual(current().principal, "alice")
