"""本机 npm 入口的固定 Python 辅助程序。只接受独立解释器。"""

import base64
import hashlib
import os
import subprocess
import sysconfig
import venv
import importlib.metadata as metadata
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve().parent
VERSION = json.loads((HERE / "package.json").read_text(encoding="utf8"))["version"]
WHEEL = HERE / f"lingshu_memory-{VERSION}-py3-none-any.whl"
PIN = "__WHEEL_SHA256__"


def installed():
    """功能名：核实安装来源。适用条件：由本机受信任的独立虚拟环境启动。
    子功能：核对插件与安装包版本、导入位置和 wheel 中的程序及资源。不适用条件：认证整机或第三方依赖。
    """
    if (
        not sys.flags.isolated
        or sys.prefix == sys.base_prefix
        or sys.version_info < (3, 11)
    ):
        raise ValueError
    dist = metadata.distribution("lingshu-memory")
    if dist.version != VERSION or hashlib.sha256(WHEEL.read_bytes()).hexdigest() != PIN:
        raise ValueError
    for package in ("lingshu", "framework"):
        spec = importlib.util.find_spec(package)
        origin = Path(dist.locate_file(f"{package}/__init__.py")).resolve()
        if (
            not origin.is_relative_to(Path(sys.prefix).resolve())
            or not spec
            or not spec.origin
        ):
            raise ValueError
        if Path(spec.origin).resolve() != origin:
            raise ValueError
    with zipfile.ZipFile(WHEEL) as archive:
        for name in archive.namelist():
            if name.startswith(("lingshu/", "framework/")):
                path = Path(dist.locate_file(name))
                if path.is_symlink() or path.read_bytes() != archive.read(name):
                    raise ValueError
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server
    from lingshu import dsh_bridge

    if not callable(Server) or not callable(stdio_server):
        raise ValueError
    return dsh_bridge


def prerequisites():
    """功能名：列出配套核心实际需要的依赖。适用条件：旧版受信虚拟环境中的本机分发元数据。
    子功能：按版本、系统标记及依赖选项遍历，拒绝未固定来源、缺失文件和外部加载。不适用条件：不联网下载或复制整个环境。
    """
    try:
        from packaging.requirements import Requirement
    except ImportError:
        from pip._vendor.packaging.requirements import Requirement

    site = Path(sysconfig.get_path("purelib")).resolve()
    prefix = Path(sys.prefix).resolve()
    if not site.is_relative_to(prefix):
        raise ValueError
    import site as sites
    allowed = {Path(p).resolve() for p in sites.getsitepackages() if Path(p).name == "site-packages"}
    sources = {}
    pending = [Requirement("mcp>=2.3,<3"), Requirement("PyYAML>=6.0.3,<7")]
    if sys.platform == "win32":
        pending.append(Requirement("pywin32>=311"))
    visited, files = set(), {}
    while pending:
        req = pending.pop()
        dist = metadata.distribution(req.name)
        if req.url or not req.specifier.contains(dist.version):
            raise ValueError
        for extra in {"", *req.extras}:
            key = (dist.metadata["Name"].lower(), extra)
            if key in visited:
                continue
            visited.add(key)
            for text in dist.requires or ():
                child = Requirement(text)
                if child.marker is None or child.marker.evaluate({"extra": extra}):
                    pending.append(child)
        origin = Path(dist.locate_file("")).resolve()
        if not dist.files or origin not in allowed:
            raise ValueError
        for part in dist.files:
            if ".." in part.parts or part.suffix == ".pyc" or "__pycache__" in part.parts:
                continue
            if part.is_absolute() or (part.suffix == ".pth" and part.name != "pywin32.pth"):
                raise ValueError
            source = Path(dist.locate_file(part))
            if source.is_symlink() or not source.resolve(strict=True).is_relative_to(origin):
                raise ValueError
            if part.hash and part.hash.mode == "sha256":
                pin = base64.urlsafe_b64decode(part.hash.value + "==").hex()
            elif part.name == "RECORD" and part.parent.name.endswith(".dist-info"):
                pin = hashlib.sha256(source.read_bytes()).hexdigest()
            else:
                raise ValueError
            if files.setdefault(part.as_posix(), pin) != pin:
                raise ValueError
            sources[part.as_posix()] = source
    return site, files, sources


