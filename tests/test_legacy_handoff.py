"""只读交接试验。固定账本版本，独立核对每一笔后续提交。"""

from contextlib import redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from io import StringIO
from unittest.mock import patch

from lingshu.adapters import import_receipt as receipts
from lingshu.adapters.journal import local_store
from lingshu.import_run import handoff, rollback, status, transfer
from lingshu.kernel import Change, Note, Rejected
from lingshu.kernel.ledger import loads
from lingshu.legacy_import import main, prepare
from test_legacy_import import SourceCopy


class HandoffChecks(SourceCopy):
    def setUp(self):
        """功能名：建立首批。适用条件：临时账户和已核原件。
        子功能：记录初始写入和回执。不适用条件：真实持有人迁入。
        """
        super().setUp()
        b = self.batch(3)
        self.params = self.home, b.scope, b.ticket
        self.initial = transfer(b, "apply", b.ticket)["head"]
        self.store = local_store(self.folder)
        self.now = datetime.now(timezone.utc)

    def _later(self, value, *, token="ticket-private"):
        """功能名：追加正式格式的独立写入。适用条件：测试账本。
        子功能：取得受查版本，设置不可出现在摘要中的标记。不适用条件：委托真实工具。
        """
        note = Note(
            value,
            "library",
            "claim",
            "独立新件",
            "交接原文",
            "测试",
            self.now,
            "local-source",
        )
        return self.store.write(
            (Change("add", note=note),),
            expected=self.store.read().head,
            token=token,
            known=self.now,
        )

    def test_post_batch_dry_run(self):
        """功能名：阻止沿用旧预演。适用条件：首批后另有提交。
        子功能：重放、令牌冲突、预演和回退均不丢失新提交。不适用条件：自动合并。
        """
        receipt = self._later("new-private")
        before = (self.folder / "journal.json").read_bytes()
        self.assertTrue(self._later("new-private").duplicate)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self._later("different")
        b, plan = prepare(*self.args)
        self.assertIsNone(b)
        self.assertEqual(plan["status"], "DEFER")
        self.assertEqual(plan["issues"], {"later_writes": 1})
        self.assertNotIn("ticket", plan)
        with self.assertRaisesRegex(Rejected, "later_writes"):
            rollback(*self.params)
        self.assertEqual(status(*self.params)["head"], receipt.digest)
        self.assertEqual((self.folder / "journal.json").read_bytes(), before)

    def test_follow_receipts(self):
        """功能名：按序复核后续提交。适用条件：同一版本分两页。
        子功能：独立写回执比对，核对连续性、版本和各动作次数。不适用条件：恢复正文。
        """
        one = self._later("a")
        two = self._later("b", token="two")
        three = self.store.write(
            (Change("archive", target="a"), Change("withdraw", target="b")),
            expected=two.digest,
            token="three",
            known=self.now,
        )
        a = handoff(*self.params, three.digest, limit=2)
        b = handoff(*self.params, three.digest, start=a["next_start"], limit=2)
        self.assertEqual(a["base"], self.initial)
        self.assertEqual(a["next_start"], 3)
        self.assertEqual(b["later_commits"], 3)
        self.assertIsNone(b["next_start"])
        expected = []
        previous = self.initial
        for r, counts in (
            (one, dict(add=1)),
            (two, dict(add=1)),
            (three, dict(archive=1, withdraw=1)),
        ):
            expected.append(
                dict(
                    revision=r.revision,
                    head=r.digest,
                    previous=previous,
                    actions=counts,
                )
            )
            previous = r.digest
        self.assertEqual(a["entries"] + b["entries"], expected)
        self.assertEqual(a["later_actions"], dict(add=2, archive=1, withdraw=1))

    def test_stale_or_missing(self):
        """功能名：限制交接版本。适用条件：请求空清单、越页或两页之间发生写入。
        子功能：拒绝错误令牌、无效页宽、旧末端和不存在的页。不适用条件：锁定未来写入。
        """
        with self.assertRaises(Rejected):
            handoff(*self.params, self.initial)
        one = self._later("a")
        for opts in (
            dict(start=0),
            dict(start=True),
            dict(start=2),
            dict(limit=0),
            dict(limit=129),
            dict(limit=False),
        ):
            with self.assertRaises(Rejected):
                handoff(*self.params, one.digest, **opts)
        for value in ("invalid", self.initial, None):
            with self.assertRaises(Rejected):
                handoff(*self.params, value)
        with self.assertRaises(Rejected):
            handoff(self.home, self.params[1], "f" * 64, one.digest)
        two = self._later("b", token="two")
        page = handoff(*self.params, two.digest, limit=1)
        self._later("c", token="three")
        with self.assertRaises(Rejected):
            handoff(*self.params, two.digest, start=page["next_start"])

    def test_undo_is_not_later_work(self):
        """功能名：单列撤回后新写入。适用条件：完整迁入撤回后仍有后续提交。
        子功能：复核交接起点和实际版本号。不适用条件：把无关动作充当撤回。
        """
        undone = rollback(*self.params)
        self.now = datetime.now(timezone.utc)
        other = self._later("private-name")
        page = handoff(*self.params, other.digest)
        self.assertTrue(page["undo_recorded"])
        self.assertEqual(page["base"], undone["head"])
        self.assertEqual(page["later_commits"], 1)
        self.assertEqual(page["entries"][0]["revision"], 3)
        self.assertEqual(page["entries"][0]["previous"], undone["head"])
        self.assertEqual(page["later_actions"], dict(add=1))

    def test_undo_interrupted(self):
        """功能名：识别撤回回执未结案。适用条件：撤回已落盘。
        子功能：再次预演不得提示可导入，撤回重试仍能完成。不适用条件：补造旧时间。
        """
        with (
            patch.object(receipts, "save", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            rollback(*self.params)
        b, plan = prepare(*self.args)
        self.assertIsNone(b)
        self.assertEqual(plan["issues"], {"pending_rollback_receipt": 1})
        self.assertEqual(rollback(*self.params)["written"], 0)

    def test_stale_receipt(self):
        """功能名：验证首批摘要。适用条件：回执和账本不一致。
        子功能：预演和交接均拒绝。不适用条件：防范全库被整体换写。
        """
        receipt = self._later("private-name")
        orig = receipts.read(self.home, self.params[1])
        receipts.save(self.home, replace(orig, head=receipt.digest))
        with self.assertRaises(Rejected):
            prepare(*self.args)
        with self.assertRaises(Rejected):
            handoff(*self.params, receipt.digest)

    def test_local_command(self):
        """功能名：核对离线交接输出。适用条件：来源已离线。
        子功能：不重新读取旧库，正常和阻断回复都不带内容与令牌。不适用条件：授予读取原件权限。
        """
        other = self._later("private-name")
        home, scope, ticket = self.params
        command = [
            "handoff",
            "--home",
            str(home),
            "--scope",
            scope,
            "--ticket",
            ticket,
            "--head",
        ]
        for value, code in ((other.digest, 0), (self.initial, 1)):
            with (
                redirect_stdout(StringIO()) as out,
                patch("lingshu.legacy_import.prepare", side_effect=AssertionError),
            ):
                self.assertEqual(main([*command, value]), code)
            raw = out.getvalue()
            for item in (
                "云雀",
                "交接原文",
                "ticket-private",
                "private-name",
                ticket,
                "local-source",
                scope,
            ):
                self.assertNotIn(item, raw)
            data = loads(raw)
            self.assertEqual(data["written"], 0)
            self.assertEqual(data["activation"], "BLOCK")
            if code:
                self.assertNotIn("entries", data)
            else:
                self.assertEqual(data["status"], "HANDOFF")
                self.assertEqual(data["entries"][0]["head"], other.digest)
