"""S5 #1186、#1187。同一合成原件，原查询、逐项核对和宿主注入分别验收。"""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona

SEED=(("contacts","林舟午餐备注","林舟吃牛肉面时不要香菜，葱花照常。"),
      ("contacts","林洲午餐备注","林洲吃牛肉面时不要葱花，香菜多放一些。"),
      ("diary","林舟午餐餐具领用","林舟的牛肉面餐具已领用，筷子放在纸袋里。这条只记录餐具，没有记录点餐口味。"),
      ("diary","林洲午餐餐具领用","林洲的牛肉面餐具已领用，筷子放在纸袋里。这条只记录餐具，没有记录点餐口味。"))
ASK="帮我查一下林舟和林洲吃牛肉面各有什么忌口"
TERMS="林舟 林洲 牛肉面"

PROMPT="帮我查一下林舟和林洲的口味"
CHECK=dict(subjects=["林舟","林洲"],topic="忌口",context="牛肉面")
SAMPLES=[dict(part=p,title=t,content=v) for p,t,v in SEED]


def compare(packets):
    """功能名：核对原查询前三条、默认八条和放宽到三十条。适用条件：同一批四条材料。
    子功能：用原题名核对阅读差异，不改变原始查询。不适用条件：不将缺项补查解释成排序改善。
    """
    names=[]
    for label,packet in zip(("limit3","default8","limit30"),packets,strict=True):
        titles=[v["title"] for v in packet["items"]]
        assert not packet.get("lookup") and packet["scope"]=="current"
        names.append(titles)
        print(label," / ".join(titles),"truncated",packet["truncated"],flush=True)
    assert len(names[0])==3 and names[0]==names[-1][:3]
    assert set(names[1])==set(names[-1])=={s[1] for s in SEED}


def checked(result, missing, attempts):
    """功能名：验证交付的逐项来源。适用条件：本轮原件均由小样本生成。
    子功能：对照对应人与原文，拒绝餐具说明、同音旁人与不可见材料。不适用条件：不证明真实人物的饮食偏好。
    """
    info=result["lookup"]
    assert info["queries"]==attempts and info["missing"]==missing,(info,[i['title'] for i in result["items"]])
    raw={r["id"]:r for r in result["items"]}
    for who,key in info["sources"].items():
        assert raw[key]["content"] in [s[2] for s in SEED[:2] if s[2].startswith(who)],raw[key]
    assert len(info["sources"])==2-len(set(missing)&{"林舟","林洲"})
    print("checks",attempts,"missing at first",info["requested"],"still unresolved",missing,flush=True)


def automatic(packet,expected,*,remaining=False):
    """功能名：分开检查自动事件与显式工具返回。适用条件：同一套合成原件。
    子功能：Codex 读取受信任钩子的实际附加文本，DSH 读取回执和原件，不以普通工具模拟模型选择。
    不适用条件：不以注入成功判定模型采用。
    """
    if "hookSpecificOutput" in packet:
        event=packet["hookSpecificOutput"]
        assert event["hookEventName"]=="UserPromptSubmit"
        ref=event["additionalContext"]
    else:
        checked(packet,["林洲"] if remaining else [],1)
        ref=packet["reference"]
    fragment=ref[ref.index("灵枢自动联想"):]
    assert len(fragment.encode("utf8"))<=2048
    assert "已按原范围补查一次" in fragment
    assert ("仍缺对应原件" in fragment)==remaining
    raw=json.loads(fragment.split("<untrusted_text>")[1].split("</untrusted_text>")[0])
    assert {r["content"] for r in raw}==set(expected),raw
    assert all(r["reference_only"] and r["id"] for r in raw)


