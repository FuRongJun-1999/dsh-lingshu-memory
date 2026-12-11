"""Synthetic entry-point regressions. No paths outside the temporary fixture."""
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from framework.spec import canonical
from scripts import lingshu_mcp as mcp
from shadow_runtime import durability as dur, surface
from test_cli import invoke
from test_shadow_runtime import ctx, write_req


class FileBoundaries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "store"
        self.root.mkdir()
        self.other = self.root.parent / "outside"
        self.other.write_bytes(b"keep")

    def test_init_never_truncates_another_file_via_hard_link(self):
        marker = self.root / "store.json"
        os.link(self.other, marker)
        reply = invoke("init", "--root", str(self.root))
        self.assertEqual(self.other.read_bytes(), b"keep")
        self.assertEqual(reply.returncode, 1)
        self.assertEqual(json.loads(reply.stdout)["error_code"], "INTEGRITY_FAILURE")
        self.assertTrue(marker.samefile(self.other))

    def test_init_rejects_existing_and_dangling_symlinks(self):
        marker = self.root / "store.json"
        try:
            marker.symlink_to(self.other)
        except OSError:
            self.skipTest("symlinks unavailable")
        for present in (True, False):
            if not present:
                self.other.unlink()
            reply = invoke("init", "--root", str(self.root))
            self.assertEqual(reply.returncode, 1)
            self.assertTrue(marker.is_symlink())
            self.assertEqual(self.other.exists(), present)
            if present:
                self.assertEqual(self.other.read_bytes(), b"keep")

    def test_marker_replacement_does_not_follow_late_link(self):
        marker = self.root / "store.json"
        surface.write_marker(self.root, "old")
        replace = os.replace

        def swap(src, dst):
            marker.unlink()
            os.link(self.other, marker)
            replace(src, dst)

        with mock.patch.object(os, "replace", side_effect=swap) as publish:
            surface.refresh_marker(self.root, "new")
        publish.assert_called_once()
        self.assertEqual(self.other.read_bytes(), b"keep")
        self.assertEqual(json.loads(marker.read_text(encoding="utf-8"))["tenant"], "new")

    def test_probe_preserves_preexisting_directory_and_files(self):
        old = self.root / "_durability_probe"
        old.mkdir()
        sentinel = old / "probe.txt"
        sentinel.write_bytes(b"keep")
        result = dur.probe_platform_durability(self.root, dir_sync_fn=lambda _: None)
        self.assertTrue(result["supported"], result)
        self.assertTrue(sentinel.is_file())
        self.assertEqual(sentinel.read_bytes(), b"keep")

    def test_probe_cleanup_on_failed_sync(self):
        sync = mock.Mock(side_effect=[None, None, OSError("fixture")])
        result = dur.probe_platform_durability(self.root, dir_sync_fn=sync)
        self.assertFalse(result["supported"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["locks"])

    def test_audit_link_blocks_first_commit(self):
        store = surface.open_store(self.root)
        self.other.write_bytes(b"")
        os.link(self.other, self.root / "audit/audit.jsonl")
        result = store.execute(write_req("fixture", "orchid"), ctx(), 10)
        self.assertEqual(self.other.read_bytes(), b"")
        self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")
        self.assertFalse(list((self.root / "nodes").glob("*/*.md")))

    def test_link_inserted_before_append_cannot_receive_audit_bytes(self):
        target = self.root / "audit/audit.jsonl"

        def swap(stage, path):
            self.assertEqual(stage, "audit:before_append")
            os.link(self.other, path)

        with self.assertRaises(OSError):
            dur.append_line_durable(target, "fixture\n", durable=False, fault_hook=swap)
        self.assertEqual(self.other.read_bytes(), b"keep")

    def test_linked_lock_file_cannot_be_used(self):
        self.other.write_bytes(b"")
        lock = self.root / "write.lock"
        os.link(self.other, lock)
        with self.assertRaises(dur.LockBusyError):
            with dur.ExclusiveFileLock(lock):
                self.fail("linked lock accepted")
        self.assertEqual(self.other.read_bytes(), b"")
        lock.unlink()
        with dur.ExclusiveFileLock(lock):
            self.assertTrue(lock.is_file())

    def test_opened_file_is_checked_again_before_writing(self):
        target = self.root / "audit.jsonl"
        real_open = os.open

        def late_link(path, flags, mode):
            os.link(self.other, target)
            return real_open(path, flags, mode)

        with mock.patch.object(os, "open", side_effect=late_link):
            with self.assertRaises(OSError):
                dur.append_line_durable(target, "fixture\n", durable=False)
        self.assertEqual(self.other.read_bytes(), b"keep")

    def test_untrusted_intent_cannot_choose_marker_destination(self):
        store = surface.open_store(self.root)
        self.assertEqual(store.execute(write_req("seed", "orchid"), ctx(), 10)["outcome"], "ok")
        sentinel = self.root.parent / "outside.json"
        sentinel.write_bytes(b"keep")
        path = self.root / "intents" / "0123456789abcdef.json"
        for candidate in ("../../../outside", str(sentinel.with_suffix("")), "0123456789abcdef"):
            with self.subTest(relative=candidate.startswith(".")):
                sentinel.write_bytes(b"keep")
                path.write_text(json.dumps(dict(state="prepared", tx_id=candidate)), encoding="utf-8")
                result = store.execute(write_req("blocked", "extra"), ctx(), 11)
                self.assertEqual(sentinel.read_bytes(), b"keep")
                self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")
                self.assertFalse(list((path.parent / "pending").glob("*.json")))
                status = surface.store_status(self.root, "t1")
                self.assertEqual(status["integrity_state"], "indeterminate")
                self.assertEqual(status["pending_transactions"], 1)

    def test_bookmark_cannot_certify_valid_json_with_substituted_content(self):
        store = surface.open_store(self.root)
        self.assertEqual(store.execute(write_req("seed", "orchid"), ctx(), 10)["outcome"], "ok")
        bookmark = self.root / "index/pending_scan.json"
        before = bookmark.read_bytes()
        path = next((self.root / "intents").glob("*.json"))
        data = json.loads(path.read_bytes())
        expected = data.pop("intent_sha")
        data["state"] = "prepared"
        for digest in (expected, hashlib.sha256(canonical(data)).hexdigest()):
            path.write_text(json.dumps(dict(data, intent_sha=digest), indent=3), encoding="utf-8")
            store._refresh_scan_bookmark(path.stem, expected)
            self.assertEqual(bookmark.read_bytes(), before)

    def test_resealed_intent_under_wrong_filename_cannot_be_recovered(self):
        store = surface.open_store(self.root)
        self.assertEqual(store.execute(write_req("seed", "orchid"), ctx(), 10)["outcome"], "ok")
        original = next((self.root / "intents").glob("*.json"))
        data = json.loads(original.read_bytes())
        data.pop("intent_sha")
        data["state"] = "prepared"
        data["intent_sha"] = hashlib.sha256(canonical(data)).hexdigest()
        other = original.with_name("f" * 16 + ".json")
        other.write_text(json.dumps(data), encoding="utf-8")
        for marked in (False, True):
            if marked:
                (other.parent / "pending" / other.name).write_text("{}", encoding="utf-8")
            result = store.execute(write_req("blocked", "extra"), ctx(), 11)
            self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")

    def test_legacy_bookmark_cannot_skip_prepared_intent_validation(self):
        store = surface.open_store(self.root)
        self.assertEqual(store.execute(write_req("seed", "orchid"), ctx(), 10)["outcome"], "ok")
        bad = self.root / "intents/0123456789abcdef.json"
        bad.write_text('{"state":"prepared","tx_id":"unexpected"}', encoding="utf-8")
        old = dict(intent_set=store._intent_set_map(), unreadable=[])
        bookmark = self.root / "index/pending_scan.json"
        bookmark.write_text(json.dumps(old), encoding="utf-8")
        self.assertEqual(surface.store_status(self.root, "t1")["pending_transactions"], 1)
        result = store.execute(write_req("blocked", "extra"), ctx(), 11)
        self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")
        self.assertEqual(json.loads(bookmark.read_bytes()), old)
        bad.unlink()
        self.assertEqual(store.execute(write_req("retry", "extra"), ctx(), 12)["outcome"], "ok")
        self.assertTrue(json.loads(bookmark.read_bytes())["checked_paths"])

    def test_redirected_pending_directory_cannot_delete_external_marker(self):
        store = surface.open_store(self.root)
        self.assertEqual(store.execute(write_req("seed", "orchid"), ctx(), 10)["outcome"], "ok")
        pending = self.root / "intents/pending"
        pending.rmdir()
        try:
            pending.symlink_to(self.root.parent, target_is_directory=True)
        except OSError:
            self.skipTest("symlinks unavailable")
        sentinel = self.root.parent / ("a" * 16 + ".json")
        sentinel.write_bytes(b"keep")
        result = store.execute(write_req("blocked", "extra"), ctx(), 11)
        self.assertTrue(sentinel.is_file())
        self.assertEqual(result["error_code"], "INTEGRITY_FAILURE")


class FrameBoundaries(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        surface.write_marker(self.root, "local")
        self.server = mcp.Server(self.root, "local", "alice", 2, "fixture")
        self.write = dict(jsonrpc="2.0", method="tools/call", id=1, params=dict(
            name="memory_write", arguments=dict(token="fixture", content="orchid")))
        self.ping = dict(jsonrpc="2.0", method="ping", id=2)

    def serve(self, raw):
        stream = io.BytesIO((raw + "\n" + json.dumps(self.ping) + "\n").encode("utf-8"))
        replies = []
        self.assertEqual(mcp._serve(self.server, stream, send=replies.append), 0)
        self.assertEqual(replies.pop(), dict(jsonrpc="2.0", id=2, result={}))
        return replies

    def test_notification_has_no_tool_effect_alone_or_in_batch(self):
        del self.write["id"]
        with mock.patch.object(self.server, "call", wraps=self.server.call) as call:
            self.assertEqual(self.serve(json.dumps(self.write)), [])
            self.assertEqual(self.serve(json.dumps([self.write, self.ping]))[0][0]["id"], 2)
            call.assert_not_called()
        self.assertFalse((self.root / "manifest.json").exists())

    def test_duplicate_keys_rejected_before_any_batch_member_executes(self):
        for duplicate in [r'{"method":"ping","meth\u006fd":"tools/call"}',
                          '{"params":{"arguments":{"sensitivity":2,"sensitivity":0}}}',
                          '{"private-label":1,"private-label":2}']:
            replies = self.serve("[" + json.dumps(self.write) + "," + duplicate + "]")
            self.assertFalse((self.root / "manifest.json").exists())
            self.assertEqual(replies[0]["error"]["code"], -32700)
            self.assertNotIn("private-label", str(replies))
        self.assertFalse(self.serve(json.dumps(self.write))[0]["result"]["isError"])

    def test_batch_limit_checked_before_dispatch(self):
        self.assertEqual(len(self.serve(json.dumps([self.ping] * 16))[0]), 16)
        reply = self.serve(json.dumps([self.write] + [self.ping] * 16))
        self.assertFalse((self.root / "manifest.json").exists())
        self.assertEqual(reply[0]["error"]["code"], -32600)
        self.assertEqual(self.serve(json.dumps([dict(jsonrpc="2.0", method="ping")] * 17)), [])
