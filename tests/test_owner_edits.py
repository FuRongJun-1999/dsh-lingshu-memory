"""本机持有人重试复核。全程使用合成内存账本。"""

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.search import builtins


class OwnerEditTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备一笔先于待测操作的提交。
        适用条件：使用临时持有人和内存库。
        子功能：记下首版与下一次操作的登记时间。
        不适用条件：不读写真实会话。
        """
        self.first = datetime(2026, 2, 1, tzinfo=UTC)
        self.now = self.first + timedelta(days=1)
        scope = Scope("sample", "reader")
        self.store = MemoryStore(scope)
        self.engine = Engine(self.store, scope, builtins())
        self.before = self.engine.submit(
            (self.note("first", self.first),),
            expected=self.store.read().head,
            token="seed",
            known=self.first,
        ).digest

    def note(self, key, at):
        """功能名：按时刻构造日记变更。
        适用条件：测试已指定编号和登记时刻。
        子功能：将时刻同时作为原件发生时间，便于比较重试。
        不适用条件：不模拟真实姓名或日期。
        """
        return Change(
            "add", note=Note(key, "diary", "message", "试验", key, "演练", at, key)
        )

    def test_retry_uses_original_base_but_never_restores_it(self):
        """功能名：在晚到撤回之后找回写入回执。
        适用条件：原请求和最初账本摘要都可复原。
        子功能：核对重建时刻、提交前版本、回执和当前撤回效果。
        不适用条件：重复回执不能授权读取撤回内容。
        """
        seen = []

        def build(base):
            """功能名：记录构造变更所用的状态。
            适用条件：首次与重试均执行同一段构造逻辑。
            子功能：在测试中比较视图头、时刻和可见编号，按当时时刻建一条记录。
            不适用条件：不把操作前视图作为交付结果。
            """
            seen.append(
                (
                    base.replay,
                    base.ledger.head,
                    base.view.head,
                    base.known,
                    tuple(base.view.live),
                )
            )
            return (self.note("second", base.known),)

        args = dict(expected=self.before, token="add")
        first = self.engine.submit_edit(build, **args, known=self.now)
        later = self.now + timedelta(days=10)
        self.engine.submit(
            (Change("withdraw", "first"),),
            expected=first.digest,
            token="remove",
            known=later,
        )
        saved = self.store.read().dump()
        again = self.engine.submit_edit(build, **args, known=later)
        self.assertEqual(
            seen,
            [
                (x, self.before, self.before, self.now, ("first",))
                for x in (False, True)
            ],
        )
        self.assertEqual(
            (again.revision, again.digest, again.ids),
            (first.revision, first.digest, first.ids),
        )
        self.assertFalse(first.duplicate)
        self.assertTrue(again.duplicate)
        self.assertEqual(self.store.read().dump(), saved)
        self.assertNotIn("first", self.engine.snapshot(Horizon(later, later)).editions)

    def test_new_content_and_changed_parts_do_not_reuse_receipt(self):
        """功能名：确认重试仍检查变更内容和当前部件。
        适用条件：日记首次登记已提交，随后换内容或停用日记。
        子功能：分别要求冲突与部件拒绝，账本保持原样。
        不适用条件：不代替宿主身份认证。
        """
        args = dict(expected=self.before, token="add", known=self.now)
        build = Mock(return_value=(self.note("a", self.now),))
        self.engine.submit_edit(build, **args)
        saved = self.store.read().dump()
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.engine.submit_edit(lambda b: (self.note("b", b.known),), **args)
        only_library = self.engine.registry.subset(("library",))
        with self.assertRaisesRegex(Rejected, "unsupported_kind"):
            Engine(self.store, self.engine.scope, only_library).submit_edit(
                build, **args
            )
        self.assertEqual(self.store.read().dump(), saved)

    def test_stale_version_pause_and_bad_token_stop_before_build(self):
        """功能名：构造变更之前核对前提。
        适用条件：请求命中暂停、未知版本、非法令牌或重试版本不符。
        子功能：各项均应拒绝，构造函数一次也不能运行。
        不适用条件：不验证外部调用者有权取得原账本。
        """
        build = Mock()
        paused = Engine(
            self.store, self.engine.scope, self.engine.registry, paused=True
        )
        for engine, token, expected, reason in (
            (paused, "next", self.before, "paused"),
            (self.engine, "next", "outdated", "stale_snapshot"),
            (self.engine, None, self.before, "stamp"),
            (self.engine, "seed", self.before, "stale_snapshot"),
        ):
            with self.subTest(reason=reason), self.assertRaisesRegex(Rejected, reason):
                engine.submit_edit(
                    build, expected=expected, token=token, known=self.now
                )
        build.assert_not_called()

    def test_commit_checks_head_after_changes_are_built(self):
        """功能名：复核准备与提交之间发生的其他写入。
        适用条件：另一次提交在当前批次准备期间完成。
        子功能：只保留先完成的提交，拒绝过期的第二批。
        不适用条件：不模拟跨机器调度。
        """

        def during(base):
            """功能名：模拟另一次独立提交。
            适用条件：仅供确定性时序测试。
            子功能：让内存库先接受独立变更，再返回原批次。
            不适用条件：真实构造函数不能自行写入。
            """
            self.engine.submit(
                (self.note("other", base.known),),
                token="other",
                expected=self.before,
                known=self.now,
            )
            return (self.note("mine", base.known),)

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.engine.submit_edit(
                during, expected=self.before, token="mine", known=self.now
            )
        self.assertEqual(self.store.read().lookup("other")["status"], "committed")
        self.assertEqual(self.store.read().lookup("mine")["status"], "unknown")
