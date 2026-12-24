"""离线核对对照包与源码，再单独组装原生 npm 插件。不下载、不发布。"""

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


def stage(wheel: Path, output: Path):
    """功能名：组装松笺原生 npm 候选。
    适用条件：可信构建输出、仓库完整、新建目标。
    子功能：核对版本、离线对照 wheel 元数据和接入模块，只装入列明的插件文件。
    不适用条件：不验证签名或依赖，不执行安装、发布或替换现有目录。
    """
    raw = (SOURCE / "package.json").read_bytes()
    manifest = json.loads(raw)
    version = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"][
        "version"
    ]
    name = f"lingshu_memory-{version}-py3-none-any.whl"
    if wheel.name != name or not manifest["version"].startswith(version + "-native."):
        raise ValueError("version")
    files = ["index.mjs", "bridge.mjs", "cli.mjs", "cordis.patch.yml"]
    if manifest["files"] != files:
        raise ValueError("files")
    data = wheel.read_bytes()
    checksum = hashlib.sha256(data).hexdigest()
    with zipfile.ZipFile(BytesIO(data)) as archive:
        meta = BytesParser().parsebytes(
            archive.read(f"lingshu_memory-{version}.dist-info/METADATA")
        )
        if meta["Version"] != version or meta["Name"] != "lingshu-memory":
            raise ValueError("metadata")
        for path in (
            "lingshu/dsh_bridge.py",
            "lingshu/adapters/dsh_plugin.mjs",
            "lingshu/adapters/dsh_session.mjs",
            "lingshu/adapters/dsh_check.mjs",
            "lingshu/adapters/dsh_host.mjs",
        ):
            if archive.read(path) != (ROOT / path).read_bytes():
                raise ValueError("bridge")
    items = {
        "package.json": raw,
        "LICENSE": (ROOT / "LICENSE").read_bytes(),
    }
    for file in [*files, "README.md"]:
        items[file] = (SOURCE / file).read_bytes()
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
