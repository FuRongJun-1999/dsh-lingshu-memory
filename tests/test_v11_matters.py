"""归属整理及撤销。仅合成数据。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class MatterTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备归属整理及撤销的样本。适用条件：空白临时目录。
        子功能：建立本机合成实例和聊天来源。不适用条件：不读取日常配置与资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})
        self.owner.switch("full", 0)
        self.entry = self.send("remember", title="文稿", content="保留", matter="咨询")
        self.old = self.entry["matter_id"]
        self.new = self.send("remember", part="matter", name="审核")["matter_id"]
        self.move = dict(operation="move", target=self.entry["id"], matter=self.new)

    def send(self, tool, **params):
        """功能名：合成调用。适用条件：当前隔离实例。
        子功能：经过正式权限与来源判断。不适用条件：不模拟模型决策。
        """
        return self.owner.agent(tool, params, source=self.chat)

    def tree(self):
        """功能名：取得持有人目录。适用条件：实例已建立。
        子功能：保留整份回执便于比对。不适用条件：不代替聊天工具的权限检查。
        """
        return self.owner.local("directory", dict(kind="tree"))

    def prepare(self, change):
        """功能名：读取预览。适用条件：已有整理方案。
        子功能：要求先有完整影响清单。不适用条件：不得对空白动作提交。
        """
        seen = self.owner.local("organize", dict(change=change))
        self.assertTrue(seen["impact"])
        return dict(change=change, review=seen["review"], confirmed=True)

    def save(self, change):
        """功能名：按已核对的预览保存。适用条件：仅本次合成案例。
        子功能：返回持有人操作回执。不适用条件：不处理助手申请或真实审批。
        """
        return self.owner.local("organize", self.prepare(change))

    def test_preview(self):
        """功能名：本机预览范围限制。适用条件：归属整理及撤销回归。
        子功能：校验同实例、版本及重复提交，外部修改不能覆盖。不适用条件：不访问日常实例。
        """
        seen = self.prepare(self.move)
        with TemporaryDirectory() as tmp:
            other = Persona(open_instance(Path(tmp), create=True))
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                other.local(
                    "organize", self.prepare(dict(operation="create", name="校验"))
                )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.local("organize", dict(seen, confirmed=False))
        self.send("remember", title="新材料", content="已变化")
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.owner.local("organize", seen)
        current = self.prepare(self.move)
        once = self.owner.local("organize", current)
        self.assertEqual(once, self.owner.local("organize", current))
        self.assertEqual(1, len(self.tree()["arrangements"]))

    def test_atomic(self):
        """功能名：半途失败整批撤回。适用条件：归属整理及撤销回归。
        子功能：模拟写入版本后发布状态更新失败，重开后无半成品。不适用条件：不访问日常实例。
        """
        before = self.tree()
        action = self.prepare(self.move)
        with patch("lingshu.persona.finish", side_effect=OSError("中断")):
            with self.assertRaises(OSError):
                self.owner.local("organize", action)
        self.owner = Persona(open_instance(self.root))
        self.assertEqual(before, self.tree())
        self.owner.local("organize", action)
        self.assertEqual(self.new, self.tree()["records"][0]["matter"])

    def test_archive(self):
        """功能名：原事项归档时暂停撤销。适用条件：归属整理及撤销回归。
        子功能：避免资料随撤销落入不可用的事项。不适用条件：不访问日常实例。
        """
        saved = self.save(self.move)
        self.save(dict(operation="archive", target=self.old))
        with self.assertRaisesRegex(Rejected, "matter_archived"):
            self.prepare(dict(operation="undo", target=saved["arrangement_id"]))
        self.assertEqual(self.new, self.tree()["records"][0]["matter"])

    def test_new_record(self):
        """功能名：空事项恢复后新资料保护。适用条件：归属整理及撤销回归。
        子功能：核对新增条目避免撤销恢复动作时连带归档。不适用条件：不访问日常实例。
        """
        self.save(dict(operation="archive", target=self.new))
        saved = self.save(dict(operation="restore", target=self.new))
        self.send("remember", title="新增", content="不可移除", matter=self.new)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.prepare(dict(operation="undo", target=saved["arrangement_id"]))
        self.assertEqual(2, len(self.tree()["records"]))

    def test_cycle(self):
        """功能名：禁止通过撤销造环。适用条件：归属整理及撤销回归。
        子功能：新层级调整导致撤销不安全时原树不变。不适用条件：不访问日常实例。
        """
        self.save(dict(operation="reparent", target=self.new, parent=self.old))
        saved = self.save(dict(operation="reparent", target=self.new, parent=None))
        self.save(dict(operation="reparent", target=self.old, parent=self.new))
        before = self.tree()
        with self.assertRaisesRegex(Rejected, "matter_tree"):
            self.prepare(dict(operation="undo", target=saved["arrangement_id"]))
        self.assertEqual(before, self.tree())
