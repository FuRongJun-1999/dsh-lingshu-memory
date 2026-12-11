"""Shared display handover using real synthetic credentials, frames and store."""
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from threading import Event
import unittest
from unittest import mock

if importlib.util.find_spec("cryptography") is None:
    raise unittest.SkipTest("host-auth missing; shared-host handover not exercised")

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from framework.model import EpochDecisionCache
from scripts import lingshu_mcp as mcp
from shadow_runtime import shared_host, surface
from shadow_runtime.host_credentials import Authority
from shadow_runtime.host_session import SessionDenied
from shadow_runtime.shared_host import SharedHost

ROOT = Path(__file__).resolve().parents[1]
AT, STAMP = surface.parse_instant("2026-01-01T00:00:00Z")


def call(name="memory_read", **args):
    return dict(jsonrpc="2.0", id=1, method="tools/call",
                params=dict(name=name, arguments=dict(at=AT, **args)))


def stream(*messages):
    return io.BytesIO(b"".join(json.dumps(msg).encode() + b"\n" for msg in messages))


def payload(reply):
    return json.loads(reply["result"]["content"][0]["text"])


class SharedHostTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        surface.write_marker(self.root, "local")
        self.accounts = {}
        self.queue = []
        self.display = {}
        self.cache = EpochDecisionCache()
        self.cache_key = dict(graph_epoch=1, tenant="local", node_id="node-1",
                              revision=1, content_sha="1" * 64)
        self.host = SharedHost(self.root, purge=self.purge)
        self.transcript = []

    def purge(self):
        self.queue.clear()
        self.display.clear()
        self.cache.clear()
        return True

    def deliver(self, frame):
        self.queue.append(frame)
        self.transcript.append(json.loads(frame))
        return True

    def login(self, who):
        if who not in self.accounts:
            key = Ed25519PrivateKey.generate()
            authority, _ = Authority.enroll("local", who, password=secrets.token_bytes(32),
                                             public_key=key.public_key())
            self.accounts[who] = authority, key
        authority, key = self.accounts[who]
        attempt = authority.begin()
        return authority.login_key(attempt, key.sign(attempt.challenge))

    def connect(self, who):
        return self.host.switch(authenticate=lambda: self.login(who), deliver=self.deliver)

    def seed(self):
        for body in ("orchid-one", "orchid-two"):
            req = surface.write_request(body, body, AT, ["alice"], 0)
            result = surface.open_store(self.root).execute(
                req, surface.context("alice", "local", 0), STAMP, trusted_session_id="fixture")
            self.assertEqual(result["outcome"], "ok")

    def test_switch_purges_cache_and_queue_before_login_and_rejects_old_cursor(self):
        self.seed()
        original = self.login("alice")
        conn = self.host.switch(authenticate=lambda: original, deliver=self.deliver)
        reader = conn.start()
        page = reader.read(surface.read_request("orchid", AT, 1))
        self.assertTrue(page["next_cursor"])
        self.cache.put(**self.cache_key, decision="alice")
        self.display["preview"] = page["records"][0]["body"]
        conn.send(b'{"id":1}\n')

        def login_bob():
            with self.assertRaises(SessionDenied):
                original()
            self.assertEqual((self.queue, self.display, self.cache.get(**self.cache_key)), ([], {}, None))
            return self.login("bob")

        second = self.host.switch(authenticate=login_bob, deliver=self.deliver)
        with self.assertRaises(SessionDenied):
            reader.read(surface.read_request("orchid", AT, 1))
        with self.assertRaises(SessionDenied):
            conn.send(b"stale")
        conn.close()  # Late cleanup must not close Bob.
        self.assertEqual(mcp.serve_shared(second, stream=stream(
            call(query="orchid"), call(query="orchid", limit=1, cursor=page["next_cursor"]),
            call("memory_get", node_id="node-1"))), 0)
        self.assertEqual(payload(self.transcript[1])["records"], 0)
        self.assertTrue(self.transcript[2]["result"]["isError"])
        self.assertNotIn("orchid-", str(self.transcript))
        self.assertEqual(self.queue, [])

    def test_switch_after_dispatch_discards_entire_batch_and_old_eof(self):
        self.seed()
        old = self.connect("alice")
        real = mcp.handle
        prepared, resume = Event(), Event()

        def pause(*args):
            reply = real(*args)
            self.assertIn("orchid-one", str(reply))
            prepared.set()
            self.assertTrue(resume.wait(10))
            return reply

        batch = [call(query="orchid"), call("memory_get", node_id="node-1")]
        with ThreadPoolExecutor(1) as workers, mock.patch.object(mcp, "handle", pause):
            job = workers.submit(mcp.serve_shared, old, stream=stream(batch))
            try:
                self.assertTrue(prepared.wait(10))
                new = self.connect("bob")
            finally:
                resume.set()
            self.assertEqual(job.result(timeout=10), 1)
        self.assertEqual(self.transcript, [])
        self.assertEqual(mcp.serve_shared(new, stream=stream(call(query="orchid"))), 0)
        self.assertEqual(payload(self.transcript[0])["records"], 0)

    def test_late_login_cannot_replace_new_account_or_undo_logout(self):
        for cancel in (False, True):
            ready, resume = Event(), Event()
            stale = self.login("alice")

            def slow():
                ready.set()
                self.assertTrue(resume.wait(10))
                return stale

            with ThreadPoolExecutor(1) as workers:
                job = workers.submit(self.host.switch, authenticate=slow, deliver=self.deliver)
                try:
                    self.assertTrue(ready.wait(10))
                    if cancel:
                        self.host.sign_out()
                    else:
                        active = self.connect("bob")
                finally:
                    resume.set()
                with self.assertRaises(SessionDenied):
                    job.result(timeout=10)
            with self.assertRaises(SessionDenied):
                stale()
            if not cancel:
                self.assertEqual(mcp.serve_shared(active, stream=stream(call(query="orchid"))), 0)

    def test_failed_cleanup_or_authentication_never_restores_previous_session(self):
        for bad in (False, None, 1, RuntimeError("private detail")):
            purge = mock.Mock(side_effect=[True, bad])
            host = SharedHost(self.root, purge=purge)
            old = self.login("alice")
            host.switch(authenticate=lambda: old, deliver=self.deliver)
            auth = mock.Mock()
            with self.assertRaises(SessionDenied) as denied:
                host.switch(authenticate=auth, deliver=self.deliver)
            self.assertNotIn("private detail", str(denied.exception))
            auth.assert_not_called()
            with self.assertRaises(SessionDenied):
                old()
        old = self.connect("alice")
        with self.assertRaises(SessionDenied):
            self.host.switch(authenticate=lambda: {"principal": "alice"}, deliver=self.deliver)
        self.assertEqual(mcp.serve_shared(old, stream=stream(call(query="orchid"))), 1)

    def test_final_handoff_revalidates_after_reader_check(self):
        session = self.login("alice")
        connection = self.host.switch(authenticate=lambda: session, deliver=self.deliver)
        reader = connection.start()
        real = reader.check_live

        def revoke():
            real()
            session.close()

        with mock.patch.object(reader, "check_live", revoke), self.assertRaises(SessionDenied):
            connection.send(b'{"id":1}\n')
        self.assertEqual(self.transcript, [])

    def test_profile_withdrawal_between_read_and_enqueue_blocks_output(self):
        self.seed()
        session = self.login("alice")
        authority, key = self.accounts["alice"]

        def signed_change(owner, action):
            message = authority.prepare_profile(owner, purpose="identity_check", action=action,
                                                revision=authority.profile_revision(owner))
            authority.confirm_profile(owner, message, key.sign(message))

        signed_change(session, "enable")
        conn = self.connect("alice")
        reader = conn.start()
        picked = reader.read(surface.read_request("orchid", AT, 1))
        self.assertEqual(len(picked["records"]), 1)
        signed_change(self.login("alice"), "withdraw")
        with self.assertRaises(SessionDenied):
            conn.send(json.dumps(picked).encode())
        self.assertEqual(self.queue, [])
        self.assertEqual(mcp.serve_shared(self.connect("bob"), stream=stream(call(query="orchid"))), 0)
        self.assertEqual(payload(self.transcript[0])["records"], 0)

    def test_wrong_tenant_ends_both_attempt_and_previous_connection(self):
        old = self.connect("alice")
        key = Ed25519PrivateKey.generate()
        other, _ = Authority.enroll("elsewhere", "alice", password=secrets.token_bytes(32),
                                    public_key=key.public_key())
        attempt = other.begin()
        wrong = other.login_key(attempt, key.sign(attempt.challenge))
        with self.assertRaises(SessionDenied):
            self.host.switch(authenticate=lambda: wrong, deliver=self.deliver)
        with self.assertRaises(SessionDenied):
            wrong()
        with self.assertRaises(SessionDenied):
            old.start()
        self.assertEqual(self.transcript, [])

    def test_switch_serializes_with_enqueue_then_purges_the_accepted_frame(self):
        inside, resume, switching = Event(), Event(), Event()

        def sink(frame):
            inside.set()
            if not resume.wait(10):
                return False
            self.queue.append(frame)
            return True

        old = self.host.switch(authenticate=lambda: self.login("alice"), deliver=sink)
        old.start()

        def switch():
            switching.set()
            return self.connect("bob")

        with ThreadPoolExecutor(2) as workers:
            sending = workers.submit(old.send, b"old")
            try:
                self.assertTrue(inside.wait(10))
                change = workers.submit(switch)
                self.assertTrue(switching.wait(10))
                self.assertFalse(change.done())
            finally:
                resume.set()
            sending.result(timeout=10)
            new = change.result(timeout=10)
        self.assertEqual(self.queue, [])
        self.assertEqual(mcp.serve_shared(new, stream=stream(call(query="orchid"))), 0)

    def test_all_frames_use_private_sink_and_stream_is_single_use(self):
        self.seed()
        conn = self.connect("alice")
        data = b"{\n\xff\n" + b"[" * 66 + b"\n" + b"x" * (mcp.MAX_FRAME_BYTES + 1) + b"\n"
        data += stream(call(query="orchid")).read()
        with mock.patch.object(mcp, "emit") as public:
            self.assertEqual(mcp.serve_shared(conn, stream=io.BytesIO(data)), 0)
            self.assertEqual(mcp.serve_shared(conn, stream=stream(call(query="orchid"))), 1)
            public.assert_not_called()
        self.assertEqual(len(self.transcript), 5)
        self.assertTrue(all("error" in item for item in self.transcript[:4]))
        self.assertEqual(payload(self.transcript[-1])["records"], 2)

    def test_private_sink_failure_stops_stream_and_closes_session(self):
        for result in (None, 1, False, OSError("queue full")):
            session = self.login("alice")
            sink = mock.Mock(side_effect=[result])
            conn = self.host.switch(authenticate=lambda: session, deliver=sink)
            self.assertEqual(mcp.serve_shared(conn, stream=stream(call(query="x"), call(query="y"))), 1)
            self.assertEqual(sink.call_count, 1)
            with self.assertRaises(SessionDenied):
                session()

    def test_operator_cli_stays_outside_shared_read_and_export_scope(self):
        self.seed()
        args = [sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "read", "--root",
                str(self.root), "--query", "orchid", "--at", AT, "--as-principal", "alice"]
        operator = subprocess.run(args, cwd=ROOT, shell=False, check=True, capture_output=True,
                                  encoding="utf-8", timeout=30, env=dict(os.environ, PYTHONUTF8="1"))
        self.assertEqual(json.loads(operator.stdout)["records"], 2)
        tools = dict(jsonrpc="2.0", id=1, method="tools/list")
        attempts = [call(name) for name in ("memory_export", "memory_status", "memory_write", "switch")]
        attempts.append(call(query="orchid", principal="alice"))
        self.assertEqual(mcp.serve_shared(self.connect("bob"), stream=stream(tools, *attempts)), 0)
        names = {tool["name"] for tool in self.transcript[0]["result"]["tools"]}
        self.assertEqual(names, {"memory_read", "memory_get"})
        self.assertEqual([r["error"]["code"] for r in self.transcript[1:]], [-32602] * len(attempts))
        self.assertNotIn("orchid-", str(self.transcript))

    def test_mutant_skipping_purge_exposes_prior_preview(self):
        source = inspect.getsource(SharedHost)
        original = "if self._purge() is not True:"
        self.assertIn(original, source)
        scope = dict(vars(shared_host))
        exec(compile(source.replace(original, "if False:"), "<missing-purge>", "exec"), scope)
        broken = scope["SharedHost"](self.root, purge=self.purge)
        broken.switch(authenticate=lambda: self.login("alice"), deliver=self.deliver)
        self.display["preview"] = "orchid-one"
        broken.switch(authenticate=lambda: self.login("bob"), deliver=self.deliver)
        self.assertEqual(self.display["preview"], "orchid-one")
