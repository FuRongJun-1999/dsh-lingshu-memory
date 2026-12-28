"""逐个比对 ZIP、安装清单、源码与离线指南。只读，不执行压缩包内容。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from lingshu.adapters.instance import PROJECT
from scripts.v4_windows import ROOT, source_id, version_id
from scripts.windows_trial import _unique


def check(zip_path):
    """功能名：核对同版候选。适用条件：完整源码、压缩包与同名校验文件。
    子功能：核对同名摘要或发行清单，拒绝错版、重复路径、错配指南、丢件或代码变化。不适用条件：不能替代发行签名、系统启动或人工审阅。
    """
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
        print("PASS", len(files), "files, version", tag, "guide, license, source", info["source"], "zip", digest)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    check(parser.parse_args().zip)
