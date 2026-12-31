"""单独冻结供维护者运行的测试程序。输出位置必须与交付目录分开。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.v4_windows import ROOT, check_entry, release_pins
from scripts.windows_trial import compatible


def build(bundle: Path, output: Path) -> None:
    """功能名：另建同源界面验收程序。适用条件：Windows 构建环境和本次检出的已验证交付目录。
    子功能：从同批源码生成冻结入口的独立核验表，复核交付入口和源码编号，使用单独的入口、分析和输出目录。
    不适用条件：不把测试代码注入产品，不向已生成的安装件添加任何文件。
    """
    bundle = bundle.resolve(strict=True)
    output = output.resolve()
    pins = release_pins()
    if output.is_relative_to(bundle.parent) or not compatible(bundle, pins=pins):
        raise ValueError("请核对安装件，并把联验程序放在交付目录之外")
    source = pins[0]
    if json.loads((bundle / "_internal/bundle.json").read_bytes()).get("source") != source:
        raise ValueError("联验程序与安装件必须来自同一检出")
    for program in ("灵枢.exe", "lingshu-mcp.exe"):
        check_entry(bundle / program)
    output.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory() as tmp:
        boot = Path(tmp) / "run_qa.py"
        boot.write_text(f"from scripts.windows_qa import main\nraise SystemExit(main({pins!r}))\n", encoding="utf8")
        assets = ["--add-data", str(ROOT / "lingshu/adapters/dsh_chat.mjs") + os.pathsep + "lingshu/adapters"]
        for ext in ("*.js", "*.css", "*.html"):
            assets.extend(["--add-data", str(ROOT / "lingshu/studio" / ext) + os.pathsep + "lingshu/studio"])
        subprocess.run([sys.executable, "-B", "-X", "utf8", "-m", "PyInstaller",
                        "--name", "lingshu-qa", "--onedir", "--console", "--noupx",
                        "--specpath", tmp, "--workpath", Path(tmp) / "work", "--paths", ROOT,
                        "--distpath", output, *assets, boot], check=True, cwd=ROOT)
    print("QA ONLY", output / "lingshu-qa/lingshu-qa.exe", "source", source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.bundle, args.output)
