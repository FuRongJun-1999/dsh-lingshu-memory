"""仅用临时账户核对安装定位、人工复核边界与独立的公共发布库。"""

import hashlib
import io
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from test_managed_records import Account, table

from lingshu import dsh_bridge, dsh_mcp
from lingshu.adapters import dsh_binding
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

    def test_host_version(self):
        """功能名：从程序目录读取精确版本。
        适用条件：四个已适配版本和不完整宿主。
        子功能：接受四个固定版本，拒绝目录伪装、缺失、损坏及近似版本。
        不适用条件：真实原生运行另测。
        """
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            (root / "package.json").write_text('{"version":"0.3.0-rc.5"}', encoding="utf8")
            package = root / "node_modules/@deepseek-ai/dsh/package.json"
            package.parent.mkdir(parents=True)
            for invalid in (None, "{", "[]", "{}", '{"version":"0.3.0-rc.50"}', '{"version":"0.4.1-alpha.10"}', '{"version":"0.4.1"}'):
                if invalid is not None:
                    package.write_text(invalid, encoding="utf8")
                with self.assertRaisesRegex(Rejected, "version"):
                    dsh_bridge.host_version(root)
            verified=("0.2.2-rc.5", "0.3.0-rc.5", "0.4.0-rc.1", "0.4.1-alpha.1")
            self.assertEqual(dsh_bridge.HOST_VERSIONS, verified)
            project = Path(__file__).resolve().parents[1]
            manifest = (project/"scripts/dsh_npm/package.json").read_text("utf8")
            self.assertIn('"dsh": "'+" || ".join(verified)+'"',manifest)
            for tag in verified:
                package.write_text(canonical({"version": tag}), encoding="utf8")
                self.assertEqual(dsh_bridge.host_version(root), tag)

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


