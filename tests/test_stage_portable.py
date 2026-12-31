"""npm 候选缺 Windows 程序包时不得静默产出。"""
import importlib.util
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
            self.assertEqual(
                stage.portable(wheel, "1.1.1", {"files": []}, {}, allow_missing=True),
                "null")


if __name__ == "__main__":
    unittest.main()
