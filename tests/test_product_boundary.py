"""正式入口、历史迁入和离线恢复之间的回归。仅使用临时合成资料。"""

from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from zipfile import ZipFile

from scripts.shadow_archive import ROOT, checked_members, snapshot


class ProductBoundary(unittest.TestCase):
    def invoke(self, *args, base=ROOT, ok=True):
        """功能名：隔离执行测试命令。适用条件：受信任的项目或临时快照。
        子功能：断言进程结果，返回标准输出。不适用条件：真实宿主或用户资料。
        """
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", *map(str, args)],
            cwd=base, capture_output=True, encoding="utf8", timeout=60,
        )
        self.assertEqual(result.returncode == 0, ok, result.stderr)
        return result.stdout

    def test_version_and_distinct_command(self):
        meta = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]
        self.assertEqual(meta["scripts"]["lingshu1"], "lingshu.__main__:main")
        self.assertEqual(self.invoke("-m", "lingshu", "--version").strip(),
                         f"{meta['name']} {meta['version']}")

    def test_retired_root_never_creates_a_store(self):
        with TemporaryDirectory() as folder:
            home = Path(folder) / "uncreated"
            for script in ("lingshu_cli", "lingshu_mcp", "codex_config"):
                for args in (["--root", home], ["--workspace", home, f"--root={home}"]):
                    self.invoke(f"scripts/{script}.py", *args, ok=False)
            self.assertFalse(home.exists())
            self.assertFalse((ROOT / "shadow_runtime").exists())

    def test_archive_requires_all_frozen_bytes(self):
        stream = BytesIO()
        with ZipFile(stream, "w") as z:
            z.writestr("scripts/import_shadow.py", b"changed")
        with ZipFile(stream) as z, self.assertRaises(ValueError):
            checked_members(z)

    def test_offline_preview_confirm_retry_and_workspace_read(self):
        with TemporaryDirectory() as folder, snapshot() as archived:
            old, new = (Path(folder) / n for n in ("old", "new"))
            self.invoke("scripts/lingshu_cli.py", "init", "--root", old, base=archived)
            self.invoke("scripts/lingshu_cli.py", "write", "--root", old, "--token", "demo",
                        "--content", "合成档案", "--at", "2026-01-01T00:00:00Z", base=archived)
            self.invoke("-m", "lingshu", "init", "--workspace", new)
            files = {p: sha256(p.read_bytes()).digest() for p in old.rglob("*") if p.is_file()}
            data = new / "journal.json"
            before = data.read_bytes()
            args = ("scripts/import_shadow.py", "--source", old, "--workspace", new)
            preview = json.loads(self.invoke(*args))
            self.assertEqual(preview["status"], "preview")
            self.invoke(*args, "--confirm", "wrong", ok=False)
            self.assertEqual(before, data.read_bytes())
            command = (*args, "--confirm", preview["plan"])
            first = json.loads(self.invoke(*command))
            self.assertEqual(first["status"], "imported")
            written = data.read_bytes()
            again = json.loads(self.invoke(*command))
            self.assertEqual(again["status"], "already_imported")
            self.assertEqual(first["receipt"], again["receipt"])
            self.assertEqual(written, data.read_bytes())
            self.assertEqual(files, {p: sha256(p.read_bytes()).digest() for p in old.rglob("*") if p.is_file()})
            actual = self.invoke("scripts/lingshu_cli.py", "status", "--workspace", new)
            self.assertEqual(json.loads(actual), json.loads(self.invoke("-m", "lingshu", "status", "--workspace", new)))
