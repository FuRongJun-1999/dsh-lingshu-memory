"""从干净提交离线构建灵枢本机版或开发包，或独立核对完整下载目录。不会上传。"""

import argparse
import hashlib
import json
import platform
import re
import shutil
import subprocess
import sys
import tarfile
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
    子功能：从已核对的 wheel 组装双程序试用包，核对资源、程序自检和配对清单。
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
    for name in ("scripts/windows_trial.py", "scripts/v4_windows.py", "scripts/windows_policy.json",
                 "scripts/restore_windows.ps1", "docs/V4_TRIAL.md",
                 "pyproject.toml", "LICENSE"):
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(root / name, target)
    package = f"lingshu-{tag}-windows-x64"
    built = stage / "windows"
    run(stage, "scripts/v4_windows.py", str(built))
    tree = built / package
    for src in (stage / "lingshu/studio").iterdir():
        if src.suffix in {".css", ".js", ".html"} and sha(src) != sha(
            tree / "_internal/lingshu/studio" / src.name
        ):
            raise RuntimeError("冻结的界面文件不一致")
    for name, option in (("灵枢.exe", "--self-test"),
                         ("lingshu-mcp.exe", "--version")):
        check = subprocess.run([str(tree / name), option], cwd=tree, shell=False, capture_output=True,
                               creationflags=subprocess.CREATE_NO_WINDOW, check=True, timeout=60)
        if option == "--version" and check.stdout.strip() != f"lingshu-mcp {tag}".encode():
            raise ValueError("配套服务版本不一致")
    archive = built / (package + ".zip")
    if sha(archive) + "  " + archive.name != archive.with_suffix(".sha256").read_text("utf8").strip():
        raise ValueError("Windows 包摘要不匹配")
    shutil.copyfile(archive, out / archive.name)


def channel(version_id: str, requested: str | None) -> str:
    """功能名：区分开发构建和本机发行候选。
    适用条件：版本号来自待打包提交，候选号由构建者单独指定。
    子功能：只允许已登记的版本，正式格式须与显式候选号逐字相同。
    不适用条件：不更改包版本，也不提供生产放行或发布权限。
    """
    base = r"(?:1\.0\.(?:0|[1-9][0-9]*)|1\.1\.[01234])"
    if requested is None and re.fullmatch(base + r"\.dev(?:0|[1-9][0-9]*)", version_id):
        return "development"
    if requested == version_id and re.fullmatch(base, version_id):
        return "local"
    raise ValueError(
        "开发构建需要允许版本的 .devN 后缀，本机版须用 --local-candidate 指定一致的 1.0.x 或 1.1.0 至 1.1.4"
    )


def check_packages(root: Path, artifacts: Path, config: dict) -> Path:
    """功能名：对照提交逐件核验可安装的源码包与 wheel。
    适用条件：输入是本次从 Git 提取的文件和本地生成的两份安装包。
    子功能：核对版本文件名、全部产品代码、工作台与宿主资源、共享模块和源码说明。
    不适用条件：不解包外部下载，不验证运行结果或证明作者身份。
    """
    tag = config["project"]["version"]
    prefix = f"lingshu_memory-{tag}"
    wheel = artifacts / f"{prefix}-py3-none-any.whl"
    source = artifacts / f"{prefix}.tar.gz"
    if set(artifacts.iterdir()) != {wheel, source}:
        raise ValueError("产物名称或版本不一致")
    required = {
        path.relative_to(root).as_posix()
        for path in (root / "lingshu").rglob("*")
        if path.is_file()
    }
    policy = json.loads((root / "scripts/windows_policy.json").read_text("utf8"))
    expected = set(policy["python_files"])
    for package, paths in config["tool"]["setuptools"]["package-data"].items():
        expected.update(package.replace(".", "/") + "/" + leaf for leaf in paths)
    if required != expected:
        raise ValueError("产品源码或资源与审定目录不一致")
    modules = config["tool"]["setuptools"]["py-modules"]
    required.add("framework/__init__.py")
    required.update(name.replace(".", "/") + ".py" for name in modules)
    with zipfile.ZipFile(wheel) as archive:
        all_names = archive.namelist()
        if len(all_names) != len(set(all_names)):
            raise ValueError("wheel 条目重复")
        meta_prefix = f"{prefix}.dist-info/"
        meta = {
            n.removeprefix(meta_prefix) for n in all_names if n.startswith(meta_prefix)
        }
        allowed_meta = {
            "METADATA",
            "WHEEL",
            "RECORD",
            "entry_points.txt",
            "top_level.txt",
            "licenses/LICENSE",
        }
        if meta != allowed_meta:
            raise ValueError("wheel 元数据缺件或多件")
        names = [n for n in all_names if not n.startswith(meta_prefix)]
        if sorted(names) != sorted(required) or any(
            archive.read(name) != (root / name).read_bytes() for name in required
        ):
            raise ValueError("wheel 缺件、多件或与源码不一致")
    originals = required | {"pyproject.toml", "LICENSE", "README.md"}
    generated = {"PKG-INFO", "setup.cfg"} | {
        "lingshu_memory.egg-info/" + leaf for leaf in (
            "PKG-INFO", "SOURCES.txt", "dependency_links.txt", "entry_points.txt", "requires.txt", "top_level.txt"
        )
    }
    with tarfile.open(source, "r:gz") as bundle:
        seen = set()
        for item in bundle:
            if item.isdir():
                if item.name != prefix and (
                    not item.name.startswith(prefix + "/")
                    or "\\" in item.name
                    or ".." in item.name.split("/")
                ):
                    raise ValueError("源码包结构不符")
                continue
            name = item.name.removeprefix(prefix + "/")
            if not item.isfile() or name == item.name or name in seen:
                raise ValueError("源码包结构不符")
            seen.add(name)
            if name in originals:
                data = bundle.extractfile(item)
                if data is None or data.read() != (root / name).read_bytes():
                    raise ValueError("源码包内容不一致")
            elif name not in generated:
                raise ValueError("源码包多件")
        if seen != originals | generated:
            raise ValueError("源码包缺件")
    return wheel


