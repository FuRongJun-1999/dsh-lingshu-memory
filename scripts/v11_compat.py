"""DSH 市场的版本选择和离线包自检。只读已安装宿主和明确指定的两个包。"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import tarfile
from tempfile import TemporaryDirectory

from scripts.v4_qa import dsh_env
from lingshu.dsh_bridge import HOST_VERSIONS
from lingshu.adapters.release import VERSION

CHECK = """
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
const cli=process.argv[1]
const load=createRequire(cli)
const boot=await import(pathToFileURL(load.resolve("@deepseek-ai/dsh-app-boot")))
const runtime=boot.getDshRuntimeVersion()
const [version,old,next,baseline]=JSON.parse(readFileSync(0,'utf8'))
assert.equal(runtime,version)
const before=boot.evaluatePluginCompatibility(old)
if (["0.2.2-rc.5","0.3.0-rc.5"].includes(runtime)) {
  assert.equal(before,undefined)
  console.log("CONTROL",runtime,"accepts",old.version,"without exemption")
} else {
  assert.ok(before && before.requirements["engines.dsh"]===old.engines.dsh)
  assert.equal(before.exempted,false)
  console.log("REPRO",runtime,"blocks",old.version,before.requirements["engines.dsh"],"without exemption")
}
const current=boot.evaluatePluginCompatibility(next)
if(baseline){
  assert.ok(current && !current.exempted)
  console.log("REPRO candidate still blocked")
}else{
  assert.equal(current,undefined)
  assert.ok(boot.evaluatePluginCompatibility(next,{},"0.4.1-alpha.10"))
  console.log("PASS",runtime,"accepts",next.version,"without exemption, unsupported version denied")
}
"""


def package(path):
    """功能名：读取指定 npm 包的清单。适用条件：离线压缩包或候选源码目录。
    子功能：核对包名、版本和已发布基线摘要。不适用条件：不解压、不执行安装脚本。
    """
    if path.is_dir():
        info = json.loads((path / "package.json").read_bytes())
    else:
        with tarfile.open(path, "r:gz") as file:
            stream = file.extractfile("package/package.json")
            assert stream is not None
            info = json.load(stream)
    assert info["name"] == "@furongjun1999/dsh-memory"
    return info


def check(node, directory, old, candidate, baseline):
    """功能名：复测市场版本拦截。适用条件：四版已验宿主，旧版接受与拦截分别核对。
    子功能：比较相同宿主对新旧声明的实际判断，另测未验版本仍拒绝。不适用条件：不模拟线上升级按钮或自动更新日常模块。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请在隔离 CPU 验收环境中运行")
    assert (
        sha256(old.read_bytes()).hexdigest()
        == "ff6072b2d9912f29d8301ac7dccfafdabe2b32f1d6fe394b6f3616a278de9755".lower()
    )
    official = package(old)
    assert official["version"] == "1.0.10"
    proposed = package(candidate)
    assert proposed["version"] == VERSION
    assert proposed["engines"]["dsh"].split(" || ") == list(HOST_VERSIONS)
    dsh = directory / "node_modules/@deepseek-ai/dsh"
    host = json.loads((dsh / "package.json").read_bytes())["version"]
    with TemporaryDirectory(prefix="dsh-engine-") as tmp:
        env = dsh_env(Path(tmp), node, 0)
        subprocess.run(
            [node, "--input-type=module", "-e", CHECK, dsh / "lib/bin.js"],
            cwd=tmp,
            env=env,
            text=True,
            check=True,
            timeout=45,
            input=json.dumps([host, official, proposed, baseline]),
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("node", "directory", "old", "candidate"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--baseline", action="store_true")
    check(**vars(parser.parse_args()))
