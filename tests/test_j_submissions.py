"""异常后的申请唯一性与明确另存。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lingshu.adapters.instance import open_instance
from lingshu.adapters.submissions import operation
from lingshu.kernel import Rejected
from lingshu.persona import Persona
from lingshu.plugins import portrait_changes


class Interrupted(TestCase):
    def test_after_both_commits(self):
        """功能名：无号跨重启核对。适用条件：原件或申请已入库，整理发生异常。
        子功能：核对替代记录、独立重复和冲突。不适用条件：不从正文推断不同聊天的来源。
        """
        for mode in ("full", "ask"):
            with self.subTest(mode=mode), TemporaryDirectory() as root:
                instance = Persona(open_instance(Path(root), create=True))
                if mode == "full":
                    instance.switch(mode, 0)
                chat = instance.agent("identity", {"task": "印刷"})["conversation"]
                data = dict(conversation=chat, title="交稿", content="同事江帆接收。")
                with patch.object(portrait_changes, "direct_preview", side_effect=ArithmeticError()):
                    first = instance.agent("remember", data)
                reopened = Persona(open_instance(Path(root)))
                got = reopened.agent("remember", data)
                self.assertEqual(first["id"], got["id"])
                self.assertTrue(got["reconciled"])
                self.assertEqual((len(reopened.store.read().commits), len(reopened.dashboard()["pending"])),
                                 (1, 0) if mode == "full" else (0, 1))
                other = reopened.agent("remember", dict(data, request_id="next"))
                self.assertNotEqual(other["id"], got["id"])

    def test_metadata_and_interruption(self):
        """功能名：核对宿主的原操作编号。适用条件：原件已写，生成回执中断。
        子功能：重连核对，不同元数据隔离，不靠 RPC 流水号合并。不适用条件：不把调用号当权限。
        """
        with TemporaryDirectory() as root:
            instance = Persona(open_instance(Path(root), create=True))
            chat = instance.agent("identity", {"task": "印刷"})["conversation"]
            data = dict(conversation=chat, title="收件", content="已收")
            instance.switch("full", 0)
            call = operation({"callId": "abc"})
            self.assertNotEqual(operation(None), operation(None))
            self.assertNotEqual(operation({"itemId": "abc"}), call)
            with patch.object(instance, "_receipt", side_effect=AttributeError()):
                first = instance.agent("remember", data, operation=call)
            self.assertEqual(first["status"], "saved")
            with self.assertRaisesRegex(Rejected, "request_conflict"):
                instance.agent("remember", dict(data, content="未收"), operation=call)
            got = instance.agent("remember", data, operation=operation({"callId": "abc"}))
            self.assertEqual(first["id"], got["id"])
            self.assertEqual(len(instance.store.read().commits), 1)
