"""串行比较原引擎、单人格检索和可选的真实 DSH 客户端，仅操作一次性磁盘样本。"""
import argparse
from datetime import UTC, datetime
import gc
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory, gettempdir
from time import perf_counter

from lingshu.adapters.durability import ExclusiveFileLock
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import FileStore, MAX_BYTES
from lingshu.adapters.originals import location
from lingshu.kernel import Change, Engine, Horizon, Note, Query, Rejected
from lingshu.persona import Persona
from lingshu.plugins.search import builtins


def process_memory():
    """功能名：采集本进程资源。适用条件：安装了测试依赖 psutil。
    子功能：记录驻留与系统提供的进程峰值。不适用条件：不计操作系统文件缓存及其他进程。
    """
    import psutil

    info = psutil.Process().memory_info()
    return dict(rss=info.rss, peak=getattr(info, "peak_wset", None))


def disk_probe(root, scope, count, label, limit, needle):
    """功能名：计量独立打开的单条路径。适用条件：当前磁盘样本创建完毕。
    子功能：按相同查词记录首查、五次热查、命中原文与资源。不适用条件：不清理操作系统缓存。
    """
    gc.collect()
    before = process_memory()["rss"]
    started = perf_counter()
    store = open_instance(root) if label == "persona" else FileStore(root, scope, logical_limit=limit)
    if label == "persona":
        agent = Persona(store)
        handle = agent.agent("identity", dict(task="演示", resume=True))["conversation"]
    else:
        engine = Engine(store, store.scope, builtins("related"))
    opened = perf_counter() - started
    times = []
    for _ in range(6):
        started = perf_counter()
        if label == "persona":
            result = agent.agent("recall", dict(conversation=handle, query=needle))
            rows = [(r["id"], r["title"], r["content"]) for r in result["items"]]
        else:
            now = datetime.now(UTC)
            page = engine.search("diary", Query(needle, 8, 16384, inspect=True), Horizon(now, now))
            rows = [(h.document.id, h.document.title, h.document.body) for h in page.hits]
        times.append(round(perf_counter() - started, 6))
        assert rows == [("day-0", needle, "合成内容0")], rows[:1]
    print(json.dumps(dict(count=count, path=label, opened=round(opened, 6), first=times[0], hot=times[1:],
                          median=median(times[1:]), before=before, **process_memory(), hit="day-0")), flush=True)


def check_damage(root, scope, label, limit, needle):
    """功能名：重开核对命中原件损坏。适用条件：仅污染临时目录中的同一条原件。
    子功能：两端均须明确拒绝交付。不适用条件：不把普通无匹配或任意错误当通过。
    """
    try:
        if label == "persona":
            agent = Persona(open_instance(root))
            handle = agent.agent("identity", dict(task="演示", resume=True))["conversation"]
            agent.agent("recall", dict(conversation=handle, query=needle))
        else:
            store = FileStore(root, scope, logical_limit=limit)
            now = datetime.now(UTC)
            Engine(store, scope, builtins("related")).search(
                "diary", Query(needle, 8, 16384, inspect=True), Horizon(now, now))
    except Rejected as error:
        assert str(error) == "integrity", str(error)
        print("PASS tamper rejected", label, str(error), flush=True)
    else:
        raise AssertionError("damaged original delivered")


def dsh_probe(root, args, needle):
    """功能名：用已安装的 DSH 客户端查同一档资料。适用条件：指定本轮打包服务。
    子功能：从真实 stdio 取回原文、核对身份隔离并断开。不适用条件：不调用模型或启动其他压力档。
    """
    from scripts.v4_client import BASE
    from scripts.v4_qa import dsh_env

    program = BASE + """
const {lingshu} = JSON.parse(execFileSync(exe, ["--instance", root, "--print-config", "mcpServers"],
  {encoding:"utf-8",windowsHide:true})).mcpServers;
const config = host.validate({...lingshu,serverName:"lingshu",transport:"stdio"}, ["lingshu"]);
const ctx = new Context();
const tools = new Map();
ctx.provide("tools");
ctx.set("tools", {register(def) {tools.set(def.name,def); return ()=>tools.delete(def.name);}});
const instance = new McpClientHost(ctx).mount(config);
try {
  await instance.ready;
  assert.equal(tools.size,7);
  const invoke = async (name,args)=>{
    const reply = await tools.get("mcp__lingshu__"+name).execute(args,{signal:AbortSignal.timeout(120000)});
    return JSON.parse(reply.content[0].text);
  };
  const a = (await invoke("identity",{task:"演示",resume:true})).conversation;
  const b = (await invoke("identity",{task:"其他"})).conversation;
  assert.notEqual(a,b);
  const read = async (conversation, query, cross=false)=>
    (await invoke("recall",{query,conversation,cross})).items;
  assert.deepEqual((await read(a,process.argv[4])).map(x=>[x.id,x.content]), [["day-0","合成内容0"]]);
  assert.deepEqual((await read(a,"独属橙伞")).map(x=>x.content),["仅演示"]);
  assert.deepEqual(await read(b,"独属橙伞"),[]);
  assert.deepEqual((await read(b,"独属橙伞",true)).map(x=>x.task),["演示"]);
  assert.deepEqual(await read(b,"私有绿伞",true),[]);
} finally { await instance.dispose(); }
assert.equal(tools.size,0);
console.log("PASS DSH packaged stdio, original, work isolation, cross, private, disconnect");
"""
    with TemporaryDirectory(prefix="v4-client-") as tmp:
        folder = Path(tmp)
        subprocess.run([args.node, "--input-type=module", "-e", program, args.dsh,
                        args.bundle / "lingshu-mcp.exe", root, needle], cwd=folder,
                       env=dsh_env(folder, args.node, 0), check=True, timeout=270)


