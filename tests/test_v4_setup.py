"""接入助手的受控实测。所有路径指向临时配置和合成实例。"""
from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
import tomllib
import unittest
from unittest.mock import patch

from lingshu.adapters import assistant
from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.kernel import Rejected
from lingshu.persona import Persona


@unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires the MCP and DSH setup extras")
class SetupTests(unittest.TestCase):
    def setUp(self):
        """功能名：准备两个人格。适用条件：独立临时目录。
        子功能：覆盖两款助手的根目录并创建合成实例。不适用条件：不碰本机助手配置。
        """
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="灵枢 安装 "))).resolve()
        self.dsh = self.base / "助手 DSH" / "cordis.patch.yml"
        self.codex = self.base / "助手 Codex" / "config.toml"
        self.enterContext(patch.dict(os.environ, {
            "DSH_HOME": str(self.dsh.parent), "CODEX_HOME": str(self.codex.parent),
        }))
        self.root = self.base / "人格 甲"
        self.a = Persona(open_instance(self.root, create=True))
        self.b = Persona(open_instance(self.base / "人格 乙", create=True))
        self.entry = json.loads(configuration(self.root))["mcpServers"]["lingshu"]

    def call(self, host, action="connect", owner=None, **kwargs):
        """功能名：从工作台调用。适用条件：两项固定助手之一。
        子功能：传选择与确认凭据。不适用条件：不模拟助手端调用。
        """
        return (owner or self.a).local("assistant", dict(host=host, action=action, **kwargs))

    def test_first_click_idempotent_and_undo(self):
        """功能名：核对一键接入。适用条件：两端尚无配置。
        子功能：只写所选助手，对照统一参数，重试不改字节，可精确撤销。不适用条件：不代替真实客户端。
        """
        for host, path in (("codex", self.codex), ("dsh", self.dsh)):
            with self.subTest(host=host):
                self.assertEqual(self.call(host, "status"), {"state": "available"})
                self.assertFalse(path.parent.exists())
                connected = self.call(host)
                self.assertEqual(connected["state"], "ready")
                self.assertFalse((self.codex if host == "dsh" else self.dsh).exists())
                before = path.read_bytes()
                if host == "codex":
                    self.assertEqual(tomllib.loads(before.decode())["mcp_servers"]["lingshu"], self.entry)
                else:
                    import yaml
                    row, = yaml.safe_load(before)[0]["insert"]
                    self.assertEqual(row["name"], "@deepseek-ai/dsh-mcp-client")
                    self.assertEqual(row["config"], dict(serverName="lingshu", transport="stdio", **self.entry))
                self.assertEqual(self.call(host), connected)
                self.assertEqual(path.read_bytes(), before)
                self.assertEqual(self.call(host, "disconnect", stamp=connected["stamp"]), {"state": "available"})
                self.assertFalse(path.exists())
        self.assertEqual(self.a.dashboard()["mode"], "ask")

    def test_original_files_and_afterwards(self):
        """功能名：保留原有助手设置。适用条件：多种格式、特殊字符和其他服务。
        子功能：覆盖换行、注释、空文档、行内补丁、动态标记和安装后的追加设置。不适用条件：不执行配置中的命令。
        """
        for host, path, sample in (
            ("codex", self.codex, ""),
            ("codex", self.codex, '# 私有\r\n[mcp_servers.other]\r\ncommand = "old"'),
            ("codex", self.codex, '\ufeff# 本地\n[features]\nquiet = true\n'),
            ("dsh", self.dsh, "# 仅有注释"),
            ("dsh", self.dsh, "[]\r\n"),
            ("dsh", self.dsh, '[{"id":"base","config":{"k":"user"}}]\n'),
            ("dsh", self.dsh, "\ufeff# 备注\r\n---\r\n- id: app\r\n  config: !!js '1+1'\r\n...\r\n"),
            ("dsh", self.dsh, "- id: mcp-manager\n  config:\n    servers:\n      old: {command: old}"),
        ):
            with self.subTest(host=host, sample=sample):
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(sample.encode())
                ready = self.call(host)
                self.assertEqual(ready["state"], "ready")
                self.assertEqual(self.call(host, "status"), ready)
                self.assertEqual(self.call(host, "disconnect", stamp=ready["stamp"]), {"state": "available"})
                self.assertEqual(path.read_bytes(), sample.encode())

        self.codex.write_bytes(b"# before\n")
        ready = self.call("codex")
        extra = b'[mcp_servers.other]\ncommand = "stay"\n'
        self.codex.write_bytes(self.codex.read_bytes() + extra)
        self.assertEqual(self.call("codex", "disconnect", stamp=ready["stamp"])["state"], "changed")
        ready = self.call("codex", "status")
        self.call("codex", "disconnect", stamp=ready["stamp"])
        self.assertEqual(self.codex.read_bytes(), b"# before\n" + extra)

    def test_codex_native_table_edits(self):
        """功能名：兼容 Codex 新建其他服务。适用条件：行内表、空表及换行规范化。
        子功能：模拟宿主新增服务、变换行尾，确认同名保护和断开不影响其他服务。不适用条件：不以文本模拟代替客户端复验。
        """
        self.codex.parent.mkdir()
        for original in ('mcp_servers = {}\n', '\ufeff"mcp_servers" = { old = {command="a"} } # 用户项\n',
                         'mcp_servers = {old={command="a"}}\n[features]\nplugins = false\n'):
            with self.subTest(original=original):
                self.codex.write_bytes(original.encode())
                ready = self.call("codex")
                self.assertEqual(ready["state"], "ready")
                self.assertEqual(self.call("codex", "disconnect", stamp=ready["stamp"])["state"], "available")
                self.assertEqual(self.codex.read_bytes(), original.encode())
        self.codex.write_bytes(b'# keep\r\n[features]\r\nplugins = false\r\n')
        self.call("codex")
        extra = '\n[mcp_servers.another]\ncommand = "user"\n'
        text = self.codex.read_text(encoding="utf-8")
        at = text.index("\n", text.index("args = ")) + 1
        self.codex.write_bytes((text[:at] + extra + text[at:]).encode())
        current = self.call("codex", "status")
        self.assertEqual(current["state"], "ready")
        self.call("codex", "disconnect", stamp=current["stamp"])
        self.assertEqual(self.codex.read_bytes(), ('# keep\n[features]\nplugins = false\n' + extra).encode())

    def test_codex_external_remove_and_reconnect(self):
        """功能名：复原 Codex 主动移除后的接入。适用条件：客户端删除行内表项但保留表前注释。
        子功能：允许重连，残余位置含其他服务时仍原样保留。不适用条件：不把手动修改程序当作移除。
        """
        self.codex.parent.mkdir()
        base = 'mcp_servers = {other = {command = "keep"}} # 自有\n'
        self.codex.write_bytes(base.encode())
        self.assertEqual(self.call("codex")["state"], "ready")
        marker = self.codex.read_bytes().splitlines(keepends=True)[0]
        self.codex.write_bytes(marker + base.encode())
        self.assertEqual(self.call("codex", "status"), {"state": "available"})
        self.assertEqual(self.codex.read_bytes(), marker + base.encode())
        ready = self.call("codex")
        self.assertEqual(ready["state"], "ready")
        self.call("codex", "disconnect", stamp=ready["stamp"])
        self.assertEqual(self.codex.read_bytes(), base.encode())

    def test_switch_or_repair_requires_current_confirmation(self):
        """功能名：更换人格与升级修复。适用条件：只操作本工具生成的原样服务。
        子功能：确认令牌绑定当前设置，旧页面和旧人格不能误断开。不适用条件：不读写记忆正文。
        """
        for host, path in (("codex", self.codex), ("dsh", self.dsh)):
            with self.subTest(host=host):
                first = self.call(host)
                before = path.read_bytes()
                other = self.call(host, owner=self.b)
                self.assertEqual(other["state"], "elsewhere")
                self.assertEqual(self.call(host, "disconnect", self.b, stamp=other["stamp"])["state"], "changed")
                self.assertEqual(self.call(host, "switch", self.b, stamp="0"*64)["state"], "changed")
                self.assertEqual(path.read_bytes(), before)
                ready = self.call(host, "switch", self.b, stamp=other["stamp"])
                self.assertEqual(ready["state"], "ready")
                self.assertEqual(self.call(host, "disconnect", stamp=first["stamp"])["state"], "changed")
                self.assertEqual(self.call(host, "status")["state"], "elsewhere")
                with patch("lingshu.adapters.connection.sys.executable", str(self.base / "移动后" / "new.exe")):
                    old = self.call(host, "status", self.b)
                    self.assertEqual(old["state"], "moved")
                    self.assertEqual(self.call(host, "switch", self.b, stamp=old["stamp"])["state"], "ready")
                    self.assertIn(b"new.exe", path.read_bytes())
                self.assertEqual(self.a.dashboard()["mode"], "ask")

    def test_malformed_or_unmanaged_content_is_preserved(self):
        """功能名：保护已有设置与冲突。适用条件：重名、损坏和来源不明。
        子功能：拒绝覆盖，手工配置完全相同则复用，响应不含宿主设置。不适用条件：不要求人手动编辑设置。
        """
        for host, path, sample in (
            ("codex", self.codex, b'[mcp_servers.lingshu]\ncommand="private"\n'),
            ("codex", self.codex, b'[broken\n'),
            ("codex", self.codex, b'\x80'),
            ("dsh", self.dsh, b'- id: mcp-manager\n  config: {servers: {lingshu: {command: private}}}'),
            ("dsh", self.dsh, b'- {id: duplicate, id: other}'),
            ("dsh", self.dsh, b'- &recursive [*recursive]'),
            ("dsh", self.dsh, b'- id: lingshu-mcp\n  config: {}'),
            ("dsh", self.dsh, b'- {insert: [{config: {serverName: lingshu}}]}'),
            ("dsh", self.dsh, b'bad: ['),
        ):
            with self.subTest(host=host, sample=sample):
                path.parent.mkdir(exist_ok=True)
                path.write_bytes(sample)
                self.assertEqual(self.call(host), {"state": "conflict"})
                self.assertEqual(path.read_bytes(), sample)
        sample = configuration(self.root, "toml").encode()
        self.codex.write_bytes(sample)
        self.assertEqual(self.call("codex"), {"state": "existing"})
        self.assertEqual(self.call("codex", "disconnect", stamp="0"*64), {"state": "existing"})
        self.assertEqual(self.codex.read_bytes(), sample)

    def test_edited_block_profile_or_busy_file(self):
        """功能名：保护第三方改动。适用条件：外部编辑、其他组合已注册或正在写入。
        子功能：按原字节比对，确认不抢锁、不重复注册、不误删除。不适用条件：不测试压力或并发运行。
        """
        profile = self.dsh.parent / "profiles/web/cordis.patch.yml"
        profile.parent.mkdir(parents=True)
        profile.write_text("- id: mcp-manager\n  config: {servers: {lingshu: {}}}\n", encoding="utf-8")
        self.assertEqual(self.call("dsh"), {"state": "conflict"})
        self.assertFalse(self.dsh.exists())
        profile.write_text("- id: user\n", encoding="utf-8")
        for host, path in (("codex", self.codex), ("dsh", self.dsh)):
            path.parent.mkdir(exist_ok=True)
            lock = path.with_name(path.name + ".lock")
            lock.write_bytes(b"99\n")
            self.assertEqual(self.call(host), {"state": "busy"})
            self.assertEqual(lock.read_bytes(), b"99\n")
            lock.unlink()
            ready = self.call(host)
            modified = path.read_bytes().replace(b"--instance", b"--unexpected")
            path.write_bytes(modified)
            self.assertEqual(self.call(host, "disconnect", stamp=ready["stamp"]), {"state": "conflict"})
            self.assertEqual(path.read_bytes(), modified)

    def test_concurrent_editor_and_bad_paths(self):
        """功能名：核对受限写入。适用条件：外部修改、危险目录和链接。
        子功能：注入替换前变化和写入失败，拒绝相对位置、实例和硬链接。不适用条件：不改系统设置。
        """
        self.codex.parent.mkdir()
        self.codex.write_bytes(b"# original")
        original = assistant.atomic_write_text

        def change(*args, **kwargs):
            """功能名：模拟其他编辑器。适用条件：测试替换前检查。
            子功能：在提交前写入另一份合成设置。不适用条件：不启动并发写入。
            """
            self.codex.write_bytes(b"# newer")
            return original(*args, **kwargs)

        with patch.object(assistant, "atomic_write_text", change):
            self.assertEqual(self.call("codex"), {"state": "busy"})
        with patch.object(assistant, "atomic_write_text", side_effect=OSError):
            self.assertEqual(self.call("codex"), {"state": "unavailable"})
        self.assertEqual(list(self.codex.parent.iterdir()), [self.codex])
        self.assertEqual(self.codex.read_bytes(), b"# newer")
        for folder in ("relative", str(self.root), str(self.root / "bad"), str(self.root / "../bad")):
            with patch.dict(os.environ, {"DSH_HOME": folder}):
                self.assertEqual(self.call("dsh"), {"state": "unavailable"})
        alias = self.base / "other"
        os.link(self.codex, alias)
        self.assertEqual(self.call("codex"), {"state": "unavailable"})
        self.assertEqual(alias.read_bytes(), b"# newer")

    def test_only_local_with_a_closed_vocabulary(self):
        """功能名：限制接入入口。适用条件：非工作台调用与非法参数。
        子功能：拒绝模型调用、任意路径、命令和未确认的变更。不适用条件：不替代网页的来源检查。
        """
        with self.assertRaises(Rejected):
            self.a.agent("assistant", {"host": "dsh", "action": "connect"})
        for host, action, extra in (
            ("other", "connect", {}), ("codex", "write", {}), ("dsh", "disconnect", {}),
            ("codex", "switch", {}), ("codex", "connect", {"args": ["extra"]}),
            ("dsh", "connect", {"command": "other"}), ("dsh", "connect", {"path": str(self.codex)}),
            ("codex", "status", {"mode": "full"}), ("codex", "status", {"stamp": "0"*64}),
        ):
            with self.assertRaises(Rejected):
                self.call(host, action, **extra)
        self.assertFalse(self.codex.parent.exists() or self.dsh.parent.exists())
