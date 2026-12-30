"""本机确认独立副本。覆盖失效、回放、暂停、半批和关联边界。"""

from datetime import UTC, datetime
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.persona_materials import notes
from lingshu.kernel import Change, Rejected
from lingshu.kernel.parts import Engine
from lingshu.persona import Persona
from scripts.persona_directory import add, workspace


class ShareCase(TestCase):
    def setUp(self):
        """功能名：准备两个陌生人格。适用条件：本地临时库。
        子功能：人类登记两个原件，保存源与目标指纹。不适用条件：无真实助手和用户资料。
        """
        _, self.group, self.source = self.enterContext(workspace())
        self.dest = add(self.group, self.source)
        with self.source.lock:
            ids = notes(
                Persona(self.source),
                [("diary", "甲", "第一条"), ("library", "乙", "第二条")],
                "试验",
            )
        self.data = dict(target=self.dest.scope.owner, ids=ids)
        self.head = self.dest.read().head

    def proposal(self):
        """功能名：构造人类待确认动作。适用条件：两条可用原件。
        子功能：保留工作台返回的一次性凭据。不适用条件：不认可替换后的正文。
        """
        result = self.group.request(
            self.source, dict(self.data, action="share_preview")
        )
        self.assertEqual([x["content"] for x in result["items"]], ["第一条", "第二条"])
        return dict(self.data, action="share", stamp=result["stamp"], confirmed=True)

    def test_invalid(self):
        """功能名：拒绝无效选择。适用条件：实际选择前后被换掉。
        子功能：本库、外部编号、重复、无确认、顺序篡改与重放。不适用条件：不模拟其他应用。
        """
        ids = self.data["ids"]
        for change in [
            dict(target=self.source.scope.owner),
            dict(ids=[]),
            dict(ids=[ids[0]] * 2),
            dict(ids=[ids[0], "foreign.id"]),
        ]:
            with self.assertRaises(Rejected):
                self.group.request(
                    self.source, dict(self.data, action="share_preview", **change)
                )
        for change in [dict(confirmed=False), dict(ids=ids[::-1])]:
            action = self.proposal()
            with self.assertRaises(Rejected):
                self.group.request(self.source, dict(action, **change))
            with self.assertRaises(Rejected):
                self.group.request(self.source, action)
        self.assertEqual(self.dest.read().head, self.head)
        action = self.proposal()
        self.assertEqual(self.group.request(self.source, action)["count"], 2)
        with self.assertRaises(Rejected):
            self.group.request(self.source, action)
        batch = self.dest.read().commits[-1]
        self.assertEqual(len(batch.changes), 2)
        self.assertEqual(len({c.note.event for c in batch.changes}), 2)
        self.assertTrue(
            all(not c.note.complete and not c.note.references for c in batch.changes)
        )

    def test_withdrawn_and_paused(self):
        """功能名：确认前重读两端。适用条件：用户看完预览，目标暂停或源件撤回。
        子功能：重开也须重新核对，仍在的其他原件不被单独复制。不适用条件：不是两端自动同步。
        """
        dest = Persona(self.dest)
        action = self.proposal()
        _, enabled, version = dest.settings()
        dest.configure(True, enabled, version)
        with self.assertRaisesRegex(Rejected, "paused"):
            self.group.request(self.source, action)
        dest.configure(False, enabled, version + 1)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.group.request(self.source, action)
        action = self.proposal()
        with self.source.lock:
            Persona(self.source).engine.submit(
                (Change("withdraw", self.data["ids"][-1]),),
                expected=self.source.read().head,
                token="test.withdraw",
                known=datetime.now(UTC),
            )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.group.request(self.source, action)
        self.assertEqual(self.dest.read().head, self.head)

    def test_failure(self):
        """功能名：模拟本机写入失败。适用条件：一批两件已预览。
        子功能：检验写入次数、未残留副本、失败后的旧确认不可重放。不适用条件：不模拟硬件断电。
        """
        action = self.proposal()
        with patch.object(
            Engine, "submit", side_effect=OSError("模拟磁盘拒写")
        ) as submit:
            with self.assertRaises(OSError):
                self.group.request(self.source, action)
            self.assertEqual(submit.call_count, 1)
            self.assertEqual(len(submit.call_args.args[0]), 2)
        self.assertEqual(self.dest.read().head, self.head)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.group.request(self.source, action)
