"""隔离候选目录，启动器和 stdio 共用一套运行时，不覆盖发行包。"""
import argparse
import json
import marshal
import re
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import sleep
import tomllib
from types import CodeType
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SPEC = """# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct)
root = Path({root})
tag = {tag}
number = {number}
info = VSVersionInfo(ffi=FixedFileInfo(filevers=number, prodvers=number, fileType=1), kids=[
    StringFileInfo([StringTable("080404B0", [
        StringStruct("FileVersion", tag), StringStruct("ProductVersion", tag),
        StringStruct("ProductName", "灵枢记忆")])]),
    VarFileInfo([VarStruct("Translation", [2052, 1200])])])
a = Analysis([str(root / "scripts" / "windows_trial.py")], pathex=[str(root)],
             datas=[(str(root / "lingshu" / "studio" / ext), "lingshu/studio")
                    for ext in ("*.js", "*.css", "*.html")] + [
                 (str(root / "lingshu/adapters/dsh_chat.mjs"), "lingshu/adapters")])
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="灵枢", version=info, console=False, upx=False)
stdio = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lingshu-mcp", version=info, console=True, upx=False)
app = COLLECT(gui, stdio, a.binaries, a.datas, name="lingshu-" + tag + "-windows-x64", upx=False)
"""


def version_id() -> str:
    """功能名：确定同批桌面与服务版本。适用条件：干净源码或已核对的 wheel 暂存区。
    子功能：核对项目清单、运行时常量和离线指南标题。不适用条件：不能自动递增或发布版本。
    """
    tag = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]["version"]
    module = (ROOT / "lingshu/adapters/release.py").read_text("utf8")
    first = (ROOT / "docs/V4_TRIAL.md").read_text("utf8").splitlines()[0]
    if (not re.fullmatch(r"(?:1\.0\.(?:0|[1-9]\d*)|1\.1\.0)(?:\.dev(?:0|[1-9]\d*))?", tag)
            or f'VERSION = "{tag}"' not in module.splitlines() or tag not in first.split()):
        raise ValueError("项目、程序与离线指南的版本不一致")
    return tag


def source_id():
    """功能名：计算候选源码摘要。适用条件：打包或复核同版说明。
    子功能：按相对路径及内容绑定程序、资源、构建入口和离线说明。不适用条件：不代替依赖清单和签名。
    """
    inputs = [ROOT / name for name in ("scripts/windows_trial.py", "scripts/v4_windows.py",
                                        "docs/V4_TRIAL.md", "LICENSE", "pyproject.toml")]
    modules = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["tool"]["setuptools"]["py-modules"]
    inputs.extend(ROOT / (module.replace(".", "/") + ".py") for module in modules)
    inputs.append(ROOT / "framework/__init__.py")
    inputs.extend(p for p in (ROOT / "lingshu").rglob("*") if p.suffix in {".py", ".html", ".css", ".js", ".mjs"})
    index = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in inputs}
    return sha256(json.dumps(index, sort_keys=True).encode()).hexdigest()


def _test_module(name: str) -> bool:
    """功能名：检查冻结模块名称。适用条件：交付入口及其内置模块目录。
    子功能：检查完整层级，识别独立联验、测试脚本和模拟模块。不适用条件：不导入被检查的包。
    """
    pieces = name.casefold().split(".")
    return (pieces[:2] == ["unittest", "mock"] or any(
        part in {"scripts", "tests", "test", "qa", "pytest"} or part.startswith(("v4_", "test_"))
        or part.endswith("_qa") for part in pieces))


def _same_code(code, path: Path) -> bool:
    """功能名：对照本次产品源码。适用条件：同一 Python 构建环境、未优化的项目脚本。
    子功能：比较完整代码对象和嵌套代码，不靠固定参数字符串推断同一版本。不适用条件：不执行归档中的代码。
    """
    return (isinstance(code, CodeType) and code == compile(
        path.read_bytes(), path.name, "exec", dont_inherit=True, optimize=0))


