"""门户 #1216。只用隔离的 DSH 配置和合成命令，验证重排与更改设置的区别。"""
import json
from importlib.util import find_spec
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from lingshu.adapters import assistant, connection, persona_binding
from lingshu.adapters.persona_status import LinkState
from lingshu.adapters.instance import open_instance


@skipUnless(find_spec("yaml"), "DSH settings depend on PyYAML")
class DshProfileFormat(TestCase):
    def setUp(self):
        """功能名：生成测试连接。适用条件：受管 DSH 直连。
        子功能：包括中文、空格、井号和插入项后的其他配置。不适用条件：不访问已安装的助手。
        """
        adapter = "file:///qa/dsh_chat.mjs"
        self.entry = dict(command=r"C:\程序 #1\lingshu-mcp.exe",
                          args=["--connection-file", r"C:\临时\cordis.patch.yml", "--dsh-adapter", adapter,
                                "--instance", r"C:\资料 库"])
        self.other = '# 其他插件请保留\n- id: extra\n  config: !!js "other"\n'
        self.base = "# 文件说明\n" + self.other
        self.doc = assistant.inspect("dsh", self.base).insert("dsh", self.entry)

    def reflow(self, doc, *, block=False):
        """功能名：只重排单条受管记录。适用条件：灵枢生成的块序列。
        子功能：模拟多行流式和块式写回。不适用条件：不重新序列化其他插件。
        """
        import yaml

        line = next(s for s in doc.splitlines() if s.startswith("- {"))
        row = json.loads(line[2:])
        if block:
            value = yaml.safe_dump([row], allow_unicode=True, width=4096).rstrip()
        else:
            value = "- " + json.dumps(row, ensure_ascii=False, indent=4, sort_keys=True).replace("\n", "\n  ")
        return doc.replace(line, value)

    def test_layout(self):
        """功能名：相同服务仍可识别和移除。适用条件：多行、换行符、块式、键序与引号改变。
        子功能：验证周边原文、后来新增的注释以及再次连接。不适用条件：不把外部批注归为受管内容。
        """
        for block in (False, True):
            for base in (None, "", "- id: other\n", "\ufeff" + self.base):
                with self.subTest(block=block, base=base):
                    origin = assistant.inspect("dsh", base).insert("dsh", self.entry)
                    formatted = self.reflow(origin, block=block).replace("\n", "\r\n")
                    doc = assistant.inspect("dsh", formatted)
                    self.assertTrue(doc.managed)
                    self.assertEqual(doc.entry, self.entry)
                    self.assertEqual(doc.base, base and base.replace("\n", "\r\n"))
                    new = assistant._verified(doc, self.entry, "dsh")
                    self.assertEqual(assistant.inspect("dsh", new), doc)
        text = self.reflow(self.doc, block=True).replace("- id: extra", "\n# 新备注\n- id: extra")
        self.assertEqual(assistant.inspect("dsh", text).base, self.base.replace("- id", "\n# 新备注\n- id"))
        self.assertIsNone(assistant.inspect("dsh", self.reflow(
            assistant.inspect("dsh", None).insert("dsh", self.entry)).rstrip()).base)

    def test_flow(self):
        """功能名：处理 DSH 对行内列表的缩进。适用条件：原文件以方括号包住多条补丁或空列表。
        子功能：验证仅有一项时没有尾逗号，另有配置时保留相邻项。不适用条件：不跨越列表边界。
        """
        for tail in ("", '  { "id": "more" }\n'):
            original = assistant.inspect("dsh", "[]").insert("dsh", self.entry)
            _, marker, row, _ = original.splitlines()
            value = json.dumps(json.loads(row.rstrip(",")), indent=4).replace("\n", "\n  ")
            formatted = "[\n  " + marker + "\n  " + value + ("," if tail else "") + "\n" + tail + "]\n"
            doc = assistant.inspect("dsh", formatted)
            self.assertTrue(doc.managed)
            self.assertEqual(doc.entry, self.entry)
            self.assertEqual(doc.base, "[\n" + tail + "]\n")

    def test_tampering(self):
        """功能名：拒绝含义或归属变化。适用条件：受管标记仍在的 DSH 配置。
        子功能：覆盖程序、参数、额外字段、重复键、另一服务、标记错位及语法歧义。不适用条件：不执行标签。
        """
        raw = self.reflow(self.doc)
        token = '"serverName": "lingshu"'
        for original, changed in (
            ("lingshu-mcp.exe", "other.exe"), ("资料 库", "另一库"), ("--instance", "--elsewhere"),
            ("dsh_chat.mjs", "other.mjs"), ("lingshu-mcp\"", "another\""), ("stdio", "http"),
            (token, '"serverName": "other"'), (token, token + ', "extra": 1'), (token, token + ", " + token),
            (token, '"serverName": !!js "lingshu"'), (token, '"serverName": &server "lingshu"'),
            ("- {", "- id: other\n- {"), ("- {", "- { # 非程序生成的批注"),
            ("v1 keep ", "v1 new "), ("# >>>", "# >>> Lingshu MCP v1 keep old\n# >>>"),
        ):
            with self.subTest(change=changed):
                self.assertIn(original, raw)
                with self.assertRaises(ValueError):
                    assistant.inspect("dsh", raw.replace(original, changed, 1))
        with self.assertRaises(ValueError):
            assistant.inspect("dsh", raw + '- id: lingshu-mcp\n')
        unmarked = "\n".join(line for line in raw.splitlines() if "# >>>" not in line)
        self.assertFalse(assistant.inspect("dsh", unmarked).managed)
        codex = assistant.inspect("codex", None).insert("codex", self.entry)
        with self.assertRaises(ValueError):
            assistant.inspect("codex", codex.replace("command =", "command  ="))

    def test_binding(self):
        """功能名：运行中的助手和工作台复核同一连接。适用条件：仅使用测试目录与当前解释器的文件标识。
        子功能：检查不写回、旧操作过期、丢失绑定、断开保留其他项。不适用条件：不运行测试文件内的命令。
        """
        folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        root, home = folder / "instance", folder / "dsh"
        store = open_instance(root, create=True)
        home.mkdir()
        path = home / "cordis.patch.yml"
        path.write_bytes(self.base.encode())
        entry = dict(command=sys.executable, args=["--instance", str(root)])
        self.enterContext(patch.dict("os.environ", DSH_HOME=str(home)))
        self.enterContext(patch.object(connection, "default_home", return_value=root))
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        self.enterContext(patch.object(assistant, "host_entry", return_value=entry))

        def act(action, **params):
            """功能名：从受管入口发起请求。适用条件：本用例的独立实例。
            子功能：指定操作和当前请求凭据。不适用条件：不提供自定目录。
            """
            return assistant.setup(root, dict(host="dsh", action=action, **params))

        old = act("connect")
        self.assertEqual(old["state"], "ready")
        raw = self.reflow(assistant._read(path)).encode()
        path.write_bytes(raw)
        linked = assistant._linked(entry, path)
        self.enterContext(patch.object(sys, "argv", [sys.executable, *linked["args"]]))
        self.assertTrue(assistant.linked(path, "dsh", root))
        current = act("status")
        self.assertEqual(current["state"], "ready")
        self.assertEqual(act("disconnect", stamp=old["stamp"])["state"], "changed")
        self.assertEqual(path.read_bytes(), raw)
        binding = path.with_name(".lingshu-dsh-binding.json")
        previous = binding.read_bytes()
        persona_binding.update(path, "dsh", [[0, "a" * 64]])
        self.assertEqual(act("status")["state"], "conflict")
        self.assertEqual(path.read_bytes(), raw)
        binding.write_bytes(previous)
        self.assertEqual(act("disconnect", stamp=current["stamp"])["state"], "available")
        self.assertFalse(assistant.linked(path, "dsh", root))
        self.assertEqual(path.read_bytes(), self.base.encode())
        other = folder / "other"
        open_instance(other, create=True)
        with persona_binding.changing(path, "dsh", other, replaced=True):
            pass
        at = persona_binding.millis() + 5000
        with patch.object(persona_binding, "millis", return_value=at):
            with persona_binding.changing(path, "dsh", root, replaced=True):
                pass
            path.write_bytes(raw)
            link = LinkState(root, "dsh", path)
            meta = {"lingshu/created": at + 1}
            self.assertTrue(persona_binding.allowed(link, store, meta))
            binding.unlink()
            self.assertFalse(persona_binding.allowed(link, store, meta))
            self.assertFalse(binding.exists())
