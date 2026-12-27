"""隔离候选目录，启动器和 stdio 共用一套运行时，不覆盖发行包。"""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
SPEC = """# -*- mode: python ; coding: utf-8 -*-
from pathlib import Path
root = Path({root})
a = Analysis([str(root / "scripts" / "windows_trial.py")], pathex=[str(root)],
             datas=[(str(root / "lingshu" / "studio" / ext), "lingshu/studio")
                    for ext in ("*.js", "*.css", "*.html")])
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="灵枢", console=False, upx=False)
stdio = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lingshu-mcp", console=True, upx=False)
app = COLLECT(gui, stdio, a.binaries, a.datas, name="灵枢V4试用", upx=False)
"""


def package(folder):
    """功能名：生成隔离试用包。适用条件：同一检出的启动器和指南。
    子功能：添加离线说明与许可证，打包后计算校验值。不适用条件：不覆盖已有压缩包或签名。
    """
    folder = Path(folder)
    source = (ROOT / "docs/V4_TRIAL.md").read_text(encoding="utf8").split("\n\n[工作任务树]")[0]
    (folder / "先读我.txt").write_text(source.replace("**", "").replace("`", ""), encoding="utf-8-sig")
    (folder / "LICENSE.txt").write_bytes((ROOT / "LICENSE").read_bytes())
    dest = folder.parent / "灵枢-单人格-Windows-试用.zip"
    with ZipFile(dest, "x", compression=ZIP_DEFLATED) as archive:
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                archive.write(path, path.relative_to(folder.parent))
    checksum = sha256(dest.read_bytes()).hexdigest()
    dest.with_suffix(".sha256").write_text(checksum+"  "+dest.name+"\n", encoding="utf8")
    print(dest.name, checksum, dest.stat().st_size)


def main():
    """功能名：构建桌面与服务。适用条件：Windows 的独立 PyInstaller 环境。
    子功能：临时生成构建配置并固定配对程序摘要。不适用条件：不修改正式发布。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    dest = parser.parse_args().output.resolve()
    dest.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp:
        file = Path(tmp) / "v4_windows.spec"
        file.write_text(SPEC.format(root=repr(str(ROOT))), encoding="utf8")
        subprocess.run([sys.executable, "-X", "utf8", "-m", "PyInstaller", "--distpath", dest,
                        "--workpath", tmp, file], cwd=ROOT, check=True)
    folder = dest / "灵枢V4试用"
    checksum = sha256((folder / "lingshu-mcp.exe").read_bytes()).hexdigest()
    (folder / "_internal" / "lingshu-mcp.sha256").write_text(checksum, encoding="ascii")
    inventory = {p.relative_to(folder).as_posix(): sha256(p.read_bytes()).hexdigest()
                 for p in sorted(folder.rglob("*")) if p.is_file()}
    (folder / "_internal" / "bundle.json").write_text(
        json.dumps(dict(format=1, schema="lingshu-persona-v1", files=inventory), sort_keys=True),
        encoding="utf8")
    package(folder)


if __name__ == "__main__":
    main()
