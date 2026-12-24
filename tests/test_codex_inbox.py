"""只在临时 Markdown 工作台验证 Codex 候选与持有人确认。"""

import asyncio
import io
import sys
from importlib.util import find_spec
import json
import tempfile
import unittest
from datetime import UTC, datetime
from unittest.mock import patch

from lingshu.adapters.journal import FileStore
from lingshu.adapters.proposal_box import CAPACITY, ProposalBox
from lingshu.codex_inbox import review, submit
from lingshu.kernel import Change, Engine, Rejected, Scope
from lingshu.plugins.project_recall import recall
from lingshu.plugins.search import builtins


class InboxTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备空库。适用条件：每个用例独立运行。
        子功能：固定范围与题名。不适用条件：不读取现役配置。
        """
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = FileStore(tmp.name, Scope("lab", "owner"), create=True)
        self.event = "演习"
        self.box = ProposalBox(self.store, self.event)
        self.data = dict(
            head=self.store.read().head,
            title="验收方法",
            body="先读清单。",
            when="仅限本次演习",
            why="可避免拿错材料",
            source="合成手册第七节",
        )

    def recall(self):
        """功能名：查回原文。适用条件：新旧版本共用相同题名。
        子功能：以新的文件端口模拟重启。不适用条件：不查看候选文件。
        """
        store = FileStore(self.store.path.parent, self.store.scope)
        engine = Engine(store, store.scope, builtins("exact"))
        return recall(
            engine,
            event=self.event,
            queries=[self.data["title"]],
            now=datetime.now(UTC),
        )

    def test_pending_confirm_correct(self):
        """功能名：验收全链路。适用条件：有依据的新增和订正。
        子功能：核对重启、原文、条件、出处、差异和前身。不适用条件：不自动验真。
        """
        first = self.box.propose(self.data)
        self.assertEqual(first, self.box.propose(self.data))
        self.assertEqual(self.recall()["sources"], [])
        self.assertEqual(self.store.read().head, self.data["head"])
        reopened = ProposalBox(self.store, self.event)
        receipt = reopened.decide(first["proposal"], True)
        old = self.recall()["sources"][0]
        self.assertEqual(old["origin"], "stated")
        self.assertIn("合成手册第七节", old["body"])
        self.assertIn(self.data["when"], old["body"])
        changed = dict(
            self.data, target=old["id"], head=receipt["head"], body="先核对封面。"
        )
        ident = self.box.propose(changed)["proposal"]
        self.assertEqual(self.recall()["sources"], [old])
        out = io.StringIO()
        with (
            patch("sys.stdout", out),
            patch("builtins.input", side_effect=["1", "yes " + ident[:12]]),
        ):
            review(reopened)
        self.assertIn("-先读清单。", out.getvalue())
        self.assertIn("+先核对封面。", out.getvalue())
        (new,) = self.recall()["sources"]
        self.assertNotEqual(old["id"], new["id"])
        self.assertIn(changed["body"], new["body"])
        self.assertEqual(new["occurred"], old["occurred"])
        self.assertEqual(self.store.read().commits[-1].changes[0].target, old["id"])
        self.assertEqual(self.box.pending(), {})

    @unittest.skipUnless(find_spec("mcp"), "需 Codex 可选依赖")
    def test_installed_protocol(self):
        """功能名：通过真实标准流提交候选。适用条件：已安装可选 SDK。
        子功能：只列提案、拒绝审批和额外字段、重开后仍未入账。不适用条件：不调用模型。
        """
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        async def run():
            """功能名：调用子进程。适用条件：临时测试目录。
            子功能：核对工具属性和应答。不适用条件：不调用账户或网络。
            """
            params = StdioServerParameters(
                command=sys.executable,
                args=[
                    "-B",
                    "-X",
                    "utf8",
                    "-m",
                    "lingshu.codex_inbox",
                    "serve",
                    "--workspace",
                    str(self.store.path.parent),
                    "--project",
                    "lab",
                    "--owner",
                    "owner",
                    "--event",
                    self.event,
                    "--checkpoint",
                    self.data["head"],
                ],
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                (tool,) = (await client.list_tools()).tools
                self.assertEqual(tool.name, "propose_memory")
                self.assertFalse(tool.annotations.read_only_hint)
                self.assertTrue((await client.call_tool("approve", {})).is_error)
                bad = await client.call_tool(tool.name, dict(self.data, approve=True))
                self.assertTrue(bad.is_error)
                self.assertFalse(self.box.pending())
                result = await client.call_tool(tool.name, self.data)
                self.assertFalse(result.is_error)
                self.assertEqual(
                    json.loads(result.content[0].text)["status"], "pending"
                )

        asyncio.run(run())
        self.assertEqual(len(self.box.pending()), 1)
        self.assertFalse(self.recall()["sources"])

    def test_reject_and_cancel(self):
        """功能名：确认不能误触。适用条件：候选已在列表。
        子功能：错码保留、明确退回、退回后拒绝旧指纹。不适用条件：不测试终端身份。
        """
        ident = self.box.propose(self.data)["proposal"]
        for reply, count in (("yes", 1), ("", 1), ("no " + ident[:12], 0)):
            with (
                patch("sys.stdout", io.StringIO()),
                patch("builtins.input", side_effect=["1", reply]),
            ):
                review(self.box)
            self.assertEqual(len(self.box.pending()), count)
        with self.assertRaisesRegex(Rejected, "missing"):
            self.box.decide(ident, True)
        self.assertEqual(self.store.read().head, self.data["head"])

    def test_two_reviewers_and_changed_head(self):
        """功能名：拒绝并发过期。适用条件：两个候选来自同一快照。
        子功能：第一份成功后第二份不可提交，相同确认可重放。不适用条件：不自动合并。
        """
        first = self.box.propose(self.data)["proposal"]
        second = self.box.propose(dict(self.data, body="先看目录。"))["proposal"]
        receipt = self.box.decide(first, True)
        self.assertEqual(receipt, self.box.decide(first, True))
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.box.decide(second, True)
        self.assertIn(second, self.box.pending())
        self.assertEqual(len(self.store.read().commits), 1)

    def test_receipt_after_interruption(self):
        """功能名：核对中断恢复。适用条件：账本写入后待办清理失败。
        子功能：重开按令牌取回执、清理待办且不重复入账。不适用条件：不模拟断电。
        """
        ident = self.box.propose(self.data)["proposal"]
        with (
            patch.object(self.box, "_save", side_effect=OSError),
            self.assertRaises(OSError),
        ):
            self.box.decide(ident, True)
        box = ProposalBox(self.store, self.event)
        self.assertEqual(box.propose(self.data)["status"], "committed")
        self.assertEqual(box.decide(ident, False)["status"], "committed")
        self.assertEqual(box.pending(), {})
        self.assertEqual(len(self.store.read().commits), 1)

    def test_scope_and_withdrawal(self):
        """功能名：约束修订目标。适用条件：还存在另一事项和已撤回记录。
        子功能：拒绝跨事项、无变化与撤回后修订。不适用条件：不能恢复旧原件。
        """
        ident = self.box.propose(self.data)["proposal"]
        other = ProposalBox(self.store, "其他")
        self.assertEqual(other.pending(), {})
        receipt = self.box.decide(ident, True)
        target = "cx-" + ident
        repeated = dict(self.data, head=receipt["head"])
        self.assertEqual(
            submit(self.box, repeated), ('{"status":"existing_title"}', True)
        )
        data = dict(repeated, target=target)
        self.assertEqual(submit(self.box, data), ('{"status":"unchanged"}', True))
        data.update(body="重新检查。")
        self.assertEqual(submit(other, data), ('{"status":"target"}', True))
        self.store.write(
            (Change("withdraw", target),),
            expected=data["head"],
            token="withdraw",
            known=datetime.now(UTC),
        )
        data.update(head=self.store.read().head)
        self.assertEqual(submit(self.box, data), ('{"status":"target"}', True))
        self.assertEqual(self.recall()["sources"], [])

    def test_bounds_and_changed_bytes(self):
        """功能名：拒绝变形输入。适用条件：字段不可信且候选区受限。
        子功能：拦截额外字段、控制符、超长、溢出及指纹不符。不适用条件：不核验网页。
        """
        for extra in (
            {"approve": True},
            {"event": "其他"},
            {"body": "\x1b[31m"},
            {"source": ""},
            {"title": "x" * 65},
            {"why": "a\u202eb"},
            {"target": None},
        ):
            self.assertEqual(
                submit(self.box, dict(self.data, **extra)),
                ('{"status":"fields"}', True),
            )
        for i in range(CAPACITY):
            self.box.propose(dict(self.data, title=str(i)))
        self.assertEqual(submit(self.box, self.data), ('{"status":"full"}', True))
        items = self.box.pending()
        ident = next(iter(items))
        items[ident]["body"] = "内容已变"
        self.box.path.write_text(json.dumps(items), encoding="utf8")
        with self.assertRaisesRegex(Rejected, "inbox"):
            self.box.decide(ident, True)
        self.assertEqual(self.store.read().head, self.data["head"])
