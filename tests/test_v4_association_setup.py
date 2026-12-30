"""仅临时用户目录。Codex 原生信任事件另在真实客户端实测。"""

from importlib.util import find_spec
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import tomllib
from unittest import TestCase, skipUnless
from unittest.mock import patch

from lingshu.adapters import assistant, codex_approval, codex_prompt, persona_launch
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_choices import private_link
from lingshu.adapters.personas import Directory
from lingshu.kernel import Rejected
from lingshu.persona import Persona


@skipUnless(find_spec("mcp"), "requires MCP SDK")
class Setup(TestCase):
    def setUp(self):
        """功能名：准备空白入口。适用条件：模拟声明核对成功，文件为真实临时副本。
        子功能：在两个实例间切换，保持日常设置隔离。不适用条件：不证明客户端加载成功。
        """
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.path = root / "合成 Codex" / "config.toml"
        self.path.parent.mkdir()
        self.enterContext(patch.dict(os.environ, {"CODEX_HOME": str(self.path.parent), "DSH_HOME": str(root / "dsh")}))
        self.a = Persona(open_instance(root / "a", create=True))
        self.b = Persona(open_instance(root / "b", create=True))
        self.enterContext(patch.object(persona_launch, "runtime", return_value=(root / "fake.exe",)))
        self.probe = self.enterContext(patch.object(codex_approval, "fingerprint", return_value="sha256:" + "a"*64))

    def do(self, action, previous=None, owner=None):
        """功能名：重放一次工作台选择。适用条件：此前快照或初始接入。
        子功能：只传按钮和确认版号。不适用条件：不直接写入绑定。
        """
        data = dict(host="codex", action=action)
        if previous:
            data["stamp"] = previous["stamp"]
        return (owner or self.a).local("assistant", data)

    def test_off_and_restore(self):
        """功能名：逐字撤回受管段。适用条件：空文件、无尾换行、行内服务和已有事件。
        子功能：联想仅在确认后激活，重连幂等，移除后恢复原文。不适用条件：不确认其他声明。
        """
        for sample in [b"", b"# hello", b'mcp_servers = { old = {command="old"} }\r\n',
                       b'[[hooks.UserPromptSubmit]]\n[[hooks.UserPromptSubmit.hooks]]\ntype="command"\ncommand="demo"\n']:
            with self.subTest(data=sample):
                self.path.write_bytes(sample)
                state = self.do("connect")
                raw = self.path.read_bytes()
                self.assertNotIn(codex_prompt.START.encode(), raw)
                on = self.do("associate", state)
                self.assertTrue(on["association"])
                after = self.path.read_bytes()
                self.assertEqual(self.do("connect"), on)
                self.assertEqual(self.path.read_bytes(), after)
                rules = tomllib.loads(after.decode())["hooks"]
                self.assertEqual(rules["UserPromptSubmit"][-1], codex_prompt.GROUP)
                key, = rules["state"]
                self.assertEqual(key, f"{self.path}:user_prompt_submit:{len(rules['UserPromptSubmit'])-1}:0")
                off = self.do("silence", on)
                self.assertEqual(raw, self.path.read_bytes())
                self.do("disconnect", self.do("associate", off))
                self.assertEqual(self.path.read_bytes(), sample)

    def test_existing_disabled_or_user_rule(self):
        """功能名：保留已有规则。适用条件：宿主停用、同名绑定或独立声明已存在。
        子功能：不启动探测程序，保留普通连接和原文。不适用条件：不接管其他插件。
        """
        for initial in ("[features]\nhooks=false", codex_prompt.RULE, "# keep"):
            with self.subTest(initial=initial):
                self.path.write_bytes(initial.encode())
                if initial == "# keep":
                    self.path.with_name("hooks.json").write_text(
                        '{"hooks":{"UserPromptSubmit":[{"hooks":[{"server":"lingshu","tool":"recall"}]}]}}')
                state = self.do("connect")
                saved = self.path.read_bytes()
                result = self.do("associate", state)
                self.assertEqual("disabled", result["association_error"])
                self.assertEqual(saved, self.path.read_bytes())
                self.do("disconnect", result)
        self.probe.assert_not_called()

    def test_consent_bound_to_snapshot(self):
        """功能名：防止过期选择、换人格继承与跨服务越权。适用条件：首次和二次接入。
        子功能：更改前后校验，自动刷新保留授权，另一人格须重新确认。不适用条件：不向 AI 开放设置。
        """
        state = self.do("connect")
        with self.path.open("ab") as f:
            f.write(b"\n# moved\n")
        self.assertEqual("changed", self.do("associate", state)["association_error"])
        self.probe.assert_not_called()
        state = self.do("associate", self.do("status"))
        self.assertTrue(state["association"])
        self.assertTrue(assistant.refresh_codex(self.a.store.path.parent, assistant.codex_key(self.a.store.path.parent)))
        self.assertTrue(self.do("status")["association"])
        switch = self.do("status", owner=self.b)
        current = self.do("switch", switch, self.b)
        self.assertNotIn("association", current)
        self.assertNotIn(codex_prompt.START, self.path.read_text("utf8"))
        with self.assertRaises(Rejected):
            self.a.local("assistant", dict(host="codex", action="associate", stamp=state["stamp"], path="elsewhere"))

    def test_probe_failure_or_modified(self):
        """功能名：核对失败保留连接。适用条件：未支持或模板已变动。
        子功能：不强行放行或改写未知设置。不适用条件：不执行外部文件。
        """
        state = self.do("connect")
        original = self.path.read_bytes()
        self.probe.side_effect = ValueError
        self.assertEqual("unsupported", self.do("associate", state)["association_error"])
        self.assertEqual(original, self.path.read_bytes())
        self.probe.side_effect = None
        on = self.do("associate", state)
        raw = self.path.read_bytes().replace(b'tool = "recall"', b'tool = "remember"')
        self.path.write_bytes(raw)
        self.assertEqual("conflict", self.do("disconnect", on)["state"])
        self.assertEqual(raw, self.path.read_bytes())

    def test_private_link(self):
        """功能名：独立入口单独选择。适用条件：同一人格还接有另一个助手目录。
        子功能：拒绝复用日常确认，核对开关和断开只影响自己的入口。不适用条件：不启动真实用户的客户端。
        """
        primary = self.do("connect")
        old = self.path.read_bytes()
        directory = Directory(self.a.store, Persona)
        link = private_link(self.a.store.path.parent, "codex")
        current = link.path.read_bytes()
        with self.assertRaises(Rejected):
            directory.request(self.a.store, dict(action="associate", key=link.key, stamp=primary["stamp"]))
        for action in ("associate", "silence", "associate"):
            stamp = link.summary()["approval_stamp"]
            directory.request(self.a.store, dict(action=action, key=link.key, stamp=stamp))
            self.assertEqual(action == "associate", link.summary()["association"])
            self.assertEqual(action == "silence", current == link.path.read_bytes())
            self.assertEqual(old, self.path.read_bytes())
        directory.request(self.a.store, dict(action="detach", key=link.key, confirmed=True))
        self.assertFalse(link.path.exists())
        self.assertEqual(old, self.path.read_bytes())

    def test_native_disable(self):
        """功能名：用户在宿主停用后保留连接。适用条件：原生声明状态新增 enabled。
        子功能：重开和刷新不得清除禁用，断开时还原原文。不适用条件：不改别的事件。
        """
        self.do("associate", self.do("connect"))
        marker = codex_prompt.END.encode()
        changed = self.path.read_bytes().replace(marker, b"enabled = false\n" + marker)
        self.path.write_bytes(changed)
        state = self.do("status")
        self.assertTrue(state["association_disabled"])
        self.assertEqual("ready", state["state"])
        self.assertEqual(self.path.read_bytes(), changed)
        self.assertTrue(assistant.refresh_codex(self.a.store.path.parent, assistant.codex_key(self.a.store.path.parent)))
        self.assertTrue(self.do("status")["association_disabled"])
        self.assertIn(b"enabled = false", self.path.read_bytes())
        self.do("disconnect", self.do("status"))
        self.assertFalse(self.path.exists())
