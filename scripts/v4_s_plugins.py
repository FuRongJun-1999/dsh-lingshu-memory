"""S3 原生插件管理器安装、更新、恢复、回退和实际工具调用。仅访问隔离样本。"""
from __future__ import annotations

from argparse import ArgumentParser, Namespace
from hashlib import sha256
import json
from pathlib import Path
import runpy

from lingshu.adapters.persona_status import LinkState
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_s_registry import NAME, RELEASE, isolated, serve
from scripts.v4_feedback import tools

BASE = r'''import {createRequire} from 'node:module';
import {join,dirname,basename} from 'node:path';
import {pathToFileURL} from 'node:url';
const [cli,dir,registry,pkg,op,version]=process.argv.slice(1), req=createRequire(cli);
const {Context}=req('@deepseek-ai/cordis');
const {Loader}=req('@deepseek-ai/cordis-plugin-loader');
const {PluginManager}=req('@deepseek-ai/dsh-plugin-manager');
const boot=req('@deepseek-ai/dsh-app-boot');
const installAnchor=join(dirname(cli),'../package.json');
const profile=boot.loadProfileDirectory('dsh',dir,installAnchor);
const ctx=new Context();
ctx.baseUrl=pathToFileURL(dir).href+'/';
await ctx.plugin(Loader);
ctx.provide('profileContext',{name:basename(dir),dir,installAnchor,patchPath:profile.patchPath,
 runtimeVersion:boot.getDshRuntimeVersion(),packageManager:{command:process.execPath,args:[process.env.LINGSHU_S_PNPM]},
 home:process.env.DSH_HOME,cwd:process.cwd(),startedBundles:profile.layers.map(layer=>layer.packageName),overlays:[],overlayPaths:[]});
await ctx.plugin(PluginManager,{registry,fallbackRegistries:[]});
try{
 const service=ctx.get("pluginManager");
'''
MOUNT = r'''const activeProfile=boot.loadProfileDirectory('dsh',dir,installAnchor);
 if(boot.createRuntimeResolution){
   const resolution=await boot.createRuntimeResolution({profile:activeProfile,installAnchor,home:process.env.DSH_HOME});
   await ctx.plugin(boot.PluginPackages,{resolution});
 }
 await boot.mountRootInclude(ctx,join(dir,'cordis.yml'),boot.readProfilePatches('dsh',ctx.profileContext,activeProfile));
 await ctx.loader.await();'''
MANAGE = BASE + r''' let reply;
 if(op==='enable'||op==='disable') {
   '''+MOUNT+r'''
   const row=(await service.listPlugins()).find(item=>item.moduleName===pkg);
   reply=await service.setPluginEnabled(row.entryId,op==='enable');
 }else{
   const answer=op==='add'?await service.installBundle(pkg+'@'+version):await service.updateBundle(pkg,version);
   reply=answer.result??answer;
 }
 if(Object.keys(boot.readProfileVersionExemptions(dir)).length)throw Error('unexpected version exemption');
 console.log("QA",JSON.stringify({changed:reply.changed,application:reply.application,error:reply.error?.code,version:reply.version,enabled:reply.enabled}));
}finally{await ctx.fiber.dispose()}'''
CALL = BASE + r''' const {hostModules}=await import(process.env.LS_QA_MODULE);
 const {toolDefinitions}=await import(new URL('./dsh_session.mjs',process.env.LS_QA_MODULE));
 const {Session,beforePrompt,Prompt,Tools,Native}=await hostModules(process.env.LS_QA_DSH);
 /** 功能名：加载宿主组件。适用条件：已核对版本的独立测试。子功能：固定官方模块。不适用条件：不接受模型输入。 */
 const load = id=>req('@deepseek-ai/'+id).default;
 for(const module of [Session,...beforePrompt,Prompt,Tools,Native,load('dsh-commands'),
   ...(beforePrompt.length?[]:[load("dsh-session-projection")]),load("dsh-user-approval"),load('dsh-agent')]) await ctx.plugin(module);
 '''+MOUNT+r'''
 let rows=await service.listPlugins();
 let definitions=toolDefinitions(ctx.tools).filter(t=>t.name.startsWith('mcp__lingshu__'));
 if(definitions.length!==7)console.log('tools',definitions.length,JSON.stringify(rows).slice(-800));
 if(definitions.map(row=>row.name.slice("mcp__lingshu__".length)).sort().join()!=="forget,identity,memory_status,recall,reflect,remember,update_memory")throw Error("seven tools");
 const native=req("@deepseek-ai/dsh-session");
 const Chat=native.Session?.create?native.Session:req('@deepseek-ai/dsh-session-store').Session;
 const id="host-real-chat", header={id,createdAt:1880000000123,cwd:process.cwd(),agentPreset:"editor",version:native.SESSION_FORMAT_VERSION??4,isSeeded:false};
 const session=Chat.create?Chat.create(id,undefined,header):Chat.fromData(new (req('@deepseek-ai/dsh-session-data').ArraySessionData)({header,inheritedEventCount:0,events:[]}),{mode:'create'});
 session.append('user/message',{content:'记下参展安排'},{surfaceOp:"append"});
 const calls=[{type:"tool-call",id:"only-one",name:"mcp__lingshu__"+op,arguments:version}];
 const batch=await ctx.tools.execute({agent:{session},calls,signal:AbortSignal.timeout(20000)});
 const result=batch.results[0].result;
 if(result.isError)throw Error(JSON.stringify(result));
 console.log('QA',result.content[0].text);
}finally{await ctx.fiber.dispose()}'''

