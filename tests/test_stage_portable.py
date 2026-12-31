"""npm 候选缺 Windows 程序包时不得静默产出。"""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "stage_dsh_npm", ROOT / "scripts/stage_dsh_npm.py")
stage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stage)


class StagePortable(unittest.TestCase):
    def test_missing_windows_zip_fails(self):
        with TemporaryDirectory() as tmp:
            wheel = Path(tmp) / "lingshu_memory-1.1.1-py3-none-any.whl"
            with self.assertRaises(ValueError):
                stage.portable(wheel, "1.1.1", {"files": []}, {})
            items = {}
            self.assertEqual(
                stage.portable(wheel, "1.1.1", {"files": []}, items, allow_missing=True),
                "null")
            self.assertIs(json.loads(items["package.json"])["private"], True)

    def test_opt_in_cannot_skip_a_present_but_invalid_zip(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "lingshu-1.1.2-windows-x64.zip").write_bytes(b"invalid")
            (root / "SHA256SUMS.txt").write_bytes(b"")
            items = {}
            with self.assertRaisesRegex(ValueError, "windows digest"):
                stage.portable(root / "wheel", "1.1.2", {"files": []}, items, allow_missing=True)
            self.assertFalse(items)


if __name__ == "__main__":
    unittest.main()
