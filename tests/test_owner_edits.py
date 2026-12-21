"""本机持有人重试复核。全程使用合成内存账本。"""

import unittest
from datetime import UTC, datetime, timedelta
from unittest.mock import Mock, patch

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

    def test_fixed_changes_use_one_preparation_and_retry_only_the_receipt(self):
        """功能名：同一次预检要使用同一份账本。
        适用条件：固定批次指向已有目标，并以相同令牌重试。
        子功能：计数预读取、核对视图版本，验证重试和冲突均由存储裁定。
        不适用条件：旧回执不说明目标仍可供读取。
        """
        check = Mock(return_value=None)
        args = dict(
            expected=self.before, token="archive", known=self.now, check_current=check
        )
        changes = (Change("archive", "first"),)
        with patch.object(self.store, "read", wraps=self.store.read) as read:
            receipt = self.engine.submit(changes, **args)
            read.assert_called_once_with()
        check.assert_called_once()
        base = check.call_args.args[0]
        self.assertEqual(base.view.head, base.ledger.head)
        self.assertEqual((base.ledger.head, base.known), (self.before, self.now))
        self.assertFalse(base.replay)
        again = self.engine.submit(changes, **args)
        self.assertEqual(again.digest, receipt.digest)
        self.assertTrue(again.duplicate)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.engine.submit((Change("withdraw", "first"),), **args)
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.engine.submit(changes, **(args | {"token": "new"}))
        check.assert_called_once()

    def test_additional_checks_cannot_skip_builtin_rules_or_signal_by_boolean(self):
        """功能名：固定批次附加条件只能收紧准入。
        适用条件：预检返回意外类型、拒绝本次写入或放行未知目标。
        子功能：逐项核对错误分类和未变的账本。
        不适用条件：不把回调作为外部可输入的权限设置。
        """
        args = dict(expected=self.before, token="attempt", known=self.now)
        good = (self.note("second", self.now),)
        for validator, batch, error in (
            (True, good, "configuration"),
            (Mock(return_value=False), good, "configuration"),
            (Mock(return_value=True), good, "configuration"),
            (Mock(side_effect=Rejected("filing")), good, "filing"),
            (
                Mock(return_value=None),
                (Change("archive", "missing"),),
                "missing_target",
            ),
        ):
            with self.subTest(error=error), self.assertRaisesRegex(Rejected, error):
                self.engine.submit(batch, check_current=validator, **args)
            self.assertEqual(self.store.read().head, self.before)

    def test_mismatched_base_cannot_start_a_new_write(self):
        """功能名：未做本次条件检查时只能核对已提交的令牌。
        适用条件：本次准备读到的版本和预期版本不同，令牌从未提交。
        子功能：在调用存储写口前拒绝，检查业务条件和实际写入都未执行。
        不适用条件：不以预检代替真正写入前的版本比较。
        """
        validator = Mock(return_value=None)
        with patch.object(self.store, "write", wraps=self.store.write) as write:
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                self.engine.submit(
                    (self.note("second", self.now),),
                    expected="0" * 64,
                    token="new",
                    known=self.now,
                    check_current=validator,
                )
            write.assert_not_called()
        validator.assert_not_called()

    def test_interleaved_commit_still_blocks_prechecked_write(self):
        """功能名：复核预检完成与真正提交之间的版本变化。
        适用条件：另一写入先于本批加锁提交。
        子功能：使另一批写入先落账，核对过期批次无回执且未归档目标。
        不适用条件：只复现确定的先后次序，不估计并发吞吐量。
        """
        other = Engine(self.store, self.store.scope, builtins())

        def intervene(base):
            """功能名：模拟另一个已获授权的工作台。
            适用条件：测试需要在预检之后插入一次有效写入。
            子功能：以相同预期版本提交一条独立记录。
            不适用条件：实际业务检查不得产生写入。
            """
            other.submit(
                (self.note("parallel", self.now),),
                expected=base.ledger.head,
                token="parallel",
                known=self.now,
            )

        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.engine.submit(
                (Change("archive", "first"),),
                expected=self.before,
                token="mine",
                known=self.now,
                check_current=intervene,
            )
        self.assertEqual(self.store.read().lookup("parallel")["status"], "committed")
        self.assertEqual(self.store.read().lookup("mine")["status"], "unknown")
        self.assertIn("first", self.engine.snapshot(Horizon(self.now, self.now)).live)

    def test_overlapping_edit_replays_at_the_committed_time(self):
        """功能名：核对同时准备的同一笔编辑。
        适用条件：刚查过令牌，另一窗口先提交，双方的登记时刻不同。
        子功能：按先完成的时刻重建整批，比较原回执，确认只新增一次。
        不适用条件：不把两次不同的写入解释为同一个意图。
        """
        write = self.store.write
        calls = []
        seen = []

        def earlier(changes, **args):
            """功能名：让另一窗口先完成。适用条件：已通过首轮检查。
            子功能：在第一次落库前登记同一编辑。不适用条件：不改变请求编号。
            """
            if not calls:
                calls.append(
                    write((self.note("one", self.now),), **{**args, "known": self.now})
                )
            return write(changes, **args)

        def build(base):
            """功能名：准备与时间有关的原件。适用条件：由内核指定登记时刻。
            子功能：记录准备次数及所用版本。不适用条件：不使用系统墙钟。
            """
            seen.append((base.replay, base.known, base.view.head))
            return (self.note("one", base.known),)

        later = self.now + timedelta(minutes=1)
        with patch.object(self.store, "write", side_effect=earlier) as submit:
            receipt = self.engine.submit_edit(
                build, expected=self.before, token="simultaneous", known=later
            )
        self.assertEqual(submit.call_count, 2)
        self.assertEqual(
            seen, [(False, later, self.before), (True, self.now, self.before)]
        )
        self.assertTrue(receipt.duplicate)
        self.assertEqual(receipt.digest, calls[0].digest)
        self.assertEqual(self.store.read().head, calls[0].digest)

    def test_equal_batch_cannot_hide_a_different_edit_base(self):
        """功能名：检查竞速返回的回执是否属于原版本。
        适用条件：另一个窗口在新版本登记相同令牌和内容。
        子功能：先插入无关变更，再提交相同内容，要求旧版本请求停止。
        不适用条件：不修改固定批次写入的重试规则。
        """
        write = self.store.write

        def changed(changes, **args):
            """功能名：构造不同的提交前版本。适用条件：原请求已经准备好。
            子功能：先登记另一笔，再在最新版本上使用相同令牌。不适用条件：不伪造回执。
            """
            first = write(
                (self.note("separate", self.now),),
                expected=self.before,
                token="separate",
                known=self.now,
            )
            write(changes, **{**args, "expected": first.digest})
            return write(changes, **args)

        with patch.object(self.store, "write", side_effect=changed) as submit:
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                self.engine.submit_edit(
                    lambda b: (self.note("same", b.known),),
                    expected=self.before,
                    token="same",
                    known=self.now,
                )
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(len(self.store.read().commits), 3)

    def test_conflict_without_commit_cannot_trigger_another_attempt(self):
        """功能名：限制冲突复查。适用条件：存储报告冲突但没有对应提交。
        子功能：确认只尝试一次，不更换令牌或放宽版本。不适用条件：不模拟网络重连。
        """
        with patch.object(
            self.store, "write", side_effect=Rejected("token_conflict")
        ) as submit:
            with self.assertRaisesRegex(Rejected, "token_conflict"):
                self.engine.submit_edit(
                    lambda b: (self.note("mine", b.known),),
                    expected=self.before,
                    token="mine",
                    known=self.now,
                )
        self.assertEqual(submit.call_count, 1)
        self.assertEqual(self.store.read().head, self.before)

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