LEGACY = """
import {pathToFileURL} from 'node:url'
const {mdcgRoot,stateRoot}=await import(pathToFileURL(process.argv[1]));
console.log('QA',JSON.stringify([mdcgRoot(),stateRoot()]));
"""
START = "0.12.1"


def operation(ctx, action, version=RELEASE, *, reject=False):
    """功能名：操作官方管理器。适用条件：仅在合成的桌面 profile 运行。
    子功能：逐次重开 Cordis、读回安装结果并排除版本豁免。不适用条件：不绕过宿主限制、不替代 Electron 交互。
    """
    old = ctx.installed()
    code, output = ctx.run(["--input-type=module", "-e", MANAGE, ctx.cli, ctx.directory, ctx.registry,
                            NAME, action, version])
    reply, = [json.loads(line[3:]) for line in output.splitlines() if line.startswith("QA ")]
    print(ctx.version, ctx.profile, action, old, "->", version, reply, flush=True)
    assert not code and (reply["application"] == "failed") == reject, output[-500:]
    assert ctx.installed() == (old if reject else version)
    if not reject:
        assert reply["changed"] and reply.get("enabled") is not False
    assert "s111-existing-service" in (ctx.directory / "cordis.patch.yml").read_text("utf8")
    return reply


def invoke(ctx, tool, **args):
    """功能名：按安装配置重开宿主并实际调用。适用条件：已启用的原生插件或工作台直连。
    子功能：用宿主加载树、执行器、真实会话与固定合成输入断言七工具结果。不适用条件：不装载模型、不代替人工评价。
    """
    module = Path(__file__).resolve().parents[1]/"lingshu/adapters/dsh_plugin.mjs"
    ctx.env.update(LS_QA_MODULE=module.as_uri(), LS_QA_DSH=str(ctx.dsh))
    code, out = ctx.run(["--input-type=module", "-e", CALL, ctx.cli, ctx.directory, ctx.registry,
                         NAME, tool, json.dumps(args)])
    assert not code
    reply, = [json.loads(line[3:]) for line in out.splitlines() if line.startswith("QA ")]
    print(ctx.version, "7 tools", tool, reply.get("mode") or reply.get("status"), flush=True)
    return reply


def legacy(ctx, *, create=False):
    """功能名：回读原版 Markdown。适用条件：已核过公开 0.12.1 包摘要。
    子功能：用原数据路径模块与原生节点读写器写入及回读合成原件。不适用条件：不加载历史模型、日常记录或迁移程序。
    """
    assert ctx.installed() == START
    _, out = ctx.run(["--input-type=module", "-e", LEGACY, ctx.folder/"lib/lib/datapath.js"])
    data, state = map(Path, json.loads(out.split("QA ")[1]))
    assert state == ctx.home/".dsh-memory" and data.is_relative_to(ctx.work)
    codec = runpy.run_path(str(ctx.folder/"md_cg/nodefile.py"))
    record = data/"nodes/old.md"
    if create:
        record.parent.mkdir(parents=True)
        record.write_text(codec["dumps"]({"id":"old", "protected":True}, "旧版周五开会。"), encoding="utf8")
        (state/"pending.fixture").write_bytes(b"synthetic-pending-one")
        (state/"grant.fixture").write_bytes(b"synthetic-existing-read-only")
    fm, body = codec["loads"](record.read_text("utf8"))
    assert fm["protected"] is True and body.strip()=="旧版周五开会。"
    return {p:p.read_bytes() for p in [record, state/"pending.fixture", state/"grant.fixture"]}


def preserved(files):
    """功能名：按原件比对。适用条件：管理器每一阶段结束后。
    子功能：确认原位置与内容不变。不适用条件：不宣称旧格式已经转到新人格。
    """
    assert all(path.read_bytes()==data for path,data in files.items())


def fixture(ctx):
    """功能名：建立独立用户项目。适用条件：刚刚初始化的全新测试目录。
    子功能：提供空的组合根和一个非灵枢条目，检查不被误删。不适用条件：不写已有用户文件。
    """
    root = ctx.directory / "cordis.yml"
    if not root.exists():
        root.write_text("[]\n", encoding="utf8")
    patch = ctx.directory/"cordis.patch.yml"
    assert patch.read_bytes() == ctx.original
    patch.write_text('[{"insert":[{"name":"cordis:group","id":"s111-existing-service","config":[]}]}]\n',
                     encoding="utf8")
    ctx.original = patch.read_bytes()


