"""版本库的原子性、重复操作和可重放性。"""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lingshu.adapters.host_chat import session
from lingshu.adapters.instance import catalog, open_instance
from lingshu.adapters.revisions import Versions
from lingshu.kernel import Rejected
from lingshu.persona import Persona


class RevisionTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备实例。适用条件：临时目录。
        子功能：独立准备会话来源。不适用条件：不读取日常资料。
        """
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.owner = Persona(open_instance(self.root, create=True))
        self.chat = session({"lingshu/thread": "a"})

    def send(self, action, **params):
        """功能名：转发测试请求。适用条件：固定来源与已创建的实例。
        子功能：沿真实入口检查参数和权限。不适用条件：不代为判断实际客户端。
        """
        return self.owner.agent(action, params, source=self.chat)

    def test_multiple_pending_same_new_destination(self):
        """功能名：同一新事项允许分别批准。适用条件：待批时事项尚未创建。
        子功能：逐张核对只新增一个事项、两张原件，改名时旧引用保留。不适用条件：不容忍实际归属已变动。
        """
        for t in ("甲", "乙"):
            self.send("remember", title=t, content=t, matter="读书")
        self.assertEqual(self.send("recall", kind="matters")["items"], [])
        cards = self.owner.dashboard()["pending"]
        for item in reversed(cards):
            self.owner.decide(item["id"], item["stamp"], True)
        (main,) = self.send("recall", kind="matters")["items"]
        self.assertEqual(
            {i["matter"] for i in self.send("recall", kind="records")["items"]},
            {main["id"]},
        )
        self.assertEqual(len(self.send("recall", kind="records")["items"]), 2)

    def test_noncommitted_batch_cannot_leak(self):
        """功能名：原件失败整批不发布。适用条件：持久提交前中断。
        子功能：核对没有新事项、没有原件、申请仍可审核。不适用条件：不覆盖生产故障日志。
        """
        self.owner.switch("full", 0)
        with patch.object(
            type(self.owner.engine), "submit", side_effect=RuntimeError("interrupted")
        ):
            response = self.send("remember", title="隔离", content="样品", matter="未写入")
            self.assertEqual(response["status"], "pending")
            self.assertTrue(response["verify"])
        self.assertEqual(self.send("recall", kind="matters")["items"], [])
        self.assertFalse(self.owner.dashboard()["records"])
        (card,) = self.owner.dashboard()["pending"]
        self.assertEqual(response["id"], card["id"])
        self.owner.decide(card["id"], card["stamp"], True)
        self.assertEqual(len(self.send("recall", kind="matters")["items"]), 1)
        self.assertEqual(len(self.owner.dashboard()["records"]), 1)

    def test_stale_and_corruption(self):
        """功能名：陈旧请求和版本损坏时停止。适用条件：同一事项两次改名。
        子功能：核对摘要拒绝不一致的前版、载荷和修改后的存档。不适用条件：不用于修复真实库。
        """
        self.owner.switch("full", 0)
        key = self.send("remember", part="matter", name="样品")["matter_id"]
        (original,) = self.send("recall", kind="matters")["items"]
        self.send(
            "update_memory",
            operation="rename",
            target=key,
            name="已登记",
            version=original["version"],
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.send(
                "update_memory",
                operation="rename",
                target=key,
                name="不能写入",
                version=original["version"],
            )
        with catalog(self.owner.store, write=True) as db:
            db.execute("UPDATE work_revisions SET reason='异常' WHERE item=?", (key,))
        with catalog(self.owner.store) as db:
            with self.assertRaisesRegex(Rejected, "integrity"):
                Versions.read(db)
