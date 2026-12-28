"""本机 npm 入口的固定 Python 辅助程序。只接受独立解释器。"""

import hashlib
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
        result = {"entry": (bridge.ASSETS / "dsh_host.mjs").as_uri()}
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
        sys.exit(main(*sys.argv[1:]))
    except Exception:
        sys.exit(2)
