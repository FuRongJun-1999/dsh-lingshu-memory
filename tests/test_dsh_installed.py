"""仅用临时账户核对安装定位、人工复核边界与独立的公共发布库。"""

import io
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from test_managed_records import Account, table

from lingshu import dsh_bridge, dsh_mcp
from lingshu.adapters.issued_access import issue, scope_directory
from lingshu.kernel.ledger import canonical, loads
from lingshu.kernel.model import Rejected
from lingshu.studio.managed import ManagedStudio


class Entry(TestCase):
    def test_profile(self):
        """功能名：核对安装条目。适用条件：临时模拟宿主安装路径。
        子功能：插件与解释器均取已装路径，默认禁写，不读取宿主配置。不适用条件：原生模块联调。
        """
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve() / "路径 含空格"
            root.mkdir()
            with self.assertRaisesRegex(Rejected, "host"):
                dsh_bridge.profile(root)
            (root / "package.json").write_text("{}", encoding="utf8")
            row = dsh_bridge.profile(root)
            self.assertEqual(
                row["name"], (dsh_bridge.ASSETS / "dsh_plugin.mjs").as_uri()
            )
            self.assertEqual(
                row["config"],
                dict(dshRoot=str(root), python=sys.executable, write=False),
            )
            with (
                patch.dict(sys.modules, {"mcp.server.lowlevel": None}),
                redirect_stderr(io.StringIO()) as err,
            ):
                with self.assertRaises(SystemExit):
                    dsh_bridge.main(["check", "--dsh-root", str(root)])
            self.assertIn(".[codex]", err.getvalue())
            self.assertEqual(list(root.iterdir()), [root / "package.json"])

    def test_scope_parent(self):
        """功能名：初始化独立发布库。适用条件：没有预建父目录。
        子功能：创建完整路径，同名拒绝，不能沿相对父目录创建库。不适用条件：受管范围签发。
        """
        with TemporaryDirectory() as tmp:
            base = Path(tmp).resolve()
            home = base / "one" / "two"
            args = ["dsh_mcp", "--domain", "site", "--init-scope", "public", "--home"]
            with (
                patch.object(sys, "argv", [*args, str(home)]),
                redirect_stdout(io.StringIO()),
            ):
                dsh_mcp.main()
            target = scope_directory(home, "site", "public") / "journal.json"
            before = target.read_bytes()
            for where in (home, base / "missing" / ".." / "outside"):
                with (
                    patch.object(sys, "argv", [*args, str(where)]),
                    redirect_stderr(io.StringIO()) as err,
                ):
                    with self.assertRaises(SystemExit) as fail:
                        dsh_mcp.main()
                    self.assertEqual(fail.exception.code, 2)
                    self.assertNotIn("Traceback", err.getvalue())
            self.assertEqual(target.read_bytes(), before)
            self.assertFalse((base / "missing").exists())
            self.assertFalse((base / "outside").exists())


class Review(Account):
    def call(self, page, action, **params):
        """功能名：向专用页发送消息。适用条件：本地测试账户。
        子功能：断言拒绝请求不带内容。不适用条件：网络环境验证。
        """
        payload = canonical(dict(op="managed", action=action, params=params)).encode()
        error, raw = page.request_json(payload)
        if error:
            self.assertFalse(raw)
            return error
        return loads(raw)

    def test_requires_review_authority(self):
        """功能名：按当前范围核验人工权限。适用条件：作者、读者和审阅者分开。
        子功能：拒绝读写代审，签发版更新后旧页失效。不适用条件：宿主身份签发。
        """
        for reader in (self.a, self.b):
            with self.assertRaisesRegex(Rejected, "access"):
                ManagedStudio(reader, review_scope="project:P")
        page = ManagedStudio(self.d, review_scope="project:P")
        self.assertEqual(self.call(page, "list")["scopes"], {"project:P": ["review"]})
        result = self.call(page, "verify", confirmed=True, data=self.review)
        self.assertEqual(result["receipt"]["committed_state"], "verified")
        self.assertFalse(self.call(page, "list", verification="unverified")["hits"])
        issue(self.home, table(revision=2, rights={}), expected=self.policy.stamp)
        self.assertEqual(self.call(page, "watch"), "unavailable")
        self.assertEqual(self.call(page, "list"), "unavailable")

    def test_narrower_than_reviewer(self):
        """功能名：只开放一个范围的查看和复核。适用条件：同一审核人另有范围及写入权。
        子功能：逐项验证列表、按号、历史、原件、核准和写入边界。不适用条件：扩大授权。
        """
        rights = {
            scope: {"write": ["a"], "review": ["a"]}
            for scope in ("project:P", "session:a")
        }
        issue(self.home, table(revision=2, rights=rights), expected=self.policy.stamp)
        actor = self.bind("a")
        other = actor.submit(
            "add", **dict(self.add, scope="session:a", title="另一本", token="fresh")
        )
        page = ManagedStudio(actor, review_scope="project:P")
        result = self.call(page, "list", scope=None)
        self.assertEqual(result["review_scope"], "project:P")
        self.assertEqual(result["scopes"], {"project:P": ["review"]})
        self.assertEqual([r["id"] for r in result["hits"]], [self.r["id"]])
        self.assertEqual(self.call(page, "list", scope="session:a"), "unavailable")
        for action in ("get", "history", "original"):
            self.assertEqual(
                self.call(page, action, id=other["id"], snapshot=result["snapshot"]),
                "unavailable",
            )
        for action in ("edit", "withdraw", "add"):
            self.assertEqual(
                self.call(page, action, data=self.add, confirmed=True), "unavailable"
            )
        wrong = dict(
            self.review, id=other["id"], expected=other["version"], scope="session:a"
        )
        self.assertEqual(
            self.call(page, "verify", data=wrong, confirmed=True), "unavailable"
        )
        self.assertEqual(actor.get(other["id"])["verification"], "unverified")
        self.assertEqual(actor.snapshot(), result["snapshot"])
