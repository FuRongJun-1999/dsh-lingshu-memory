"""公开试用包、本机明文目录及验证入口的回归检查。"""

import ast
import os
import subprocess
import sys
import unittest
import warnings
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.journal import FileStore, workspace_notice
from lingshu.kernel import Scope
from lingshu.studio.session import Session
from scripts import check_all
from scripts.trial_release import sha, verify

ROOT = Path(__file__).resolve().parents[1]


class Safeguards(unittest.TestCase):
    def test_download_set(self) -> None:
        """功能名：验证公开清单对应的下载集合。
        适用条件：临时合成目录内有独立清单摘要。
        子功能：拒绝内容被改、换清单、缺项、多项、重名、路径和不规则名称。
        不适用条件：不运行被核对文件。
        """
        with TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = root / "SHA256SUMS.txt"
            target = root / "trial.zip"
            target.write_bytes(b"sample")
            line = sha(target) + "  trial.zip\n"
            manifest.write_text(line, "utf8")
            reference = sha(manifest)
            self.assertEqual(verify(root, reference), 1)
            target.write_bytes(b"changed")
            with self.assertRaisesRegex(ValueError, "资产"):
                verify(root, reference)
            target.write_bytes(b"sample")
            for body in (
                "",
                line + line,
                line.replace("trial", "../trial"),
                line.replace("trial", "missing"),
                line + "extra",
            ):
                manifest.write_text(body, "utf8")
                with self.assertRaisesRegex(ValueError, "清单"):
                    verify(root, reference)
                with self.assertRaises((ValueError, OSError)):
                    verify(root, sha(manifest))
            manifest.write_text(line, "utf8")
            (root / "unexpected.txt").write_bytes(b"x")
            with self.assertRaisesRegex(ValueError, "目录"):
                verify(root, reference)

    def test_private_location_and_browser(self) -> None:
        """功能名：检查资料库打开时的风险提示。
        适用条件：不同平台创建新目录，再在已有目录打开。
        子功能：Windows 显示访问账户提醒，POSIX 核对新目录，练习库无真实目录提示。
        不适用条件：不仿真平台真实 ACL 或云盘策略。
        """
        with TemporaryDirectory() as temp:
            folder = Path(temp) / "empty"
            scope = Scope("sample", "owner")
            FileStore(folder, scope, create=True)
            store = FileStore(folder, scope)
            state = Session(store).request({"op": "state"})
            self.assertEqual(state["privacy_notice"], store.privacy_notice)
            if os.name == "posix":
                self.assertEqual(folder.stat().st_mode & 0o077, 0)
                self.assertEqual(store.privacy_notice, "")
            else:
                self.assertIn("共享", store.privacy_notice)
            self.assertEqual(Session.practice().summary()["privacy_notice"], "")

    @unittest.skipUnless(os.name == "posix", "POSIX ownership and permission bits")
    def test_posix_permissions_are_advisory(self) -> None:
        """功能名：验证已有宽权限目录与文件的提示。
        适用条件：仅在自建 POSIX 临时目录内变动权限。
        子功能：检查所有者不符、已有目录新建、重新打开、搜索历史与账本，保留权限不代改。
        不适用条件：不核验真实用户的资料。
        """
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            folder.chmod(0o750)
            scope = Scope("sample", "owner")
            with self.assertWarnsRegex(UserWarning, "明文"):
                FileStore(folder, scope, create=True)
            with self.assertWarnsRegex(UserWarning, "明文"):
                FileStore(folder, scope)
            self.assertEqual(folder.stat().st_mode & 0o777, 0o750)
            folder.chmod(0o700)
            with patch("os.geteuid", return_value=folder.stat().st_uid + 1):
                self.assertIn("所有者", workspace_notice(folder))
            for name in ("journal.json", "search-activity.json"):
                target = folder / name
                target.touch()
                target.chmod(0o644)
                with self.assertWarnsRegex(UserWarning, "明文"):
                    FileStore(folder, scope)
                self.assertEqual(target.stat().st_mode & 0o777, 0o644)
                target.chmod(0o600)
            with warnings.catch_warnings():
                warnings.simplefilter("error", UserWarning)
                FileStore(folder, scope)

    def test_untracked_workspace_files(self) -> None:
        """功能名：防止误提交新建的明文文件。
        适用条件：复制当前忽略规则至空的临时 Git 仓库。
        子功能：覆盖嵌套目录、原子写残留、配置模板与可提交文件。
        不适用条件：不能撤销已有提交或阻止强制添加。
        """
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / ".gitignore").write_bytes((ROOT / ".gitignore").read_bytes())
            subprocess.run(["git", "init", "-q"], cwd=folder, shell=False, check=True)
            private = [
                "demo/" + n
                for n in [
                    "journal.json",
                    "journal.lock",
                    "journal.sqlite3",
                    "journal.sqlite3-journal",
                    "managed.sqlite3",
                    "managed.sqlite3-wal",
                    "originals/diary/ab/test.md",
                    "originals/legacy/ab/.temp.tmp",
                    "search-activity.json",
                    "journal.json.abc.tmp",
                    "search-activity.json.def.tmp",
                    ".env.local",
                ]
            ]
            paths = private + ["demo/.env.example", "demo/notes.json"]
            output = subprocess.check_output(
                [
                    "git",
                    "-c",
                    "core.excludesFile=" + os.devnull,
                    "check-ignore",
                    "--no-index",
                    "--",
                    *paths,
                ],
                cwd=folder,
                shell=False,
                text=True,
                encoding="utf8",
            )
            self.assertEqual(output.splitlines(), private)

    def test_verification_fails_closed_with_optimization(self) -> None:
        """功能名：核对验证脚本不会因关闭断言而通过。
        适用条件：项目内使用 Python 断言的独立验证入口。
        子功能：枚举源码，子进程实际用优化模式运行，并检查总门禁拒绝优化环境。
        不适用条件：不运行不可信来源的文件。
        """
        with (
            patch.dict(check_all.ENV, {"PYTHONOPTIMIZE": "1"}),
            patch("subprocess.run") as run,
        ):
            with self.assertRaises(SystemExit):
                check_all.main()
            run.assert_not_called()
        checked = []
        for path in sorted((ROOT / "scripts").glob("verify_*.py")):
            tree = ast.parse(path.read_text("utf8"))
            if not any(isinstance(node, ast.Assert) for node in ast.walk(tree)):
                continue
            with self.subTest(script=path.name):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-B",
                        "-S",  # 未安装可选 SDK 时也必须先明确拒绝验收
                        "-X",
                        "utf8",
                        "-O",
                        "-m",
                        "scripts." + path.stem,
                    ],
                    cwd=ROOT,
                    capture_output=True,
                    encoding="utf8",
                    shell=False,
                    check=False,
                    timeout=30,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertRegex(result.stderr, "断言|Assertions must be enabled")
                checked.append(path.stem)
        self.assertIn("verify_heat", checked)