class HostBinding(Account):
    """只在临时目录为一个已登记的会话生成连接条件。"""

    def setUp(self):
        """功能名：隔离安装和账户。适用条件：合成账户已签发。
        子功能：将安装位置、绑定文件和账本分开。不适用条件：真实配置。
        """
        super().setUp()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        (self.root / "package.json").write_text("{}", encoding="utf8")
        manifest = self.root / "node_modules/@deepseek-ai/dsh/package.json"
        manifest.parent.mkdir(parents=True)
        manifest.write_text('{"version":"0.3.0-rc.5"}', encoding="utf8")
        self.path = self.root / "只读 01.lsbind"
        self.fields = dict(
            home=self.home,
            account="home",
            subject="owner",
            session="a",
            scope="project:P",
        )

    def test_private_reference_and_no_overwrite(self):
        """功能名：绑定只给安装条目一份引用。适用条件：调用者已确认目标。
        子功能：核对摘要、默认只读、重复保护、账本不变。不适用条件：真实身份核实。
        """
        before = self.a.snapshot()
        dsh_binding.prepare(self.path, **self.fields)
        raw = self.path.read_bytes()
        self.assertFalse(loads(raw)["write"])
        if os.name != "nt":
            self.assertEqual(self.path.stat().st_mode & 0o077, 0)
        self.assertEqual(
            dsh_bridge.profile(self.root, self.path),
            {
                "name": (dsh_bridge.ASSETS / "dsh_host.mjs").as_uri(),
                "config": {
                    "dshRoot": str(self.root),
                    "python": sys.executable,
                    "bindingFile": str(self.path),
                    "bindingSha256": hashlib.sha256(raw).hexdigest(),
                    "write": False,
                },
            },
        )
        with self.assertRaisesRegex(Rejected, "binding_exists"):
            dsh_binding.prepare(self.path, **self.fields, write=True)
        self.assertEqual(raw, self.path.read_bytes())
        self.assertEqual(before, self.a.snapshot())

    def test_deny_unissued_or_wider_access(self):
        """功能名：拒绝未签发的连接条件。适用条件：同名、同主体、异角色或越界输入。
        子功能：拒绝时不创文件。不适用条件：修改上游授权。
        """
        for delta in (
            dict(account="other"),
            dict(subject="other"),
            dict(session="e"),
            dict(session="missing"),
            dict(scope="session:e"),
            dict(scope="public"),
            dict(scope="shared:Q", write=True),
            dict(write="true"),
            dict(subject="judge", session="d", write=True),
        ):
            with self.subTest(delta=delta), self.assertRaises(Rejected):
                dsh_binding.prepare(self.path, **dict(self.fields, **delta))
            self.assertFalse(self.path.exists())
        for path in (Path("relative"), self.home / "private.lsbind"):
            with self.assertRaises(Rejected):
                dsh_binding.prepare(path, **self.fields)

    def test_no_silent_renewal(self):
        """功能名：绑定不自动换版。适用条件：同一会话的读写权保持不变但已重新签发。
        子功能：旧版拒绝，需明确另建绑定。不适用条件：绕开使用者复核。
        """
        dsh_binding.prepare(self.path, **self.fields, write=True)
        self.assertTrue(dsh_binding.descriptor(self.path)["write"])
        issue(self.home, table(revision=2), expected=self.policy.stamp)
        with self.assertRaisesRegex(Rejected, "stale_access"):
            dsh_bridge.profile(self.root, self.path)

    def test_strict_files(self):
        """功能名：拒绝非规范绑定。适用条件：文件损坏、字段变更或手工加宽权限。
        子功能：核对格式、大小、身份、类型、范围和当前签发版。不适用条件：恶意同机进程。
        """
        dsh_binding.prepare(self.path, **self.fields)
        text = self.path.read_text("utf8")
        for value in [
            text + "\n",
            " " * (dsh_binding.LIMIT + 1),
            text[:-1] + ',"write":false}',
            *[
                canonical(dict(loads(text), **delta))
                for delta in (
                    dict(extra="unknown"),
                    dict(session="b"),
                    dict(stamp="0" * 64),
                    dict(format="unknown"),
                    dict(write=1),
                    dict(recordScope="session:b"),
                )
            ],
        ]:
            self.path.write_bytes(value.encode("utf8"))
            with self.assertRaises(Rejected):
                dsh_binding.descriptor(self.path)

    def test_prepare_command(self):
        """功能名：核对命令入口。适用条件：模拟已安装 MCP，命令只生成条目。
        子功能：重读同一文件产生相同结果，重复创建报错不泄露参数。不适用条件：原生装载。
        """
        base = ["--dsh-root", str(self.root), "--binding", str(self.path)]
        args = [
            "prepare",
            *base,
            "--home",
            str(self.home),
            "--account",
            "home",
            "--subject",
            "owner",
            "--session",
            "a",
            "--scope",
            "session:a",
            "--write",
        ]
        with patch.dict(
            sys.modules,
            {
                "mcp.server.lowlevel": Mock(),
                "mcp.server.stdio": Mock(),
            },
        ):
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(dsh_bridge.main(args), 0)
            with redirect_stdout(io.StringIO()) as again:
                self.assertEqual(dsh_bridge.main(["profile", *base]), 0)
            with redirect_stderr(io.StringIO()) as err:
                self.assertEqual(dsh_bridge.main(args), 2)
            self.assertNotIn(str(self.home), err.getvalue())
            self.assertEqual(out.getvalue(), again.getvalue())
            self.assertIs(loads(out.getvalue())["config"]["write"], True)
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                dsh_bridge.main([*args[:-1], "--w"])

    def test_changed_during_prepare(self):
        """功能名：拒绝交付中途被调换的条目。适用条件：准备与复核之间换成另一份合格绑定。
        子功能：核对原始意图和读回字节摘要，失败不打印配置。不适用条件：单凭时间判断文件变化。
        """
        args = [
            "prepare",
            "--dsh-root",
            str(self.root),
            "--binding",
            str(self.path),
            "--home",
            str(self.home),
            "--account",
            "home",
            "--subject",
            "owner",
            "--session",
            "a",
            "--scope",
            "project:P",
        ]
        prepare = dsh_binding.prepare

        def replace(path, **params):
            """功能名：模拟并发替换。适用条件：本机合成授权。
            子功能：换成同一读者的另一可读范围。不适用条件：真实用户资料。
            """
            expected = prepare(path, **params)
            data = loads(path.read_bytes())
            data["recordScope"] = "session:a"
            path.write_bytes(canonical(data).encode("utf8"))
            return expected

        with (
            patch.dict(
                sys.modules, {"mcp.server.lowlevel": Mock(), "mcp.server.stdio": Mock()}
            ),
            patch.object(dsh_binding, "prepare", replace),
            redirect_stdout(io.StringIO()) as out,
            redirect_stderr(io.StringIO()) as err,
        ):
            self.assertEqual(dsh_bridge.main(args), 2)
        self.assertFalse(out.getvalue())
        self.assertIn("改变", err.getvalue())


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