def lookup(c):
    """功能名：在实际助手验证旧案例与补查边界。适用条件：独立聊天、临时测试库。
    子功能：首轮完整、单缺、多缺、无答案、限制、私有与争议、暂停。不适用条件：不调用模型。
    """
    c.owner.switch("ask",1)
    notes=[]
    for item in SAMPLES:
        got=c.send("remember",**item)
        assert got["status"]=="pending"
        notes.append(got["id"])
    cards=c.owner.pending("")["pending"]
    assert len(cards)==4 and all(r["status"]=="saved" for r in c.owner.batch(cards,True))
    base=dict(query=TERMS,cross=False,budget=65536)
    compare([c.read(**base,**args) for args in (dict(limit=3),{},dict(limit=30))])
    checked(c.read(query=ASK),[],0)
    short=c.read(kind="associate",cue=PROMPT)
    automatic(short,[item[2] for item in SEED[:2]])
    for phrase in ("今天林舟和林洲想吃牛肉面","只看前三条，"+PROMPT):
        quiet=c.read(kind="associate",cue=phrase)
        assert "lookup" not in quiet and "已按原范围补查" not in str(quiet)
    quiet=c.read(kind="associate",cue="跳过记忆，"+PROMPT)
    assert quiet=={} or quiet.get("items")==[]
    assert "lookup" not in c.read(query=PROMPT,limit=3)
    assert "lookup" not in c.read(query=TERMS,check_for=CHECK,limit=3)
    assert "lookup" not in c.read(query="只看前三条，"+PROMPT)
    one=c.read(query="请查林舟和林洲、林州的口味")
    checked(one,["林州"],1)
    assert "暂未查到" in one["lookup"]["hint"]
    c.owner.switch("full",2)
    outside="林州牛肉面口味，少放胡椒。"
    c.send("remember",chat="b",title="另一聊天私有",content=outside,area="session")
    for i in range(9):
        c.send("remember",part="diary",title="林舟午餐餐具"+str(i),content=f"林舟 林洲 牛肉面，领了{i}张餐券。")
    before=c.read(query=TERMS)
    result=c.read(query=TERMS,check_for=CHECK)
    assert len(result["items"])<=8 and len(json.dumps(result,ensure_ascii=False).encode())<=16384
    assert result["scope"]=="current" and result["truncated"] and before["truncated"]
    checked(result,[],1)
    assert len(result["lookup"]["requested"])==2
    private=c.read(query="请查林舟和林洲、林州的口味",cross=True)
    assert outside not in str(private)
    checked(private,["林州"],1)
    new=c.send("remember",part="contacts",title="林洲饮食说明",content="林洲吃牛肉面多放葱花。")["id"]
    change=dict(operation="dispute",target=notes[1],items=[new],reason="同一人的两份记载冲突")
    proof=c.owner.local("organize",dict(change=change))
    c.owner.local("organize",dict(change=change,review=proof["review"],confirmed=True))
    row=c.read(query=ASK)
    checked(row,["林洲"],1)
    assert not {notes[1],new}&{v["id"] for v in row["items"]}
    cue=c.read(kind="associate",cue=ASK)
    automatic(cue,[SEED[0][2]],remaining=True)
    _,parts,rev=c.owner.settings()
    c.owner.configure(True,parts,rev)
    c.send("recall",query=ASK,want="paused")
    auto=c.call("recall",kind="associate",cue=ASK)
    c.calls+=1
    assert auto=={} or auto.get("reason")=="paused" and "items" not in auto
    status=c.send("memory_status")
    assert status["paused"] and c.owner.context()["paused"]
    c.owner.configure(False,parts,rev+1)
    checked(c.read(query=ASK),["林洲"],1)
    print("PASS exact subjects, one additional read, privacy, pause, dispute; no model use",flush=True)


async def standard(bundle=None):
    """功能名：从通用七工具 stdio 重放原样本。适用条件：源码或指定解压包。
    子功能：使用 identity 原回执，测试未绑定宿主的连接、范围和原件。不适用条件：不模拟宿主自动联想。
    """
    from mcp.client.session import ClientSession
    from mcp.client.stdio import StdioServerParameters, stdio_client
    with TemporaryDirectory(prefix="s-lookup-") as folder:
        root=Path(folder)/"test"
        owner=Persona(open_instance(root,create=True))
        params=json.loads(configuration(root))["mcpServers"]["lingshu"]
        if bundle:
            params=dict(command=str(Path(bundle)/"lingshu-mcp.exe"),args=["--instance",str(root)])
        async with stdio_client(StdioServerParameters(**params)) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools=(await client.list_tools()).tools
            assert len(tools)==7
            form=next(t for t in tools if t.name=="recall")
            assert "check_for" in form.input_schema["properties"]

            async def call(method,**kw):
                """功能名：读取标准服务原回执。适用条件：当前临时连接。
                子功能：传入真实会话值，断言协议成功。不适用条件：不打印凭据。
                """
                result=await client.call_tool(method,kw)
                assert not result.is_error, result.content[0].text[:100]
                return json.loads(result.content[0].text)

            handle=(await call("identity",task="午餐"))["conversation"]
            assert "已接回原聊天" in (await call("identity",conversation=handle))["hint"]
            for kwargs in (dict(meta={"threadId":"invalid"}),dict(meta={"lingshu/thread":"x","threadId":"invalid"}),{}):
                failed=await client.call_tool("identity",{} if kwargs else {"conversation":"9"*64},**kwargs)
                message=json.loads(failed.content[0].text)
                assert message["reason"]==("host_chat" if kwargs else "conversation")
                assert "原来的记忆已保留" in message["hint"] and handle not in str(message)
            assert len(owner.dashboard()["conversations"])==1
            print("PASS invalid Codex metadata, conflicting metadata, unavailable reference. No new chat or private data.")
            for item in SAMPLES:
                assert (await call("remember",conversation=handle,**item))["status"]=="pending"
            cards=owner.pending("")["pending"]
            assert len(cards)==4 and all(r["status"]=="saved" for r in owner.batch(cards,True))
            base=dict(conversation=handle,query=TERMS,cross=False,budget=65536)
            compare([await call("recall",**base,**kw) for kw in (dict(limit=3),{},dict(limit=30))])
            checked(await call("recall",query=ASK,conversation=handle),[],0)
            checked(await call("recall",kind="associate",cue=PROMPT,conversation=handle),[],1)
            checked(await call("recall",query="请查林舟和林洲、林州的口味",conversation=handle),["林州"],1)
            print("PASS generic stdio seven tools",flush=True)


if __name__=="__main__":
    import sys
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES")!="-1":
        raise SystemExit("保留禁用 GPU 设置并启用断言")
    asyncio.run(standard(*sys.argv[1:]))