def probe_codex(root, args, known=None):
    """功能名：在另一个客户端检查相同人格。适用条件：独立测试的 Codex app-server。
    子功能：在插件变更前后核对权限、身份、待审批与原始内容。不适用条件：不把 Codex 结果计为 DSH 安装。
    """
    owner = Persona(open_instance(root, create=not root.exists()))
    with tools(Namespace(codex=args.codex,dsh=None,bundle=args.bundle), root) as send:
        result = send("memory_status")
        assert result["mode"] == "ask" and not result["paused"]
        if not known:
            draft = send("remember",title="旧待批",content="原审批草稿",part="diary",area="common")
            assert draft["status"]=="pending"
            known = (result["persona"], draft["id"])
        else:
            assert result["persona"] == known[0]
        assert known[1] in [item["id"] for item in owner.pending("")["pending"]]
        print("Codex status, original pending, ask PASS",flush=True)
        return known


def suite(args, server):
    """功能名：单个宿主四条独立插件路径。适用条件：仅限本次已核对摘要的包。
    子功能：新装、失败恢复、原路升级和主动退回，核对旧原件和增量。不适用条件：不作为线上仓库或桌面外壳人工验收。
    """
    host = (args.node,args.dsh,args.pnpm,server)
    with isolated(*host) as ctx:
        fixture(ctx)
        if args.historical_probe and ctx.version=="0.4.0-rc.2":
            assert operation(ctx,"add","1.0.10",reject=True)["error"] == "incompatible-version"
        operation(ctx,"add")
        operation(ctx,"enable")
        status = invoke(ctx,"memory_status")
        assert status["mode"]=="ask" and not status["paused"]
        root = ctx.work/"Lingshu/default"
        path = ctx.directory/".lingshu-plugin/cordis.patch.yml"
        from lingshu.adapters import assistant
        from scripts.v4_qa import installed_response
        entry = assistant.inspect("dsh", assistant._read(path)).entry
        program = Path(entry["command"])
        assert program.resolve().is_relative_to(ctx.work.resolve())
        installed_response(LinkState(root, "dsh", path), program, args.bundle)
        print("FRESH PASS",flush=True)
    with isolated(*host) as ctx:
        fixture(ctx)
        operation(ctx,"add",START)
        original = legacy(ctx, create=True)
        root = ctx.work/"Lingshu/default"
        known = probe_codex(root,args)
        manifest = ctx.directory/"package.json"
        before = manifest.read_bytes()
        if args.historical_probe and ctx.version=="0.4.1-alpha.1":
            assert operation(ctx,"update","1.0.10",reject=True)["error"] == "incompatible-version"
        # 只撤下回环仓库的候选文件，版本清单仍有效，验证原包可继续使用。
        key, = [k for k in server.files if k.endswith("-"+RELEASE+".tgz")]
        saved = server.files.pop(key)
        try:
            operation(ctx,"update",reject=True)
        finally:
            server.files[key] = saved
        assert before == manifest.read_bytes() and legacy(ctx)==original
        probe_codex(root,args,known)
        print("INTERRUPTED PASS",flush=True)
        operation(ctx,"update")
        preserved(original)
        operation(ctx,"enable")
        first = invoke(ctx,"memory_status")
        assert first["persona"] == known[0] and first["mode"]=="ask" and not first["paused"]
        probe_codex(root,args,known)
        print("UPGRADE PASS",flush=True)
        extra = invoke(ctx,"remember",title="新增会议",content="仅保留在新版。",part="diary",area="common")
        assert extra["status"]=="pending"
        receipt = invoke(ctx,"memory_status",receipt=extra["id"])
        assert "pending" in json.dumps(receipt), receipt
        active = ctx.directory/".lingshu-plugin/cordis.patch.yml"
        saved_link = active.read_bytes()
        # 管理器 update 只接受升版，回退用同一管理器的指定版本安装入口。
        operation(ctx,"add",START)
        assert legacy(ctx)==original and active.read_bytes()==saved_link
        probe_codex(root,args,known)
        assert {known[1],extra["id"]} <= {row["id"] for row in Persona(open_instance(root)).pending("")["pending"]}
        operation(ctx,"update")
        result = invoke(ctx,"memory_status",receipt=extra["id"])
        assert result==receipt
        preserved(original)
        print("ROLLBACK + REOPEN PASS",flush=True)


def main():
    """功能名：串行验收指定 DSH 版本。适用条件：已备齐本地构建和公开旧版。
    子功能：分包、分客户端，所有配置和收据均在临时目录。不适用条件：不启动宿主日常环境或发布新版。
    """
    parser=ArgumentParser(description=__doc__)
    for name in ("node","dsh","pnpm","prior","candidate","codex","bundle"):
        parser.add_argument("--"+name,required=True,type=Path)
    parser.add_argument("--historical-probe",action="store_true",help="仅重现旧轮 1.0.10 阻断，当前版本不做此项")
    args=parser.parse_args()
    old, = args.prior.glob("*-0.12.1.tgz")
    assert sha256(old.read_bytes()).hexdigest()=="02f009efa048aeda12fef7d574a4844e550cd1a847fc2a90d0c31b9a2dc397ed"
    with serve(args.prior,args.candidate) as server:
        suite(args,server)


if __name__=="__main__":
    main()
