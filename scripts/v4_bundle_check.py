"""只检查可信本机构建的 ZIP。临时取出两个交付程序，比对冻结代码，不运行压缩包内容。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from lingshu.adapters.instance import PROJECT
from scripts import v4_windows
from scripts.v4_windows import ROOT, source_id, version_id
from scripts.windows_trial import REQUIRED, _unique


def check(zip_path):
    """功能名：核对同版候选。适用条件：同一构建环境中可信的本地交付件和源码。
    子功能：验证所有必需项、工作台资源、清单、两个程序及冻结模块。不适用条件：不处理不可信程序，不替代签名和启动实测。
    """
    if not __debug__:
        raise ValueError("验收需要启用断言")
    digest = sha256(zip_path.read_bytes()).hexdigest()
    tag = version_id()
    assert zip_path.name == f"lingshu-{tag}-windows-x64.zip"
    sidecar = zip_path.with_suffix(".sha256")
    expected = digest + "  " + zip_path.name
    if sidecar.is_file():
        assert sidecar.read_text(encoding="utf8").strip() == expected
    if not sidecar.is_file() or (zip_path.parent / "SHA256SUMS.txt").exists():
        entries = (zip_path.parent / "SHA256SUMS.txt").read_text("utf-8-sig").splitlines()
        assert [line for line in entries if line.endswith("  " + zip_path.name)] == [expected]
    with ZipFile(zip_path) as archive:
        root = zip_path.stem + "/"
        path = root + "_internal/bundle.json"
        info = json.loads(archive.read(path), object_pairs_hook=_unique)
        assert info["version"] == tag
        assert type(info["format"]) is int and info["format"] == 1
        assert info["schema"] == PROJECT and info["source"] == source_id()
        files = info["files"]
        from io import BytesIO
        v4_windows.verify_files(files)
        v4_windows.verify_library(BytesIO(archive.read(root + "_internal/base_library.zip")))
        assert archive.read(root + "恢复完整程序.cmd") == v4_windows.recovery_command(files)
        assets = {"_internal/lingshu/studio/" + item.name: item for item in (ROOT / "lingshu/studio").iterdir()
                  if item.suffix in {".css", ".js", ".html"}}
        assets["_internal/lingshu/adapters/dsh_chat.mjs"] = ROOT / "lingshu/adapters/dsh_chat.mjs"
        if not isinstance(files, dict) or not REQUIRED.issubset(files) or not assets.keys() <= files.keys():
            raise ValueError("交付压缩包缺少程序或工作台必需文件")
        programs = ("灵枢.exe", "lingshu-mcp.exe")
        if {name for name in files if name.casefold().endswith(".exe")} != set(programs):
            raise ValueError("交付压缩包只能包含两个指定的程序")
        assert "_internal/bundle.json" not in files
        names = archive.namelist()
        assert len(names) == len(set(x.casefold() for x in names))
        assert set(names) == {root + name for name in files} | {path}
        for name, expected in files.items():
            assert "\\" not in name and ":" not in name and not set(name.split("/")) & {"", ".", ".."}
            assert sha256(archive.read(root + name)).hexdigest() == expected, name
        assert archive.read(root + "_internal/lingshu-mcp.sha256").decode() == files["lingshu-mcp.exe"]
        assert archive.read(root + "LICENSE.txt") == (ROOT / "LICENSE").read_bytes()
        text = (ROOT / "docs/V4_TRIAL.md").read_text(encoding="utf8").split("\n\n[工作任务树]")[0]
        guide = archive.read(root + "先读我.txt").decode("utf-8-sig").replace("\r\n", "\n")
        assert guide == text.replace("**", "").replace("`", "")
        for name, reference in assets.items():
            if files[name] != sha256(reference.read_bytes()).hexdigest():
                raise ValueError("工作台资源与源码不符 " + name)
        with TemporaryDirectory(prefix="lingshu-inspect-") as tmp:
            for name in programs:
                program = Path(tmp) / name
                program.write_bytes(archive.read(root + name))
                v4_windows.check_entry(program)
        print("PASS", len(files), "files, version", tag, "guide, license, source", info["source"], "zip", digest)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    check(parser.parse_args().zip)
