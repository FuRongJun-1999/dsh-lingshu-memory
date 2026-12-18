"""从干净提交离线构建灵枢试用包，或独立核对完整下载目录。不会上传。"""

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUMS = "SHA256SUMS.txt"


def sha(path: Path) -> str:
    """功能名：计算文件的 SHA-256。
    适用条件：单个本地普通文件。
    子功能：按流读取，拒绝符号链接和其他文件类型。
    不适用条件：摘要无法证明发布者身份。
    """
    if path.is_symlink() or not path.is_file():
        raise ValueError("需要普通文件")
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(folder: Path, expected: str) -> int:
    """功能名：对照独立取得的清单摘要逐项核验下载。
    适用条件：专用目录只存清单和该次发布资产。
    子功能：拒绝清单被换、非法路径、重复项、漏项、多项及内容改变。
    不适用条件：不运行被检查的程序，不为未签名资产签发来源证明。
    """
    manifest = folder / SUMS
    if sha(manifest) != expected:
        raise ValueError("清单摘要不一致")
    seen = {SUMS.casefold()}
    names = set()
    for line in manifest.read_text("utf-8-sig").splitlines():
        match = re.fullmatch(
            r"([a-f0-9]{64})  ([a-zA-Z0-9][a-zA-Z0-9._+-]*[a-zA-Z0-9])", line
        )
        if not match or match[2].casefold() in seen:
            raise ValueError("非法文件名或重复项")
        digest, name = match.groups()
        seen.add(name.casefold())
        names.add(name)
        if sha(folder / name) != digest:
            raise ValueError("资产摘要不一致")
    if not names or {p.name for p in folder.iterdir()} != names | {SUMS}:
        raise ValueError("目录应仅含清单及其列出的全部文件")
    return len(names)


def run(cwd: Path, *args: str) -> None:
    """功能名：以当前构建环境运行独立步骤。
    适用条件：本机已安装固定版本的构建依赖。
    子功能：显式参数调用，超时和非零退出均中止打包。
    不适用条件：不下载或安装依赖。
    """
    subprocess.run(
        [sys.executable, "-I", "-B", "-X", "utf8", *args],
        cwd=cwd,
        shell=False,
        check=True,
        timeout=240,
    )


def portable(root: Path, wheel: Path, out: Path, tag: str) -> None:
    """功能名：从同次 wheel 生成 Windows 便携包。
    适用条件：Windows x64 构建环境有 Tk 和 PyInstaller。
    子功能：提取已构建内容，核对全部页面资源，运行冻结程序自检后压缩。
    不适用条件：不声称与历史发行的图标、签名或二进制逐字节一致。
    """
    if (
        sys.platform != "win32"
        or platform.machine().lower() not in ("amd64", "x86_64")
        or sys.maxsize <= 2**32
    ):
        raise RuntimeError("需要 Windows x64 Python")
    stage = root / "stage"
    with zipfile.ZipFile(wheel) as z:
        z.extractall(stage)
    shutil.copyfile(root / "scripts/windows_trial.py", stage / "entry.py")
    run(
        stage,
        "-m",
        "PyInstaller",
        "--onedir",
        "--windowed",
        "--noupx",
        "--name",
        "灵枢",
        "--paths",
        str(stage),
        "--add-data",
        "lingshu/studio:lingshu/studio",
        "--log-level",
        "WARN",
        "entry.py",
    )
    tree = stage / "dist/灵枢"
    for src in (stage / "lingshu/studio").iterdir():
        if src.suffix in {".css", ".js", ".html"} and sha(src) != sha(
            tree / "_internal/lingshu/studio" / src.name
        ):
            raise RuntimeError("冻结的界面文件不一致")
    subprocess.run(
        [str(tree / "灵枢.exe"), "--self-test"],
        cwd=tree,
        shell=False,
        creationflags=subprocess.CREATE_NO_WINDOW,
        check=True,
        timeout=60,
    )
    name = f"lingshu-{tag}-windows-x64"
    with zipfile.ZipFile(out / (name + ".zip"), "x", zipfile.ZIP_DEFLATED) as z:
        for item in sorted(tree.rglob("*")):
            if item.is_file():
                z.write(item, name + "/" + item.relative_to(tree).as_posix())


