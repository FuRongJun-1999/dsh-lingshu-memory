"""#1162 在独立 0.3.0-rc.5 原生管理器重演旧升级，检验随包配套与旧聊天。"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import venv
from zipfile import ZipFile

from scripts.v4_s_registry import isolated, serve
from scripts.v4_s_plugins import fixture, operation, probe_codex

PIN = {
    "1.0.8":"00b945405115eb638235020772d9d8818dea1261eabc7dfdab68e1c99e68f46a",
    "1.0.9":"73c149b19e8d7ffc89ebad1dba87816c63b83cea00355fdea2ec395b8ee5278f",
}


def existing(ctx):
    """功能名：建立合成旧安装。适用条件：插件 1.0.8 已由原生管理器安装。
    子功能：全新环境仅放入对应公开 wheel，依赖沿用测试机已验证安装。不适用条件：不调用用户旧插件或更改基础解释器。
    """
    home=ctx.work/"lingshu lib"/"venv"
    venv.EnvBuilder(with_pip=False,system_site_packages=True).create(home)
    old=home/"Scripts/python.exe"
    with ZipFile(next(ctx.folder.glob("*1.0.8-*.whl"))) as wheel:
        wheel.extractall(home/"Lib/site-packages")
    return old


def locate(ctx,python,code=0):
    """功能名：从插件入口检查配套程序。适用条件：当前临时绑定指向旧版专用环境。
    子功能：检查真实返回值与安装位置。不适用条件：不把找到模块当作已连上。
    """
    result=subprocess.run([python,"-I","-B","-X","utf8",ctx.folder/"runtime.py","locate",ctx.dsh],
        cwd=ctx.work,env=ctx.env,capture_output=True,timeout=60,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    assert result.returncode==code,(code,result.returncode,result.stderr[-300:])
    if code:
        assert not result.stdout
        return
    return json.loads(result.stdout)


def verify(ctx,old,version):
    """功能名：核对原环境保持不变。适用条件：模拟中断与成功切换。
    子功能：再次从原解释器读取安装件版本及全部产品文件。不适用条件：不借用当前检出的模块。
    """
    result=subprocess.check_output([old,"-I","-B","-c","import importlib.metadata as m;print(m.version('lingshu-memory'))"],
        cwd=ctx.work,env=ctx.env,timeout=18)
    assert result.decode().strip()==version
    folder=old.parents[1]/"Lib/site-packages"
    return {p.relative_to(folder).as_posix():sha256(p.read_bytes()).hexdigest() for p in folder.rglob("*") if p.is_file()}


def core(ctx,args):
    """功能名：实际更新 1.0.8 → 1.0.9 → 候选。适用条件：独立 DSH 和只读本地仓库。
    子功能：重现错配、模拟一次核心损坏、还原后自检与重用；从两端回读旧状态。不适用条件：不安装到日常环境。
    """
    assert ctx.version=="0.3.0-rc.5"
    fixture(ctx)
    operation(ctx,"add","1.0.8")
    old=existing(ctx)
    snapshot=verify(ctx,old,"1.0.8")
    assert "dsh_host.mjs" in locate(ctx,old)["entry"]
    new=ctx.work/"test-persona"
    known=probe_codex(new,args)
    operation(ctx,"update","1.0.9")
    locate(ctx,old,3)
    assert verify(ctx,old,"1.0.8")==snapshot
    print("REPRO #1162 DSH plugin 1.0.9 / installed core 1.0.8 exit 3",flush=True)
    operation(ctx,"update")
    artifact=next(ctx.folder.glob("*1.1.1-*.whl"))
    # 仅在本临时目录的普通独立副本模拟一次损坏，不改写 pnpm 的内容寻址缓存。
    data=artifact.read_bytes()
    identity=artifact.stat()
    backup=artifact.with_suffix(".saved")
    artifact.rename(backup)
    try:
        with artifact.open("xb") as stream:
            stream.write(data[:-1])
        locate(ctx,old,3)
        assert verify(ctx,old,"1.0.8")==snapshot
        probe_codex(new,args,known)
    finally:
        if artifact.exists():
            artifact.rename(artifact.with_suffix(".bad"))
        assert backup.stat().st_ino==identity.st_ino
        backup.rename(artifact)
    response=locate(ctx,old)
    program=Path(response["python"])
    assert program.is_relative_to(ctx.work/"LingshuPrograms") and program!=old
    assert locate(ctx,old)==response
    assert verify(ctx,old,"1.0.8")==snapshot
    verify(ctx,program,"1.1.1")
    print("Independent 1.1.1 core verified and reused, original 1.0.8 unchanged",flush=True)
    code,out=ctx.run([ctx.folder/"cli.mjs","check","--python",old,"--dsh-root",ctx.dsh],required=False,timeout=185)
    assert not code and json.loads(out)["status"]=="PASS",out[-550:]
    probe_codex(new,args,known)
    assert verify(ctx,old,"1.0.8")==snapshot
    print("Native synthetic approval and Records PASS",flush=True)
    return old


def main():
    """功能名：指定单独的复现环境。适用条件：已准备独立桌面宿主、候选与旧包。
    子功能：检查旧包摘要，从临时仓库顺序安装。不适用条件：不访问在线包管理器。
    """
    parser=ArgumentParser(description=__doc__)
    for name in ("node","dsh","pnpm","prior","candidate","codex","bundle"):
        parser.add_argument("--"+name,required=True,type=Path)
    args=parser.parse_args()
    for version,pin in PIN.items():
        old, = args.prior.glob("*-"+version+".tgz")
        assert sha256(old.read_bytes()).hexdigest()==pin
    with serve(args.prior,args.candidate) as server, isolated(args.node,args.dsh,args.pnpm,server) as ctx:
        core(ctx,args)


if __name__=="__main__":
    main()
