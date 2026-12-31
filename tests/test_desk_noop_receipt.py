"""无业务差异的跟踪保存也应落为已保存回执。"""
import sqlite3
import unittest

from lingshu.adapters.revisions import finish, receipt


class DeskNoopReceipt(unittest.TestCase):
    def test_finish_without_publishing_clears_body_and_writes_receipt(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE decisions (seq INTEGER PRIMARY KEY, action TEXT, ref TEXT, at TEXT)")
        db.execute("CREATE TABLE desk_saves (rid TEXT, body TEXT, failure TEXT)")
        db.execute("INSERT INTO desk_saves VALUES ('desk.x', '{}', NULL)")
        finish(db, "desk.x", True)
        body = db.execute("SELECT body FROM desk_saves WHERE rid='desk.x'").fetchone()[0]
        self.assertIsNone(body)
        self.assertEqual(receipt(db, "desk.x"), {"status": "saved"})

    def test_uncommitted_finish_keeps_body(self):
        db = sqlite3.connect(":memory:")
        db.execute("CREATE TABLE decisions (seq INTEGER PRIMARY KEY, action TEXT, ref TEXT, at TEXT)")
        db.execute("CREATE TABLE desk_saves (rid TEXT, body TEXT, failure TEXT)")
        db.execute("INSERT INTO desk_saves VALUES ('desk.x', '{}', NULL)")
        finish(db, "desk.x", False)
        body = db.execute("SELECT body FROM desk_saves WHERE rid='desk.x'").fetchone()[0]
        self.assertEqual(body, "{}")


if __name__ == "__main__":
    unittest.main()
