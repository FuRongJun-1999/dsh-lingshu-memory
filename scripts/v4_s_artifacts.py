"""S1.06 对比实包与混入额外程序的内存样本，核对 npm 候选全部内容。仅用于审定本机构建。"""
from __future__ import annotations

import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from scripts import stage_dsh_npm, v4_windows


def refused(function, *args):
    """功能名：断言异常输入不能通过。适用条件：预期的交付检查拒绝。
    子功能：只接受明示的内容差异。不适用条件：不吞掉构建依赖或其他环境错误。
    """
    try:
        function(*args)
    except ValueError:
        return
    raise AssertionError("异常内容未检出")


def frozen(path: Path, root: Path):
    """功能名：验证内外两层的多件检查。适用条件：本次可信 Windows ZIP。
    子功能：用真实引导目录模拟数据、二进制、路径型测试模块、钩子、指令变化。不适用条件：不处理来源不明的 exe。
    """
    from PyInstaller.archive.readers import CArchiveReader

    with ZipFile(path) as source:
        prefix = path.stem + "/"
        files = json.loads(source.read(prefix + "_internal/bundle.json"))["files"]
        v4_windows.verify_files(files)
        for name in ("_internal/lingshu/adapters/dsh_chat.mjs", "_internal/lingshu/studio/index.html"):
            refused(v4_windows.verify_files, {k:v for k,v in files.items() if k != name})
        for extra in ("_internal/scripts/windows_qa.py", "_internal/previous.mjs", "ignored.bin"):
            refused(v4_windows.verify_files, {**files, extra: sha256(b"inert").hexdigest()})
        shell = source.read(prefix + "恢复完整程序.cmd")
        lines = shell.decode("utf8").split("\n", 5)
        assert len(lines) == 6 and "-split [char]10,6" in lines[3] and "function Install-LingshuCopy" in lines[5]
        for name in ("灵枢.exe", "lingshu-mcp.exe"):
            program = root / name
            program.write_bytes(source.read(prefix + name))
            archive = CArchiveReader(str(program))
            v4_windows.check_archive(archive)
            for fake, tag in (("assets", "x"), ("earlier", "b"), ("pyi_rth_unreviewed", "s"),
                              ("scripts/windows_qa.py", "m")):
                with patch.dict(archive.toc, {fake: (0, tag)}):
                    refused(v4_windows.check_archive, archive)
            with patch.dict(archive.toc, {"pyi_rth_inspect": archive.toc["pyi_rth_pkgutil"]}):
                refused(v4_windows.check_archive, archive)
            names = archive.open_embedded_archive("PYZ.pyz").toc
            for extra in ("ordinary", "trial_release", "v11_probe", "persona_directory", r"scripts\driver.py"):
                refused(v4_windows.check_modules, set(names) | {extra})
    print("PASS build inventory, missing adapter, 2 actual programs, unexpected CArchive entries, changed hook, PYZ")


def portable_cases(path: Path, root: Path):
    """功能名：验证 npm 组包对程序内容的独立核对。适用条件：同源 Windows 成品、隔离临时目录。
    子功能：即使同步改了清单与摘要，仍拒绝额外文件、错版程序、错误基础库及恢复命令。
    不适用条件：不运行变体，不修改原件，不进行安装或发布。
    """
    version = v4_windows.version_id()
    candidate = root / path.name
    prefix, key = path.stem + "/", "_internal/bundle.json"
    with ZipFile(path) as source:
        original = json.loads(source.read(prefix + key))
        content = {name: source.read(prefix + name) for name in original["files"]}
    empty = BytesIO()
    with ZipFile(empty, "w"):
        pass
    cases = (
        ("extra.txt", b"inert"),
        ("_internal/base_library.zip", empty.getvalue()),
        ("恢复完整程序.cmd", b""),
        ("_internal/lingshu-mcp.sha256", b"0" * 64),
        (None, None),
    )
    for name, data in cases:
        files = dict(original["files"])
        record = dict(original, files=files)
        if name:
            files[name] = sha256(data).hexdigest()
        else:
            record["source"] = "0" * 64
        with ZipFile(candidate, "w") as output:
            output.writestr(prefix + key, json.dumps(record))
            for filename in files:
                output.writestr(prefix + filename, data if filename == name else content[filename])
        digest = sha256(candidate.read_bytes()).hexdigest()
        (root / "SHA256SUMS.txt").write_text(digest + "  " + path.name, encoding="utf8")
        manifest, items = {"files": []}, {}
        refused(stage_dsh_npm.portable, root / "wheel", version, manifest, items, True)
        assert manifest == {"files": []} and not items
    print("PASS npm rejects", len(cases), "inconsistent Windows packages even with updated local digests")


def packages(wheel: Path, archive: Path, root: Path):
    """功能名：还原核对 npm 候选。适用条件：仅限同一检出的本地 npm pack。
    子功能：字节比对所有安装件和内嵌轮子，并模拟错误轮子。不适用条件：不连接注册表或发布包。
    """
    stage = root / "stage"
    stage_dsh_npm.stage(wheel, stage)
    expected = {"package/" + p.name: p.read_bytes() for p in stage.iterdir()}
    with tarfile.open(archive, "r:gz") as pack:
        assert sorted(pack.getnames()) == sorted(expected)
        for member in pack:
            assert member.isfile() and pack.extractfile(member).read() == expected[member.name]
    with ZipFile(wheel) as whl:
        for i, extra in enumerate((True,False)):
            stream = BytesIO()
            with ZipFile(stream, "w") as invalid:
                for name in whl.namelist():
                    if extra or not name.endswith("/dsh_chat.mjs"):
                        invalid.writestr(name, whl.read(name))
                if extra:
                    invalid.writestr("other.py", b"# inert")
            wrong = root / wheel.name
            wrong.write_bytes(stream.getvalue())
            refused(stage_dsh_npm.stage, wrong, root / str(i))
    print("PASS npm", len(expected), "files, wheel exact, extra and missing refused", sha256(archive.read_bytes()).hexdigest())


def main():
    """功能名：顺序复核已生成的两种包。适用条件：构建环境具备 PyInstaller。
    子功能：只在全新临时目录建立样本。不适用条件：不在关闭断言时运行。
    """
    if not __debug__:
        raise SystemExit("需要启用断言")
    parser = argparse.ArgumentParser()
    parser.add_argument("zip", type=Path)
    parser.add_argument("tgz", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        frozen(args.zip, Path(tmp))
        wheel, = args.zip.parent.glob("*.whl")
        packages(wheel, args.tgz, Path(tmp))
        portable_cases(args.zip, Path(tmp))


if __name__ == "__main__":
    main()