def build(destination: Path, windows: bool) -> str:
    """功能名：从指定的当前提交生成试测资产和可审查记录。
    适用条件：可信、干净的 Git 检出，使用不存在的仓库外目标目录。
    子功能：只取提交内的打包输入，生成源码包、wheel、可选 Windows 包、来源记录及清单。
    不适用条件：不打包工作目录残留，不上传或签名，不重写已发布版本。
    """
    out = destination.resolve()
    if out.is_relative_to(ROOT) or out.exists():
        raise ValueError("请指定仓库外尚不存在的输出目录")
    if subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, shell=False):
        raise ValueError("请在干净工作树构建")
    commit = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, shell=False, text=True
    ).strip()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        archive = root / "source.zip"
        subprocess.run(
            [
                "git",
                "archive",
                "--format=zip",
                "-o",
                str(archive),
                commit,
                "lingshu",
                "framework",
                "shadow_runtime",
                "pyproject.toml",
                "LICENSE",
                "README.md",
                "scripts/windows_trial.py",
            ],
            cwd=ROOT,
            shell=False,
            check=True,
        )
        with zipfile.ZipFile(archive) as z:
            z.extractall(root)
        tag = tomllib.loads((root / "pyproject.toml").read_text("utf8"))["project"][
            "version"
        ]
        if not re.fullmatch(r"1[.]0[.]\d+[.]dev\d+", tag):
            raise ValueError("仅用于 1.0 试测版本")
        artifacts = root / "artifacts"
        artifacts.mkdir()
        run(
            root,
            "-c",
            "from setuptools import build_meta as b; b.build_sdist('artifacts'); b.build_wheel('artifacts')",
        )
        (wheel,) = artifacts.glob("*.whl")
        with zipfile.ZipFile(wheel) as z:
            payload = [p for p in z.namelist() if ".dist-info/" not in p]
            if not payload or any(
                z.read(p) != (root / p).read_bytes() for p in payload
            ):
                raise ValueError("wheel 与源码不一致")
        metadata = {
            "commit": commit,
            "version": tag,
            "python": platform.python_version(),
            "platform": sys.platform,
            "setuptools": version("setuptools"),
            "signed": False,
        }
        if windows:
            portable(root, wheel, artifacts, tag)
            metadata["pyinstaller"] = version("pyinstaller")
            metadata["hooks"] = version("pyinstaller-hooks-contrib")
        (artifacts / "build.json").write_text(
            json.dumps(metadata, indent=2) + "\n", "utf8", newline="\n"
        )
        sums = "".join(f"{sha(p)}  {p.name}\n" for p in sorted(artifacts.iterdir()))
        (artifacts / SUMS).write_text(sums, "utf8", newline="\n")
        expected = sha(artifacts / SUMS)
        verify(artifacts, expected)
        shutil.copytree(artifacts, out)
        verify(out, expected)
        return expected


def main() -> None:
    """功能名：选择离线构建或校验。
    适用条件：使用者明确给出目标路径和操作。
    子功能：核验模式强制提供独立清单摘要，构建模式输出新摘要。
    不适用条件：不覆盖现有资产。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    make = commands.add_parser("build")
    make.add_argument("folder", type=Path)
    make.add_argument("--windows", action="store_true")
    check = commands.add_parser("verify")
    check.add_argument("folder", type=Path)
    check.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    if args.action == "verify":
        print("核验通过", verify(args.folder, args.manifest_sha256), "个文件")
    else:
        print("清单 SHA-256", build(args.folder, args.windows))


if __name__ == "__main__":
    main()