def check_dsh_guide(guide: str, engines: str, tag: str) -> None:
    """功能名：核对 DSH 随包说明。适用条件：构建归档和本地插件暂存。
    子功能：核对标题、门户发布页、离线包名及每个完整宿主版本，避免前缀或正文其他位置误命中。
    不适用条件：不要求 npm 已发布，也不判断宿主实际兼容性。
    """
    hosts = [host.strip() for host in engines.split("||")]
    lines = re.findall(r"^已验收 ([^。\r\n]+)。", guide, re.MULTILINE)
    stated = re.split(r"\s*(?:、|和)\s*", lines[0]) if len(lines) == 1 else []
    portal = f"https://github.com/FuRongJun-1999/dsh-memory/releases/tag/v{tag}"
    offline = re.findall(r"^npm install [^\r\n]*?\./furongjun1999-dsh-memory-([^/\s]+)\.tgz(?=\s|$)",
                         guide, re.MULTILINE)
    if (not guide.startswith(f"# 灵枢记忆 {tag} ")
            or re.findall(r"\[发布页\]\(([^)\r\n]+)\)", guide) != [portal]
            or offline != [tag]
            or not all(hosts) or len(hosts) != len(set(hosts))
            or sorted(stated) != sorted(hosts)):
        raise ValueError("DSH 随包说明与发布页或宿主清单版本不一致")


def check_versions(root: Path, tag: str) -> None:
    """功能名：打包前核对同批版本。适用条件：从可信提交提取构建输入。
    子功能：同时检查 Python 运行时、Windows 说明、DSH 包清单与随包 README，含不带 Windows 的构建。
    不适用条件：不判断某个版本在远端是否已经发布。
    """
    runtime = (root / "lingshu/adapters/release.py").read_text("utf8").splitlines()
    heading = (root / "docs/V4_TRIAL.md").read_text("utf8").splitlines()[0]
    npm = json.loads((root / "scripts/dsh_npm/package.json").read_bytes())
    wheels = [name for name in npm["files"] if name.endswith(".whl")]
    readme = (root / "scripts/dsh_npm/README.md").read_text("utf8")
    check_dsh_guide(readme, npm["engines"]["dsh"], tag)
    if (f'VERSION = "{tag}"' not in runtime or tag not in heading.split() or npm["version"] != tag
            or wheels != [f"lingshu_memory-{tag}-py3-none-any.whl"]):
        raise ValueError("项目、运行时、DSH 包与试用指南版本不一致")


def build(destination: Path, windows: bool, requested: str | None = None) -> str:
    """功能名：从选定提交生成本机资产和可审查记录。
    适用条件：可信、干净的 Git 检出，使用不存在的仓库外目标目录。
    子功能：从提交提取构建输入，先核对各入口版本，再生成安装件、来源记录及清单。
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
                "pyproject.toml",
                "LICENSE",
                "README.md",
                "scripts/dsh_npm/package.json",
                "scripts/dsh_npm/README.md",
                "scripts/windows_trial.py",
                "scripts/v4_windows.py",
                "scripts/windows_policy.json",
                "scripts/restore_windows.ps1",
                "docs/V4_TRIAL.md",
            ],
            cwd=ROOT,
            shell=False,
            check=True,
        )
        with zipfile.ZipFile(archive) as z:
            z.extractall(root)
        config = tomllib.loads((root / "pyproject.toml").read_text("utf8"))
        tag = config["project"]["version"]
        track = channel(tag, requested)
        check_versions(root, tag)
        artifacts = root / "artifacts"
        artifacts.mkdir()
        run(
            root,
            "-c",
            "from setuptools import build_meta as b; b.build_sdist('artifacts'); b.build_wheel('artifacts')",
        )
        wheel = check_packages(root, artifacts, config)
        metadata = {
            "repository": "FuRongJun-1999/dsh-lingshu-memory",
            "commit": commit,
            "channel": track,
            "version": tag,
            "python": platform.python_version(),
            "platform": sys.platform,
            "setuptools": version("setuptools"),
            "signed": False,
        }
        if windows:
            portable(root, wheel, artifacts, tag)
            with zipfile.ZipFile(artifacts / f"lingshu-{tag}-windows-x64.zip") as archive:
                contents = archive.read(f"lingshu-{tag}-windows-x64/_internal/bundle.json")
                metadata["windows_build"] = hashlib.sha256(contents).hexdigest()[:12]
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
    make.add_argument(
        "--local-candidate",
        metavar="VERSION",
        help="明确选择与当前源码版本相同的本机发行候选",
    )
    check = commands.add_parser("verify")
    check.add_argument("folder", type=Path)
    check.add_argument("--manifest-sha256", required=True)
    args = parser.parse_args()
    if args.action == "verify":
        print("核验通过", verify(args.folder, args.manifest_sha256), "个文件")
    else:
        print("清单 SHA-256", build(args.folder, args.windows, args.local_candidate))


if __name__ == "__main__":
    main()
