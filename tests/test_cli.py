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

        status = invoke("status", "--root", self.root)
        self.assertEqual(status.returncode, 0, status.stderr)
        payload = json.loads(status.stdout)
        self.assertEqual(payload["node_revisions"], 1)
        self.assertTrue(payload["manifest"])
        self.assertGreaterEqual(payload["audit_rows"], 1)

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


if __name__ == "__main__":
    unittest.main()
