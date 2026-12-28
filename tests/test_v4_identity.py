"""P2，工作可以共用，临时会话必须独立。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lingshu.adapters.identities import correct_job, identity, resolve
from lingshu.adapters.instance import catalog, open_instance
from lingshu.kernel import Rejected


class IdentityTests(TestCase):
    def setUp(self):
        """功能名：准备工作匹配样本。适用条件：每例使用新目录。
        子功能：登记自动清理并建立人格。不适用条件：不续接外部会话。
        """
        box = TemporaryDirectory()
        self.addCleanup(box.cleanup)
        self.root = Path(box.name)
        self.store = open_instance(self.root / "ai", create=True)

    def test_continue(self):
        """功能名：验证明确续接。适用条件：多次传入工作名或已有会话值。
        子功能：检查匹配方式和窗口隔离。不适用条件：不从任意自然语言猜测身份。
        """
        original = identity(self.store, task="项目 A")
        other = identity(self.store, task="继续昨天的项目 A")
        self.assertNotEqual(original["conversation"], other["conversation"])
        self.assertEqual(other["reason"], "resume")
        self.assertEqual(identity(self.store, task="项目 Ａ", resume=True)["reason"], "resume")
        self.assertEqual(identity(self.store, task="项目 Ａ")["reason"], "separate")
        self.assertEqual(identity(self.store, task="继续项目 A")["reason"], "ambiguous")
        self.assertEqual(identity(self.store, task="项目 A2")["reason"], "new")
        reopened = open_instance(self.root / "ai")
        self.assertEqual(identity(reopened, conversation=original["conversation"]), original)
        with self.assertRaises(Rejected):
            identity(open_instance(self.root / "other", create=True),
                     conversation=other["conversation"])
        with self.assertRaises(Rejected):
            identity(reopened, conversation="0" * 64)

    def test_literal_prefix(self):
        """功能名：保留带续接字样的工作原名。适用条件：普通名称开头像指令。
        子功能：核对无目标、明确另开、同名隔离、明确选择及非法参数。不适用条件：不猜自然语言的真正含义。
        """
        first = identity(self.store, task="继续教育")
        self.assertEqual((first["task"], first["reason"]), ("继续教育", "new"))
        self.assertEqual(identity(self.store, task="教育")["reason"], "new")
        self.assertEqual(identity(self.store, task="继续教育", resume=True)["task"], "继续教育")
        self.assertEqual(identity(self.store, task="继续教育")["reason"], "separate")
        literal = identity(self.store, task="接着教育", resume=False)
        self.assertEqual((literal["task"], literal["reason"]), ("接着教育", "new"))
        self.assertEqual(identity(self.store, task="请继续教育")["reason"], "resume")
        with self.assertRaises(Rejected):
            identity(self.store, conversation=first["conversation"], resume=False)
        for bad in (None, 0, "false"):
            with self.assertRaises(Rejected):
                identity(self.store, task="读书会", resume=bad)

    def test_ambiguous_and_human_correction(self):
        """功能名：验证歧义隔离。适用条件：已存在多个可续接事项。
        子功能：新建独立窗口再纠正工作。不适用条件：不追改旧原件。
        """
        for task in ("研究", "研究 甲"):
            self.assertEqual(identity(self.store, task=task)["reason"], "new")
        self.assertEqual(identity(self.store, task="研究 甲 的资料", resume=True)["reason"], "ambiguous")
        a = identity(self.store, task="继续研究 甲 的结论")
        self.assertEqual(a["reason"], "ambiguous")
        with catalog(self.store) as db:
            before = resolve(db, a["conversation"])
        correct_job(self.store, before.sid, "研究", before.job)
        self.assertEqual(identity(self.store, conversation=a["conversation"])["task"], "研究")
        with self.assertRaises(Rejected):
            correct_job(self.store, before.sid, "旧窗口误改", before.job)
        with self.assertRaises(Rejected):
            identity(self.store, task="研究", conversation=a["conversation"])
