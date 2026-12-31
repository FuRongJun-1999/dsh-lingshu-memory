"""归档与撤销恢复都必须尊重原件保护，使用临时单人格库。"""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class ProtectionArchive(unittest.TestCase):
    def setUp(self):
        """功能名：准备带下级事项的资料。适用条件：临时库。
        子功能：在子事项下保存原件。不适用条件：不读取日常连接。
        """
        root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(root, create=True))
        chat = session({"lingshu/thread": "archive"})
        self.owner.switch("full", 0)
        self.parent = self.owner.agent(
            "remember", dict(part="matter", name="版务"), source=chat
        )["matter_id"]
        self.child = self.owner.agent(
            "remember", dict(part="matter", name="印刷", parent=self.parent), source=chat
        )["matter_id"]
        self.target = self.owner.agent(
            "remember", dict(title="封面约定", content="第二版", matter=self.child), source=chat
        )["id"]

    def commit(self, operation, target, **args):
        """功能名：确认一次工作台操作。适用条件：合成资料。
        子功能：预览并核对变更后提交。不适用条件：不确认真实请求。
        """
        change = dict(operation=operation, target=target, **args)
        seen = self.owner.local("organize", dict(change=change))
        return self.owner.local(
            "organize", dict(change=change, review=seen["review"], confirmed=True)
        )

    def test_protected_member_blocks_archive(self):
        """功能名：阻止上级和下级归档。适用条件：先获得还未受保护的预览。
        子功能：加保护后重放旧预览，重试父子归档。不适用条件：不阻止解除保护。
        """
        change = dict(operation="archive", target=self.parent)
        old = self.owner.local("organize", dict(change=change))
        self.commit("protect_local", self.target, field="protected", value=True)
        with self.assertRaisesRegex(Rejected, "cannot_forget|stale_snapshot"):
            self.owner.local("organize", dict(change=change, review=old["review"], confirmed=True))
        for item in (self.child, self.parent):
            with self.assertRaisesRegex(Rejected, "cannot_forget"):
                self.commit("archive", item)
        self.commit("protect_local", self.target, field="protected", value=False)
        self.assertEqual(self.commit("archive", self.parent)["status"], "saved")

    def test_unprotected_member_passes(self):
        """功能名：分开检查两种保护。适用条件：原件仅不可覆盖。
        子功能：归档、恢复后加不可遗忘，撤销恢复应中止。不适用条件：不允许借归档改变原件。
        """
        self.commit("protect_local", self.target, field="immutable", value=True)
        self.commit("archive", self.parent)
        restored = self.commit("restore", self.parent)
        self.commit("protect_local", self.target, field="protected", value=True)
        with self.assertRaisesRegex(Rejected, "cannot_forget"):
            self.commit("undo", restored["arrangement_id"])
        self.commit("protect_local", self.target, field="protected", value=False)
        self.assertEqual(self.commit("undo", restored["arrangement_id"])["status"], "saved")

    def test_unknown_policy_blocks_archive(self):
        """功能名：保护不明时停止归档。适用条件：保护数据无法判定。
        子功能：模拟摘要核对失败并观察拒绝原因。不适用条件：未知不等于原件未受保护。
        """
        with patch("lingshu.plugins.work_organize.protection_flags", return_value=None):
            with self.assertRaisesRegex(Rejected, "protection_unknown"):
                self.commit("archive", self.parent)


if __name__ == "__main__":
    unittest.main()