def isolated_program():
    """功能名：从随包核心建立专用副本。适用条件：旧版已有专用环境、依赖齐全、插件包通过摘要核对。
    子功能：仅复制依赖清单内的已核实文件，校验每项内容、程序来源与缓存，异常副本原样留下。不适用条件：不运行 pip 安装或修改原环境。
    """
    if (not sys.flags.isolated or sys.prefix == sys.base_prefix or sys.version_info < (3, 11)
            or hashlib.sha256(WHEEL.read_bytes()).hexdigest() != PIN):
        raise ValueError
    previous = metadata.distribution("lingshu-memory")
    if (previous.version not in {"1.0.8", "1.0.9", "1.0.10", "1.1.0", VERSION}
            or not Path(previous.locate_file("")).resolve().is_relative_to(Path(sys.prefix).resolve())):
        raise ValueError
    site, files, sources = prerequisites()
    with zipfile.ZipFile(WHEEL) as whl:
        for name in whl.namelist():
            if (name in files or "\\" in name or ":" in name or set(name.split("/")) & {"", ".", ".."}):
                raise ValueError
            files[name] = hashlib.sha256(whl.read(name)).hexdigest()
    identity = [PIN, sys.prefix, sys.base_prefix, sys.version, sorted(files.items())]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    local = Path(os.environ["LOCALAPPDATA"]) if sys.platform == "win32" else Path.home()/".local/share"
    base = local/"LingshuPrograms"/("core-"+key)
    if not local.is_absolute() or local.anchor.startswith(("//", "\\\\")) or base.resolve() != base:
        raise ValueError
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    relative = site.relative_to(Path(sys.prefix).resolve())
    binary = Path("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    for path in sorted(base.glob("copy-*"), reverse=True):
        try:
            if path.resolve() == path and valid_copy(path, relative, binary, files):
                return path / binary
        except OSError:
            continue
    path = Path(tempfile.mkdtemp(prefix="copy-", dir=base))
    venv.EnvBuilder(with_pip=False, symlinks=False).create(path)
    target = path / relative
    target.mkdir(exist_ok=True, parents=True)
    with zipfile.ZipFile(WHEEL) as whl:
        for name, pin in files.items():
            data = whl.read(name) if name in whl.NameToInfo else sources[name].read_bytes()
            if hashlib.sha256(data).hexdigest() != pin:
                raise ValueError
            dest = target / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            with dest.open("xb") as stream:
                stream.write(data)
    if not valid_copy(path, relative, binary, files):
        raise ValueError
    return path / binary


def valid_copy(path, relative, binary, files):
    """功能名：核对专用程序。适用条件：新建或复用本机独立环境。
    子功能：校验解释器、启动目录、文件全集和摘要，不复用额外模块、重定向或未完成副本。不适用条件：不为整台计算机背书。
    """
    cfg = (path/"pyvenv.cfg").read_text("utf8")
    if (not cfg.startswith("home = "+str(Path(sys._base_executable).parent)+"\n")
            or "include-system-site-packages = false" not in cfg):
        return False
    program = path / binary
    if (program.resolve() != program or program.read_bytes()!=Path(sys.executable).read_bytes()
            or (path/"pyvenv.cfg").resolve() != path/"pyvenv.cfg"):
        return False
    target = path / relative
    seen = set()
    for item in target.rglob("*"):
        if item.is_symlink() or item.resolve() != item:
            return False
        if item.is_file():
            name = item.relative_to(target).as_posix()
            if name not in files or hashlib.sha256(item.read_bytes()).hexdigest() != files[name]:
                return False
            seen.add(name)
    return seen == files.keys()


def retry(arguments):
    """功能名：插件配套程序自修复。适用条件：首次检查明确命中核心错版或文件不全。
    子功能：独立解释器用相同的固定校验器再验一次，校验成功才交付。失败保持原配置。不适用条件：不为用户签发或扩大权限。
    """
    python = isolated_program()
    return subprocess.run([str(python), "-I", "-B", "-X", "utf8", str(HERE/"runtime.py"),
                           "--verified-copy", *arguments], timeout=150, check=False).returncode


def exercise(bridge, root):
    """功能名：从 npm 入口做原生试接。适用条件：真实宿主程序和临时合成库。
    子功能：复用原版自检，在临时目录将原生命令装配定向到本包；保持原始断言。
    不适用条件：装载现役配置或替用户批准会话。
    """
    original = bridge.ASSETS
    with tempfile.TemporaryDirectory() as tmp:
        staging = Path(tmp).resolve()
        probe = "dsh_check.mjs"
        (staging / probe).write_bytes((original / probe).read_bytes())
        for name in ("dsh_host.mjs", "dsh_plugin.mjs", "dsh_session.mjs"):
            target = HERE / "index.mjs" if name == "dsh_host.mjs" else original / name
            (staging / name).write_text(
                "export * from " + json.dumps(target.as_uri()) + ";\n", encoding="utf8"
            )
        bridge.ASSETS = staging
        try:
            return bridge.exercise(root)
        finally:
            bridge.ASSETS = original


def main(mode, directory, *args):
    """功能名：分派环境核对、试接或生成配置。适用条件：新版宿主及明确的安装路径。
    子功能：拒绝版本不符，补丁只打印到本机。不适用条件：签发授权、修改配置或自动切换。
    """
    try:
        bridge = installed()
    except Exception:
        return 3
    root = Path(directory)
    bridge.host_version(root)
    bridge.profile(root)
    if mode == "locate" and not args:
        result = {"entry": (bridge.ASSETS / "dsh_host.mjs").as_uri(), "python": sys.executable}
    elif mode == "check" and not args:
        result = exercise(bridge, root)
    elif mode == "patch" and len(args) == 1:
        try:
            config = bridge.profile(root, Path(args[0]))["config"]
        except (ValueError, RuntimeError, OSError):
            return 4
        result = [
            {"id": "furongjun1999-dsh-memory-v1", "disabled": False, "config": config}
        ]
    else:
        return 2
    print(json.dumps(result, ensure_ascii=True))
    return 0


if __name__ == "__main__":
    try:
        copied = sys.argv[1] == "--verified-copy"
        args = sys.argv[2 if copied else 1:]
        result = main(*args)
        if result == 3 and not copied and args[0] in {"locate", "check", "patch"}:
            try:
                result = retry(args)
            except Exception:
                result = 3
        sys.exit(result)
    except Exception:
        sys.exit(2)
