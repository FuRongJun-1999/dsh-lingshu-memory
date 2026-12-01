import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import workspace_index


class WorkspaceIndexTests(unittest.TestCase):
    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.temp_root = Path(temp_dir.name)

    def make_checkout(self, name):
        root = self.temp_root / name
        root.mkdir()
        for dirname in workspace_index.DIR_ROLES:
            (root / dirname).mkdir()
        for filename in workspace_index.ROOT_FILES:
            if filename != 'WORKSPACE_INDEX.md':
                (root / filename).touch()
        return root

    def test_linked_worktree_matches_regular_checkout(self):
        checkout = self.make_checkout('checkout')
        worktree = self.make_checkout('worktree')
        gitdir = checkout / '.git' / 'worktrees' / worktree.name
        gitdir.mkdir(parents=True)
        (worktree / '.git').write_text(f'gitdir: {gitdir.as_posix()}\n', encoding='utf-8')

        with patch.object(workspace_index, 'ROOT', checkout):
            expected = workspace_index.rendered()
        with patch.object(workspace_index, 'ROOT', worktree):
            self.assertEqual(workspace_index.rendered(), expected)

    def test_git_extra_is_rejected(self):
        root = self.make_checkout('checkout')
        (root / '.git-extra').touch()

        with patch.object(workspace_index, 'ROOT', root):
            with self.assertRaisesRegex(ValueError, r'unregistered or missing roots: .*\.git-extra'):
                workspace_index.rendered()

    def test_missing_readme_is_rejected(self):
        root = self.make_checkout('checkout')
        (root / 'README.md').unlink()

        with patch.object(workspace_index, 'ROOT', root):
            with self.assertRaisesRegex(ValueError, r'unregistered or missing roots: .*README\.md'):
                workspace_index.rendered()

    def fixture_root(self):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        for name in workspace_index.DIR_ROLES:
            (root / name).mkdir()
        for name in workspace_index.ROOT_FILES:
            if name != "WORKSPACE_INDEX.md":
                (root / name).write_text("fixture\n", encoding="utf-8")
        return temp, root

    def test_git_metadata_file_is_not_a_business_root_file(self):
        temp, root = self.fixture_root()
        self.addCleanup(temp.cleanup)
        (root / ".git").write_text("gitdir: ../main/.git/worktrees/feature\n", encoding="utf-8")
        with patch.object(workspace_index, "ROOT", root):
            self.assertIn("## 目录", workspace_index.rendered())

    def test_git_metadata_directory_is_not_a_business_root_directory(self):
        temp, root = self.fixture_root()
        self.addCleanup(temp.cleanup)
        (root / ".git").mkdir()
        with patch.object(workspace_index, "ROOT", root):
            self.assertIn("## 根文件", workspace_index.rendered())

    def test_unregistered_root_file_is_still_rejected(self):
        temp, root = self.fixture_root()
        self.addCleanup(temp.cleanup)
        (root / "unexpected.txt").write_text("must be registered\n", encoding="utf-8")
        with patch.object(workspace_index, "ROOT", root):
            with self.assertRaisesRegex(ValueError, "unregistered or missing roots"):
                workspace_index.rendered()

if __name__ == "__main__":
    unittest.main()
