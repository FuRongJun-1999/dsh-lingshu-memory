"""与已安装的 DSH MCP 客户端串行复核隔离场景。不启动聊天模型。"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_qa import dsh_env

BRIDGE = r"""
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import assert from 'node:assert/strict';
const [dir, raw] = process.argv.slice(1);
const installed = createRequire(join(dir,'package.json'));
const local = name => import(pathToFileURL(installed.resolve(name)));
const {Context} = await local('@deepseek-ai/cordis');
const mod = await local('@deepseek-ai/dsh-mcp-client');
const config = {...JSON.parse(raw), serverName:'lingshu',transport:'stdio'};
const ctx = new Context(), tools = new Map();
ctx.provide('tools');
ctx.set('tools',{register(tool) {tools.set(tool.name,tool);return ()=>tools.delete(tool.name);}});
let live;
if (mod.McpClientHost) {
  const client = new mod.McpClientHost(ctx);
  live = client.mount(client.validate(config, ['lingshu']));
} else {
  const fiber=ctx.plugin(async inner=>mod.apply(inner,mod.Config({...config,failOnStartupError:true})));
  live={ready:Promise.resolve(fiber),dispose:()=>fiber.dispose()};
}
const send = value=>process.stdout.write(JSON.stringify(value)+'\n');
const timeout = setTimeout(()=>process.exit(90),60000);
try {
  await live.ready;
  const names=['identity','memory_status','recall','remember','update_memory','reflect','forget'];
  assert.deepEqual([...tools.keys()].sort(),names.map(n=>'mcp__lingshu__'+n).sort());
  send({ready:true});
  for await (const line of createInterface({input:process.stdin,terminal:false,crlfDelay:Infinity})){
    const [name, args] = JSON.parse(line);
    try {
      const tool = tools.get('mcp__lingshu__'+name);
      const reply = await tool.execute(args,{signal:AbortSignal.timeout(12000)});
      send(JSON.parse(reply.content[0].text));
    } catch (error) {
      const r=JSON.parse(error.message);
      assert.ok(r.status==='rejected' || r.status==='invalid_request');
      send(r);
    }
  }
} finally { await live.dispose(); clearTimeout(timeout); }
assert.equal(tools.size,0);
"""


@contextmanager
def connector(args, root: Path, entry=None):
    """功能名：隔离挂载七个实际 DSH 工具。适用条件：提供已装好的宿主目录。
    子功能：选用源码或已解压的服务程序，通过管道顺序收发，退出时销毁测试主目录。
    不适用条件：不加载日常配置、联网、记录会话值或自动批准。
    """
    if entry is None:
        entry = json.loads(configuration(root))["mcpServers"]["lingshu"]
        if args.bundle:
            entry = {"command": str(args.bundle / "lingshu-mcp.exe"), "args": ["--instance", str(root)]}
    with TemporaryDirectory(prefix="dsh-client-") as folder:
        env = dsh_env(Path(folder), args.node, 0)
        proc = subprocess.Popen([args.node, "--input-type=module", "-e", BRIDGE, args.client, json.dumps(entry)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=folder, encoding="utf8",
                                env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def call(name, **data):
            """功能名：发送单次合成请求。适用条件：已挂载客户端。
            子功能：读取一条 JSON 回执。不适用条件：不主动重试。
            """
            proc.stdin.write(json.dumps([name, data]) + "\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())

        try:
            assert json.loads(proc.stdout.readline()) == {"ready": True}
            yield call
        finally:
            proc.stdin.close()
            try:
                assert proc.wait(timeout=20) == 0
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
                raise
            finally:
                proc.stdout.close()


def credentials(args, root: Path) -> None:
    """功能名：确认私密字段防误存及本机停用。适用条件：临时资料、真实 DSH 客户端。
    子功能：核对两档权限、待批、旧会话拒绝、合法摘要、重连及新窗口隔离。
    不适用条件：不读取凭据文件或调用真实助手。
    """
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        who = call("identity", task="排练")["conversation"]
        assert call("memory_status")["mode"] == "ask"
        draft = dict(conversation=who, title="练习材料", content="合成记录")
        for mode in ("ask", "full"):
            if mode == "full":
                owner.switch("full", 0)
            for field in ("title", "content"):
                bad = dict(draft, area="common", **{field: "请移除" + who})
                result = call("remember", **bad)
                assert result["reason"] == "private_value" and who not in json.dumps(result)
        assert not owner.dashboard()["pending"] and not owner.dashboard()["records"]
        record = call("remember", **dict(draft, area="session", content="a" * 64))
        assert record["status"] == "saved"
        saved = call("remember", **draft)
        assert saved["status"] == "saved"
        assert call("update_memory", **dict(draft, target=saved["id"], title=who))["reason"] == "private_value"
        assert call("reflect", **draft, condition=who, basis=[saved["id"]])["reason"] == "private_value"
        owner.switch("ask", 1)
        assert call("remember", **draft)["status"] == "pending"
        info = owner.dashboard()
        row, = info["conversations"]
        before = owner.pending("")["version"]
        owner.local("revoke", dict(sid=row["sid"], expected=row["job"]))
        assert owner.pending(before)["pending"][0]["inactive"]
        assert owner.batch(info["pending"], True)[0]["status"] == "blocked"
        assert owner.batch(info["pending"], False)[0]["status"] == "rejected"
        assert call("recall", conversation=who, query="练习")["reason"] == "conversation"
        assert call("remember", **draft)["reason"] == "conversation"
    with connector(args, root) as call:
        assert call("identity", conversation=who)["reason"] == "conversation"
        fresh = call("identity", task="继续排练")["conversation"]
        assert fresh != who
        item, = call("recall", conversation=fresh, query="练习")["items"]
        assert item["id"] == saved["id"] and item["area"] == "work"
    print("PASS #303 both modes, six blocked writes, revoke, stalled approval, reconnect, private scope")


def main():
    """功能名：顺序执行选定用例。适用条件：本机已准备 DSH 和 Node。
    子功能：新建临时目录，逐组重置测试材料。不适用条件：不写宿主目录或复用真实实例。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", type=Path)
    parser.add_argument("client", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--issue", choices=["303"])
    args = parser.parse_args()
    args.node, args.client = args.node.resolve(strict=True), args.client.resolve(strict=True)
    if args.bundle:
        args.bundle = args.bundle.resolve(strict=True)
    manifest = args.client / "node_modules/@deepseek-ai/dsh-mcp-client/package.json"
    print("DSH client", json.loads(manifest.read_text(encoding="utf8"))["version"],
          "bundle" if args.bundle else "source", flush=True)
    with TemporaryDirectory(prefix="safety-") as folder:
        credentials(args, Path(folder) / "session")


if __name__ == "__main__":
    main()
