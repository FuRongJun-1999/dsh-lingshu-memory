"""Error and degradation branches of the durability layer.

The evaluator measured durability.py at 69% coverage with the uncovered lines
concentrated in failure paths, so these cases are exercised directly instead of
being inferred from the happy path.
"""
import os
import pathlib
import tempfile
import threading
import time
import unittest
from unittest import mock

from shadow_runtime import durability as dur


class DurabilityErrorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_fsync_dir_rejects_non_directory(self):
        target = self.root / "plain.txt"
        target.write_text("x", encoding="utf-8")
        with self.assertRaises(OSError) as caught:
            dur.fsync_dir(target)
        self.assertIn("not a directory", str(caught.exception))

    def test_lock_times_out_across_threads(self):
        lock = self.root / "locks" / "write.lock"
        held = threading.Event()
        release = threading.Event()

        def hold():
            with dur.ExclusiveFileLock(lock, timeout_s=5.0):
                held.set()
                release.wait(5.0)

        worker = threading.Thread(target=hold, daemon=True)
        worker.start()
        self.assertTrue(held.wait(5.0))
        try:
            with self.assertRaises(dur.LockBusyError) as caught:
                with dur.ExclusiveFileLock(lock, timeout_s=0.2):
                    pass
            self.assertEqual(str(caught.exception), "LOCK_BUSY")
        finally:
            release.set()
            worker.join(5.0)

    def test_lock_reports_unavailable_when_path_is_a_directory(self):
        lock_dir = self.root / "locks" / "write.lock"
        lock_dir.mkdir(parents=True)
        with self.assertRaises(dur.LockBusyError) as caught:
            with dur.ExclusiveFileLock(lock_dir, timeout_s=1.0):
                pass
        self.assertEqual(str(caught.exception), "LOCK_UNAVAILABLE")

    def test_atomic_write_skips_fsync_when_not_durable(self):
        target = self.root / "body.md"
        with mock.patch("shadow_runtime.durability.os.fsync") as fsync, \
                mock.patch("shadow_runtime.durability.fsync_dir") as dir_sync:
            dur.atomic_write_text(target, "hello", durable=False)
        self.assertEqual(fsync.call_count, 0)
        self.assertEqual(dir_sync.call_count, 0)
        self.assertEqual(target.read_text(encoding="utf-8"), "hello")

    def test_atomic_write_propagates_directory_sync_failure(self):
        target = self.root / "body.md"

        def broken(_path):
            raise OSError("DIR_SYNC_FAILED")

        with mock.patch("shadow_runtime.durability.fsync_dir", broken):
            with self.assertRaises(OSError) as caught:
                dur.atomic_write_text(target, "hello", durable=True)
        self.assertIn("DIR_SYNC_FAILED", str(caught.exception))

    def test_append_line_propagates_directory_sync_failure(self):
        target = self.root / "audit" / "audit.jsonl"

        def broken(_path):
            raise OSError("DIR_SYNC_FAILED")

        with mock.patch("shadow_runtime.durability.fsync_dir", broken):
            with self.assertRaises(OSError) as caught:
                dur.append_line_durable(target, "row-1\n", durable=True)
        self.assertIn("DIR_SYNC_FAILED", str(caught.exception))

    def test_probe_reports_non_fixed_volume_honestly(self):
        result = dur.probe_platform_durability(self.root, drive_check_fn=lambda _p: (False, "non_fixed_drive:5"))
        self.assertFalse(result["supported"])
        self.assertEqual(result["reason"], "non_fixed_drive:5")

    def test_probe_reports_error_instead_of_claiming_support(self):
        def broken(_path):
            raise OSError("NOPE")

        result = dur.probe_platform_durability(self.root, dir_sync_fn=broken)
        self.assertFalse(result["supported"])
        self.assertTrue(result["reason"].startswith("probe_error:"))

    def test_probe_reports_support_on_a_working_volume(self):
        result = dur.probe_platform_durability(self.root)
        self.assertTrue(result["supported"], result)
        self.assertEqual(result["probe_version"], 1)
        self.assertTrue(result["volume_id"])
        self.assertNotIn("reason", result)


if __name__ == "__main__":
    unittest.main()
