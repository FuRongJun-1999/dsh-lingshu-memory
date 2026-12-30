"""核对发行身份和启动器自动升级。只使用临时主目录和合成资料。"""
from datetime import UTC, datetime
from hashlib import sha256
from importlib.util import find_spec
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

from lingshu.adapters import assistant, transition
from lingshu.adapters.instance import PROJECT, open_instance
from lingshu.adapters.journal import local_store
from lingshu.adapters.release import VERSION
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona
from scripts import trial_release, windows_trial

ROOT = Path(__file__).resolve().parents[1]


class ReleaseTests(unittest.TestCase):
    def test_candidate_distinct_and_consistent(self):
        """功能名：拒绝再把单人格程序装成 1.0.9。适用条件：从工程检出运行。
        子功能：比对安装清单、两个命令行、桌面和插件声明。不适用条件：不代替安装后握手。
        """
        from lingshu.desktop import TITLE

        tag = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
        self.assertGreater(tuple(map(int, tag.split(".")[:3])), (1, 0, 9))
        self.assertEqual(VERSION, tag)
        self.assertIn(f" {tag} ", TITLE)
        for module in ("lingshu", "lingshu.persona_mcp"):
            text = subprocess.check_output([sys.executable, "-X", "utf8", "-B", "-m", module, "--version"],
                                           cwd=ROOT, encoding="utf8", timeout=30)
            self.assertEqual(text.strip().split()[-1], tag)
        manifest = json.loads((ROOT / "scripts/dsh_npm/package.json").read_text("utf8"))
        self.assertEqual(manifest["version"], tag)
        self.assertEqual([n for n in manifest["files"] if n.endswith(".whl")],
                         [f"lingshu_memory-{tag}-py3-none-any.whl"])
        self.assertIn(tag, (ROOT / "docs/V4_TRIAL.md").read_text("utf8").splitlines()[0])

    def test_no_test_driver_in_shipping_entry(self):
        """功能名：限制交付构建的入口。适用条件：检查本次打包脚本和产品入口。
        子功能：禁止联验开关、自动确认、测试模块或依赖测试目录的写入流程。不适用条件：不代替实包进程检查。
        """
        entry = (ROOT / "scripts/windows_trial.py").read_text(encoding="utf8")
        for marker in ("--v4-test-", "--v4-self-test", "unittest.mock", "askokcancel", "isolated_studio",
                       "isolated_upgrade", "first_use", "trial_home", "windows_qa", "LINGSHU_QA"):
            with self.subTest(name=marker):
                self.assertNotIn(marker, entry)
        self.assertNotIn("windows_qa", (ROOT / "scripts/v4_windows.py").read_text(encoding="utf8"))

    def test_bundle_requires_both_programs_assets_and_entry_check(self):
        """功能名：交付压缩包独立验收。适用条件：同版本、同源码字段且哈希全部重算的合成清单。
        子功能：删除必需项、替换任一程序或资源时拒绝，核对只向临时目录写两个固定文件。
        不适用条件：不执行合成程序，实际冻结程序另做 DSH 验收。
        """
        from zipfile import ZipFile
        from scripts import v4_bundle_check, v4_windows

        root = Path(self.enterContext(TemporaryDirectory()))
        archive = root / f"lingshu-{VERSION}-windows-x64.zip"
        guide = (ROOT / "docs/V4_TRIAL.md").read_text("utf8").split("\n\n[工作任务树]")[0]
        source = v4_windows.source_id()
        original = {"灵枢.exe": b"gui", "lingshu-mcp.exe": b"mcp", "LICENSE.txt": (ROOT / "LICENSE").read_bytes(),
                    "先读我.txt": guide.replace("**", "").replace("\x60", "").encode("utf-8-sig")}
        original.update({"_internal/lingshu/studio/" + path.name: path.read_bytes()
                         for path in (ROOT / "lingshu/studio").iterdir() if path.suffix in {".js", ".css", ".html"}})
        original["_internal/lingshu/adapters/dsh_chat.mjs"] = (ROOT / "lingshu/adapters/dsh_chat.mjs").read_bytes()
        checked = []

        def rebuild(contents):
            """功能名：生成自洽样本。适用条件：仅临时目录内的固定数据。
            子功能：同步更新配对摘要与文件清单。不适用条件：不使用已交付程序。
            """
            files = dict(contents)
            files["_internal/lingshu-mcp.sha256"] = sha256(files.get("lingshu-mcp.exe", b"")).hexdigest().encode()
            manifest = dict(format=1, version=VERSION, schema=PROJECT, source=source,
                            files={name: sha256(data).hexdigest() for name, data in files.items()})
            with ZipFile(archive, "w") as zipped:
                for name, data in files.items():
                    zipped.writestr(archive.stem + "/" + name, data)
                zipped.writestr(archive.stem + "/_internal/bundle.json", json.dumps(manifest))
            sidecar = sha256(archive.read_bytes()).hexdigest() + "  " + archive.name
            archive.with_suffix(".sha256").write_text(sidecar, encoding="utf8")

        def inspect(program):
            """功能名：记录被复核的程序。适用条件：不依赖 PyInstaller 的合成压缩包。
            子功能：核对临时位置、名称和原始内容。不适用条件：不替代实际字节码比对。
            """
            self.assertEqual({path.name for path in program.parent.iterdir()} - {"灵枢.exe", "lingshu-mcp.exe"}, set())
            checked.append(program)
            if program.read_bytes() != original[program.name]:
                raise ValueError("program mismatch")

        with patch.object(v4_windows, "check_entry", side_effect=inspect):
            for missing in ("灵枢.exe", "lingshu-mcp.exe", "_internal/lingshu/studio/index.html",
                            "_internal/lingshu/studio/persona.css",
                            "_internal/lingshu/adapters/dsh_chat.mjs"):
                with self.subTest(missing=missing), self.assertRaises((ValueError, AssertionError)):
                    rebuild({k: v for k, v in original.items() if k != missing})
                    v4_bundle_check.check(archive)
            with self.assertRaises(ValueError):
                rebuild({**original, "_internal/extra.EXE": b"not a real executable"})
                v4_bundle_check.check(archive)
            for name in ("灵枢.exe", "lingshu-mcp.exe", "_internal/lingshu/studio/persona.js",
                         "_internal/lingshu/adapters/dsh_chat.mjs"):
                with self.subTest(changed=name), self.assertRaises((ValueError, AssertionError)):
                    rebuild({**original, name: b"stale"})
                    v4_bundle_check.check(archive)
            checked.clear()
            rebuild(original)
            v4_bundle_check.check(archive)
            self.assertEqual([p.name for p in checked], ["灵枢.exe", "lingshu-mcp.exe"])
            self.assertFalse(any(p.exists() for p in checked))

    def test_dsh_chat_checked_in_npm_stage_and_portable(self):
        """功能名：随包适配器缺失或旧版时发行校验拒绝。适用条件：合成 wheel 与模拟冻结目录。
        子功能：npm staging 与便携包组装分别核对 dsh_chat.mjs 的存在和内容。
        不适用条件：不运行 PyInstaller 或冻结程序，Windows 实包另行验收。
        """
        from zipfile import ZipFile
        from scripts import stage_dsh_npm

        root = Path(self.enterContext(TemporaryDirectory()))
        paths = ("lingshu/__init__.py", "lingshu/adapters/release.py", "lingshu/persona_mcp.py",
                 "lingshu/dsh_bridge.py", "lingshu/dsh_diary.py", "lingshu/plugins/scene_filing.py",
                 "lingshu/adapters/dsh_plugin.mjs", "lingshu/adapters/dsh_session.mjs",
                 "lingshu/adapters/dsh_check.mjs", "lingshu/adapters/dsh_diary.mjs",
                 "lingshu/adapters/dsh_history.mjs", "lingshu/adapters/dsh_host.mjs",
                 "lingshu/adapters/dsh_chat.mjs")
        wheel = root / f"lingshu_memory-{VERSION}-py3-none-any.whl"
        for mode in ("missing", "stale", "ok"):
            with ZipFile(wheel, "w") as archive:
                archive.writestr(f"lingshu_memory-{VERSION}.dist-info/METADATA",
                                 f"Name: lingshu-memory\nVersion: {VERSION}\n")
                for name in paths:
                    if mode == "missing" and name.endswith("dsh_chat.mjs"):
                        continue
                    data = b"stale" if mode == "stale" and name.endswith("dsh_chat.mjs") \
                        else (ROOT / name).read_bytes()
                    archive.writestr(name, data)
            if mode == "ok":
                stage_dsh_npm.stage(wheel, root / "npm-out")
                self.assertTrue((root / "npm-out" / wheel.name).is_file())
            else:
                with self.subTest(stage=mode), self.assertRaises((ValueError, KeyError)):
                    stage_dsh_npm.stage(wheel, root / f"npm-{mode}")

        chat = (ROOT / "lingshu/adapters/dsh_chat.mjs").read_bytes()
        for mode in ("missing", "stale", "ok"):
            case = root / mode
            for name in ("scripts/windows_trial.py", "scripts/v4_windows.py", "docs/V4_TRIAL.md",
                         "pyproject.toml", "LICENSE"):
                target = case / name
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(b"fixture")
            package_wheel = case / "wheel.whl"
            with ZipFile(package_wheel, "w") as archive:
                archive.writestr("lingshu/studio/index.html", b"page")
                archive.writestr("lingshu/adapters/dsh_chat.mjs", chat)
            out = case / "out"
            out.mkdir()

            def fake_run(cwd, *args, mode=mode):
                built = Path(args[-1])
                tree = built / f"lingshu-{VERSION}-windows-x64"
                studio = tree / "_internal/lingshu/studio"
                studio.mkdir(parents=True)
                (studio / "index.html").write_bytes(b"page")
                if mode != "missing":
                    adapters = tree / "_internal/lingshu/adapters"
                    adapters.mkdir(parents=True)
                    (adapters / "dsh_chat.mjs").write_bytes(b"stale" if mode == "stale" else chat)
                archive = built / f"lingshu-{VERSION}-windows-x64.zip"
                archive.write_bytes(b"zip")
                archive.with_suffix(".sha256").write_text(
                    sha256(b"zip").hexdigest() + "  " + archive.name, encoding="utf8")

            from unittest.mock import Mock
            fake_subprocess = Mock()
            fake_subprocess.CREATE_NO_WINDOW = 0
            fake_subprocess.run.return_value.stdout = f"lingshu-mcp {VERSION}".encode()
            with (patch.object(sys, "platform", "win32"),
                  patch.object(trial_release.platform, "machine", return_value="AMD64"),
                  patch.object(trial_release, "run", side_effect=fake_run),
                  patch.object(trial_release, "subprocess", fake_subprocess)):
                if mode == "ok":
                    trial_release.portable(case, package_wheel, out, VERSION)
                    self.assertTrue((out / f"lingshu-{VERSION}-windows-x64.zip").is_file())
                else:
                    with self.subTest(portable=mode), self.assertRaises((ValueError, RuntimeError)):
                        trial_release.portable(case, package_wheel, out, VERSION)

    def test_bundle_scans_full_module_list_and_product_code(self):
        """功能名：识别本次程序以外的冻结内容。适用条件：不依赖 PyInstaller 的目录与代码对象。
        子功能：验证换入口、额外脚本、嵌套联验模块、旧桌面及缺失 MCP 均中止检查。
        不适用条件：不运行代码对象，不推断第三方依赖来源。
        """
        import marshal
        from unittest.mock import Mock
        from scripts import v4_windows

        archive, pyz = Mock(), Mock()
        entry = compile((ROOT / "scripts/windows_trial.py").read_bytes(), "windows_trial.py", "exec",
                        dont_inherit=True, optimize=0)
        archive.extract.return_value = marshal.dumps(entry)
        archive.toc = {"windows_trial": (0, "s"), "pyi_rth_inspect": (0, "s"), "PYZ.pyz": (0, "z")}
        archive.open_embedded_archive.return_value = pyz
        current = {name: compile((ROOT / (name.replace(".", "/") + ".py")).read_bytes(),
                                name, "exec", dont_inherit=True, optimize=0)
                   for name in ("lingshu.desktop", "lingshu.persona_mcp", "lingshu.studio.server")}
        pyz.toc = dict.fromkeys([*current, "ordinary"])
        pyz.extract.side_effect = current.__getitem__
        v4_windows.check_archive(archive)
        for module in ("scripts.driver", "windows_qa", "vendor.windows_qa", "nested.v4_qa", "tests.helpers",
                       "pkg.test_driver", "other.V4_SAFETY_DSH", "scripts", "unittest.mock", "qa.runner"):
            with self.subTest(module=module), patch.dict(pyz.toc, {module: None}), self.assertRaises(ValueError):
                v4_windows.check_archive(archive)
        with patch.dict(archive.toc, {"other": (0, "s")}), self.assertRaises(ValueError):
            v4_windows.check_archive(archive)
        with patch.dict(pyz.toc, {"lingshu.desktop": None}, clear=True), self.assertRaises(ValueError):
            v4_windows.check_archive(archive)
        stale = compile("VERSION = 'earlier'", "desktop.py", "exec")
        with patch.dict(current, {"lingshu.desktop": stale}), self.assertRaises(ValueError):
            v4_windows.check_archive(archive)
        archive.extract.return_value = marshal.dumps(stale)
        with self.assertRaises(ValueError):
            v4_windows.check_archive(archive)

    def test_trial_must_not_move_the_desktop_test_to_another_drive(self):
        """功能名：阻止首次启动自检换到其他可写位置。适用条件：测试应用目录存在或不可创建。
        子功能：用目录身份核对不同路径写法，再用文件挡住目录，要求失败且不在别处开库。不适用条件：不访问日常目录。
        """
        import os
        from unittest.mock import patch
        from scripts import windows_qa

        root = Path(self.enterContext(TemporaryDirectory()))
        # Windows 临时目录可能含 8.3 短名。跨平台再用同一目录的另一种写法验证。
        for location in (root, root / ".." / root.name):
            with self.subTest(location=location), patch.dict(os.environ, {"LOCALAPPDATA": str(location)}):
                with windows_qa.trial_home("临时联验 ") as tmp:
                    self.assertTrue(Path(tmp).parent.samefile(root))
                self.assertEqual(list(root.iterdir()), [])
        blocked = root / "blocked"
        blocked.write_bytes(b"fixture")
        with patch.dict(os.environ, {"LOCALAPPDATA": str(blocked)}):
            with self.assertRaises(OSError), windows_qa.trial_home("桌面测试 "):
                self.fail("不可写目录不能继续自检")
            self.assertEqual(blocked.read_bytes(), b"fixture")
            self.assertEqual(list(root.iterdir()), [blocked])
        with (patch.dict(os.environ, {"LOCALAPPDATA": "relative"}), self.assertRaises(OSError),
              windows_qa.trial_home("桌面测试 ")):
            self.fail("相对路径不能继续自检")

    def test_trial_denial_does_not_retry_random_names(self):
        """功能名：验证受限程序被拒绝写入后立即结束。适用条件：目录存在但系统不允许新建。
        子功能：模拟 Windows 可写性预判为真而实际创建被拒，核对只申请一次。不适用条件：不改变真实权限。
        """
        import os
        from unittest.mock import patch
        from scripts import windows_qa

        root = Path(self.enterContext(TemporaryDirectory()))
        with (patch.dict(os.environ, {"LOCALAPPDATA": str(root)}), patch("tempfile.TMP_MAX", 3),
              patch("os.mkdir", side_effect=PermissionError(13, "denied")) as attempt,
              self.assertRaises(PermissionError), windows_qa.trial_home("联验 ")):
            self.fail("拒绝时不能打开工作台")
        self.assertEqual(attempt.call_count, 1)
        self.assertEqual(list(root.iterdir()), [])

    def test_trial_cleanup_checks_directory_identity(self):
        """功能名：防止回收位置已变化的联验目录。适用条件：合成实例和模拟的文件标识变化。
        子功能：核对越界名称被拒，回收前标识不符时保留文件。不适用条件：不操作真实的重定向路径。
        """
        import os
        from unittest.mock import patch
        from scripts import windows_qa

        root = Path(self.enterContext(TemporaryDirectory()))
        with patch.dict(os.environ, {"LOCALAPPDATA": str(root)}):
            with self.assertRaises(OSError), windows_qa.trial_home("../意外的目录"):
                self.fail("不应在测试根目录外创建文件")
            with (patch("os.path.samestat", return_value=False), self.assertRaises(OSError),
                  windows_qa.trial_home("临时联验 ") as tmp):
                marker = Path(tmp) / "marker"
                marker.write_bytes(b"fixture")
            self.assertEqual(marker.read_bytes(), b"fixture")

    def test_build_refuses_stale_inputs(self):
        """功能名：阻止任何一种构建混入旧文件。适用条件：使用提交中的真实输入逐件制造版本错配。
        子功能：运行时、门户共用指南、DSH 清单或内附 wheel 任一不同即须中断。不适用条件：不操作下载或发布。
        """
        root = Path(self.enterContext(TemporaryDirectory()))
        files = ("lingshu/adapters/release.py", "docs/V4_TRIAL.md", "scripts/dsh_npm/package.json")
        for name in files:
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_bytes((ROOT / name).read_bytes())
        trial_release.check_versions(root, VERSION)
        for name in files:
            with self.subTest(name=name):
                path = root / name
                correct = path.read_text(encoding="utf8")
                path.write_text(correct.replace(VERSION, "1.0.9", 1), encoding="utf8")
                with self.assertRaisesRegex(ValueError, "版本不一致"):
                    trial_release.check_versions(root, VERSION)
                path.write_text(correct, encoding="utf8")
        path = root / files[-1]
        wrong = json.loads(path.read_text(encoding="utf8"))
        wrong["files"].append("lingshu_memory-1.0.9-py3-none-any.whl")
        path.write_text(json.dumps(wrong), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "版本不一致"):
            trial_release.check_versions(root, VERSION)

    def test_bundle_refuses_same_schema_different_build(self):
        """功能名：验证基线与旧版。适用条件：合成安装包。
        子功能：先排除错版再校验原包。不适用条件：不执行二进制。
        """
        root, files, manifest = self.bundle()
        info = dict(format=1, schema=PROJECT, files=files)
        for data in (info, dict(info, version="1.0.9")):
            manifest.write_text(json.dumps(data), encoding="utf8")
            self.assertFalse(windows_trial.compatible(root))

    def bundle(self):
        """功能名：防止解压错配。适用条件：同一资料结构的多个程序包。
        子功能：按实际字节建立一份当前版本的清单，先检查正常路径。不适用条件：不验证代码签名。
        """
        root = Path(self.enterContext(TemporaryDirectory()))
        files = {}
        for name in ("灵枢.exe", "lingshu-mcp.exe", "_internal/lingshu-mcp.sha256", "先读我.txt",
                     "LICENSE.txt", "_internal/lingshu/studio/index.html", "_internal/lingshu/studio/persona.js",
                     "_internal/lingshu/adapters/dsh_chat.mjs"):
            file = root / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(files["lingshu-mcp.exe"].encode() if name.endswith(".sha256") else name.encode())
            files[name] = sha256(file.read_bytes()).hexdigest()
        manifest = root / "_internal/bundle.json"
        info = dict(format=1, version=VERSION, schema=PROJECT, files=files)
        manifest.write_text(json.dumps(info), encoding="utf8")
        self.assertTrue(windows_trial.compatible(root))
        return root, files, manifest

    def test_extraction_requires_exact_inventory(self):
        """功能名：核对真实解压目录。适用条件：有一份自洽的合成配对清单。
        子功能：拒绝未登记文件、缺件、大小写错配、非规范路径、重复键或服务配对摘要变化。
        不适用条件：不提供发行签名，也不运行样本。
        """
        root, files, manifest = self.bundle()
        leftover = root / "_internal/旧版残留.txt"
        leftover.write_text("旧版", encoding="utf8")
        self.assertFalse(windows_trial.compatible(root))
        leftover.unlink()
        correct = manifest.read_text(encoding="utf8")
        for name in ("_internal\\lingshu-mcp.sha256", "./LICENSE.txt", "license.txt",
                     "_internal/../LICENSE.txt", "_internal/bundle.json", "unused"):
            with self.subTest(name=name):
                info = json.loads(correct)
                info["files"][name] = files["LICENSE.txt"]
                manifest.write_text(json.dumps(info), encoding="utf8")
                self.assertFalse(windows_trial.compatible(root))
        for bad in ('{"version": "1.0.9", ' + correct[1:], correct.replace('"format": 1', '"format": true')):
            manifest.write_text(bad, encoding="utf8")
            self.assertFalse(windows_trial.compatible(root))
        manifest.write_text(correct, encoding="utf8")
        self.assertTrue(windows_trial.compatible(root))
        service = root / "lingshu-mcp.exe"
        service.unlink()
        self.assertFalse(windows_trial.compatible(root))
        service.write_bytes(b"other test data")
        manifest.write_text(correct.replace(files[service.name], sha256(service.read_bytes()).hexdigest()), encoding="utf8")
        self.assertFalse(windows_trial.compatible(root))

    def test_redirected_entries_never_count_as_package_files(self):
        """功能名：拒绝重定向。适用条件：从根、内部目录、清单到普通文件。
        子功能：跨平台模拟 Windows 重解析点，另查本机能建立的链接。不适用条件：不改真实安装目录。
        """
        import stat
        from types import SimpleNamespace

        root, _, manifest = self.bundle()
        original = Path.lstat

        def redirected(path):
            """功能名：模拟文件系统重定向。适用条件：被选中的合成路径。
            子功能：仅替换属性位。不适用条件：不创建系统挂载点。
            """
            info = original(path)
            if path == chosen:
                return SimpleNamespace(st_mode=info.st_mode, st_nlink=1,
                                       st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
            return info

        for chosen in (root, root / "_internal", manifest, root / "LICENSE.txt"):
            with self.subTest(target=chosen.name), patch.object(Path, "lstat", redirected):
                self.assertFalse(windows_trial.compatible(root))
        self.assertTrue(windows_trial.compatible(root))
        if os.name != "nt":
            alias = Path(self.enterContext(TemporaryDirectory())) / "link"
            alias.symlink_to(root, target_is_directory=True)
            self.assertFalse(windows_trial.compatible(alias))


class PersonalUpgradeTests(unittest.TestCase):
    def setUp(self):
        """功能名：建立旧版样本。适用条件：临时旧目录和空白主目录。
        子功能：写入一条旧约定，隔离助手和所有升级位置。不适用条件：不遍历日常主目录。
        """
        from lingshu.adapters import quick_upgrade
        self.flow = quick_upgrade
        self.temp = Path(self.enterContext(TemporaryDirectory(prefix="升级 核对 "))).resolve()
        self.enterContext(patch.dict(os.environ, {k: str(self.temp / name) for k, name in
                         (("DSH_HOME", "DSH"), ("CODEX_HOME", "Codex"), ("LOCALAPPDATA", "app"),
                          ("USERPROFILE", "app"), ("HOME", "app"))}))
        self.old = self.temp / "1.0.9 资料"
        self.old.mkdir(mode=0o700)
        self.source = local_store(self.old, create=True)
        self.add("first", "集合地点")
        self.base = self.source.read().dump()
        self.dest = quick_upgrade.location()
        self.assertTrue(self.dest.is_relative_to(self.temp))

    def add(self, key, title):
        """功能名：模拟已提交的旧版记录。适用条件：独立本机账本。
        子功能：以最新版本为前提追加记录。不适用条件：不修改待审内容。
        """
        now = datetime(2026, 1, 1, tzinfo=UTC)
        note = Note(key, "diary", "message", title, "周三在大厅", "安排", now, "source")
        self.source.write((Change("add", note=note, utterance="周三来"),),
                          expected=self.source.read().head, known=now, token=key)

    def prepare(self):
        """功能名：模拟点选一次旧目录并确认。适用条件：原资料已停止写入。
        子功能：检查备份及重启时的定位。不适用条件：不能推断未知身份。
        """
        self.assertEqual(self.flow.phase(self.dest), "empty")
        self.flow.prepare(self.old, self.dest, self.flow.review(self.old))
        self.assertEqual(self.flow.phase(self.dest), "prepared")
        self.assertEqual(self.flow.selected(self.dest), self.old)
        self.assertEqual(local_store(self.dest / "original").read().dump(), self.base)

    def test_stop_resume_and_return(self):
        """功能名：停止后接续升级和回退。适用条件：个人副本。
        子功能：不再次选目录，检查默认批准、完整快照、冻结和旧格式。不适用条件：不测试旧程序写新格式。
        """
        self.prepare()
        upgrade = self.flow
        active = transition.activate(upgrade.selected(self.dest), self.dest)["path"]
        self.assertEqual(upgrade.phase(self.dest), "active")
        person = Persona(open_instance(active))
        self.assertEqual(person.dashboard()["mode"], "ask")
        record, = person.dashboard()["records"]
        self.assertEqual((record["actor"], record["task"]), ("local", "本机记录"))
        result = transition.rollback(upgrade.selected(self.dest), self.dest)
        self.assertEqual(result["replayed"], 0)
        self.assertEqual(upgrade.phase(self.dest), "cleanup")
        upgrade.finish(self.dest)
        self.assertEqual(upgrade.phase(self.dest), "returned")
        self.assertEqual(local_store(self.dest / "return/previous").read().dump(), self.base)
        self.assertEqual(self.source.read().dump(), self.base)
        self.assertTrue((self.dest / "return/complete/journal.json").is_file())
        with self.assertRaises(Rejected):
            self.flow.prepare(self.old, self.dest, self.flow.review(self.old))

    def test_review_both_sources_before_repeating(self):
        """功能名：再次升级时不静默落下另一份副本。适用条件：已回退并完成断开。
        子功能：从旧版进入、完整副本待批和批准、确认过期、再次核对与原件保留。
        不适用条件：不自动合并或扩大资料可见范围。
        """
        self.prepare()
        transition.activate(self.old, self.dest)
        transition.rollback(self.old, self.dest)
        self.flow.finish(self.dest)
        previous, full = self.dest / "return/previous", self.dest / "return/complete"
        again = self.dest.with_name("2")
        report = self.flow.review(previous)
        original = self.flow.repeat_review(previous, again)
        self.assertFalse(original["changed"])
        owner = Persona(open_instance(full))
        self.assertEqual(len(owner.dashboard()["records"]), 1)
        self.assertEqual(self.flow.repeat_review(previous, again), original)
        who = owner.agent("identity", dict(task="校对"))["conversation"]
        owner.agent("remember", dict(conversation=who, title="回退后", content="完整副本的新约定"))
        with self.assertRaisesRegex(Rejected, "repeat_changed"):
            self.flow.prepare(previous, again, report, repeat=original)
        self.assertFalse(again.exists())
        with self.assertRaisesRegex(Rejected, "repeat_changed"):
            self.flow.prepare(previous, again, report)
        current = self.flow.repeat_review(previous, again)
        self.assertTrue(current["changed"])
        self.flow.prepare(previous, again, report, repeat=current)
        self.assertEqual(self.flow.phase(again), "prepared")
        self.assertEqual(owner.batch(owner.dashboard()["pending"], True)[0]["status"], "saved")
        with self.assertRaisesRegex(Rejected, "repeat_changed"):
            self.flow.activate(again, repeat=current)
        self.assertEqual(self.flow.phase(again), "prepared")
        updated = self.flow.repeat_review(previous, again)
        self.assertTrue(updated["changed"])
        self.assertNotEqual(updated, current)
        self.flow.activate(again, repeat=updated)
        self.assertEqual(self.flow.phase(again), "active")
        self.assertEqual(self.flow.saved_copy(again), full)
        self.assertEqual(len(Persona(open_instance(again / "instance")).dashboard()["records"]), 1)
        self.assertEqual(len(Persona(open_instance(full)).dashboard()["records"]), 2)
        self.assertEqual(local_store(previous).read().dump(), self.base)
        self.assertEqual(self.source.read().dump(), self.base)

    def test_repeat_unmodified_and_resumed(self):
        """功能名：确认未改动的新版完整副本不增加步骤。适用条件：回退后没有写入。
        子功能：两次启动分别备份和切换，保留两侧记录。不适用条件：不手动搬移目录。
        """
        self.prepare()
        transition.activate(self.old, self.dest)
        transition.rollback(self.old, self.dest)
        self.flow.finish(self.dest)
        previous, again = self.dest / "return/previous", self.dest.with_name("2")
        current = self.flow.repeat_review(previous, again)
        self.assertFalse(current["changed"])
        self.flow.prepare(previous, again, self.flow.review(previous), repeat=current)
        self.assertEqual(self.flow.phase(again), "prepared")
        resumed = self.flow.repeat_review(self.flow.selected(again), again)
        self.assertEqual(resumed, current)
        self.flow.activate(again, repeat=resumed)
        self.assertEqual(self.flow.phase(again), "active")
        self.assertTrue(self.flow.saved_copy(again).is_dir())

    def test_damaged_snapshot_cannot_retire_assistant(self):
        """功能名：完整副本异常时保留回退现场。适用条件：回退已冻结但尚未断开。
        子功能：核对快照变化时不改助手、旧资料和完成标记，恢复后可重试。不适用条件：不自动修复损坏的文件。
        """
        self.prepare()
        transition.activate(self.old, self.dest)
        transition.rollback(self.old, self.dest)
        path = self.dest / "return/complete/journal.json"
        good = path.read_bytes()
        path.write_bytes(good[:-1])
        with patch.object(assistant, "retire") as detach:
            with self.assertRaisesRegex(Rejected, "backup_changed"):
                self.flow.finish(self.dest)
            detach.assert_not_called()
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        self.assertEqual(self.source.read().dump(), self.base)
        path.write_bytes(good)
        self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "returned")

    def test_source_fork_and_locator_tamper(self):
        """功能名：检测源分叉及回执损坏。适用条件：已备份，尚未切换。
        子功能：检查外部写入、替换定位和保留副本。不适用条件：不自动合并历史。
        """
        self.prepare()
        self.add("second", "另一次约定")
        with self.assertRaisesRegex(Rejected, "history_changed"):
            transition.activate(self.flow.selected(self.dest), self.dest)
        self.assertFalse((self.dest / "instance").exists())
        transition._write(self.dest / "selected.json", {"path": str(self.temp / "elsewhere")})
        with self.assertRaises((Rejected, OSError)):
            self.flow.selected(self.dest)
        self.assertEqual(local_store(self.dest / "original").read().dump(), self.base)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_retire_uses_same_directory_and_recorded_homes(self):
        """功能名：路径拼法与发现位置分开核对。适用条件：快捷升级后接入两个助手。
        子功能：按目录实体识别实例，启动位置变化仍可复核先前连接，保留新位置。不适用条件：不跟随助手目录重定向。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        dsh = self.temp / "DSH/cordis.patch.yml"
        codex = self.temp / "Codex/config.toml"
        alternate = active.with_name("INSTANCE")
        if os.name != "nt":
            wrong = active.with_name("wrong")
            wrong.symlink_to(self.old, target_is_directory=True)
            chained = active.with_name("chained")
            chained.symlink_to(alternate, target_is_directory=True)
            alternate.symlink_to(active, target_is_directory=True)
            for bad in (wrong, chained):
                self.assertEqual(assistant.setup(bad, dict(host="codex", action="connect"))["state"], "unavailable")
                self.assertFalse(codex.parent.exists())
        self.assertTrue(active.samefile(alternate))
        for host, path in (("dsh", active), ("codex", alternate)):
            self.assertEqual(assistant.setup(path, dict(host=host, action="connect"))["state"], "ready")
        if os.name != "nt":
            doc = assistant.inspect("codex", codex.read_text(encoding="utf8"))
            self.assertEqual(doc.entry["args"][-1], str(active))
            self.assertEqual(assistant.setup(active, dict(host="codex", action="status"))["state"], "ready")
            # 回退还要能查出老配置里先前写入的同一目录别名。
            entry = dict(doc.entry, args=[*doc.entry["args"][:-1], str(alternate)])
            codex.write_bytes(assistant.inspect("codex", doc.base).insert("codex", entry).encode())
        new = self.temp / "new"
        new.mkdir()
        other = new / "cordis.patch.yml"
        other.write_bytes(b"# user settings\n[]\n")
        os.environ.update(DSH_HOME=str(new), CODEX_HOME=str(self.temp / "newer"))
        transition.rollback(self.old, self.dest)
        self.flow.finish(self.dest)
        self.assertFalse(dsh.exists() or codex.exists())
        self.assertEqual(other.read_bytes(), b"# user settings\n[]\n")
        self.assertFalse((self.temp / "newer").exists())
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertEqual(self.source.read().dump(), self.base)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_cleanup_profile_and_unrelated_persona(self):
        """功能名：回退时另查 DSH 独立组合。适用条件：顶层段被移走或另一人格并存。
        子功能：拒绝把仍指向本实例的组合算成已断开，确认不同人格后仅移除自己的顶层段。
        不适用条件：不写组合文件。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        self.assertEqual(assistant.setup(active, dict(host="dsh", action="connect"))["state"], "ready")
        top = self.temp / "DSH/cordis.patch.yml"
        profile = top.parent / "profiles/web/cordis.patch.yml"
        profile.parent.mkdir(parents=True)
        own = top.read_bytes()
        top.rename(profile)
        transition.rollback(self.old, self.dest)
        with self.assertRaisesRegex(Rejected, "changed_assistant"):
            self.flow.finish(self.dest)
        self.assertFalse(top.exists())
        self.assertEqual(profile.read_bytes(), own)
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        top.write_bytes(own)
        other = self.temp / "另一人格"
        open_instance(other, create=True)
        different = assistant.inspect("dsh", None).insert(
            "dsh", {"command": "local", "args": ["--instance", str(other)]}).encode()
        profile.write_bytes(different)
        self.assertTrue(self.flow.finish(self.dest))
        self.assertEqual(profile.read_bytes(), different)
        self.assertFalse(top.exists())
        self.assertEqual(self.source.read().dump(), self.base)

    @unittest.skipUnless(find_spec("yaml"), "requires DSH extra")
    def test_cleanup_manual_variants(self):
        """功能名：对未登记的手工写法保守复核。适用条件：当前发现的 DSH 与 Codex 位置。
        子功能：覆盖转义、相对路径、网络路径和不确定参数，明确另一人格时不阻碍回退。
        不适用条件：不推断其他工作目录或连接网络共享。
        """
        self.prepare()
        root = transition.activate(self.old, self.dest)["path"]
        transition.rollback(self.old, self.dest)
        other = self.temp / "其他"
        open_instance(other, create=True)
        for host, filename in (("dsh", "DSH/cordis.patch.yml"), ("codex", "Codex/config.toml")):
            path = self.temp / filename
            path.parent.mkdir()
            for args in (["--instance", str(root)], ["--instance", "instance"],
                         ["--instance", r"\\offline\unused"], ["--instance", str(root), "--other"],
                         ["--instance=" + str(root)], ["--instance=" + str(root), "--instance", str(other)],
                         ["--instance", str(other), "--instance", str(root)],
                         ["--instance", str(self.temp / "not-here")]):
                with self.subTest(host=host, args=args):
                    if host == "codex":
                        text = '[mcp_servers."lingshu"]\ncommand = "local"\nargs = ' + json.dumps(args)
                    else:
                        text = assistant.inspect("dsh", None).insert(
                            "dsh", {"command": "local", "args": args}).split("\n", 1)[1]
                    manual = text.replace("lingshu", r"\u006cingshu").encode()
                    path.write_bytes(manual)
                    self.assertIn("changed", assistant.retire(root)[host])
                    self.assertEqual(path.read_bytes(), manual)
            path.write_bytes(assistant.inspect(host, None).insert(
                host, {"command": "local", "args": ["--instance", str(other)]}).split("\n", 1)[1].encode())
            self.assertEqual(assistant.retire(root)[host], ["other"])
        self.assertTrue(self.flow.finish(self.dest))
        self.assertEqual(self.source.read().dump(), self.base)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_cleanup_missing_confirmation_and_recheck(self):
        """功能名：已删除位置仅由本人确认跳过。适用条件：能核对本机父目录，其他连接已清理。
        子功能：先取消，再检查同名重建、原登记变动、不可达父目录和未核实回执。
        不适用条件：不自行确认，不扫描改名后的文件。
        """
        self.prepare()
        root = transition.activate(self.old, self.dest)["path"]
        folder = self.temp / "tools/DSH"
        os.environ["DSH_HOME"] = str(folder)
        for host in ("codex", "dsh"):
            self.assertEqual(assistant.setup(root, dict(host=host, action="connect"))["state"], "ready")
        transition.rollback(self.old, self.dest)
        lost = self.temp / "改名的目录"
        folder.rename(lost)
        original = (lost / "cordis.patch.yml").read_bytes()
        with self.assertRaisesRegex(Rejected, "unavailable_assistant") as notice:
            self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        self.assertFalse(folder.exists() or (self.temp / "Codex/config.toml").exists())
        targets = notice.exception.targets
        self.assertEqual([(host, path) for host, path, *_ in targets], [("dsh", folder)])
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest, confirmed_missing=())
        with self.assertRaisesRegex(Rejected, "history_changed"):
            self.flow.finish(self.dest, confirmed_missing=(("dsh", folder, ()),))
        codex = self.temp / "Codex/config.toml"
        manual = ('[mcp_servers.lingshu]\ncommand = "local"\nargs = ' + json.dumps(["--instance", str(root)])).encode()
        codex.write_bytes(manual)
        with self.assertRaisesRegex(Rejected, "changed_assistant") as conflict:
            self.flow.finish(self.dest, confirmed_missing=targets)
        self.assertFalse(hasattr(conflict.exception, "targets"))
        self.assertEqual(codex.read_bytes(), manual)
        codex.unlink()
        folder.mkdir()
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest, confirmed_missing=targets)
        folder.rmdir()
        parent = folder.parent
        hold = parent.with_name("unavailable")
        parent.rename(hold)
        with self.assertRaises(Rejected) as blocked:
            self.flow.finish(self.dest, confirmed_missing=targets)
        self.assertFalse(hasattr(blocked.exception, "targets"))
        hold.rename(parent)
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        self.assertFalse(self.flow.finish(self.dest, confirmed_missing=targets))
        self.assertEqual(transition._read(self.dest / "return/disconnected.json"),
                         {"checked": "holder_confirmed_missing"})
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertEqual((lost / "cordis.patch.yml").read_bytes(), original)
        self.assertEqual(self.source.read().dump(), self.base)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_busy_changed_and_moved_do_not_claim_success(self):
        """功能名：逐端移除与中断恢复。适用条件：两端都登记过同一升级实例。
        子功能：占用、去标记、位置替换或假写入均不发完成回执，未受影响的助手先断开。
        不适用条件：不覆盖手工编辑或重新创建丢失的配置目录。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        dsh = self.temp / "DSH/cordis.patch.yml"
        codex = self.temp / "Codex/config.toml"
        for host in ("dsh", "codex"):
            self.assertEqual(assistant.setup(active, dict(host=host, action="connect"))["state"], "ready")
        transition.rollback(self.old, self.dest)
        original = dsh.read_bytes()
        lock = dsh.with_suffix(".yml.lock")
        lock.write_bytes(b"busy")
        with self.assertRaisesRegex(Rejected, "busy_assistant"):
            self.flow.finish(self.dest)
        self.assertFalse(codex.exists())
        self.assertEqual(dsh.read_bytes(), original)
        lock.unlink()
        dsh.write_bytes(original.split(b"\n", 1)[1])
        manual = dsh.read_bytes()
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        self.assertEqual(dsh.read_bytes(), manual)
        dsh.write_bytes(original)
        moved = self.temp / "moved"
        dsh.parent.rename(moved)
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        self.assertFalse(dsh.parent.exists())
        dsh.parent.mkdir()
        dsh.write_bytes(original)
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        self.assertEqual(dsh.read_bytes(), original)
        dsh.unlink()
        dsh.parent.rmdir()
        moved.rename(dsh.parent)
        with patch.object(assistant, "_save"), self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        self.assertFalse((self.dest / "return/disconnected.json").exists())
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertFalse(dsh.exists())
        self.assertEqual(self.source.read().dump(), self.base)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_reappearing_connection_requires_another_pass(self):
        """功能名：发回执前复验两侧。适用条件：助手在处理另一端时重写了连接。
        子功能：检测先前已移除的受管段再次出现，下一次可安全重试。不适用条件：不锁定其他程序的未来操作。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        path = self.temp / "DSH/cordis.patch.yml"
        for host in ("dsh", "codex"):
            self.assertEqual(assistant.setup(active, dict(host=host, action="connect"))["state"], "ready")
        original = path.read_bytes()
        transition.rollback(self.old, self.dest)
        save = assistant._save

        def restore_first(target, old, new, host, **options):
            """功能名：模拟外部恢复。适用条件：第二个助手正在断开。
            子功能：仅还原第一份合成设置。不适用条件：不访问真实助手。
            """
            save(target, old, new, host, **options)
            if host == "codex":
                path.write_bytes(original)

        with patch.object(assistant, "_save", restore_first), self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        profile = path.parent / "profiles/web/cordis.patch.yml"
        profile.parent.mkdir(parents=True)
        codex = self.temp / "Codex/config.toml"
        codex.write_bytes(assistant.inspect("codex", None).insert(
            "codex", {"command": "local", "args": ["--instance", str(active)]}).encode())

        def restore_profile(target, old, new, host, **options):
            """功能名：模拟最后一刻出现网页连接。适用条件：第一处已断开，第二处即将回读。
            子功能：只写入临时网页设置并验证复核能发现。不适用条件：不触及日常配置。
            """
            save(target, old, new, host, **options)
            if host == "codex":
                profile.write_bytes(original)

        with patch.object(assistant, "_save", restore_profile), self.assertRaisesRegex(Rejected, "changed_assistant"):
            self.flow.finish(self.dest)
        self.assertFalse(path.exists() or codex.exists() or (self.dest / "return/disconnected.json").exists())
        self.assertEqual(profile.read_bytes(), original)
        profile.unlink()
        self.assertTrue(self.flow.finish(self.dest))
        self.assertFalse(path.exists())

    def test_older_selection_reports_only_discovered(self):
        """功能名：兼容旧定位回执。适用条件：早期快捷升级没有记录助手位置。
        子功能：允许核对已知位置和完成资料回退，不宣称所有连接均已断开。不适用条件：不凭空推断旧主目录。
        """
        self.prepare()
        transition._write(self.dest / "selected.json", {"path": str(self.old)})
        transition.activate(self.old, self.dest)
        transition.rollback(self.old, self.dest)
        self.assertFalse(self.flow.finish(self.dest))
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertEqual(transition._read(self.dest / "return/disconnected.json"), {"checked": "discovered"})

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_disconnect_before_rollback_drops_location(self):
        """功能名：主动断开后不再依赖原助手目录。适用条件：本次快捷升级曾连接且已手动断开。
        子功能：核对位置注销与无连接回退。不适用条件：不清理未由程序创建的设置。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        ready = assistant.setup(active, dict(host="dsh", action="connect"))
        result = assistant.setup(active, dict(host="dsh", action="disconnect", stamp=ready["stamp"]))
        self.assertEqual(result["state"], "available")
        from lingshu.adapters import persona_binding

        home = self.temp / "DSH"
        patch_file = home / "cordis.patch.yml"
        self.assertFalse(patch_file.exists())
        marker, rows = persona_binding.read(patch_file, "dsh")
        self.assertEqual(len(rows), 1)
        self.assertEqual(list(home.iterdir()), [marker])
        saved = marker.read_bytes()
        detached = self.temp / "detached"
        home.rename(detached)
        transition.rollback(self.old, self.dest)
        self.assertTrue(self.flow.finish(self.dest))
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertFalse(home.exists())
        self.assertEqual((detached / marker.name).read_bytes(), saved)

    @unittest.skipUnless(find_spec("mcp") and find_spec("yaml"), "requires both assistant extras")
    def test_only_retire_upgraded_connection_and_retry(self):
        """功能名：只撤销本次接入。适用条件：两个助手对应不同人格。
        子功能：模拟占用、中止、重启及重试。其他设置逐字保留。不适用条件：不接管第三方同名项。
        """
        self.prepare()
        active = transition.activate(self.old, self.dest)["path"]
        path = self.temp / "DSH/cordis.patch.yml"
        path.parent.mkdir()
        initial = "# 既有设置\r\n[]\r\n".encode()
        path.write_bytes(initial)
        self.assertEqual(assistant.setup(active, dict(host="dsh", action="connect"))["state"], "ready")
        other = self.temp / "other"
        open_instance(other, create=True)
        assistant.setup(other, dict(host="codex", action="connect"))
        codex = self.temp / "Codex/config.toml"
        before = codex.read_bytes()
        with self.assertRaises(Rejected):
            self.flow.finish(self.dest)
        transition.rollback(self.old, self.dest)
        lock = path.with_suffix(".yml.lock")
        lock.write_bytes(b"occupied")
        with self.assertRaises((OSError, Rejected)):
            self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "cleanup")
        self.assertNotEqual(path.read_bytes(), initial)
        lock.unlink()
        self.flow.finish(self.dest)
        self.assertEqual(self.flow.phase(self.dest), "returned")
        self.assertEqual(path.read_bytes(), initial)
        self.assertEqual(codex.read_bytes(), before)
