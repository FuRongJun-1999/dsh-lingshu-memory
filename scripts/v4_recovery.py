"""在两个独立的解压目录中模拟更新中断、缺件和回退。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
import subprocess
from tempfile import TemporaryDirectory

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona

if __package__:
    from .v4_qa import sandbox
else:
    from v4_qa import sandbox

def main():
    """功能名：检查回退。适用条件：仅合成实例及两个独立程序目录。
    子功能：分别错配程序版号与资料格式、截断资源，核对拒绝时的数据和旧程序重连。不适用条件：不覆盖已安装版本。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    good = args.bundle.resolve()
    old = (args.previous or good).resolve()
    with TemporaryDirectory(prefix="灵枢 更新 ") as tmp:
        root = Path(tmp)/"数据"
        bad = Path(tmp)/"更新"
        env = sandbox(tmp)

        def invoke(folder, code, *options):
            """功能名：启动指定版本。适用条件：已指定沙盒路径。
            子功能：核对窗口和服务进程退出码。不适用条件：不启动日常工作台。
            """
            for exe, params in (("灵枢.exe", ["--v4-self-test"]),
                                ("lingshu-mcp.exe", ["--instance", root, *options, "--print-config", "mcpServers"])):
                proc = subprocess.run([folder/exe, *params], capture_output=True, env=env, cwd=tmp,
                                      creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=35)
                assert proc.returncode == code, (exe, proc.returncode, proc.stderr[-200:])
            if not code:
                assert json.loads(proc.stdout)["mcpServers"]["lingshu"]["args"] == ["--instance", str(root)]

        invoke(old, 0, "--init")
        person = Persona(open_instance(root))
        before = person.dashboard()
        invoke(good, 0)
        fingerprint = {p: sha256(p.read_bytes()).digest() for p in root.rglob("*") if p.is_file()}
        copytree(good, bad)
        manifest = bad/"_internal/bundle.json"
        version = manifest.read_bytes()
        manifest.write_text(json.dumps(dict(json.loads(version), version="1.0.9")), encoding="utf8")
        invoke(bad, 12)
        manifest.write_text(json.dumps(dict(json.loads(version), schema="future")), encoding="utf8")
        invoke(bad, 12)
        manifest.write_bytes(version)
        guide = bad/"先读我.txt"
        original = guide.read_bytes()
        guide.write_bytes(b"mismatched instructions")
        invoke(bad, 12)
        guide.write_bytes(original)
        (bad/"_internal/lingshu/studio/persona.js").write_bytes(b"incomplete")
        invoke(bad, 12)
        assert fingerprint == {p: sha256(p.read_bytes()).digest() for p in root.rglob("*") if p.is_file()}
        invoke(old, 0)
        assert Persona(open_instance(root)).dashboard() == before
        print("PASS incorrect version, incompatible schema, mismatched guide, damaged asset, untouched instance, previous program reopened")


if __name__ == "__main__":
    main()
