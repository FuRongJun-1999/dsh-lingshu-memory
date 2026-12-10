"""End-to-end test for the command-line entry point on a fresh directory."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def invoke(*args):
    return subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", *args],
                          cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          env=dict(os.environ, PYTHONUTF8="1"), shell=False, timeout=30)


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = self.temp.name

    def tearDown(self):
        self.temp.cleanup()

    def test_init_write_read_status_round_trip(self):
        init = invoke("init", "--root", self.root)
        self.assertEqual(init.returncode, 0, init.stderr)
        self.assertEqual(json.loads(init.stdout)["state"], "initialised")

        write = invoke("write", "--root", self.root, "--content", "night shift banana reminder",
                       "--token", "tok-1", "--at", "2026-12-07T10:00:00Z")
        self.assertEqual(write.returncode, 0, write.stderr)
        self.assertEqual(json.loads(write.stdout)["commit_status"], "committed")

        read = invoke("read", "--root", self.root, "--query", "banana", "--at", "2026-12-07T12:00:00Z")
        self.assertEqual(read.returncode, 0, read.stderr)
        payload = json.loads(read.stdout)
        self.assertEqual(payload["records"], 1)
        self.assertIn("banana", payload["hits"][0]["body"])
        self.assertEqual(payload["hits"][0]["locator"]["id"], "node-1")

        self.assertEqual(payload["hits"][0]["locator"]["revision"], 1)

        status = invoke("status", "--root", self.root)
        self.assertEqual(status.returncode, 0, status.stderr)
        payload = json.loads(status.stdout)
        self.assertEqual(payload["node_revisions"], 1)
        self.assertEqual(payload["counts_scope"], "this-tenant")
        self.assertTrue(payload["marker"])
        self.assertTrue(payload["manifest_valid"])
        self.assertTrue(payload["store_wide"]["manifest"])
        self.assertEqual(payload["status_schema"], 5)

    def test_query_without_match_returns_no_records(self):
        invoke("init", "--root", self.root)
        invoke("write", "--root", self.root, "--content", "night shift banana reminder",
               "--token", "tok-1", "--at", "2026-12-07T10:00:00Z")
        read = invoke("read", "--root", self.root, "--query", "zebra", "--at", "2026-12-07T12:00:00Z")
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(read.stdout)["records"], 0)

    def test_write_without_token_is_rejected_by_the_parser(self):
        init = invoke("init", "--root", self.root)
        self.assertEqual(init.returncode, 0, init.stderr)
        missing = invoke("write", "--root", self.root, "--content", "no token")
        self.assertNotEqual(missing.returncode, 0)


    def test_business_rejection_is_not_reported_as_success(self):
        init = invoke("init", "--root", self.root)
        self.assertEqual(init.returncode, 0, init.stderr)
        # A writer outside its own reader ceiling is a malformed call, not a denial:
        # it must say so instead of pointing the caller at authentication.
        rejected = invoke("write", "--root", self.root, "--content", "alice only",
                          "--token", "tok-1", "--readers", "bob", "--at", "2026-12-07T10:00:00Z")
        self.assertEqual(rejected.returncode, 1)
        payload = json.loads(rejected.stdout)
        self.assertEqual(payload["outcome"], "error")
        self.assertEqual(payload["error_code"], "INVALID_ARGUMENT")
        self.assertIn("reader_ceiling", payload.get("detail", ""))
        status = invoke("status", "--root", self.root)
        self.assertEqual(json.loads(status.stdout)["node_revisions"], 0)

    def test_integrity_failure_is_reported_as_structured_error(self):
        invoke("init", "--root", self.root)
        invoke("write", "--root", self.root, "--content", "night shift banana",
               "--token", "tok-1", "--at", "2026-12-07T10:00:00Z")
        bodies = sorted(Path(self.root, "nodes").glob("*/rev_*.md"))
        self.assertEqual(len(bodies), 1)
        bodies[0].write_bytes(bodies[0].read_bytes() + b"tampered")
        read = invoke("read", "--root", self.root, "--query", "banana", "--at", "2026-12-07T12:00:00Z")
        self.assertEqual(read.returncode, 1, read.stdout)
        payload = json.loads(read.stdout)
        self.assertEqual(payload["outcome"], "error")
        self.assertEqual(payload["error_code"], "INTEGRITY_FAILURE")
        self.assertNotIn("Traceback", read.stderr)

    def test_get_returns_the_full_body_and_preview_cut_is_declared(self):
        invoke("init", "--root", self.root)
        body = "长" * 900
        invoke("write", "--root", self.root, "--content", body, "--token", "tok-get",
               "--at", "2026-12-07T10:00:00Z")
        read = invoke("read", "--root", self.root, "--query", "长", "--at", "2026-12-07T12:00:00Z")
        hit = json.loads(read.stdout)["hits"][0]
        self.assertEqual(hit["limit"], 120)
        self.assertTrue(hit["truncated"])
        self.assertEqual(hit["body_length"], 900)
        got = invoke("get", "--root", self.root, "--node-id", hit["locator"]["id"],
                     "--at", "2026-12-07T12:00:00Z")
        self.assertEqual(got.returncode, 0, got.stderr)
        payload = json.loads(got.stdout)
        self.assertTrue(payload["found"])
        self.assertEqual(payload["body"], body)

    def test_init_reports_a_tenant_change(self):
        invoke("init", "--root", self.root, "--tenant", "alpha")
        again = invoke("init", "--root", self.root, "--tenant", "beta")
        self.assertEqual(again.returncode, 0, again.stderr)
        payload = json.loads(again.stdout)
        self.assertEqual(payload["state"], "tenant-changed")
        self.assertEqual(payload["previous_tenant"], "alpha")
        marker = json.loads(Path(self.root, "store.json").read_text(encoding="utf-8"))
        self.assertEqual(marker["tenant"], "beta")


if __name__ == "__main__":
    unittest.main()

class CliArgumentErrorTests(unittest.TestCase):
    """A07: an argument error still prints the one-line JSON the CLI promises."""

    def test_unknown_command_prints_json(self):
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "frobnicate"],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        self.assertEqual(proc.returncode, 2)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["error_code"], "INVALID_ARGUMENT")
        self.assertEqual(payload["outcome"], "error")

    def test_missing_required_option_prints_json(self):
        proc = subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", "write", "--token", "t"],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONUTF8="1"), timeout=60)
        self.assertEqual(proc.returncode, 2)
        payload = json.loads(proc.stdout.strip().splitlines()[-1])
        self.assertEqual(payload["error_code"], "INVALID_ARGUMENT")

class CliHintAndReadersTests(unittest.TestCase):
    """A08/A16: a fixed-caller CLI should not point at an impossible action."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", *args],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONUTF8="1"), timeout=60)

    def test_get_missing_node_keeps_the_contract_next_action_and_adds_a_hint(self):
        temp = tempfile.TemporaryDirectory()
        try:
            init = self.run_cli("init", "--root", temp.name)
            self.assertEqual(init.returncode, 0)
            proc = self.run_cli("get", "--root", temp.name, "--node-id", "node-404")
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["error_code"], "NOT_FOUND_OR_DENIED")
            # next_action is a contract field shared with the MCP adapter, so it stays
            # "authenticate"; the CLI only adds the hint that says how to act as another
            # principal. Rewriting the value made the two entry points disagree.
            self.assertEqual(payload["next_action"], "authenticate")
            self.assertIn("--as-principal", payload["hint"])
        finally:
            temp.cleanup()

    def test_comma_separated_readers_is_an_argument_error(self):
        temp = tempfile.TemporaryDirectory()
        try:
            init = self.run_cli("init", "--root", temp.name)
            self.assertEqual(init.returncode, 0)
            proc = self.run_cli("write", "--root", temp.name, "--content", "x", "--token", "t",
                                "--readers", "alice,bob")
            self.assertEqual(proc.returncode, 2)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["error_code"], "INVALID_ARGUMENT")
            self.assertIn("space-separated", payload["detail"])
        finally:
            temp.cleanup()

