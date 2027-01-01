"""无业务差异的跟踪保存仍须使用原操作号、原回执和事务结果。"""
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.revisions import Versions, finish, receipt
from lingshu.kernel import Rejected
from lingshu.persona import Directory, Persona


class DeskNoopReceipt(unittest.TestCase):
    def setUp(self):
        """功能名：准备独立库。适用条件：回执验收。
        子功能：创建空白工作台。不适用条件：不访问日常资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))

    def test_reopen_and_retry(self):
        """功能名：核对无差异回执。适用条件：已完成校验且无需写新版本。
        子功能：仅替换业务差异生成，验证真实票据、送达、重开和重复确认。不适用条件：不放宽同名改名校验。
        """
        def confirm_without_edits(directory, action, data, rid):
            directory.book.receipt.update(matter_id="original")

        probe = dict(page="matters", ref="nochange")
        change = dict(operation="create", name="例会")
        local = self.owner.local
        with patch.object(Directory, "matter_change", confirm_without_edits):
            preview = local("organize", dict(change=change))
            body = dict(change=change, review=preview["review"], confirmed=True)
            form = dict(probe, channel="organize", body=body, policy=local("save_status", probe)["policy"])
            ticket = local("save_begin", form)["ticket"]
            call = dict(body, _send=dict(probe, ticket=ticket))
            saved = local("organize", call)
        self.assertEqual(saved["matter_id"], "original")
        with catalog(self.owner.store, write=True) as db:
            db.execute("UPDATE desk_saves SET until_at='2000-01-01'")
            self.assertEqual(db.execute("SELECT count(*) FROM work_revisions").fetchone()[0], 0)
            self.assertIsNone(db.execute("SELECT body FROM desk_saves").fetchone()[0])
        reopened = Persona(open_instance(self.root))
        status = reopened.local("save_status", probe)
        self.assertEqual(status["status"], "saved")
        self.assertEqual(status["result"], saved)
        self.assertEqual(reopened.local("organize", call), saved)
        self.assertEqual(reopened.local("save_begin", form)["result"], saved)
        with self.assertRaisesRegex(Rejected, "request_conflict"):
            reopened.local("organize", dict(call, change=dict(change, name="其他")))

    def test_uncommitted_or_missing_batch_keeps_body(self):
        """功能名：核对未提交回执。适用条件：空批次失败或丢失。
        子功能：保留原表单，不凭再次对账伪造已保存。不适用条件：不重放业务动作。
        """
        probe = dict(page="tasks", ref="unfinished")
        body = dict(token="unfinished", title="未送达", plan={})
        self.owner.local("save_begin", dict(probe, channel="task", body=body,
                         policy=self.owner.local("save_status", probe)["policy"]))
        with catalog(self.owner.store, write=True) as db:
            rid = "desk.unfinished"
            book = Versions()
            book.stage(db, rid, "", "human", datetime.now(UTC), "核对", tracked=True)
            finish(db, rid, False)
            finish(db, rid, True)
            self.assertEqual(receipt(db, rid), {})
            self.assertIsNotNone(db.execute("SELECT body FROM desk_saves").fetchone()[0])


if __name__ == "__main__":
    unittest.main()
