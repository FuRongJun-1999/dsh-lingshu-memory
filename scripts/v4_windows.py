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
from importlib.metadata import distribution
from PyInstaller.utils.win32.versioninfo import (
    VSVersionInfo, FixedFileInfo, StringFileInfo, StringTable, StringStruct, VarFileInfo, VarStruct)
root = Path({root})
tag = {tag}
number = {number}
info = VSVersionInfo(ffi=FixedFileInfo(filevers=number, prodvers=number, fileType=1), kids=[
    StringFileInfo([StringTable("080404B0", [
        StringStruct("FileVersion", tag), StringStruct("ProductVersion", tag),
        StringStruct("ProductName", "灵枢记忆"), StringStruct("FileDescription", "Lingshu-{source}")])]),
    VarFileInfo([VarStruct("Translation", [2052, 1200])])])
notice = next(p for p in distribution('pyrage').files if str(p).endswith('.dist-info/licenses/LICENSE'))
a = Analysis([{entry}], pathex=[str(root)], hiddenimports=['pyrage'],
             datas=[(str(root / "lingshu" / "studio" / ext), "lingshu/studio")
                    for ext in ("*.js", "*.css", "*.html")] + [
                 (str(notice.locate()), "pyrage"),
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
    if (not re.fullmatch(r"(?:1\.0\.(?:0|[1-9]\d*)|1\.1\.[01234])(?:\.dev(?:0|[1-9]\d*))?", tag)
            or f'VERSION = "{tag}"' not in module.splitlines() or tag not in first.split()):
        raise ValueError("项目、程序与离线指南的版本不一致")
    return tag


def source_id():
    """功能名：计算候选源码摘要。适用条件：打包或复核同版说明。
    子功能：按相对路径及内容绑定程序、资源、构建入口和离线说明。不适用条件：不代替依赖清单和签名。
    """
    inputs = [ROOT / name for name in ("scripts/windows_trial.py", "scripts/v4_windows.py",
                                        "scripts/windows_policy.json", "scripts/restore_windows.ps1",
                                        "docs/V4_TRIAL.md", "LICENSE", "pyproject.toml")]
    modules = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf8"))["tool"]["setuptools"]["py-modules"]
    inputs.extend(ROOT / (module.replace(".", "/") + ".py") for module in modules)
    inputs.append(ROOT / "framework/__init__.py")
    inputs.extend(p for p in (ROOT / "lingshu").rglob("*") if p.suffix in {".py", ".html", ".css", ".js", ".mjs"})
    index = {p.relative_to(ROOT).as_posix(): sha256(p.read_bytes()).hexdigest() for p in inputs}
    return sha256(json.dumps(index, sort_keys=True).encode()).hexdigest()


def policy():
    """功能名：读取经审阅的程序目录。适用条件：与发行源码一起检出的独立清单。
    子功能：固定解释器、构建器、运行时及冻结模块。不适用条件：不从待验安装目录学习名单。
    """
    return json.loads((ROOT / "scripts/windows_policy.json").read_text("utf8"))


def digest(data):
    """功能名：生成有序文件集合摘要。适用条件：本次构建的名称或内容表。
    子功能：规范化键序，避免目录遍历顺序改变结果。不适用条件：不证明本地程序已签名。
    """
    return sha256(json.dumps(data, sort_keys=True).encode("ascii")).hexdigest()


def inputs():
    """功能名：生成应交付的项目文件。适用条件：单一审定提交的安装资源。
    子功能：固定脚本、页面、指南和许可证，用于构建与独立复核。不适用条件：不收取工作目录中的其他文件。
    """
    data = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["tool"]["setuptools"]["package-data"]
    names = ["lingshu/studio/" + name for name in data["lingshu.studio"]] + ["lingshu/adapters/dsh_chat.mjs"]
    content = {"_internal/" + name: (ROOT / name).read_bytes() for name in names}
    source = (ROOT / "docs/V4_TRIAL.md").read_text(encoding="utf8").split("\n\n[工作任务树]")[0]
    content["先读我.txt"] = source.replace("**", "").replace(chr(96), "").replace("\n", "\r\n").encode("utf-8-sig")
    content["LICENSE.txt"] = (ROOT / "LICENSE").read_bytes()
    return content


def verify_files(inventory):
    """功能名：复核程序完整集合。适用条件：打包前或打开构建压缩包。
    子功能：核对独立的运行时名称与内容摘要、项目文件和启动器。不适用条件：不放行随附清单额外声明的文件。
    """
    lock = policy()
    extra = {"灵枢.exe", "lingshu-mcp.exe", "_internal/lingshu-mcp.sha256",
             "恢复完整程序.cmd", "_internal/base_library.zip"}
    reference = {k: sha256(v).hexdigest() for k, v in inputs().items()}
    if not extra <= inventory.keys() or any(inventory.get(k) != h for k, h in reference.items()):
        raise ValueError("程序、说明或 DSH 接入资源不完整")
    runtime = {k: v for k, v in inventory.items() if k not in extra and k not in reference}
    if digest(sorted(runtime)) != lock["names"] or digest(runtime) != lock["runtime"]:
        raise ValueError("运行时的文件集合或内容不匹配")


def verify_library(stream):
    """功能名：核对冻结基础库。适用条件：本地生成的标准库压缩包。
    子功能：比对全部文件名和 155 个源模块的代码，排除时间戳差异。不适用条件：不执行归档代码。
    """
    import os

    with ZipFile(stream) as z:
        names = z.namelist()
        if digest(sorted(names)) != policy()["stdlib"]:
            raise ValueError("冻结基础库目录有变化")
        for name in names:
            if not _same_code(marshal.loads(z.read(name)[16:]), Path(os.__file__).parent / name[:-1]):
                raise ValueError("基础库不匹配 " + name)


def restore_text():
    """功能名：生成独立恢复脚本。适用条件：Windows 交付件已确定版本与来源。
    子功能：将目标锁定为官方指定版本和相同构建来源。不适用条件：不读取助手设置、用户凭据或网络参数。
    """
    raw = (ROOT / "scripts/restore_windows.ps1").read_text("utf8")
    return raw.replace("__VERSION__", version_id()).replace("__SOURCE__", source_id())


def recovery_command(inventory):
    """功能名：构造可直接双击的独立恢复入口。适用条件：同批两份程序已生成。
    子功能：固定原程序摘要，以系统自带的 PowerShell 运行内嵌本地脚本。不适用条件：不请求管理员权限或加载用户配置。
    """
    ps = restore_text().replace("__GUI__", inventory["灵枢.exe"]).replace("__SERVICE__", inventory["lingshu-mcp.exe"])
    command = (
        '@echo off\r\nsetlocal DisableDelayedExpansion\r\nset "LINGSHU_RESTORE_FILE=%~f0"\r\n'
        '"%SystemRoot%\\System32\\WindowsPowerShell\\v1.0\\powershell.exe" -NoLogo -NoProfile -NonInteractive '
        '-Command "$ErrorActionPreference=\'Stop\'; $f=$env:LINGSHU_RESTORE_FILE; '
        '$body=([IO.File]::ReadAllText($f,[Text.Encoding]::UTF8) -split [char]10,6)[5]; '
        '& ([ScriptBlock]::Create($body))"\r\nexit /b %errorlevel%\r\n'
    )
    return command.encode("ascii") + ps.replace("\n", "\r\n").encode("utf8")


def release_pins():
    """功能名：取得同一构建的独立检查依据。适用条件：冻结入口或从相同源码验收。
    子功能：汇集源码、外部依赖、界面与恢复脚本的权威值。不适用条件：不从待检目录或其清单取值。
    """
    lock = policy()
    reference = {k: sha256(v).hexdigest() for k, v in inputs().items()}
    return (source_id(), lock["runtime"], lock["stdlib"], reference, restore_text(),
            recovery_command({"灵枢.exe": "__GUI__", "lingshu-mcp.exe": "__SERVICE__"}))


def frozen_entry():
    """功能名：固定构建期目录与恢复入口。适用条件：冻结主程序及服务或对照同批入口源码。
    子功能：将外部依赖、页面和来源摘要写入两个入口。不适用条件：不把测试代码或可配置的下载地址写入程序。
    """
    pin = release_pins()
    raw = (ROOT / "scripts/windows_trial.py").read_text("utf8")
    if raw.count("PINS = ()") != 1:
        raise ValueError("缺少构建入口")
    return raw.replace("PINS = ()", "PINS = " + repr(pin)).encode("utf8")


def check_boot(archive):
    """功能名：检查所有引导模块。适用条件：本地固定版本的 PyInstaller 归档。
    子功能：按名称、类型、启动参数和代码逐件比对。不适用条件：不允许任意同前缀脚本、二进制或数据条目。
    """
    import os
    import PyInstaller

    root = Path(PyInstaller.__file__).parent
    loader = root / "loader"
    scripts = {"struct": Path(os.__file__).with_name("struct.py"), "pyiboot01_bootstrap": loader / "pyiboot01_bootstrap.py"}
    for name in ("pyimod01_archive", "pyimod02_importers", "pyimod03_ctypes", "pyimod04_pywin32"):
        scripts[name] = loader / (name + ".py")
    for key in ("inspect", "pkgutil", "multiprocessing", "pywintypes", "setuptools", "cryptography_openssl", "_tkinter"):
        home = root.parent / "_pyinstaller_hooks_contrib" if key in ("cryptography_openssl", "pywintypes") else root / "hooks"
        name = "pyi_rth_" + key
        scripts[name] = home / "rthooks" / (name + ".py")
    allowed = {k: "m" if k == "struct" or k.startswith("pyimod") else "s" for k in scripts}
    allowed.update({"windows_trial": "s", "PYZ.pyz": "z"})
    if ({k: v[-1] for k, v in archive.toc.items()} != allowed
            or archive.options != ["pyi-contents-directory _internal"]):
        raise ValueError("引导目录或启动参数与构建输入不匹配")
    for name, path in scripts.items():
        if not _same_code(marshal.loads(archive.extract(name)), path):
            raise ValueError("引导代码不匹配 " + name)


def check_modules(names):
    """功能名：核对冻结产品和依赖目录。适用条件：检查 PYZ 内的全部模块。
    子功能：项目模块逐一列出，外部依赖锁定集合。不适用条件：不因模块名字看似普通而放行多件。
    """
    lock = policy()
    products = set(lock["products"])
    if not products <= set(names) or digest(sorted(set(names) - products)) != lock["libraries"]:
        raise ValueError("冻结产品或依赖模块目录改变")


def _test_module(name: str) -> bool:
    """功能名：检查冻结模块名称。适用条件：交付入口及其内置模块目录。
    子功能：检查完整层级，识别独立联验、测试脚本和模拟模块。不适用条件：不导入被检查的包。
    """
    pieces = re.split(r"[./\\\\]", name.casefold())
    return (pieces[0].startswith(("persona_", "v11_")) or pieces[0] in {"windows_trial_qa", "trial_release"}
            or pieces[:2] == ["unittest", "mock"] or any(
        part in {"scripts", "tests", "test", "qa", "pytest"} or part.startswith(("v4_", "v11_", "test_"))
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
    check_boot(archive)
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
            or marshal.loads(entry) != compile(frozen_entry(), "windows_trial.py", "exec", dont_inherit=True, optimize=0)):
        raise ValueError("交付入口与当前源码不符或含联验代码")
    pyz = archive.open_embedded_archive("PYZ.pyz")
    check_modules(pyz.toc)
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
    for label, data in inputs().items():
        if "/" not in label:
            with (folder / label).open("xb") as stream:
                stream.write(data)
    inventory = {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
                 for p in sorted(folder.rglob("*")) if p.is_file()}
    recovery = "恢复完整程序.cmd"
    with (folder / recovery).open("xb") as stream:
        stream.write(recovery_command(inventory))
    inventory[recovery] = sha256((folder / recovery).read_bytes()).hexdigest()
    verify_files(inventory)
    verify_library(folder / "_internal/base_library.zip")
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
    import platform
    import PyInstaller
    from importlib.metadata import version
    if not find_spec("pyrage") or version("pyrage") != "1.4.0":
        parser.error("构建环境缺少审定版本的 pyrage 加密组件")
    if PyInstaller.__version__ != policy()["pyinstaller"] or platform.python_version() != policy()["python"]:
        raise ValueError("请使用审定版本的 Python 和 PyInstaller")
    number = tuple(map(int, re.findall(r"\d+", tag)))
    number += (0,) * (4 - len(number))
    dest.mkdir(parents=True, exist_ok=False)
    work = TemporaryDirectory()
    try:
        tmp = work.name
        file = Path(tmp) / "v4_windows.spec"
        entry = Path(tmp) / "windows_trial.py"
        entry.write_bytes(frozen_entry())
        file.write_text(SPEC.format(root=repr(str(ROOT)), tag=repr(tag), number=number,
                                    entry=repr(str(entry)), source=source_id()), encoding="utf8")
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
