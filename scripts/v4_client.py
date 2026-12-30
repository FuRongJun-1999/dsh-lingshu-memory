"""独立加载本机已安装的 DSH MCP 客户端与 JS SDK，不启动用户配置或外部服务。"""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona

if __package__:
    from .v4_qa import dsh_env
else:
    from v4_qa import dsh_env

BASE = """
import {createRequire} from "node:module";
import {pathToFileURL} from "node:url";
import {join} from "node:path";
import {execFileSync} from "node:child_process";
import assert from "node:assert/strict";
const [base, exe, root] = process.argv.slice(1);
const installed = createRequire(join(base, "package.json"));
const local = async id=>import(pathToFileURL(installed.resolve(id)));
const dshModule = await local("@deepseek-ai/dsh-mcp-client");
const {McpClientHost}=dshModule;
const {Context} = await local("@deepseek-ai/cordis");
const {Client} = await local("@modelcontextprotocol/client");
const {StdioClientTransport} = await local("@modelcontextprotocol/client/stdio");
const host = McpClientHost ? new McpClientHost(new Context()) : null;
const mountTools = (config, tools)=>{
  const ctx = new Context();
  ctx.provide("tools");
  ctx.set("tools", {register(def) { tools.set(def.name,def); return ()=>tools.delete(def.name); }});
  if (McpClientHost) {
    const bridge = new McpClientHost(ctx);
    return bridge.mount(bridge.validate(config, ["lingshu"]));
  }
  const fiber=ctx.plugin(async inner=>dshModule.apply(inner,dshModule.Config({...config,failOnStartupError:true})));
  return {ready:Promise.resolve(fiber),dispose:()=>fiber.dispose()};
};
const names = ["identity","recall","remember","memory_status","forget","reflect","update_memory"].sort();
"""

PROBE = BASE + """
const {lingshu} = JSON.parse(execFileSync(exe, ["--instance", root, "--init", "--print-config", "mcpServers"],
  {encoding:"utf-8",windowsHide:true})).mcpServers;
if (host) {
  const config = host.validate({...lingshu,serverName:"lingshu",transport:"stdio"}, ["lingshu"]);
  const result = await host.probe(config);
  assert.ok(result.ok && result.closeConfirmed && !result.truncated);
  assert.deepEqual(result.toolNames.sort(),names);
  console.log("DSH connector PASS",result.serverInfo, result.toolNames);
} else {
  const tools=new Map();
  const instance=mountTools({...lingshu,serverName:"lingshu",transport:"stdio"}, tools);
  try {
    await instance.ready;
    assert.deepEqual([...tools.keys()].sort(),names.map(n=>"mcp__lingshu__"+n));
  } finally { await instance.dispose(); }
  assert.equal(tools.size,0);
  console.log("DSH connector PASS legacy apply, verified registration and disposal",names);
}
const client = new Client({name:"lingshu-qa",version:"1"}, {capabilities:{}});
await client.connect(new StdioClientTransport(lingshu));
try {
  assert.deepEqual((await client.listTools()).tools.map(t=>t.name).sort(),names);
  const call = async (name,args)=>JSON.parse((await client.callTool({name,arguments:args})).content[0].text);
  const {conversation} = await call("identity",{task:"书房"});
  assert.equal((await call("remember",{title:"约定",content:"周五",conversation})).status,"pending");
  assert.deepEqual((await call("recall",{query:"约定",conversation})).items,[]);
  console.log("JS SDK PASS discovery and pending isolation");
} finally { await client.close(); }
"""


STEPS = """
  const current = await invoke("memory_status");
  assert.equal(current.mode, state.phase==="full" ? "full" : "ask");
  if(state.phase==="ask"){
    state.persona = current.persona;
    state.a = (await invoke("identity",{task:"会场"})).conversation;
    state.b = (await invoke("identity",{task:"会场",resume:true})).conversation;
    assert.notEqual(state.a,state.b);
    const pending = await invoke("remember",{conversation:state.a,title:"雨天",content:"二楼"});
    assert.equal(pending.status,"pending");
    assert.deepEqual((await invoke("recall",{query:"雨天",conversation:state.b})).items,[]);
  } else if(state.phase==="full"){
    assert.equal(state.persona,current.persona);
    const shared = await invoke("recall",{query:"雨天",conversation:state.b});
    assert.equal(shared.items[0].content,"二楼");
    state.target = shared.items[0].id;
    assert.equal((await invoke("remember",{conversation:state.a,title:"本窗",content:"私有",area:"session"})).status,"saved");
    assert.deepEqual((await invoke("recall",{query:"本窗",conversation:state.b,cross:true})).items,[]);
    const c = (await invoke("identity",{task:"园艺"})).conversation;
    assert.deepEqual((await invoke("recall",{query:"雨天",conversation:c})).items,[]);
    assert.equal((await invoke("recall",{query:"雨天",conversation:c,cross:true})).items[0].task,"会场");
  } else if(state.phase==="revoked"){
    assert.equal((await invoke("forget",{target:state.target,conversation:state.a})).status,"pending");
  } else {
    assert.notEqual(current.persona,state.persona);
    await assert.rejects(invoke("identity",{conversation:state.a}));
    const independent = await invoke("identity",{task:"会场"});
    assert.deepEqual((await invoke("recall",{query:"雨天",conversation:independent.conversation,cross:true})).items,[]);
  }
"""

