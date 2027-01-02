"""DSH 直连与原生插件的共享入口。所有模拟写入都在本轮创建的临时目录。"""
from contextlib import contextmanager
from importlib.util import find_spec
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

from lingshu.adapters import assistant, connection, dsh_plugin
from lingshu.adapters.dsh_home import ENTRY, LOCAL, PLUGIN, alternate, enabled, plugin_target
from lingshu.adapters.instance import open_instance


@skipUnless(find_spec("yaml"), "requires DSH setup")
class Activation(TestCase):
    def setUp(self):
        """功能名：准备可点选的网页配置。适用条件：每次独立实例。
        子功能：以固定命令替代程序定位，其他读写、锁及绑定沿真实路径执行。不适用条件：不调用任何模型或实际助手。
        """
        self.work = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.work / "instance"
        open_instance(self.root, create=True)
        self.home = self.work / "dsh"
        self.profile = self.home / "profiles/web"
        self.profile.mkdir(parents=True)
        self.config = self.profile / "cordis.patch.yml"
        self.side = self.profile / LOCAL / self.config.name
        self.manifest = self.profile / "package.json"
        self.meta = dict(name="dsh-profile-web", private=True, dsh=dict(profile=dict(bundles=[PLUGIN])),
                         dependencies={PLUGIN: "1.1.2", "existing": "1.0.0"})
        self.manifest.write_text(json.dumps(self.meta), "utf8")
        self.enabled = json.dumps([dict(id=ENTRY, disabled=False)])
        self.config.write_text(self.enabled, "utf8")
        self.entry = dict(command=str(self.work / "lingshu-mcp.exe"), args=["--instance", str(self.root)])
        self.enterContext(patch.object(sys, "frozen", True, create=True))
        self.enterContext(patch.object(connection, "default_home", return_value=self.root))
        self.enterContext(patch.object(assistant, "host_entry", return_value=self.entry))

    def test_manifest(self):
        """功能名：准确判断插件声明。适用条件：清单可能被第三方改写。
        子功能：比对错误类型、近似包名、空映射和唯一定义。不适用条件：不替包管理器修复清单。
        """
        for wrong in (PLUGIN, [PLUGIN], {PLUGIN: []}, {}, {PLUGIN + "-alt": "1"}, None):
            self.manifest.write_text(json.dumps(dict(self.meta, dependencies=wrong)), "utf8")
            self.assertFalse(enabled(self.profile, assistant._read))
            self.assertEqual(dsh_plugin.activate(self.profile), {"skip": True})
            self.assertFalse(self.side.exists())
        self.manifest.write_text(json.dumps(self.meta), "utf8")
        self.assertTrue(enabled(self.profile, assistant._read))
        for wrong in ('"text"', "[]", '{"dsh": "text"}', '{"dsh": {"profile": "text"}}',
                      '{"dsh": {"profile": {"bundles": "text"}}}'):
            self.manifest.write_text(wrong, "utf8")
            self.assertFalse(alternate(self.config, assistant._read))
            self.assertEqual(plugin_target(self.config, assistant._read), self.config)

    def test_late_direct_entry(self):
        """功能名：锁内复核直连及绑定。适用条件：预检后到取得编辑锁前。
        子功能：模拟外部编辑者更改主目录、配置或绑定，确认插件不会接管。不适用条件：不依赖线程调度顺序。
        """
        original = assistant._locked
        for dest in (self.config, self.home / self.config.name, self.config.with_name(".lingshu-dsh-binding.json")):
            before = assistant._read(dest)
            new = "{}" if dest.suffix == ".json" else assistant.inspect("dsh", before).insert("dsh", self.entry)

            @contextmanager
            def inject(path, where=dest, content=new):
                """功能名：插入编辑。适用条件：实际获取插件锁前。
                子功能：插入完整合成配置。不适用条件：不操作工作台目录。
                """
                if path == self.side:
                    where.write_bytes(content.encode("utf8"))
                with original(path):
                    yield

            with patch.object(assistant, "_locked", inject):
                self.assertEqual(dsh_plugin.activate(self.profile), {"skip": True})
            self.assertEqual(assistant._read(dest), new)
            self.assertFalse(self.side.exists())
            self.assertFalse(list(self.home.rglob("*.lock")))
            if before is None:
                dest.unlink()
            else:
                dest.write_bytes(before.encode("utf8"))

    def test_failed_revalidation(self):
        """功能名：失败只撤本次修改。适用条件：已落盘尚未回读。
        子功能：模拟停用、后来出现的直连和第三方改写。不适用条件：不覆盖另一方内容。
        """
        original = assistant._save
        direct = assistant.inspect("dsh", self.enabled).insert("dsh", self.entry)
        for case in ("disable", "direct", "third"):
            self.config.write_text(self.enabled, "utf8")

            def changed(path, *args, test=case, **kwargs):
                """功能名：注入写后事件。适用条件：临时插件文件首次提交。
                子功能：模拟不遵守锁的其他编辑者。不适用条件：不拦截回退。
                """
                original(path, *args, **kwargs)
                if path == self.side and not kwargs.get("restoring"):
                    if test == "third":
                        path.write_text("[] # other", "utf8")
                    else:
                        self.config.write_text(direct if test == "direct" else "[]", "utf8")

            with patch.object(assistant, "_save", changed), self.assertRaises((ValueError, OSError)):
                dsh_plugin.activate(self.profile)
            self.assertEqual(assistant._read(self.side), "[] # other" if case == "third" else None)
            self.assertFalse(self.side.with_name(".lingshu-dsh-binding.json").exists())
            self.assertFalse(list(self.home.rglob("*.lock")))

    def test_direct_after_apply(self):
        """功能名：复现插件最后复核前的外部改写。适用条件：已完成安装动作但还未交付。
        子功能：只撤回刚写入的插件和首次绑定，保留后来者。不适用条件：不操作真实目录或助手。
        """
        direct = assistant.inspect("dsh", self.enabled).insert("dsh", assistant._linked(self.entry, self.config))
        apply = assistant._apply

        def late(*args, **kwargs):
            """功能名：插入最后一次变化。适用条件：受管保存已经成功。
            子功能：改写相邻入口。不适用条件：不接管原子写入。
            """
            result = apply(*args, **kwargs)
            self.config.write_bytes(direct.encode())
            return result

        with patch.object(assistant, "_apply", late), self.assertRaises(ValueError):
            dsh_plugin.activate(self.profile)
        self.assertFalse(self.side.exists() or self.side.with_name(".lingshu-dsh-binding.json").exists())
        self.assertEqual(self.config.read_bytes(), direct.encode())
        self.assertFalse(list(self.home.rglob("*.lock")))

    def test_retire_unlisted_side(self):
        """功能名：回退直连与未登记的插件。适用条件：同一人格的两个入口。
        子功能：核实不再复活，保留其他设置。不适用条件：不读冻结实例。
        """
        dsh_plugin.activate(self.profile)
        direct = assistant.inspect("dsh", self.enabled).insert("dsh", assistant._linked(self.entry, self.config))
        self.config.write_bytes(direct.encode())
        (self.root / "v4-frozen.json").write_bytes(b"{}")
        state = assistant._detach(self.root, self.config, "dsh", None, verify_only=False)
        self.assertEqual(state, "removed")
        self.assertEqual(assistant._read(self.config), self.enabled)
        self.assertTrue(self.config.with_name(".lingshu-dsh-binding.json").is_file())
        self.assertFalse(self.side.exists())
        self.assertTrue(dsh_plugin.activate(self.profile)["skip"])