class StoreGuardTests(unittest.TestCase):
    """R3: the CLI must refuse a root that is not a store, and leave nothing behind."""

    def run_cli(self, *args):
        return subprocess.run([sys.executable, "-X", "utf8", "-B", "scripts/lingshu_cli.py", *args],
                              cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                              env=dict(os.environ, PYTHONUTF8="1"), timeout=60)

    def test_write_into_missing_root_is_refused(self):
        temp = tempfile.TemporaryDirectory()
        try:
            ghost = Path(temp.name) / "ghost"
            proc = self.run_cli("write", "--root", str(ghost), "--content", "x", "--token", "t")
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["error_code"], "STORE_NOT_INITIALISED")
            self.assertFalse(ghost.exists())
        finally:
            temp.cleanup()

    def test_write_through_symlinked_marker_is_refused(self):
        temp = tempfile.TemporaryDirectory()
        try:
            root = Path(temp.name)
            self.assertEqual(self.run_cli("init", "--root", str(root)).returncode, 0)
            marker = root / "store.json"
            marker.unlink()
            try:
                marker.symlink_to(root / "nowhere.json")
            except (OSError, NotImplementedError):
                self.skipTest("symlinks are not available here")
            proc = self.run_cli("write", "--root", str(root), "--content", "x", "--token", "t")
            self.assertEqual(proc.returncode, 1)
            payload = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(payload["error_code"], "STORE_NOT_INITIALISED")
        finally:
            temp.cleanup()
