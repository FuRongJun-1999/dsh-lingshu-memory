"""#1162 使用原生 DSH 会话日志重开，断言许可有效、过期、取消和撤销。"""
from __future__ import annotations

from argparse import ArgumentParser
import json
from pathlib import Path
from hashlib import sha256

from lingshu.adapters import dsh_binding, dsh_personal
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import canonical
from scripts.v4_s_registry import isolated, serve, NAME
from scripts.v4_s_plugins import fixture, operation, BASE, MOUNT, probe_codex
from scripts.v4_s_core import existing, PIN

RESUME = BASE + r"""
 const assert=req("node:assert/strict");
 const {hostModules}=await import(process.env.LS_QA_MODULE);
 const {Session,beforePrompt,Prompt,Tools,Native}=await hostModules(process.env.LS_QA_DSH);
 /** 功能名：装入原生宿主。适用条件：隔离安装。子功能：固定模块名。不适用条件：不加载模型。 */
 const load=id=>req('@deepseek-ai/'+id);
 const {createUserMessage}=load('dsh-llm');
 /** 功能名：在推理边界固定回应。适用条件：离线合成会话。
  * 子功能：只返回一行固定文字。不适用条件：不调用模型、网络或显卡。 */
 async function* stream(){
   yield {type:"block-start",index:0,blockType:"text"};
   yield {type:"text-delta",index:0,text:"已收悉"};
   yield {type:"block-end",index:0,block:{type:"text",text:"已收悉"}};
   yield {type:"finish",reason:"stop"};
 }
 ctx.provide("llm",{prepareCall:async config=>({config,adapterDefaults:{},stream})});
 await ctx.plugin(load("dsh-session-persistence-jsonl"),{root:join(process.cwd(),"native-history")});
 for(const module of [Session,...beforePrompt,Prompt,Tools,Native,load("dsh-commands").default,
   load("dsh-user-approval").default,load("dsh-agent").default,load("dsh-agent-loop").default])
   await ctx.plugin(module);
 const spec=JSON.parse(version);
 if(op!=="seed"){
""" + MOUNT + r"""
   const row=(await service.listPlugins()).find(r=>r.moduleName===pkg);
   if(spec.wrong){
     assert.equal(row.fiberPhase,"failed",JSON.stringify(row));
     console.log('QA',JSON.stringify({wrong:true}));
   }else if(row?.fiberPhase!=="active")throw Error(JSON.stringify(row));
 }
 if(!spec.wrong){
   const options={agentOptions:{provider:"offline",model:"fixture"},meta:{cwd:process.cwd()}};
   const id=spec.id;
   const handle=spec.restore?await ctx.agents.resume({...options,resumeSessionId:id}):
      await ctx.agents.create({...options,sessionId:id});
   const agent=handle.agent, signal=AbortSignal.timeout(50000);
   const prompts=[];
   ctx.on("approval/request",async req=>{
     prompts.push(req.displayReason.zh);
     if(spec.revoke)await ctx.lingshu.revoke(agent);
     return spec.answer??"allowed-once";
   });
   const real=Date.now;
   if(spec.past) Date.now=()=>real()-8*3600*1000-60000;
   /** 功能名：送入准入前后的真实用户轮。适用条件：独立临时聊天。
    * 子功能：等待离线循环收尾。不适用条件：不人工构造读权。 */
   async function turn(){
     agent.followup(createUserMessage({source:{kind:"user"},content:[{type:"text",text:"展馆安排在哪里？"}]}));
     await agent.whenIdle();
   }
   try{await turn();if(spec.repeat)await turn();}finally{Date.now=real;}
   let seen=false;
   let status="";
   if(op!=="seed" && !spec.past){
     if(spec.detach)await ctx.commands.execute(agent,"/lingshu-disconnect",[],signal);
     status=(await ctx.commands.execute(agent,"/lingshu-status",[],signal)).result.text;
     const calls=[{type:"tool-call",id:"one",name:"lingshu_read",arguments:JSON.stringify({query:"展馆"})}];
     const batch=await ctx.tools.execute({agent,calls,signal});
     const result=batch.results[0].result;
     assert.ok(!JSON.stringify(result.value??{}).includes("不应越界"));
     seen=!result.isError && JSON.stringify(result.value).includes("旧原件周四开馆");
   }
   console.log("QA",JSON.stringify({prompts:prompts.length,renew:prompts.some(x=>x.includes("确认重新连接原工作身份")),
     seen,status,old:agent.session.firstLiveSeq>0,events:agent.session.snapshotEvents().length}));
   await handle.dispose();
 }
}finally{await ctx.fiber.dispose()}
"""


