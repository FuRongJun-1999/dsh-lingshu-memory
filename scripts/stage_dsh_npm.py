"""把已经构建的工作台 wheel 与 npm 入口装入新的本地目录。不下载、不发布。"""

import argparse
import hashlib
import json
from pathlib import Path
import tomllib
import zipfile
from email.parser import BytesParser
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scripts/dsh_npm"
PIN = "__WHEEL_SHA256__"


def stage(wheel: Path, output: Path):
    """功能名：组装与 Python 核心同版本的 npm 候选。
    适用条件：可信构建输出、仓库完整、新建目标。
    子功能：核对两份版本声明、运行时版本、wheel 元数据和接入模块，将实测摘要写入入口。
    不适用条件：不验证签名或依赖，不执行安装、发布或替换现有目录。
    """
    raw = (SOURCE / "package.json").read_bytes()
    manifest = json.loads(raw)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"][
        "version"
    ]
    name = f"lingshu_memory-{version}-py3-none-any.whl"
    config = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["tool"]["setuptools"]
    required = set(json.loads((ROOT / "scripts/windows_policy.json").read_text("utf8"))["python_files"])
    for package, files in config["package-data"].items():
        required.update(package.replace(".", "/") + "/" + x for x in files)
    required.add("framework/__init__.py")
    required.update(x.replace(".", "/")+".py" for x in config["py-modules"])
    meta_paths = {f"lingshu_memory-{version}.dist-info/{x}" for x in
                  ("METADATA", "WHEEL", "RECORD", "entry_points.txt", "top_level.txt", "licenses/LICENSE")}
    if (
        wheel.name != name
        or manifest["version"] != version
        or name not in manifest["files"]
    ):
        raise ValueError("version")
    data = wheel.read_bytes()
    checksum = hashlib.sha256(data).hexdigest()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        if (sorted(archive.namelist()) != sorted(required | meta_paths)
                or any(archive.read(k) != (ROOT / k).read_bytes() for k in required)):
            raise ValueError("wrong artifact contents")
        meta = BytesParser().parsebytes(
            archive.read(f"lingshu_memory-{version}.dist-info/METADATA")
        )
        if meta["Version"] != version or meta["Name"] != "lingshu-memory":
            raise ValueError("metadata")
        if f'VERSION = "{version}"' not in archive.read("lingshu/adapters/release.py").decode("utf8").splitlines():
            raise ValueError("runtime version")
        for path in (
            "lingshu/__init__.py",
            "lingshu/adapters/release.py",
            "lingshu/persona_mcp.py",
            "lingshu/dsh_bridge.py",
            "lingshu/dsh_diary.py",
            "lingshu/plugins/scene_filing.py",
            "lingshu/adapters/dsh_plugin.mjs",
            "lingshu/adapters/dsh_session.mjs",
            "lingshu/adapters/dsh_check.mjs",
            "lingshu/adapters/dsh_diary.mjs",
            "lingshu/adapters/dsh_history.mjs",
            "lingshu/adapters/dsh_host.mjs",
            "lingshu/adapters/dsh_chat.mjs",
        ):
            if archive.read(path) != (ROOT / path).read_bytes():
                raise ValueError("bridge")
    items = {
        "package.json": raw,
        name: data,
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
    }
    for file in (
        "index.mjs",
        "bridge.mjs",
        "cli.mjs",
        "runtime.py",
        "cordis.patch.yml",
        "README.md",
    ):
        source = (SOURCE / file).read_text("utf8")
        if source.count(PIN) != int(file in ("bridge.mjs", "runtime.py", "README.md")):
            raise ValueError("pin")
        items[file] = source.replace(PIN, checksum).encode("utf8")
    if (set(items) != set(manifest["files"]) | {"package.json", "README.md", "LICENSE"}
            or not items["README.md"].decode().startswith("# 灵枢记忆 " + version + " ")
            or f"/tag/v{version})".encode() not in items["README.md"]):
        raise ValueError("npm files or guide mismatch")
    output.mkdir()
    for file, content in items.items():
        (output / file).write_bytes(content)
    print(checksum)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    stage(args.wheel, args.output)
