"""Real ephemeral proofs on a private host. Never use real user credentials."""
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
    raise unittest.SkipTest("optional host-auth extra missing; credential verification not exercised")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts import lingshu_mcp as mcp
from shadow_runtime import host_credentials as auth, surface
from shadow_runtime.host_session import HostReader, SessionDenied


class HostCredentials(unittest.TestCase):
    def setUp(self):
        self.now = 1800000000
        self.password = secrets.token_bytes(32)
        self.key = Ed25519PrivateKey.generate()
        self.host, self.recovery = self.enroll()

    def enroll(self, cls=auth.Authority, tenant="local"):
        return cls.enroll(tenant, "alice", password=self.password,
                          public_key=self.key.public_key(), clock=lambda: self.now)

    def signed_login(self, host=None):
        host = host or self.host
        attempt = host.begin()
        return host.login_key(attempt, self.key.sign(attempt.challenge))

    def test_password_positive_wrong_missing_and_single_use(self):
        for bad in (secrets.token_bytes(32), None, b"", "a" * 32):
            attempt = self.host.begin()
            with self.assertRaises(SessionDenied):
                self.host.login_password(attempt, bad)
            with self.assertRaises(SessionDenied):
                self.host.login_password(attempt, self.password)
        attempt = self.host.begin()
        session = self.host.login_password(attempt, self.password)
        self.assertEqual((session().principal, session().tenant, session().clearance), ("alice", "local", 0))
        with self.assertRaises(SessionDenied):
            self.host.login_key(attempt, self.key.sign(attempt.challenge))

    def test_forgery_wrong_key_malformed_and_changed_message(self):
        other = Ed25519PrivateKey.generate()
        for sign in (lambda msg: None, lambda msg: b"x", lambda msg: bytes(64),
                     other.sign, lambda msg: self.key.sign(msg + b"changed")):
            attempt = self.host.begin()
            with self.assertRaises(SessionDenied):
                self.host.login_key(attempt, sign(attempt.challenge))
        with self.assertRaises(SessionDenied):
            self.host.begin()
        self.now += 60
        self.assertEqual(self.signed_login()().principal, "alice")

    def test_copying_challenge_or_replaying_on_other_connection_or_tenant_fails(self):
        first = self.host.begin()
        proof = self.key.sign(first.challenge)
        other, _ = self.enroll(tenant="other")
        for host, handle in ((self.host, auth.Attempt(first.challenge)), (self.host, self.host.begin()),
                             (other, first), (other, other.begin()), (self.host, None)):
            with self.assertRaises(SessionDenied):
                host.login_key(handle, proof)
        session = self.host.login_key(first, proof)
        self.assertEqual(session().tenant, "local")
        with self.assertRaises(SessionDenied):
            self.host.login_key(first, proof)

    def test_eight_simultaneous_replays_get_exactly_one_session(self):
        attempt = self.host.begin()
        proof = self.key.sign(attempt.challenge)
        gate = Barrier(8, timeout=15)

        def login(_):
            gate.wait()
            try:
                return self.host.login_key(attempt, proof)
            except SessionDenied:
                return None

        with ThreadPoolExecutor(max_workers=8) as workers:
            sessions = [s for s in workers.map(login, range(8)) if s is not None]
        self.assertEqual(len(sessions), 1)
        self.assertEqual(sessions[0]().principal, "alice")

    def test_expiry_before_and_during_verification_and_clock_rollback(self):
        live = self.signed_login()
        attempt = self.host.begin()
        self.now += 60
        with self.assertRaises(SessionDenied):
            self.host.login_key(attempt, self.key.sign(attempt.challenge))
        derive = auth._derive

        def slow(*args):
            self.now += 60
            return derive(*args)

        with mock.patch.object(auth, "_derive", slow), self.assertRaises(SessionDenied):
            self.host.login_password(self.host.begin(), self.password)
        self.now = live().expires_at
        with self.assertRaises(SessionDenied):
            live()
        fresh = self.signed_login()
        self.now -= 1
        with self.assertRaises(SessionDenied):
            fresh()
        self.now += 1
        with self.assertRaises(SessionDenied):
            fresh()

    def test_no_implicit_success_on_verifier_failure_or_missing_proof(self):
        with mock.patch.object(auth, "_derive", side_effect=RuntimeError("private detail")):
            with self.assertRaises(SessionDenied) as denied:
                self.host.login_password(self.host.begin(), self.password)
            self.assertNotIn("private detail", str(denied.exception))
        with mock.patch.object(self.host, "_verify", return_value=None), self.assertRaises(SessionDenied):
            self.host.login_key(self.host.begin(), bytes(64))
        with self.assertRaises(SessionDenied):
            self.host._finish(self.host.begin(), "profile", True)
        with self.assertRaises(SessionDenied):
            auth.Session(self.host)()
        session = self.signed_login()
        with mock.patch.object(auth.os, "getpid", return_value=-1), self.assertRaises(SessionDenied):
            session()

    def test_recovery_replaces_both_credentials_and_invalidates_all_old_handles(self):
        before = self.signed_login()
        epoch = before().auth_epoch
        pending = self.host.begin()
        password = secrets.token_bytes(32)
        key = Ed25519PrivateKey.generate()
        for code, pw, public in ((secrets.token_bytes(32), password, key.public_key()),
                                 (self.recovery, self.password, key.public_key()),
                                 (self.recovery, password, self.key.public_key())):
            with self.assertRaises(SessionDenied):
                self.host.recover(code, password=pw, public_key=public)
        self.assertEqual(before().auth_epoch, epoch)
        next_code = self.host.recover(self.recovery, password=password, public_key=key.public_key())
        self.assertNotEqual(self.recovery, next_code)
        with self.assertRaises(SessionDenied):
            self.host.recover(self.recovery, password=self.password, public_key=self.key.public_key())
        with self.assertRaises(SessionDenied):
            before()
        with self.assertRaises(SessionDenied):
            self.host.login_key(pending, key.sign(pending.challenge))
        with self.assertRaises(SessionDenied):
            self.host.login_password(self.host.begin(), self.password)
        with self.assertRaises(SessionDenied):
            self.signed_login()
        after = self.host.login_password(self.host.begin(), password)
        self.assertEqual(after().auth_epoch, epoch + 1)
        attempt = self.host.begin()
        self.assertEqual(self.host.login_key(attempt, key.sign(attempt.challenge))().auth_epoch, epoch + 1)

    def test_recovery_racing_a_login_cannot_leave_old_session_live(self):
        attempt = self.host.begin()
        proof = self.key.sign(attempt.challenge)
        gate = Barrier(2, timeout=15)

        def login():
            gate.wait()
            try:
                return self.host.login_key(attempt, proof)
            except SessionDenied:
                return None

        with ThreadPoolExecutor(max_workers=1) as workers:
            pending = workers.submit(login)
            gate.wait()
            self.host.recover(self.recovery, password=secrets.token_bytes(32),
                              public_key=Ed25519PrivateKey.generate().public_key())
            old = pending.result(timeout=15)
        if old is not None:
            with self.assertRaises(SessionDenied):
                old()
        with self.assertRaises(SessionDenied):
            self.signed_login()

    def test_logout_blocks_open_reader_but_keeps_other_session_live(self):
        first, second = self.signed_login(), self.signed_login()
        self.assertNotEqual(first().session_id, second().session_id)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            surface.write_marker(root, "local")
            reader = HostReader(root, resolve=first, clock=lambda: self.now)
            first.close()
            with self.assertRaises(SessionDenied):
                reader.read(surface.read_request("orchid", "2026-01-01T00:00:00Z", 1))
            self.assertEqual(second().principal, "alice")

    def test_both_methods_drive_real_hosted_frames_without_exposing_secrets(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            surface.write_marker(root, "local")
            at, stamp = surface.parse_instant("2026-01-01T00:00:00Z")
            result = surface.open_store(root).execute(
                surface.write_request("fixture", "orchid", at, ["alice"], 0),
                surface.context("alice", "local", 0), stamp, trusted_session_id="seed")
            self.assertEqual(result["outcome"], "ok")
            def frame(**args):
                return json.dumps(dict(jsonrpc="2.0", method="tools/call", id=1,
                                       params=dict(name="memory_read", arguments=dict(query="orchid", at=at, **args))))
            frames = "\n".join([frame(), frame(password="fake"), frame(signature="fake")]).encode()
            for session in (self.signed_login(), self.host.login_password(self.host.begin(), self.password)):
                # Only the host's live resolver crosses into the MCP server.
                output = io.StringIO()
                with mock.patch("shadow_runtime.host_session.time.time", return_value=self.now), \
                        mock.patch("sys.stdout", output):
                    self.assertEqual(mcp.serve_hosted(root, resolve=session, stream=io.BytesIO(frames)), 0)
                replies = [json.loads(line) for line in output.getvalue().splitlines()]
                self.assertEqual(json.loads(replies[0]["result"]["content"][0]["text"])["hits"][0]["body"], "orchid")
                self.assertEqual([item["error"]["code"] for item in replies[1:]], [-32602, -32602])
                files = b"".join(p.read_bytes() for p in root.rglob("*") if p.is_file())
                for value in (self.password, self.recovery, self.host._verifier, session().session_id.encode()):
                    if value in files or value.hex() in output.getvalue() or value in output.getvalue().encode():
                        self.fail("credential or host session identifier crossed the memory boundary")

    def test_mutants_detect_missing_signature_and_missing_consumption(self):
        source = inspect.getsource(auth.Authority)
        for old, new in (("self._key.verify(proof, message)", "pass"),
                         ("self._pending.pop(attempt, None)", "self._pending.get(attempt)")):
            self.assertIn(old, source)
            scope = dict(vars(auth))
            exec(compile(source.replace(old, new), "<unsafe-host>", "exec"), scope)
            broken, _ = self.enroll(scope["Authority"])
            attempt = broken.begin()
            proof = self.key.sign(attempt.challenge)
            if new == "pass":
                proof = bytes(64)
            else:
                broken.login_key(attempt, proof)
            self.assertEqual(broken.login_key(attempt, proof)().principal, "alice")
