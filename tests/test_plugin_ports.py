"""用不带存储对象的引擎替身检查插件接口。"""

from contextlib import closing
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins import (
    contact_example,
    event_example,
    life_example,
    planner_example,
)
from lingshu.plugins.search import builtins
from lingshu.turns import TurnSession

NOW = datetime(2026, 12, 31, 15, 30, tzinfo=UTC)
SCOPE = Scope("example", "owner")


class PluginPortTests(unittest.TestCase):
    def setUp(self):
        """功能名：组装合成范围与空内存库。
        适用条件：本类每个测试独立启动。
        子功能：固定时间和空账本版本，使用三种已登记的阅读器。
        不适用条件：不绑定实际会话。
        """
        self.store = MemoryStore(SCOPE)
        self.engine = Engine(self.store, SCOPE, builtins())
        self.head = self.store.read().head

    def test_initial_seed_does_not_adopt_an_interleaved_writers_head(self):
        """功能名：练习初始化只认上一笔自己的回执。
        适用条件：首次载入后另一个已获准的会话追加一条日记。
        子功能：使第二批在提交前遇到版本变化，核对原来两笔保留、其余练习暂停。
        不适用条件：不要求跨批回滚，不模拟掉电。
        """
        from lingshu.demo import seed

        other = Engine(self.store, SCOPE, builtins())
        submit = self.engine.submit

        def another_writer(changes, **kwargs):
            """功能名：确定性安排另一窗口的提交。
            适用条件：第一笔演示批次刚完成。
            子功能：插入一件不同来源的事件，再把原回执交给练习流程。
            不适用条件：仅作时序测试，不在服务中挂接其他操作。
            """
            result = submit(changes, **kwargs)
            if result.revision == 1:
                at = kwargs["known"]
                item = Note(
                    "extra", "diary", "message", "消息", "合成", "试验", at, "other"
                )
                other.submit(
                    (Change("add", note=item),),
                    expected=result.digest,
                    token="extra",
                    known=at,
                )
            return result

        with patch.object(self.engine, "submit", side_effect=another_writer):
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                seed(self.engine, NOW.date())
        log = self.store.read()
        self.assertEqual([c.token for c in log.commits], ["example-0", "extra"])
        with self.assertRaisesRegex(Rejected, "not_empty"):
            seed(self.engine, NOW.date())
        self.assertEqual(self.store.read().head, log.head)

    def test_fixed_ids_cannot_reuse_a_committed_token(self):
        """功能名：一次性初始化不重建旧批次。
        适用条件：用预期版本提交一个标记，随后尝试复用该标记。
        子功能：检查首次状态、拒绝重复令牌及历史不变。
        不适用条件：不改变一般写入接口允许匹配回执的契约。
        """
        item = Note("init", "library", "claim", "雨天", "带伞", "出行", NOW, "sample")
        build = Mock(return_value=(Change("add", note=item),))
        with self.assertRaisesRegex(Rejected, "stamp"):
            self.engine.submit_initial(build, expected=self.head, token="", known=NOW)
        build.assert_not_called()
        receipt = self.engine.submit_initial(
            build, expected=self.head, token="init", known=NOW
        )
        base = build.call_args.args[0]
        self.assertEqual(base.ledger.head, self.head)
        self.assertFalse(base.replay)
        with self.assertRaisesRegex(Rejected, "token_conflict"):
            self.engine.submit_initial(
                build, expected=receipt.digest, token="init", known=NOW
            )
        self.assertEqual(self.store.read().head, receipt.digest)

    def test_initial_duplicate_receipt_is_rejected(self):
        """功能名：初始化交错重复仍拒绝。
        适用条件：准备期间另一窗口以同令牌同批次抢先提交。
        子功能：核对不返回 duplicate 成功回执且账本只新增一批。
        不适用条件：不改变一般写入的回执重取契约。
        """
        item = Note("init", "library", "claim", "雨天", "带伞", "出行", NOW, "sample")
        changes = (Change("add", note=item),)
        other = Engine(self.store, SCOPE, builtins())
        submit = self.engine.submit

        def interleaved(batch, **kwargs):
            """功能名：安排同令牌抢先提交。适用条件：交错时序测试。子功能：先由另一窗口落库再走原提交。不适用条件：不用于服务路径。"""
            other.submit(batch, **kwargs)
            return submit(batch, **kwargs)

        with (
            patch.object(self.engine, "submit", side_effect=interleaved),
            self.assertRaisesRegex(Rejected, "token_conflict"),
        ):
            self.engine.submit_initial(
                Mock(return_value=changes),
                expected=self.head,
                token="init-race",
                known=NOW,
            )
        self.assertEqual(len(self.store.read().commits), 1)

    def test_examples_need_only_narrow_owner_operations(self):
        """功能名：核对四套练习所需的实际接口和预读次数。
        适用条件：替身只有范围、注册表、首次登记时刻与两类提交操作。
        子功能：逐个导入，用同一操作标记隔日再试，区分重复回执和禁止再次载入。
        不适用条件：不以练习通过认定真实记录可以导入。
        """
        port = SimpleNamespace(
            scope=SCOPE,
            registry=self.engine.registry,
            submitted_at=self.engine.submitted_at,
            submit=self.engine.submit,
            submit_initial=self.engine.submit_initial,
        )
        for mod, extra, single in (
            (planner_example, {}, False),
            (event_example, {"phase": "start"}, False),
            (life_example, {}, True),
            (contact_example, {}, True),
        ):
            with self.subTest(module=mod.__name__):
                head = self.store.read().head
                args = dict(expected=head, token=mod.__name__.split(".")[-1], **extra)
                with patch.object(self.store, "read", wraps=self.store.read) as read:
                    first = mod.load_example(port, now=NOW, **args)
                    read.assert_called_once_with()
                self.assertFalse(first.duplicate)
                self.assertEqual(self.engine.submitted_at(args["token"]), NOW)
                later = NOW + timedelta(days=1)
                if single:
                    with self.assertRaisesRegex(Rejected, "example_loaded"):
                        mod.load_example(port, now=later, **args)
                else:
                    again = mod.load_example(port, now=later, **args)
                    self.assertTrue(again.duplicate)
                    self.assertEqual(first.digest, again.digest)
                self.assertEqual(first.digest, self.store.read().head)

    def test_scope_change_blocks_storage_before_a_read_or_hint(self):
        """功能名：绑定改变时提前拒绝读取。
        适用条件：绑定完成后存储切换了持有人。
        子功能：用监视器核对快照、版本提示、提交时刻和初次装载均未读取资料。
        不适用条件：不鉴别操作者的真实身份。
        """
        self.store.scope = Scope("example", "other")
        with (
            patch.object(self.store, "read") as read,
            patch.object(self.store, "revision_hint") as hint,
        ):
            for op in (
                lambda: self.engine.snapshot(Horizon(NOW, NOW)),
                self.engine.revision_hint,
                lambda: self.engine.submitted_at("new"),
                lambda: self.engine.submit_initial(
                    Mock(), expected=self.head, token="new", known=NOW
                ),
            ):
                with self.subTest(op=op), self.assertRaisesRegex(Rejected, "scope"):
                    op()
            read.assert_not_called()
            hint.assert_not_called()

    def test_hint_is_optional_and_cannot_bypass_a_pause(self):
        """功能名：版本提示只在可用时返回。
        适用条件：存储没有提示能力或引擎已暂停。
        子功能：检查缺少提示和没有回执各自返回空值，暂停后不调用存储。
        不适用条件：不使用提示批准原件读取。
        """
        with patch.object(self.store, "revision_hint", None):
            self.assertIsNone(self.engine.revision_hint())
        self.assertIsNone(self.engine.submitted_at("new"))
        self.engine.paused = True
        with patch.object(self.store, "revision_hint") as hint:
            with self.assertRaisesRegex(Rejected, "paused"):
                self.engine.revision_hint()
            hint.assert_not_called()

    def test_association_can_work_without_direct_storage_access(self):
        """功能名：自动联想只依赖公开读取操作。
        适用条件：当前事项有一条可见原件，随后由持有人撤回。
        子功能：断言静默轮不查提示，有线索时展示，撤回后停止。
        不适用条件：不把提示相同当成继续展示的理由。
        """
        item = Note("rain", "library", "claim", "雨天", "带伞", "出行", NOW, "sample")
        added = self.engine.submit(
            (Change("add", note=item),), expected=self.head, token="seed", known=NOW
        )
        hint = Mock(return_value="unchanged")
        port = SimpleNamespace(
            scope=SCOPE,
            registry=self.engine.registry,
            check_active=self.engine.check_active,
            revision_hint=hint,
            snapshot=self.engine.snapshot,
            validate=self.engine.validate,
        )
        options = dict(
            event="出行",
            channels=("association",),
            authorize=lambda *_: True,
            permit=lambda *_: True,
        )
        with closing(TurnSession(port, **options)) as session:
            self.assertEqual(session.turn("雨天", now=NOW, silent=True).status, "quiet")
            hint.assert_not_called()
            self.assertEqual(session.turn("雨天", now=NOW).status, "suggest")
            hint.assert_called_once_with()
            later = NOW + timedelta(days=1)
            self.engine.submit(
                (Change("withdraw", "rain"),),
                expected=added.digest,
                token="gone",
                known=later,
            )
            self.assertEqual(session.turn("雨天", now=later).status, "no_match")
            self.assertEqual(
                session.turn("雨天", now=later, expected=self.store.read().head).status,
                "no_match",
            )
