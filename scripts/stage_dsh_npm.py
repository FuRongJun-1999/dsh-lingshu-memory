"""把已经构建的工作台 wheel 与 npm 入口装入新的本地目录。不下载、不发布。"""

import argparse
import hashlib
import json
from pathlib import Path
import sys
import tomllib
import zipfile
from email.parser import BytesParser
from io import BytesIO

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(ROOT))
SOURCE = ROOT / "scripts/dsh_npm"
PIN = "__WHEEL_SHA256__"


def portable(wheel, version, manifest, items, allow_missing=False):
    """功能名：随离线候选携带已核对的 Windows 程序。适用条件：同次构建的 ZIP 和 wheel。
    子功能：复查发行清单、版本、路径、内容与适配器，写入独立摘要。不适用条件：不下载、不发布或签名，不推定外部压缩包可信；allow_missing 只供非 Windows 开发核对，产物不能作为上架候选。
    """
    path = wheel.with_name(f"lingshu-{version}-windows-x64.zip")
    if not path.exists():
        if allow_missing:
            manifest["private"] = True
            items["package.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2)+"\n").encode("utf8")
            return "null"
        # 缺 Windows 程序包时不产出候选，避免把 pins=null 的包误当正式候选发布。
        raise ValueError("windows zip missing")
    from scripts import v4_windows
    from scripts.windows_trial import _unique
    from lingshu.adapters.instance import PROJECT

    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    listing = (path.parent / "SHA256SUMS.txt").read_text("utf-8-sig").splitlines()
    prefix = path.stem + "/"
    if [line for line in listing if line.endswith("  " + path.name)] != [digest + "  " + path.name]:
        raise ValueError("windows digest")
    with zipfile.ZipFile(BytesIO(raw)) as z:
        key = "_internal/bundle.json"
        record = z.read(prefix + key)
        meta = json.loads(record, object_pairs_hook=_unique)
        files = meta["files"]
        if (meta["version"] != version or type(meta["format"]) is not int or meta["format"] != 1
                or meta["schema"] != PROJECT or meta["source"] != v4_windows.source_id()
                or not isinstance(files, dict) or key in files
                or sorted(z.namelist()) != sorted(prefix + name for name in [key, *files])
                or any("\\" in name or ":" in name or set(name.split("/")) & {"", ".", ".."}
                       or hashlib.sha256(z.read(prefix + name)).hexdigest() != pin for name, pin in files.items())
                or not {"灵枢.exe", "lingshu-mcp.exe"} <= files.keys()
                or z.read(prefix + "_internal/lingshu/adapters/dsh_chat.mjs")
                != (ROOT / "lingshu/adapters/dsh_chat.mjs").read_bytes()):
            raise ValueError("windows mismatch")
        # 与 v4_bundle_check 同口径：清单外文件、错版运行时和恢复脚本改动都不能随包钉入。
        v4_windows.verify_files(files)
        if z.read(prefix + "_internal/lingshu-mcp.sha256") != files["lingshu-mcp.exe"].encode("ascii"):
            raise ValueError("windows mcp mismatch")
        v4_windows.verify_library(BytesIO(z.read(prefix + "_internal/base_library.zip")))
        if z.read(prefix + "恢复完整程序.cmd") != v4_windows.recovery_command(files):
            raise ValueError("windows recovery mismatch")
    items[path.name] = raw
    manifest["files"].append(path.name)
    items["package.json"] = (json.dumps(manifest, ensure_ascii=False, indent=2)+"\n").encode("utf8")
    return json.dumps(dict(zip=digest, record=hashlib.sha256(record).hexdigest()))


def stage(wheel: Path, output: Path, allow_missing_windows=False):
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
    program = portable(wheel, version, manifest, items, allow_missing_windows)
    for file in (
        "index.mjs",
        "portable.mjs",
        "bridge.mjs",
        "cli.mjs",
        "runtime.py",
        "cordis.patch.yml",
        "README.md",
    ):
        source = (SOURCE / file).read_text("utf8")
        if source.count(PIN) != int(file in ("bridge.mjs", "runtime.py", "README.md")):
            raise ValueError("pin")
        if source.count("__PROGRAM_PINS__") != int(file == "portable.mjs"):
            raise ValueError("portable pin")
        items[file] = source.replace(PIN, checksum).replace("__PROGRAM_PINS__", program).encode("utf8")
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
    parser.add_argument("--allow-missing-windows", action="store_true",
                        help="仅供非 Windows 开发核对：缺 Windows ZIP 时标为私有包，产物不能作为上架候选")
    args = parser.parse_args()
    stage(args.wheel, args.output, args.allow_missing_windows)
