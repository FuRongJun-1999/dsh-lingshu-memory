"""在 DSH 0.4.1-alpha.1 自带插件管理器中离线复验旧版换包。无需启动旧插件。"""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from scripts.v4_qa import dsh_env
from scripts.v11_compat import package
from lingshu.adapters.release import VERSION

DRIVER = """
import {createRequire} from 'node:module'
import {pathToFileURL} from 'node:url'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {join} from 'node:path'
const [cli, pnpm, first, blocked, proposed, version]=process.argv.slice(1)
const load=createRequire(cli)
const {runPluginCommand}=await import(pathToFileURL(load.resolve("@deepseek-ai/dsh-plugin-manager/operations")))
const {resolveProfileDir,getDshRuntimeVersion,readProfileVersionExemptions}=await import(
    pathToFileURL(load.resolve("@deepseek-ai/dsh-app-boot")))
assert.equal(getDshRuntimeVersion(),"0.4.1-alpha.1")
const profile="web", dir=resolveProfileDir(profile)
const ctx={profile,dir,installAnchor:cli,cwd:process.cwd()}
const opts={execution:"cli",command:process.execPath,args:[pnpm],outputBytes:16384,
    lockWaitMs:10000,lookupTimeoutMs:12000,onOutput:(s,stream)=>process[stream].write(s)}
const name="@furongjun1999/dsh-memory"
const file=join(dir,"node_modules",name,"package.json")
for(const [tgz, want, ok] of [[first,"0.12.1",true],[blocked,"0.12.1",false],[proposed,version,true]]){
  const before=ok?null:readFileSync(file)
  const status=await runPluginCommand(ctx,["add",tgz,"--offline","--ignore-scripts","--config.auto-install-peers=false"],opts)
  assert.equal(status.exitCode,ok?0:1)
  if(!ok) {
    assert.ok(status.incompatible.some(item=>item.name===name && item.version==="1.0.10"))
    assert.ok(readFileSync(file).equals(before))
  }
  const info=JSON.parse(readFileSync(file))
  assert.equal(info.name,name)
  assert.equal(info.version,want)
  assert.equal(Object.keys(readProfileVersionExemptions(dir)).length,0)
  console.log(ok?"PASS installed":"REPRO rejected 1.0.10 and preserved",info.name,info.version,"without version exemptions")
}
"""


def replace(node, directory, pnpm, cache, legacy, old, candidate):
    """功能名：用实际插件管理器替换旧包。适用条件：0.4.1-alpha.1、已缓存依赖及两个官方旧档。
    子功能：按顺序验证旧包、被拒后的恢复、候选包和无豁免。不适用条件：不连接商城，不启动旧插件，不读真实资料。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请在隔离 CPU 验收环境中运行")
    for archive, version, pin in (
        (
            legacy,
            "0.12.1",
            "02f009efa048aeda12fef7d574a4844e550cd1a847fc2a90d0c31b9a2dc397ed",
        ),
        (
            old,
            "1.0.10",
            "ff6072b2d9912f29d8301ac7dccfafdabe2b32f1d6fe394b6f3616a278de9755",
        ),
    ):
        assert (
            sha256(archive.read_bytes()).hexdigest() == pin
            and package(archive)["version"] == version
        )
    assert package(candidate)["version"] == VERSION
    cli = directory / "node_modules/@deepseek-ai/dsh/lib/bin.js"
    with TemporaryDirectory(prefix="dsh-upgrade-") as tmp:
        env = dsh_env(Path(tmp), node, 0)
        env.update(
            CI="true",
            NPM_CONFIG_CACHE_DIR=str(cache / "cache"),
            NPM_CONFIG_STORE_DIR=str(cache / "store"),
            XDG_CACHE_HOME=str(cache / "cache"),
            NPM_CONFIG_IGNORE_SCRIPTS="true",
            NPM_CONFIG_OFFLINE="true",
            NPM_CONFIG_AUTO_INSTALL_PEERS="false",
            NPM_CONFIG_REGISTRY="https://registry.npmjs.org/",
        )
        subprocess.run(
            [
                node,
                "--input-type=module",
                "-e",
                DRIVER,
                cli,
                pnpm,
                legacy,
                old,
                candidate,
                VERSION,
            ],
            env=env,
            cwd=tmp,
            timeout=170,
            check=True,
        )


if __name__ == "__main__":
    replace(*(Path(p).resolve(strict=True) for p in sys.argv[1:]))