def template(ctx, old):
    """功能名：建立原授权模板。适用条件：本次临时受管账户。
    子功能：通过正式授权服务签发单一 AI 自有范围并预置旧原件。不适用条件：不读真实会话或导入资料。
    """
    home=ctx.work/"account"
    home.mkdir()
    key=ctx.work/"holder"
    holder=LocalAuthority(home,"trial","keeper",key,mode="new")
    row=dict(session="anchor",subject="finn",operator="bot",subject_kind="human",operator_kind="ai",
             maintain=False,grants={"session:anchor":["write"],"self:finn":["write"]})
    holder.confirm(holder.preview(None,dict(rows=[row],retire=[]))[0],None)
    stamp,table,data=dsh_personal.draft(holder,"anchor",host=ctx.dsh,profile=ctx.directory,write=False)
    path=ctx.work/"personal.lsbind"
    fp=dsh_binding.create(path,canonical(data).encode())
    holder.confirm(table,stamp)
    record=Records(home,"trial","finn","anchor")
    record.submit("add",scope="self:finn",token="keep",part="diary",title="展馆",content="旧原件周四开馆")
    record.submit("add",scope="session:anchor",token="private",part="diary",title="展馆私记",content="不应越界")
    patch=ctx.directory/"cordis.patch.yml"
    state=json.loads(patch.read_bytes())
    state.append(dict(id="furongjun1999-dsh-memory-v1",disabled=False,
                      config=dict(bindingFile=str(path),bindingSha256=fp,python=str(old),dshRoot=str(ctx.dsh),write=False)))
    patch.write_bytes(json.dumps(state).encode())
    return holder


def run(ctx,id,*,count,seen,renew=False,op="turn",**options):
    """功能名：以新宿主进程建立或恢复聊天。适用条件：真实 DSH 原生驱动及合成日志。
    子功能：核对批准次数、原件内容、是否恢复、是否显示确认重新连接。不适用条件：不代替模型表达意图或真人操作。
    """
    spec=dict(id=id,**options)
    module=Path(__file__).resolve().parents[1]/"lingshu/adapters/dsh_plugin.mjs"
    ctx.env.update(LS_QA_MODULE=module.as_uri(),LS_QA_DSH=str(ctx.dsh))
    assert ("LINGSHU_DSH_PROFILE" in ctx.env)==bool(options.get("wrong"))
    _,output=ctx.run(["--input-type=module","-e",RESUME,ctx.cli,ctx.directory,ctx.registry,
                      NAME,op,json.dumps(spec)],timeout=115)
    reply, = [json.loads(line[3:]) for line in output.splitlines() if line.startswith("QA ")]
    print(id,spec,reply,flush=True)
    if options.get("wrong"):
        assert reply["wrong"]
        return
    assert reply["seen"] is seen and reply["prompts"]==count and reply["renew"] is renew
    if options.get("restore"):
        assert reply["old"]


def suite(ctx,args):
    """功能名：逐一核对有效、仅过期、拒绝、撤权和来源错误。适用条件：已隔离的原生管理器安装。
    子功能：原配置保留旧解释器，先后交给两个客户端核对，未变更任何真实策略。不适用条件：不模拟线上市场。
    """
    fixture(ctx)
    operation(ctx,"add","1.0.8")
    old=existing(ctx)
    holder=template(ctx,old)
    patch=ctx.directory/"cordis.patch.yml"
    before=patch.read_bytes()
    operation(ctx,"update")
    assert patch.read_bytes()==before
    root=ctx.work/"current-persona"
    known=probe_codex(root,args)
    run(ctx,"original",count=1,seen=True)
    run(ctx,"original",restore=True,count=0,seen=True)
    run(ctx,"original",restore=True,count=0,seen=False,detach=True)
    run(ctx,"original",restore=True,count=0,seen=False)
    run(ctx,"expired",count=1,past=True,seen=False)
    run(ctx,"expired",restore=True,count=1,renew=True,seen=False,answer="cancelled",repeat=True)
    run(ctx,"expired",restore=True,count=1,renew=True,seen=True,repeat=True)
    run(ctx,"expired",restore=True,count=0,seen=True)
    run(ctx,"anchor",op="seed",count=0,seen=False)
    run(ctx,"anchor",restore=True,count=1,seen=True)
    run(ctx,"anchor",restore=True,count=0,seen=True)
    run(ctx,"unknown",op="seed",count=0,seen=False)
    run(ctx,"unknown",restore=True,count=0,seen=False)
    run(ctx,"retired",count=1,past=True,seen=False)
    run(ctx,"retired",restore=True,count=1,renew=True,seen=False,revoke=True)
    run(ctx,"retired",restore=True,count=0,seen=False)
    ctx.env["LINGSHU_DSH_PROFILE"]=str(ctx.work/"elsewhere")
    try:
        run(ctx,"wrong",count=0,seen=False,wrong=True)
    finally:
        ctx.env.pop("LINGSHU_DSH_PROFILE")
    stamp,table,_=dsh_personal.draft(holder,"anchor")
    holder.confirm(table,stamp)
    run(ctx,"expired",restore=True,count=0,seen=False)
    probe_codex(root,args,known)
    assert patch.read_bytes()==before


def main():
    """功能名：入口。适用条件：提供本地归档、DSH 和 Codex。
    子功能：验旧包摘要和临时目录。不适用条件：不启用日常助手、模型或外部网络。
    """
    parser=ArgumentParser()
    for name in ("node","dsh","pnpm","prior","candidate","codex","bundle"):
        parser.add_argument("--"+name,required=True,type=Path)
    args=parser.parse_args()
    old,=args.prior.glob("*-1.0.8.tgz")
    assert sha256(old.read_bytes()).hexdigest()==PIN["1.0.8"]
    with serve(args.prior,args.candidate) as server,isolated(args.node,args.dsh,args.pnpm,server) as ctx:
        suite(ctx,args)


if __name__=="__main__":
    main()