def prepare(root, count, needle):
    """功能名：一次性产生恰好指定数量的日记。适用条件：本机新建临时空目录。
    子功能：含一条工作记录与一条会话记录，旧默认容量不足时须实测拒绝。不适用条件：不改变任何用户上限。
    """
    base = open_instance(root, create=True)
    who = Persona(base)
    who.switch("full", 0)
    handle = who.agent("identity", dict(task="演示"))["conversation"]
    for area, title, content in (("work", "独属橙伞", "仅演示"), ("session", "私有绿伞", "仅原窗口")):
        receipt = who.agent("remember", dict(conversation=handle, area=area, title=title, content=content))
        assert receipt["status"] == "saved"
        assert who.agent("recall", dict(conversation=handle, query=title))["items"][0]["content"] == content
    who.switch("ask", 1)
    log = base.read()
    now = datetime.now(UTC)
    for start in range(0, count-2, 4000):
        batch = tuple(Change("add", note=Note(f"day-{i}", "diary", "message",
                       "排练" if i else needle, f"合成内容{i}", "演示", now, "sample"))
                      for i in range(start, min(start + 4000, count-2)))
        log, _ = log.append(batch, expected=log.head, token=f"batch-{start}", known=now)
    size = len(log.dump().encode())
    assert sum(len(c.changes) for c in log.commits) == count
    print(json.dumps(dict(count=count, bytes=size, legacy_limit=MAX_BYTES, persona_limit=base._capacity)), flush=True)
    assert base._capacity == 64 * 1024 * 1024 and MAX_BYTES == 32 * 1024 * 1024
    if size > MAX_BYTES:
        legacy = FileStore(root, log.scope)
        try:
            with legacy.lock:
                legacy._save(log)
        except Rejected as error:
            assert str(error) == "journal_limit"
            print("PASS legacy default refused; explicit 64 MiB for comparison", flush=True)
        else:
            raise AssertionError("default limit")
    started = perf_counter()
    with base.lock:
        base._save(log)
    assert len(base._cached.sources) == count
    bucket, key, *_ = base._cached.sources[2]
    print("saved", count, "seconds", round(perf_counter()-started, 3), process_memory(), flush=True)
    return log.scope, base._capacity if size > MAX_BYTES else MAX_BYTES, root / location(bucket, key)


def measure(root, args):
    """功能名：对照两条检索路径。适用条件：单档合成磁盘样本。
    子功能：先后读取相同数据，在本次 DSH 退出后再破坏原件。不适用条件：不测试物理断电或线上延迟。
    """
    needle = "紫杉庭院"
    scope, limit, original = prepare(root, args.count, needle)
    for label in ("original_engine", "persona"):
        disk_probe(root, scope, args.count, label, limit, needle)
    gc.collect()
    if args.node:
        dsh_probe(root, args, needle)
    assert needle.encode() in original.read_bytes()
    original.write_bytes(b"damaged")
    for label in ("original_engine", "persona"):
        check_damage(root, scope, label, limit, needle)


def main():
    """功能名：单进程串行运行一档。适用条件：本机临时目录有空间。
    子功能：互斥并降低自身调度优先级，校验可选客户端参数。不适用条件：不调度并发任务。
    """
    import psutil

    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("count", type=int, choices=(100, 10000, 100000))
    for name in ("node", "dsh", "bundle"):
        parser.add_argument("--" + name, type=lambda p: Path(p).resolve())
    args = parser.parse_args()
    if sum(bool(x) for x in (args.node, args.dsh, args.bundle)) not in (0, 3):
        parser.error("请同时指定 --node、--dsh 和 --bundle")
    if hasattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS"):
        psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
    with ExclusiveFileLock(Path(gettempdir()) / "lingshu-v4-scale.lock", timeout_s=0.1):
        if args.count == 100000:
            assert psutil.virtual_memory().available > 4 * 1024**3
            assert psutil.disk_usage(gettempdir()).free > 2 * 1024**3
        with TemporaryDirectory(prefix="lingshu-scale-") as tmp:
            measure(Path(tmp), args)
    print("PASS cleaned", args.count, flush=True)


if __name__ == "__main__":
    main()
