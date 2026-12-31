"""Use real Git indexes with synthetic local files, never a user's data."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from scripts import public_guard, workspace_index


class CandidateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "checkout"
        self.root.mkdir()
        self.git("init", "--quiet")
        for name in workspace_index.DIR_ROLES:
            (self.root / name).mkdir()
        for name in workspace_index.ROOT_FILES:
            (self.root / name).touch()
        (self.root / ".gitignore").write_bytes((public_guard.ROOT / ".gitignore").read_bytes())
        self.git("add", ".")
        for module in (workspace_index, public_guard):
            self.enterContext(patch.object(module, "ROOT", self.root))

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, check=True, capture_output=True
        ).stdout

    def put(self, name, data=b"synthetic\n"):
        path = self.root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return path

    def guard(self, failed):
        with redirect_stdout(io.StringIO()) as log:
            result = public_guard.main()
        self.assertEqual(bool(result), failed, log.getvalue())
        return log.getvalue()

    def test_ignored_runtime_state_is_not_opened_or_reported(self):
        before = workspace_index.rendered()
        known = public_guard.public_files()
        for name in ("state/_tape/run/objects/aa", ".zcode/cache", ".env.local",
                     "docs/state/instance.md", "artifacts/trace", ".private/context"):
            self.put(name, b"\xff")
        self.assertEqual(public_guard.public_files(), known)
        self.assertEqual(workspace_index.rendered(), before)
        self.guard(False)

    def test_only_reviewed_recovery_path_is_text_and_scanned(self):
        """功能名：限定可公开的 Windows 恢复模板。适用条件：临时 Git 工作树。
        子功能：核对模板正文仍查隐私，其他同名脚本和同后缀文件拒绝。不适用条件：不执行脚本。
        """
        template = "scripts/restore_windows.ps1"
        self.put(template)
        self.guard(False)
        self.put(template, b"synthetic: C:" + b"/" + b"Users/example/not-real")
        self.put("docs/restore_windows.ps1")
        self.put("scripts/other.ps1")
        log = self.guard(True)
        self.assertIn(template + " privacy:private_drive", log)
        self.assertIn("docs/restore_windows.ps1 unapproved_file_type", log)
        self.assertIn("scripts/other.ps1 unapproved_file_type", log)

    def test_forced_add_is_not_hidden_by_ignore_rules(self):
        self.put("state/cache/extensionless")
        self.git("add", "-f", "--", "state/cache/extensionless")
        self.guard(True)
        with self.assertRaisesRegex(ValueError, "unregistered or missing roots"):
            workspace_index.rendered()

    def test_general_gitignore_does_not_hide_tracked_files(self):
        self.put("docs/保留 原文.bin")
        self.git("add", "-f", "--", "docs/保留 原文.bin")
        with (self.root / ".gitignore").open("a", encoding="utf-8") as stream:
            stream.write("\n*.bin\n")
        self.put("docs/ignored.bin")
        self.put("docs/new file.withoutapproval")
        log = self.guard(True)
        self.assertIn("docs/保留 原文.bin unapproved_file_type", log)
        self.assertIn("docs/new file.withoutapproval unapproved_file_type", log)
        self.assertNotIn("ignored.bin", log)

    def test_ignored_body_cannot_satisfy_a_public_link(self):
        self.put("docs/state/private.md")
        self.put("docs/page.md", b"[note](<state/private.md>)\n")
        self.assertIn("broken_local_link", self.guard(True))

    def test_new_business_roots_still_need_registration(self):
        self.put("new module/notes.md")
        with self.assertRaisesRegex(ValueError, "new module"):
            workspace_index.rendered()

    def test_index_failure_is_not_a_pass_or_a_private_scan(self):
        self.put("state/_tape/internal", b"\xff")
        (self.root / ".git/index").write_bytes(b"not a Git index")
        log = self.guard(True)
        self.assertNotIn("_tape", log)
        self.assertIn("candidate_inventory", log)

    def test_gitfile_and_working_copy_use_the_same_rules(self):
        self.put("state/_tape/run/untracked")
        self.put("docs/source.md")
        self.git("add", "docs/source.md")
        before = public_guard.public_files()
        self.git("init", "-q", "--separate-git-dir", str(self.root.with_name(self.root.name + "_git")))
        self.assertTrue((self.root / ".git").is_file())
        self.assertEqual(public_guard.public_files(), before)
        self.guard(False)
        # The index points to an innocuous note, but the working document changed.
        self.put("docs/source.md", b"first line\x00second line")
        self.assertIn("control_character", self.guard(True))

    def test_missing_tracked_source_cannot_vanish_from_the_scan(self):
        (self.root / "README.md").unlink()
        self.assertIn("candidate_inventory", self.guard(True))

    def test_force_added_text_in_local_only_directories_is_refused(self):
        for rel in ("state/_tape/entry.md", ".private/note.md", ".zcode/activity.txt", ".env.notes.txt",
                    "work/originals/diary/ab/private.md", "managed.sqlite3", "journal.json"):
            with self.subTest(rel=rel):
                self.put(rel, b"\xff")
                self.git("add", "-f", "--", rel)
                self.assertIn("private_candidate", self.guard(True))
                self.git("rm", "-q", "--cached", "--", rel)

    def test_archive_without_git_scans_every_candidate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch.object(public_guard, "ROOT", root):
                (root / "safe.txt").write_text("example\n", encoding="utf-8")
                self.guard(False)
                (root / "state").mkdir()
                (root / "state/opaque").touch()
                self.guard(True)
