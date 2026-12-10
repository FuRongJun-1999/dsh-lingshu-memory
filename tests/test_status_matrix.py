"""A34: freeze the four-state matrix, the legacy-field meaning and the marker layouts."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(os.environ, PYTHONUTF8="1")


def run(*args):
    return subprocess.run([sys.executable, "-X", "utf8", "-B", *args], cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", env=ENV, timeout=60)


class StatusMatrixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def init(self):
        self.assertEqual(run("scripts/lingshu_cli.py", "init", "--root", str(self.root)).returncode, 0)

    def write(self, token="t1", body="alpha body", principal="alice", clearance="3", readers=None):
        args = ["scripts/lingshu_cli.py", "write", "--root", str(self.root), "--content", body,
                "--token", token, "--as-principal", principal, "--clearance", clearance]
        if readers:
            args += ["--readers", *readers]
        self.assertEqual(run(*args).returncode, 0)

    def status(self):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "memory_status", "arguments": {}}})
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", str(self.root), "--principal", "alice", "--clearance", "3"],
                              cwd=ROOT, input=(payload + chr(10)).encode(), capture_output=True, env=ENV)
        reply = json.loads(proc.stdout.decode().splitlines()[0])
        return json.loads(reply["result"]["content"][0]["text"])

    def body_paths(self):
        return sorted((self.root / "nodes").rglob("rev_*.md"))

    def test_a_rewritten_intent_is_noticed_without_a_count_change(self):
        """Same file count, broken content: the snapshot must not reuse the old tally."""
        self.init()
        self.write()
        self.write(token="t2", body="beta body")
        self.assertEqual(self.status()["unreadable_intents"], 0)
        victim = sorted((self.root / "intents").glob("*.json"))[0]
        raw = victim.read_bytes()
        victim.write_bytes(raw[:len(raw) - 1] + b"\x00")
        status = self.status()
        self.assertEqual(status["unreadable_intents"], 1)
        self.assertEqual(status["integrity_detail"], "intent_ledger_unreadable")

    @unittest.skipUnless(os.name == "posix", "ctime only moves on posix filesystems")
    def test_a_restored_mtime_does_not_hide_a_rewrite(self):
        """Restoring mtime is not enough: ctime moves, so the bookmark cannot match."""
        self.init()
        self.write()
        self.write(token="t2", body="beta body")
        self.assertEqual(self.status()["unreadable_intents"], 0)
        victim = sorted((self.root / "intents").glob("*.json"))[0]
        raw = victim.read_bytes()
        stat = victim.stat()
        victim.write_bytes(raw[:len(raw) - 1] + b"\x00")
        os.utime(victim, ns=(stat.st_atime_ns, stat.st_mtime_ns))
        status = self.status()
        self.assertEqual(status["unreadable_intents"], 1)
        self.assertEqual(status["integrity_detail"], "intent_ledger_unreadable")

    def test_an_unparseable_intent_without_a_marker_is_still_reported(self):
        """A transaction nobody will roll back must not read as a healthy store."""
        self.init()
        self.write()
        stray = self.root / "intents" / "stray.json"
        stray.write_text('{"state": "prepared", "tx_id": ', encoding="utf-8")
        status = self.status()
        self.assertEqual(status["unreadable_intents"], 1)
        self.assertEqual(status["pending_transactions"], 0)
        self.assertEqual(status["integrity_state"], "indeterminate")
        self.assertEqual(status["integrity_detail"], "intent_ledger_unreadable")
        stray.unlink()
        self.assertEqual(self.status()["integrity_state"], "healthy")

    def test_status_is_not_healthy_while_a_transaction_is_unresolved(self):
        """A prepared intent leaves manifest and metadata disagreeing until recovery runs."""
        from shadow_runtime import surface
        import shadow_runtime.store as store_mod
        root = self.root
        store = surface.open_store(root)
        at, now = surface.parse_instant("2026-12-01T00:00:00Z")
        c_alice = surface.context("alice", "local", 3)
        store.execute(surface.write_request("t1", "v1 body", at, ["alice"], 1, principal="alice"), c_alice, now)
        self.assertEqual(surface.store_status(root, "local")["integrity_state"], "healthy")

        def crash(stage, path=None):
            if stage == "meta:after_replace" and Path(path).name.startswith("rev_000001.meta.json"):
                raise store_mod.InjectedCrash("synthetic")

        mod = dict(surface.write_request("m1", "v2 body", at, ["alice"], 1, principal="alice"),
                   kind="Write.modify", node_id="node-1", expected_revision=1)
        reopened = surface.open_store(root)
        with self.assertRaises(store_mod.InjectedCrash):
            reopened.execute(mod, c_alice, now, fault_hook=crash)

        after = surface.store_status(root, "local")
        self.assertEqual(after["pending_transactions"], 1)
        self.assertEqual((after["integrity_state"], after["integrity_detail"]),
                         ("indeterminate", "recovery_pending"))

    def test_matrix_healthy_and_empty(self):
        self.init()
        empty = self.status()
        self.assertEqual((empty["integrity_state"], empty["integrity_detail"]), ("empty", "initialised_without_records"))
        self.write()
        healthy = self.status()
        self.assertEqual((healthy["integrity_state"], healthy["integrity_detail"]), ("healthy", "verified"))
        # legacy fields keep their old meaning for readers that never heard of integrity_state
        self.assertEqual(healthy["status_schema"], 7)
        self.assertEqual(healthy["node_revisions"], healthy["expected_revisions"])
        self.assertEqual(healthy["broken_count"], 0)
        self.assertTrue(healthy["manifest_valid"])

    def test_matrix_digest_mismatch_is_corrupt(self):
        self.init()
        self.write()
        body = self.body_paths()[0]
        body.write_text("tampered body", encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "corrupt")
        self.assertGreaterEqual(payload["broken_count"], 1)
        # a corrupt store refuses new writes instead of quietly rebuilding itself
        self.assertNotEqual(run("scripts/lingshu_cli.py", "write", "--root", str(self.root),
                                "--content", "beta body", "--token", "t2",
                                "--as-principal", "alice", "--clearance", "3").returncode, 0)

    def test_matrix_missing_manifest_with_data_is_corrupt(self):
        other = tempfile.TemporaryDirectory()
        try:
            root = Path(other.name)
            subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "init",
                            "--root", str(root)], cwd=ROOT, check=True, capture_output=True, env=ENV)
            subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write",
                            "--root", str(root), "--content", "alpha body", "--token", "t1",
                            "--as-principal", "alice", "--clearance", "3"], cwd=ROOT, check=True,
                           capture_output=True, env=ENV)
            (root / "manifest.json").unlink()
            payload = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                                      "--root", str(root), "--principal", "alice", "--clearance", "3"],
                                     cwd=ROOT, input=(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                                  "params": {"name": "memory_status",
                                                                             "arguments": {}}}) + chr(10)).encode(),
                                     capture_output=True, env=ENV)
            reply = json.loads(payload.stdout.decode().splitlines()[0])
            status = json.loads(reply["result"]["content"][0]["text"])
            self.assertEqual(status["integrity_detail"], "manifest_missing_with_data")
        finally:
            other.cleanup()

    def test_status_reports_a_reset_audit_chain(self):
        """A store whose log is shorter than its transactions is not healthy."""
        from shadow_runtime import surface
        root = self.root
        store = surface.open_store(root)
        at, now = surface.parse_instant("")
        for i in range(3):
            store.execute(surface.write_request("a%d" % i, "body %d" % i, at, ["alice"], 1,
                                                principal="alice"),
                          surface.context("alice", "local", 3), now)
        healthy = surface.store_status(root, "local")
        self.assertEqual((healthy["integrity_state"], healthy["audit_state"], healthy["audit_entries"]),
                         ("healthy", "ok", 3))

        (Path(root) / "audit" / "audit.jsonl").unlink()
        after = surface.store_status(root, "local")
        self.assertEqual((after["integrity_state"], after["integrity_detail"]), ("corrupt", "audit_chain_reset"))
        self.assertEqual((after["audit_state"], after["audit_entries"]), ("failed", 0))

    def test_matrix_indeterminate_without_marker(self):
        self.assertEqual(self.status()["integrity_state"], "indeterminate")

    def test_matrix_marker_layouts(self):
        self.init()
        self.write()
        marker = self.root / "store.json"
        self.assertTrue(self.status()["marker"])
        original = marker.read_text(encoding="utf-8")
        marker.unlink()
        try:
            marker.symlink_to(self.root / "elsewhere.json")
        except (OSError, NotImplementedError):
            marker.write_text(original, encoding="utf-8")
            self.skipTest("symlinks are not available here")
        try:
            symmetric = self.status()
        finally:
            marker.unlink()
            marker.write_text(original, encoding="utf-8")
        self.assertEqual((symmetric["integrity_state"], symmetric["integrity_detail"]),
                         ("indeterminate", "marker_is_symlink"))

    def test_legacy_fields_survive_a_missing_manifest(self):
        self.init()
        self.write()
        (self.root / "manifest.json").unlink()
        payload = self.status()
        # an older reader only knows these four fields; they must not claim health
        self.assertFalse(payload["manifest_valid"])
        self.assertEqual(payload["node_revisions"], 0)
        self.assertIsNone(payload["expected_nodes"])
        self.assertEqual(payload["integrity_state"], "corrupt")

    def test_invalid_manifest_without_revisions_is_not_empty(self):
        self.init()
        (self.root / "manifest.json").write_text("{", encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "corrupt")
        self.assertEqual(payload["integrity_detail"], "manifest_invalid")

    def test_unreadable_manifest_is_indeterminate(self):
        self.init()
        self.write()
        manifest = self.root / "manifest.json"
        original = manifest.read_text(encoding="utf-8")
        os.chmod(manifest, 0o000)
        try:
            payload = self.status()
        finally:
            os.chmod(manifest, 0o644)
            manifest.write_text(original, encoding="utf-8")
        if os.name == "nt":
            self.skipTest("file permissions are not enforced here")
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "manifest_unreadable")

    def test_missing_body_alone_is_corrupt(self):
        self.init()
        self.write()
        self.body_paths()[0].unlink()
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "corrupt")
        self.assertEqual(payload["integrity_detail"], "broken_revisions")
        self.assertEqual(payload["broken_count"], 1)

    def test_unenumerable_nodes_dir_is_not_empty(self):
        self.init()
        self.write()
        nodes = self.root / "nodes"
        os.chmod(nodes, 0o000)
        try:
            payload = self.status()
        finally:
            os.chmod(nodes, 0o755)
        if os.name == "nt":
            self.skipTest("directory permissions are not enforced here")
        self.assertNotEqual(payload["integrity_state"], "empty")
        self.assertEqual(payload["integrity_state"], "indeterminate")

    def test_status_without_view_reports_nulls(self):
        """The no-view payload must not pretend any count is zero.

        Real lock contention is exercised by the Linux probe (see AUDIT_BACKLOG A30):
        a held lock makes a store write answer RESOURCE_EXHAUSTED, and the same
        contention makes this payload the answer for status.
        """
        import sys
        sys.path.insert(0, str(ROOT))
        from shadow_runtime import surface
        payload = surface._status_without_view(self.root, "lock_busy_view")
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "lock_busy_view")
        for key in ("node_revisions", "expected_nodes", "expected_revisions", "broken_count", "orphan_revisions"):
            self.assertIsNone(payload[key])
        self.assertIsNone(payload["store_wide"]["unreadable_revisions"])
        self.assertIsNone(payload["manifest_valid"])
        self.assertEqual(payload["root"], str(self.root))

    def test_unenumerable_untracked_dir_is_not_zero(self):
        self.init()
        hidden = self.root / "nodes" / "untracked"
        hidden.mkdir(parents=True)
        (hidden / "rev_000001.md").write_text("orphan", encoding="utf-8")
        os.chmod(hidden, 0o000)
        try:
            payload = self.status()
        finally:
            os.chmod(hidden, 0o755)
        if os.name == "nt":
            self.skipTest("directory permissions are not enforced here")
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertIsNone(payload["orphan_revisions"])

    def test_unreadable_body_is_indeterminate_not_corrupt(self):
        self.init()
        self.write()
        body = self.body_paths()[0]
        os.chmod(body, 0o000)
        try:
            payload = self.status()
        finally:
            os.chmod(body, 0o644)
        if os.name == "nt":
            self.skipTest("file permissions are not enforced here")
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertIn("scan_error", payload["integrity_detail"])

    def test_mid_iteration_enoent_is_a_failed_scan(self):
        from unittest.mock import patch
        import sys
        sys.path.insert(0, str(ROOT))
        from shadow_runtime import surface

        class FakeEntry(object):
            name = "one"
            path = "/unused/one"

            def is_dir(self, follow_symlinks=False):
                return False

        def interrupted(_path):
            def generator():
                yield FakeEntry()
                raise FileNotFoundError("vanished during enumeration")
            return generator()

        with patch("os.scandir", interrupted):
            entries, error = surface._scan_nodes("/unused")
        self.assertIsNone(entries)
        self.assertEqual(error, "FileNotFoundError")

    def test_dangling_nodes_link_is_indeterminate(self):
        self.init()
        nodes = self.root / "nodes"
        if nodes.exists():
            nodes.rmdir()
        try:
            nodes.symlink_to(self.root / "nowhere")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available here")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertIsNone(payload["orphan_revisions"])

    def test_dangling_manifest_link_is_indeterminate(self):
        self.init()
        manifest = self.root / "manifest.json"
        try:
            manifest.symlink_to(self.root / "nowhere.json")
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are not available here")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "manifest_broken_link")

    def test_meta_digest_tamper_is_corrupt(self):
        self.init()
        self.write()
        meta = sorted((self.root / "nodes").rglob("rev_*.meta.json"))[0]
        record = json.loads(meta.read_text(encoding="utf-8"))
        record["created_at"] = (record.get("created_at") or 1) + 1
        meta.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "corrupt")
        self.assertEqual(payload["broken_count"], 1)

    def test_missing_index_is_indeterminate_until_refreshed(self):
        self.init()
        self.write()
        index = self.root / "index" / "inverted.json"
        saved = index.read_text(encoding="utf-8")
        index.unlink()
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "index_unavailable")
        index.write_text(saved, encoding="utf-8")
        refreshed = run("scripts/lingshu_cli.py", "refresh-index", "--root", str(self.root))
        self.assertEqual(refreshed.returncode, 0)
        self.assertEqual(self.status()["integrity_state"], "healthy")

    def test_other_tenant_nodes_are_not_my_orphans(self):
        self.init()
        self.write()
        self.assertEqual(self.status()["orphan_revisions"], 0)
        beta = run("scripts/lingshu_cli.py", "write", "--root", str(self.root), "--content", "beta body",
                   "--token", "b1", "--as-principal", "bob", "--clearance", "3", "--tenant", "beta")
        self.assertEqual(beta.returncode, 0)
        payload = self.status()
        self.assertEqual(payload["node_revisions"], 1)
        self.assertEqual(payload["orphan_revisions"], 0)

    def test_status_on_missing_root_creates_nothing(self):
        ghost = self.root / "ghost"
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", str(ghost), "--principal", "alice", "--clearance", "3"],
                              cwd=ROOT, input=(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                           "params": {"name": "memory_status",
                                                                      "arguments": {}}}) + chr(10)).encode(),
                              capture_output=True, env=ENV)
        reply = json.loads(proc.stdout.decode().splitlines()[0])
        payload = json.loads(reply["result"]["content"][0]["text"])
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "no_store_marker")
        self.assertFalse(ghost.exists())
        self.assertIsNone(payload["node_revisions"])

    def test_symlinked_marker_reports_no_counts(self):
        self.init()
        self.write()
        marker = self.root / "store.json"
        original = marker.read_text(encoding="utf-8")
        marker.unlink()
        try:
            marker.symlink_to(self.root / "elsewhere.json")
        except (OSError, NotImplementedError):
            marker.write_text(original, encoding="utf-8")
            self.skipTest("symlinks are not available here")
        try:
            payload = self.status()
        finally:
            marker.unlink()
            marker.write_text(original, encoding="utf-8")
        self.assertEqual((payload["integrity_state"], payload["integrity_detail"]),
                         ("indeterminate", "marker_is_symlink"))
        self.assertIsNone(payload["node_revisions"])

    def test_index_content_tamper_is_detected(self):
        self.init()
        self.write()
        index = self.root / "index" / "inverted.json"
        original = json.loads(index.read_text(encoding="utf-8"))
        original["inverted"] = {}          # content changed, seal left as-is
        index.write_text(json.dumps(original, sort_keys=True), encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["index_state"], "invalid")

    def test_meta_field_set_tamper_is_corrupt(self):
        import sys
        sys.path.insert(0, str(ROOT))
        from shadow_runtime.store import _sha_obj
        self.init()
        self.write()
        meta = sorted((self.root / "nodes").rglob("rev_*.meta.json"))[0]
        record = json.loads(meta.read_text(encoding="utf-8"))
        record.pop("source_edges", None)
        body = {k: v for k, v in record.items() if k != "meta_sha"}
        record["meta_sha"] = _sha_obj(body)
        meta.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["integrity_state"], "corrupt")
        self.assertEqual(payload["broken_count"], 1)

    def test_empty_existing_dir_is_not_touched(self):
        empty = self.root / "empty"
        empty.mkdir()
        payload = self.status_for(empty)
        self.assertEqual(payload["integrity_state"], "indeterminate")
        self.assertEqual(payload["integrity_detail"], "no_store_marker")
        self.assertIsNone(payload["node_revisions"])
        self.assertFalse((empty / "locks").exists())

    def status_for(self, root):
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "memory_status", "arguments": {}}})
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_mcp.py",
                               "--root", str(root), "--principal", "alice", "--clearance", "3"],
                              cwd=ROOT, input=(payload + chr(10)).encode(), capture_output=True, env=ENV)
        reply = json.loads(proc.stdout.decode().splitlines()[0])
        return json.loads(reply["result"]["content"][0]["text"])

    def test_orphan_counts_once_and_unattributed_separately(self):
        self.init()
        self.write()
        nodes = self.root / "nodes"
        donor = sorted(nodes.iterdir())[0]
        import shutil
        clone = nodes / "cloned-node"
        shutil.copytree(donor, clone)
        payload = self.status()
        self.assertEqual(payload["orphan_revisions"], 1)
        orphan_body = nodes / "bodiless"
        orphan_body.mkdir()
        (orphan_body / "rev_000001.md").write_text("unowned", encoding="utf-8")
        payload = self.status()
        self.assertEqual(payload["orphan_revisions"], 1)
        self.assertEqual(payload["store_wide"]["orphan_unattributed"], 1)