NATIVE = BASE + """
import {readFileSync} from "node:fs";
const state = JSON.parse(readFileSync(0, "utf8"));
const {lingshu} = JSON.parse(execFileSync(exe, ["--instance", root, "--print-config", "mcpServers"],
  {encoding:"utf-8",windowsHide:true})).mcpServers;
const tools = new Map();
const instance = mountTools({...lingshu,serverName:"lingshu",transport:"stdio"},tools);
try {
  await instance.ready;
  assert.deepEqual([...tools.keys()].sort(),names.map(n=>"mcp__lingshu__"+n));
  const invoke = async (name,args={})=>{
    const tool = tools.get("mcp__lingshu__"+name);
    const reply = await tool.execute(args,{signal:AbortSignal.timeout(8000)});
    return JSON.parse(reply.content[0].text);
  };

""" + STEPS + """
} finally { await instance.dispose(); }
assert.equal(tools.size,0);
process.stdout.write(JSON.stringify(state));
"""


SDK = BASE + """
import {readFileSync} from "node:fs";
const state = JSON.parse(readFileSync(0, "utf8"));
const {lingshu} = JSON.parse(execFileSync(exe, ["--instance", root, "--print-config", "mcpServers"],
  {encoding:"utf-8",windowsHide:true})).mcpServers;
const client = new Client({name:"lingshu-matrix",version:"1"}, {capabilities:{}});
await client.connect(new StdioClientTransport(lingshu));
try {
  assert.deepEqual((await client.listTools()).tools.map(t=>t.name).sort(),names);
  const invoke = async (name,args={})=>{
    const response = await client.callTool({name,arguments:args});
    const value = JSON.parse(response.content[0].text);
    if (response.isError) throw new Error(value.reason);
    return value;
  };
""" + STEPS + """
} finally { await client.close(); }
process.stdout.write(JSON.stringify(state));
"""


def exercise(args, folder, label, code):
    """功能名：用 DSH 原生工具或 JS SDK验证两个合成实例。适用条件：独立测试目录及已安装客户端。
    子功能：临时收集实际注册的定义，逐阶段复连、批准、撤权、核对跨查及断开。
    不适用条件：不加载真实宿主账户、对话记录或模型服务。
    """
    main = folder / "A"
    other = folder / "B"
    owner = Persona(open_instance(main, create=True))
    open_instance(other, create=True)
    env = dsh_env(folder, args.node.resolve(), 0)
    state = {}
    for phase in ("ask", "full", "revoked", "independent"):
        root = other if phase == "independent" else main
        result = subprocess.run([args.node.resolve(), "--input-type=module", "-e", code,
                                 args.client_root.resolve(), args.bundle.resolve() / "lingshu-mcp.exe", root],
                                input=json.dumps(dict(state, phase=phase)), stdout=subprocess.PIPE, cwd=folder,
                                encoding="utf8", env=env, timeout=35, check=True)
        state = json.loads(result.stdout)
        if phase == "ask":
            owner.batch(owner.dashboard()["pending"], True)
            owner.switch("full", 0)
        elif phase == "full":
            owner.switch("ask", 1)
        print("PASS", label, phase)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("node", "client_root", "bundle"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="灵枢 主机联验 ") as tmp:
        subprocess.run([args.node.resolve(), "--input-type=module", "-e", PROBE, args.client_root.resolve(),
                        args.bundle.resolve() / "lingshu-mcp.exe", Path(tmp)/"probe"], cwd=tmp,
                       env=dsh_env(Path(tmp), args.node.resolve(), 0), timeout=40, check=True)
    for label, program in (("DSH client", NATIVE), ("JS SDK", SDK)):
        with TemporaryDirectory(prefix="灵枢 原生工具 ") as tmp:
            exercise(args, Path(tmp), label, program)
