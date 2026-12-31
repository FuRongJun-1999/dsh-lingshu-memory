"""归档事项不得绕过不可遗忘标记。"""
import unittest
from types import SimpleNamespace

from lingshu.kernel import Rejected
from lingshu.plugins.work_organize import Organizer


class _Book:
    def __init__(self, protected):
        self.protected = protected

    def get(self, series, item, watch=False):
        return None

    def current(self, series, item):
        if not self.protected:
            return None
        return {"actor": "human", "author": "本机", "values": {
            "edition": "note1",
            "flags": {"locator": {"id": "note1", "revision": 1},
                      "protected": True, "immutable": False}}}


def _organizer(protected):
    org = Organizer.__new__(Organizer)
    org.book = _Book(protected)
    org.d = SimpleNamespace(versions={
        "item1": [SimpleNamespace(note=SimpleNamespace(id="note1"))]})
    return org


class ProtectionArchive(unittest.TestCase):
    def test_protected_member_blocks_archive(self):
        with self.assertRaises(Rejected) as caught:
            _organizer(True).check_not_protected({"item1"})
        self.assertEqual(str(caught.exception), "cannot_forget")

    def test_unprotected_member_passes(self):
        _organizer(False).check_not_protected({"item1", "unknown"})


if __name__ == "__main__":
    unittest.main()
