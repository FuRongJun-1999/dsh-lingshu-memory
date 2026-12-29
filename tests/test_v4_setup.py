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
                    args = self.entry["args"].copy()
                    args[-2:-2] = ["--connection-file",str(self.codex),"--codex"]
                    self.assertEqual(tomllib.loads(before.decode())["mcp_servers"]["lingshu"], dict(self.entry, args=args))
                else:
                    import yaml
                    row, = yaml.safe_load(before)[0]["insert"]
                    url = Path(assistant.__file__).with_name("dsh_chat.mjs").resolve().as_uri()
                    args = self.entry["args"].copy()
                    args[-2:-2] = ["--connection-file",str(self.dsh),"--dsh-adapter", url]
                    self.assertEqual(row["name"], url)
                    self.assertEqual(row["config"], dict(serverName="lingshu", transport="stdio",
                                                         command=self.entry["command"], args=args))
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

    def web_profile(self, web):
        """功能名：生成本人安装的 DSH 网页标记。适用条件：新建的临时测试目录。
        子功能：对照 Windows 默认归属，在创建时明确指定当前账户，验证所有标记。不适用条件：不接管已有文件或改变系统权限。
        """
        from lingshu.adapters import dsh_home

        self.assertTrue(web.resolve().is_relative_to(self.base))
        folders = (web.parent.parent, web.parent, web)
        meta = {"name": "dsh-profile-web", "dsh": {"profile": {"bundles": ["web"]}}}
        files = {web / "package.json": json.dumps(meta).encode(), web / "cordis.yml": b"- id: app\n"}
        if os.name == "nt":
            from contextlib import closing
            import win32api
            import win32file
            import win32security as security

            with closing(security.OpenProcessToken(win32api.GetCurrentProcess(), 8)) as token:
                user, _ = security.GetTokenInformation(token, security.TokenUser)
            # 提权测试机创建的目录可能默认归管理员组。这个对照仍须按真实所有者判定。
            control = folders[0].with_name("默认归属对照")
            comparison = control / "profiles/web"
            comparison.mkdir(parents=True)
            for path, raw in files.items():
                (comparison / path.name).write_bytes(raw)
            descriptor = security.GetNamedSecurityInfo(str(control), security.SE_FILE_OBJECT,
                                                       security.OWNER_SECURITY_INFORMATION)
            owner = descriptor.GetSecurityDescriptorOwner()
            admins = security.CreateWellKnownSid(security.WinBuiltinAdministratorsSid, None)
            with patch.object(dsh_home, "_locations", return_value=[(control, "对照")]):
                found = list(dsh_home.web_homes(self.root, assistant._read))
            self.assertEqual(found, [(control, "对照")] if owner == user else [])
            print("DSH control: current user =", owner == user, "administrators =", owner == admins,
                  "detected =", bool(found))
            attrs = security.SECURITY_ATTRIBUTES()
            attrs.SECURITY_DESCRIPTOR.SetSecurityDescriptorOwner(user, False)
            for folder in folders:
                win32file.CreateDirectory(str(folder), attrs)
            for path, raw in files.items():
                with closing(win32file.CreateFile(str(path), win32file.GENERIC_WRITE, 0, attrs,
                                                  win32file.CREATE_NEW, win32file.FILE_ATTRIBUTE_NORMAL, None)) as handle:
                    win32file.WriteFile(handle, raw)
        else:
            web.mkdir(parents=True)
            for path, raw in files.items():
                path.write_bytes(raw)
        self.assertTrue(dsh_home._owned((*folders, *files)))
        for path, raw in files.items():
            self.assertEqual(path.read_bytes(), raw)

    def independent(self, *, stale=False, owner=None):
        """功能名：建立独立网页版。适用条件：模拟图形程序未继承启动器的主目录。
        子功能：限定临时用户与网页标记的归属，按需还原误写默认版的受管段。不适用条件：不读取或写入真实 DSH。
        """
        self.enterContext(patch.dict(os.environ, {"USERPROFILE": str(self.base), "HOME": str(self.base),
                                                  "DSH_HOME": ""}))
        self.default = self.base / ".dsh/cordis.patch.yml"
        self.web = self.base / "dsh-home/cordis.patch.yml"
        self.profile = self.web.parent / "profiles/web"
        self.web_profile(self.profile)
        if stale:
            self.default.parent.mkdir()
            old = json.loads(configuration(owner or self.root))["mcpServers"]["lingshu"]
            old["command"] = str(self.base / "old" / "lingshu-mcp.exe")
            original = assistant.inspect("dsh", "# default\r\n")
            self.default.write_bytes(original.insert("dsh", old).encode())

    def test_separate_web_only_and_no_guess_after_change(self):
        """功能名：一键接到独立网页版。适用条件：只有一个启动器生成的网页环境。
        子功能：目标缺失、陈旧或伪造时不回落到默认版，复点不重复。不适用条件：不允许传入客户端路径。
        """
        self.independent()
        first, = self.call("dsh", "status")["choices"]
        self.assertEqual(first["state"], "available")
        self.assertNotIn(str(self.base), json.dumps(first, ensure_ascii=False))
        self.assertFalse(self.web.exists() or self.default.parent.exists())
        self.assertEqual(self.call("dsh")["state"], "changed")
        self.assertEqual(self.call("dsh", target="0"*64)["state"], "changed")
        self.assertEqual(self.call("dsh", owner=self.b, target=first["target"])["state"], "changed")
        with self.assertRaises(Rejected):
            self.call("dsh", target=str(self.web), path=str(self.web))
        with self.assertRaises(Rejected):
            self.call("codex", target=first["target"])
        ready = self.call("dsh", target=first["target"])
        self.assertEqual(ready["state"], "ready")
        original = self.web.read_bytes()
        self.assertEqual(self.call("dsh", target=first["target"]), ready)
        self.assertEqual(self.web.read_bytes(), original)
        self.assertFalse(self.default.parent.exists())
        self.assertEqual(self.call("dsh", "disconnect", stamp=ready["stamp"],
                                   target=first["target"])["state"], "available")
        (self.profile / "cordis.yml").unlink()
        self.assertEqual(self.call("dsh", target=first["target"])["state"], "changed")
        self.assertFalse(self.web.exists() or self.default.parent.exists())

    def test_lost_web_marker_preserves_rollback_target(self):
        """功能名：快捷回退仍能定位消失的网页标记。适用条件：曾通过工作台接上独立版。
        子功能：验证实际受管位置可复核，新发现的默认位置不创建设置。不适用条件：不改动系统中的 DSH。
        """
        from lingshu.adapters import quick_upgrade, transition
        from lingshu.adapters.journal import local_store

        self.independent()
        old, dest = self.base / "old", self.base / "quick"
        old.mkdir()
        local_store(old, create=True)
        quick_upgrade.prepare(old, dest, quick_upgrade.review(old))
        root = transition.activate(old, dest)["path"]
        item, = assistant.setup(root, dict(host="dsh", action="status"))["choices"]
        ready = assistant.setup(root, dict(host="dsh", action="connect", target=item["target"]))
        self.assertEqual(ready["state"], "ready")
        self.assertTrue(self.web.is_file())
        (self.profile / "cordis.yml").unlink()
        self.assertNotIn("choices", assistant.setup(root, dict(host="dsh", action="status")))
        transition.rollback(old, dest)
        self.assertTrue(quick_upgrade.finish(dest))
        self.assertFalse(self.web.exists() or self.default.exists())

    def test_repair_old_default_then_retire(self):
        """功能名：修复同人格的错位连接。适用条件：旧试用包已写入默认版。
        子功能：确认前不写，保留两个位置的其他设置，冻结后撤回独立版连接。不适用条件：不操作实际升级。
        """
        self.independent(stale=True)
        before = self.default.read_bytes()
        patch_file = self.profile / "cordis.patch.yml"
        patch_file.write_bytes(b"- id: profile\n")
        self.web.write_bytes(b"# custom\n")
        first, default = self.call("dsh", "status")["choices"]
        self.assertEqual((first["state"], default["state"]), ("repair", "moved"))
        self.assertEqual(self.default.read_bytes(), before)
        self.assertEqual(self.web.read_bytes(), b"# custom\n")
        token = dict(target=first["target"], stamp=first["stamp"])
        self.assertEqual(self.call("dsh", "repair", **token)["state"], "ready")
        self.assertEqual(self.default.read_bytes(), b"# default\r\n")
        self.assertEqual(self.web.read_bytes().count(b"lingshu-mcp\""), 1)
        self.assertEqual(self.call("dsh", "repair", **token)["state"], "changed")
        first, default = self.call("dsh", "status")["choices"]
        self.assertEqual((first["state"], default["state"]), ("ready", "available"))
        (self.root / "v4-frozen.json").write_bytes(b"{}")
        assistant.retire(self.root)
        self.assertEqual(self.web.read_bytes(), b"# custom\n")
        self.assertEqual(patch_file.read_bytes(), b"- id: profile\n")
        self.assertFalse(self.codex.exists())

    def test_repair_protect_other_owner_manual_and_profile(self):
        """功能名：防止跨人格搬移。适用条件：默认版有其他人格、自建服务或网页重名。
        子功能：只显示各自可行的动作，不同实例的凭据不可混用。不适用条件：不替用户解决自建配置冲突。
        """
        self.independent(stale=True, owner=self.base / "人格 乙")
        before = self.default.read_bytes()
        first, default = self.call("dsh", "status")["choices"]
        self.assertEqual((first["state"], default["state"]), ("available", "elsewhere"))
        self.assertEqual(self.call("dsh", "repair", target=first["target"], stamp=default["stamp"])["state"],
                         "changed")
        self.assertEqual(self.default.read_bytes(), before)
        self.default.write_bytes(b"- id: unrelated\n")
        first, default = self.call("dsh", "status")["choices"]
        self.assertEqual((first["state"], default["state"]), ("available", "available"))
        foreign = b"- id: mcp-manager\n  config: {servers: {lingshu: {}}}\n"
        (self.profile / "cordis.patch.yml").write_bytes(foreign)
        self.assertEqual(self.call("dsh", target=first["target"])["state"], "conflict")
        self.assertEqual(self.default.read_bytes(), b"- id: unrelated\n")
        self.assertFalse(self.web.exists())

    def test_repair_stale_locks_and_undo(self):
        """功能名：处理接入期间的冲突。适用条件：旧位置被改、目标被占用或撤旧失败。
        子功能：复查双快照，模拟第二步失败，验证逐字回滚。不适用条件：不运行并行压力测试。
        """
        self.independent(stale=True)
        before = self.default.read_bytes()
        item = self.call("dsh", "status")["choices"][0]
        token = dict(target=item["target"], stamp=item["stamp"])
        for file in (self.web, self.default):
            original = file.read_bytes() if file.exists() else None
            file.write_bytes((original or b"") + b"# changed\n")
            self.assertEqual(self.call("dsh", "repair", **token)["state"], "changed")
            self.assertTrue(file.read_bytes().endswith(b"# changed\n"))
            if original is None:
                file.unlink()
            else:
                file.write_bytes(original)
            lock = file.with_name(file.name + ".lock")
            lock.write_bytes(b"99\n")
            self.assertEqual(self.call("dsh", "repair", **token)["state"], "busy")
            self.assertEqual(lock.read_bytes(), b"99\n")
            lock.unlink()
        save = assistant._save

        def fail_old(path, *args):
            """功能名：注入撤旧失败。适用条件：目标已经写入。
            子功能：仅让原位置拒绝写入。不适用条件：不修改真实权限。
            """
            if path == self.default:
                raise OSError("fixture")
            save(path, *args)

        with patch.object(assistant, "_save", fail_old):
            self.assertEqual(self.call("dsh", "repair", **token)["state"], "unavailable")
        self.assertFalse(self.web.exists())
        self.assertEqual(self.default.read_bytes(), before)
        self.assertEqual(self.call("dsh", "repair", **token)["state"], "ready")

    def test_explicit_home_and_untrusted_markers(self):
        """功能名：优先遵循明确指定的 DSH。适用条件：同时存在独立安装或无效标记。
        子功能：显式主目录不探测，拒绝非本人、异常链接和非 DSH 环境。不适用条件：不读取脚本内容。
        """
        self.independent()
        with patch.dict(os.environ, {"DSH_HOME": str(self.dsh.parent)}), \
                patch.object(assistant, "web_homes", side_effect=AssertionError):
            self.assertEqual(self.call("dsh")["state"], "ready")
            self.assertTrue(self.dsh.exists())
        with patch("lingshu.adapters.dsh_home._owned", return_value=False):
            self.assertEqual(self.call("dsh", "status"), {"state": "available"})
        manifest = self.profile / "package.json"
        manifest.write_bytes(b'{"name":"other"}')
        self.assertEqual(self.call("dsh", "status"), {"state": "available"})
        os.link(manifest, self.base / "alias")
        self.assertEqual(self.call("dsh", "status"), {"state": "unavailable"})
        self.assertFalse(self.default.exists() or self.web.exists())

    def test_multi_web_choice_bound_to_path(self):
        """功能名：多套网页版按按钮区分。适用条件：两个独立主目录和一套默认版。
        子功能：只改所点位置，两个相同连接也不能套用断开确认，只移除所选服务。不适用条件：不依靠文件时间猜用途。
        """
        self.independent(stale=True)
        second = self.base / "other/dsh-home/cordis.patch.yml"
        web = second.parent / "profiles/web"
        second.parent.parent.mkdir()
        self.web_profile(web)
        locations = [(self.web.parent, "D 盘网页版"), (second.parent, "E 盘网页版")]
        with patch("lingshu.adapters.dsh_home._locations", return_value=locations):
            first, other, default = self.call("dsh", "status")["choices"]
            self.assertNotEqual(first["target"], other["target"])
            self.assertEqual(self.call("dsh", "repair", stamp=other["stamp"], target=first["target"])["state"],
                             "changed")
            self.assertFalse(self.web.exists() or second.exists())
            self.assertEqual(self.call("dsh", "repair", stamp=first["stamp"], target=first["target"])["state"],
                             "ready")
            self.assertTrue(self.web.is_file())
            self.assertFalse(second.exists())
            ready = self.call("dsh", target=other["target"])
            entries = []
            for selected in (self.web, second):
                doc = assistant.inspect("dsh", selected.read_text(encoding="utf8"))
                self.assertTrue(doc.managed)
                args = doc.entry["args"]
                at = args.index("--connection-file")
                self.assertEqual(args[at+1], str(selected))
                entries.append((doc.entry["command"], args[:at]+args[at+2:]))
            self.assertEqual(entries[0], entries[1])
            self.assertEqual(self.call("dsh", "disconnect", stamp=ready["stamp"], target=first["target"])["state"],
                             "changed")
            self.assertEqual(self.call("dsh", "disconnect", stamp=ready["stamp"], target=other["target"])["state"],
                             "available")
            self.assertTrue(self.web.is_file())
            self.assertFalse(second.exists())