def check_archive(archive) -> None:
    """功能名：复核可信本地构建的内部目录。适用条件：由本次构建环境产生的 PyInstaller 归档。
    子功能：核对启动脚本、全部 PYZ 模块名及随包项目模块代码。不适用条件：不解析来源不明的程序或验证第三方签名。
    """
    scripts = {name for name, meta in archive.toc.items() if meta[-1] == "s"}
    extra = scripts - {"windows_trial", "pyiboot01_bootstrap"}
    if ("windows_trial" not in scripts or any(not name.startswith("pyi_rth_") for name in extra)
            or any(_test_module(name) for name in archive.toc)
            or {name for name, meta in archive.toc.items() if meta[-1] == "z"} != {"PYZ.pyz"}):
        raise ValueError("交付程序启动脚本不符")
    entry = archive.extract("windows_trial")
    forbidden = (b"--v4-test-", b"--v4-self-test", b"isolated_studio", b"isolated_upgrade", b"isolated_renewal", b"first_use",
                 b"askokcancel", b"unittest.mock", b"trial_home", b"LINGSHU_QA", b"_qa")
    if (not entry or any(token in entry for token in forbidden)
            or not _same_code(marshal.loads(entry), ROOT / "scripts/windows_trial.py")):
        raise ValueError("交付入口与当前源码不符或含联验代码")
    pyz = archive.open_embedded_archive("PYZ.pyz")
    required = {"lingshu.desktop", "lingshu.persona_mcp", "lingshu.studio.server"}
    if not required.issubset(pyz.toc) or any(_test_module(name) for name in pyz.toc):
        raise ValueError("交付程序缺少核心模块或含联验模块")
    # 只从检出目录建立对照表，不把归档提供的路径用于文件读取。
    sources = {}
    for package in ("lingshu", "framework"):
        for path in (ROOT / package).rglob("*.py"):
            parts = path.relative_to(ROOT).with_suffix("").parts
            name = ".".join(parts[:-1] if parts[-1] == "__init__" else parts)
            sources[name] = path
    for name in pyz.toc:
        if name.split(".")[0] in ("lingshu", "framework"):
            if name not in sources or not _same_code(pyz.extract(name), sources[name]):
                raise ValueError(f"冻结模块与本次源码不符 {name}")


def check_entry(program: Path) -> None:
    """功能名：核对交付程序的冻结入口。适用条件：刚由本次构建生成的可信可执行文件。
    子功能：读取内部目录并对照本次入口与项目模块。不适用条件：不接受外来程序，不替代启动与真实助手检查。
    """
    from PyInstaller.archive.readers import CArchiveReader

    check_archive(CArchiveReader(str(program)))
    print("PASS clean frozen entry", program.name)


def package(folder):
    """功能名：生成隔离试用包。适用条件：同一检出的启动器和指南。
    子功能：写入包版本、离线说明与许可证，打包后计算校验值。不适用条件：不覆盖已有压缩包或签名。
    """
    folder = Path(folder)
    tag = version_id()
    source = (ROOT / "docs/V4_TRIAL.md").read_text(encoding="utf8").split("\n\n[工作任务树]")[0]
    (folder / "先读我.txt").write_text(source.replace("**", "").replace("`", ""), encoding="utf-8-sig")
    (folder / "LICENSE.txt").write_bytes((ROOT / "LICENSE").read_bytes())
    inventory = {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
                 for p in sorted(folder.rglob("*")) if p.is_file()}
    source_hash = source_id()
    (folder / "_internal" / "bundle.json").write_text(
        json.dumps(dict(format=1, version=tag, schema="lingshu-persona-v1", source=source_hash, files=inventory), sort_keys=True),
        encoding="utf8")
    print("source", source_hash, "files", len(inventory))
    dest = folder.parent / f"lingshu-{tag}-windows-x64.zip"
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(folder.parent))
    checksum = sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".sha256").write_text(checksum+"  "+dest.name+"\n", encoding="utf8")
    print(dest.name, checksum, dest.stat().st_size)


def main():
    """功能名：构建桌面与服务。适用条件：Windows 的独立 PyInstaller 环境。
    子功能：核对依赖，将同一版号写入两个可执行文件、目录和配对清单。不适用条件：不修改正式发布。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    dest = parser.parse_args().output.resolve()
    if not find_spec("yaml") or not find_spec("mcp"):
        parser.error("请先在构建环境安装 mcp 可选依赖组（包括 PyYAML）")
    tag = version_id()
    number = tuple(map(int, re.findall(r"\d+", tag)))
    number += (0,) * (4 - len(number))
    dest.mkdir(parents=True, exist_ok=False)
    work = TemporaryDirectory()
    try:
        tmp = work.name
        file = Path(tmp) / "v4_windows.spec"
        file.write_text(SPEC.format(root=repr(str(ROOT)), tag=repr(tag), number=number), encoding="utf8")
        subprocess.run([sys.executable, "-X", "utf8", "-m", "PyInstaller", "--distpath", dest,
                        "--workpath", tmp, file], cwd=ROOT, check=True)
    finally:
        # Windows 可能在构建子进程退出后短暂占用刚生成的可执行文件。
        for delay in (0, 0.25, 0.5, 1, 2, 4):
            sleep(delay)
            try:
                work.cleanup()
                break
            except PermissionError:
                if delay == 4:
                    raise
    folder = dest / f"lingshu-{tag}-windows-x64"
    for program in ("灵枢.exe", "lingshu-mcp.exe"):
        check_entry(folder / program)
    checksum = sha256((folder / "lingshu-mcp.exe").read_bytes()).hexdigest()
    (folder / "_internal" / "lingshu-mcp.sha256").write_text(checksum, encoding="ascii")
    package(folder)


if __name__ == "__main__":
    main()
