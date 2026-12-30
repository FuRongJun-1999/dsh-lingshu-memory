"""与已安装的 DSH MCP 客户端串行复核隔离场景。不启动聊天模型。"""
from __future__ import annotations

import argparse
from contextlib import ExitStack, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copytree
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import assistant, quick_upgrade, transition
from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.adapters.journal import local_store
from lingshu.kernel import Change, Note, Rejected
from lingshu.persona import Persona
from scripts.v4_qa import dsh_env, sandbox

BRIDGE = r"""
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import assert from 'node:assert/strict';
const [dir, raw, scenario] = process.argv.slice(1);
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
  if (scenario === 'refusal') {
    await live.ready.catch(() => undefined);
    assert.equal(tools.size,0);
    send({ready:false});
  } else {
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
  }
} finally { await live.dispose(); clearTimeout(timeout); }
assert.equal(tools.size,0);
"""


@contextmanager
def connector(args, root: Path, entry=None, *, refusal=False):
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
        scenario = "refusal" if refusal else "normal"
        proc = subprocess.Popen([args.node, "--input-type=module", "-e", BRIDGE, args.client, json.dumps(entry), scenario],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, cwd=folder, encoding="utf8",
                                env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def call(name, /, **data):
            """功能名：发送单次合成请求。适用条件：已挂载客户端。
            子功能：工具名按位置传入，允许人物卡使用 name 字段，读取一条 JSON 回执。不适用条件：不主动重试。
            """
            proc.stdin.write(json.dumps([name, data]) + "\n")
            proc.stdin.flush()
            return json.loads(proc.stdout.readline())

        try:
            assert json.loads(proc.stdout.readline()) == {"ready": not refusal}
            yield None if refusal else call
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
            for payload in (
                {"content": "-".join(who[i:i+8] for i in range(0, len(who), 8))},
                {"title": who[:32], "content": who[32:]},
                {"content": who[:32]}, {"content": who[32:]},
            ):
                result = call("remember", **dict(draft, area="common", **payload))
                assert result.get("reason") == "private_value" and who not in json.dumps(result), mode
        assert not owner.dashboard()["pending"] and not owner.dashboard()["records"]
        record = call("remember", **dict(draft, area="session", content="a" * 64))
        assert record["status"] == "saved"
        saved = call("remember", **draft)
        assert saved["status"] == "saved"
        assert call("update_memory", **dict(draft, target=saved["id"], title=who))["reason"] == "private_value"
        assert call("reflect", **draft, condition=who, basis=[saved["id"]])["reason"] == "private_value"
        method = call("reflect", conversation=who, title="经验", content="改在室内",
                      condition="冬天", basis=[saved["id"]])
        change = dict(conversation=who, target=method["id"], title="经验", content="暖房\n\n适用条件　" + who)
        for mode in ("full", "ask"):
            if mode == "ask":
                owner.switch("ask", 1)
            denial = call("update_memory", **change)
            assert denial.get("reason") == "private_value" and who not in json.dumps(denial)
            assert not owner.dashboard()["pending"]
            approved, = call("recall", conversation=who, query="经验")["items"]
            assert approved["id"] == method["id"] and approved["content"] == "改在室内\n\n适用条件　冬天"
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
    print("PASS #303 both modes, fragment checks, raw drafts, revoke, stalled approval, reconnect, private scope")


def matching(args, root: Path) -> None:
    """功能名：核对同名隔离和明确续接。适用条件：独立新实例、DSH 注册的七工具。
    子功能：区分聊天标记与凭据、待批与待核实、同题不同文、同名与近名、点选、跨查和重连。
    不适用条件：不由测试器替模型判断两段自然语言是否冲突。
    """
    owner = Persona(open_instance(root, create=True))
    title = "例会安排"
    with connector(args, root) as call:
        first = call("identity", task="读书会")["conversation"]
        peer = call("identity", task="读书会", resume=True)["conversation"]
        assert first != peer
        labels = [call("identity", conversation=handle)["chat_code"] for handle in (first, peer)]
        assert len(set(labels)) == 2
        assert set(labels) == {item["chat_code"] for item in owner.dashboard()["conversations"]}
        assert call("identity", conversation=labels[0])["reason"] == "conversation"

        def read(who, **opts):
            """功能名：核查相同标题。适用条件：测试连接仍打开。
            子功能：只读本次指定窗口。不适用条件：不依赖排序猜测命中。
            """
            return call("recall", conversation=who, query=title, **opts)

        def approve():
            """功能名：提交合成工作台的一次决定。适用条件：只有一个合成待办。
            子功能：从临时实例读取当前卡片核对回执。不适用条件：不操作个人工作台。
            """
            row, = owner.dashboard()["pending"]
            assert owner.batch([row], True)[0]["status"] == "saved"

        assert call("remember", conversation=first, title=title, content="周三")["status"] == "pending"
        assert owner.pending("")["pending"][0]["chat_code"] == labels[0]
        assert read(first) == {"status": "pending", "items": [], "truncated": False, "scope": "current"}
        assert read(peer)["status"] == "unknown"
        approve()
        item, = read(peer)["items"]
        assert (item["use"], item["saved_by"], item["content"]) == ("incomplete", "approved", "周三")
        assert call("remember", conversation=peer, title=title, content="周五")["status"] == "pending"
        half = read(peer)
        assert half["pending"] and "周五" not in str(half) and len(half["items"]) == 1
        approve()
        both = read(first)["items"]
        assert {item["content"] for item in both} == {"周三", "周五"} and all(i["needs_check"] for i in both)
        one = read(peer, limit=1)
        assert len(one["items"]) == 1 and one["items"][0]["needs_check"] and "同题" in one["reading_policy"]
        now = datetime.now(UTC)
        objection = Note("counter", "library", "claim", "合成反证", "已登记争议", "复核", now, "test",
                         against=(item["id"],))
        owner.engine.submit((Change("add", note=objection),), expected=owner.store.read().head,
                            known=now, token="dispute")
        remaining, = read(first)["items"]
        assert remaining["content"] == "周五" and not remaining.get("needs_check")
        owner.engine.submit((Change("withdraw", "counter"),), expected=owner.store.read().head,
                            known=datetime.now(UTC), token="retract")
        assert len(read(peer)["items"]) == 2
        assert call("remember", conversation=first, area="session", title=title, content="本窗")["status"] == "pending"
        approve()
        separate = call("identity", task="读书会")
        near = call("identity", task="读书会2")
        unclear = call("identity", task="继续读书会")
        assert (separate["reason"], near["reason"], unclear["reason"]) == ("separate", "new", "ambiguous")
        for row in (separate, unclear):
            assert row["chat_code"] in row["hint"] and row["conversation"] not in row["hint"]
        for row in (separate, near, unclear):
            assert not read(row["conversation"])["items"]
        current = unclear["conversation"]
        assert len(read(near["conversation"], cross=True)["items"]) == 2
        choices = owner.dashboard()["conversations"]
        active = next(c for c in choices if c["reason"] == "ambiguous")
        target = next(c for c in choices if c["name"] == "读书会")
        owner.local("correct", dict(sid=active["sid"], expected=active["job"], target=target["job"]))
        assert len(read(current)["items"]) == 2 and len(read(first)["items"]) == 3
        assert not read(separate["conversation"])["items"]
        spare = next(c for c in choices if c["reason"] == "separate")
        owner.local("correct", dict(sid=spare["sid"], expected=spare["job"], target=target["job"]))
        assert call("identity", task="读书会", resume=True)["reason"] == "resume"
        assert call("update_memory", conversation=first, title=title, content="周日",
                    target=item["id"])["status"] == "pending"
        assert "周日" not in str(read(first))
        literal = call("identity", task="继续教育")
        assert (literal["task"], literal["reason"]) == ("继续教育", "new")
        assert call("identity", task="教育")["reason"] == "new"
        assert call("identity", task="继续教育", resume=True)["task"] == "继续教育"
        assert call("identity", task="继续教育")["reason"] == "separate"
        forced = call("identity", task="接着读书会", resume=False)
        assert forced["task"] == "接着读书会" and not read(forced["conversation"])["items"]
    with connector(args, root) as call:
        assert call("identity", conversation=current)["reason"] == "corrected"
        assert call("identity", conversation=current)["chat_code"] == active["chat_code"]
        assert call("identity", conversation=peer)["chat_code"] == labels[1]
        restored = call("recall", conversation=current, query=title)["items"]
        assert {row["content"] for row in restored} == {"周三", "周五"}
    print("PASS #306 display labels, matching, literal prefix, choice, pending, approved, same title, limit=1, dispute and restore, private, cross, restart")


def inventory(args, folder):
    """功能名：通过 Windows 安装件核对残留与恢复。适用条件：提供已核对的解压目录。
    子功能：在独立副本挂载，加入普通文本后核对两个进程拒绝及 DSH 无工具，再移除文本重接。
    不适用条件：不运行来源不明的程序，不修改原安装件或日常资料。
    """
    bundle = copytree(args.bundle, folder / "程序")
    root = folder / "合成实例"
    owner = Persona(open_instance(root, create=True))
    entry = {"command": str(bundle / "lingshu-mcp.exe"), "args": ["--instance", str(root)]}
    with connector(args, root, entry) as call:
        status = call("memory_status")
        assert status["mode"] == "ask"
    old = bundle / "_internal/上次解压的残留.txt"
    old.write_text("普通文本", encoding="utf8")

    def snapshot():
        """功能名：比较本次实例的全部原文件。适用条件：进程已退出。
        子功能：按路径、内容摘要核对。不适用条件：不跟踪访问时间。
        """
        return {p.relative_to(root): sha256(p.read_bytes()).digest() for p in root.rglob("*") if p.is_file()}

    before = snapshot()
    for exe, flags in (("灵枢.exe", ["--self-test"]), ("lingshu-mcp.exe", entry["args"])):
        result = subprocess.run([bundle / exe, *flags], cwd=folder, env=sandbox(folder), timeout=30,
                                input=b"", capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        assert result.returncode == 12 and not result.stdout
    with connector(args, root, entry, refusal=True) as call:
        assert call is None
    assert snapshot() == before and owner.dashboard()["mode"] == "ask"
    old.unlink()
    with connector(args, root, entry) as call:
        assert call("memory_status") == status
    print("PASS #304 normal, extra text blocks GUI and stdio before use, DSH empty, files unchanged, clean reconnect")
    if args.previous:
        from zipfile import ZipFile
        assert sha256(args.previous.read_bytes()).hexdigest() == (
            "8e7f018cfdb05ba3abd44978e88c38c9d8b0a45be9aa8ca371136d4d1030f85a")
        with ZipFile(args.previous) as archive:
            for name in ("灵枢.exe", "lingshu-mcp.exe", "_internal/bundle.json"):
                path = bundle / name
                candidate = path.read_bytes()
                try:
                    prior = archive.read("lingshu-1.0.10-windows-x64/" + name)
                    assert prior != candidate
                    path.write_bytes(prior)
                    for exe, flags in (("灵枢.exe", ["--self-test"]), ("lingshu-mcp.exe", entry["args"])):
                        result = subprocess.run([bundle / exe, *flags], cwd=folder, env=sandbox(folder),
                                                timeout=30, input=b"", capture_output=True,
                                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                        assert result.returncode == 12 and not result.stdout, (name, exe, result.returncode)
                    with connector(args, root, entry, refusal=True) as call:
                        assert call is None
                    assert snapshot() == before
                finally:
                    path.write_bytes(candidate)
        with connector(args, root, entry) as call:
            assert call("memory_status") == status
        print("PASS #304 1.0.10 GUI, service and manifest each substituted separately, fail closed, clean reconnect")


def retirement(args, folder: Path):
    """功能名：在真实 DSH 客户端交叉检查回退前后的接入。适用条件：独占临时目录。
    子功能：核对同一实例的别名、位置变化、占用重试、其他设置、待批保留和原件。
    不适用条件：不启动聊天模型，主程序界面与正式旧程序另由升级联验核对。
    """
    folder.mkdir()
    env = sandbox(folder)
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, env))
        old = folder / "合成旧库"
        old.mkdir()
        store = local_store(old, create=True)
        now = datetime.now(UTC)
        note = Note("before", "diary", "message", "集合约定", "橙色标志", "活动", now, "test")
        store.write((Change("add", note=note),), expected=store.read().head, known=now, token="test-previous")
        before = store.read().dump()
        dest = quick_upgrade.location()
        assert dest.is_relative_to(folder)
        quick_upgrade.prepare(old, dest, quick_upgrade.review(old))
        active = transition.activate(old, dest)["path"]
        alias = active.with_name("INSTANCE")
        if os.name != "nt":
            alias.symlink_to(active, target_is_directory=True)
        assert alias.samefile(active)
        dsh = Path(env["DSH_HOME"]) / "cordis.patch.yml"
        codex = Path(env["CODEX_HOME"]) / "config.toml"
        base = b"# user settings\r\n[]\r\n"
        dsh.parent.mkdir()
        dsh.write_bytes(base)
        if args.bundle:
            # 仅隔离驱动选择包内 MCP，运行时配对检查与实际 stdio 进程均保持原样。
            stack.enter_context(patch.object(sys, "frozen", True, create=True))
            stack.enter_context(patch.object(sys, "executable", str(args.bundle / "灵枢.exe")))
        for host, selected in (("dsh", alias), ("codex", active)):
            assert assistant.setup(selected, dict(host=host, action="connect"))["state"] == "ready"
        settings = assistant.inspect("dsh", dsh.read_bytes().decode())
        assert settings.managed and settings.entry["args"][-1] == str(alias)
        from scripts.v11_client import client
        with connector(args, active, settings.entry) as call:
            assert call("identity", task="练习").get("reason") == "host_chat"
        with client(args, alias, entry=settings.entry) as call:
            who = call("identity")
            assert who["chat_code"] and "conversation" not in who
            item, = call("recall", query="集合约定")["items"]
            assert item["content"] == "橙色标志"
            assert call("remember", title="新约定", content="绿色标志")["status"] == "pending"
        os.environ.update(DSH_HOME=str(folder / "另一套"), CODEX_HOME=str(folder / "另一个"))
        summary = transition.rollback(old, dest)
        assert summary["pending"] == 1
        lock = dsh.with_suffix(".yml.lock")
        lock.write_bytes(b"occupied")
        try:
            quick_upgrade.finish(dest)
        except Rejected as exc:
            assert str(exc) == "busy_assistant"
        else:
            raise AssertionError("未断开时不能显示成功")
        assert quick_upgrade.phase(dest) == "cleanup" and not codex.exists()
        assert dsh.read_bytes() != base and not (dest / "return/disconnected.json").exists()
        lock.unlink()
        profile = dsh.parent / "profiles/web/cordis.patch.yml"
        profile.parent.mkdir(parents=True)
        managed = dsh.read_bytes()
        dsh.rename(profile)
        assert assistant.retire(active)["dsh"][0] == "changed"
        assert not dsh.exists() and profile.read_bytes() == managed
        try:
            quick_upgrade.finish(dest)
        except Rejected as exc:
            assert str(exc) == "changed_assistant"
        else:
            raise AssertionError("网页组合仍指向冻结实例")
        profile.rename(dsh)
        manual = Path(os.environ["CODEX_HOME"]) / "config.toml"
        manual.parent.mkdir()
        raw = ('[mcp_servers."\\u006cingshu"]\ncommand = "local"\nargs = ' +
               json.dumps(["--instance", str(active), "--other"])).encode()
        manual.write_bytes(raw)
        assert "changed" in assistant.retire(active)["codex"]
        assert manual.read_bytes() == raw and quick_upgrade.phase(dest) == "cleanup"
        manual.unlink()
        manual.parent.rmdir()
        assert dsh.read_bytes() == base
        other = folder / "另一个人格"
        open_instance(other, create=True)
        entry = json.loads(configuration(other))["mcpServers"]["lingshu"]
        separate = assistant.inspect("dsh", None).insert("dsh", entry).encode()
        profile.write_bytes(separate)
        assert quick_upgrade.finish(dest) and quick_upgrade.phase(dest) == "returned"
        assert profile.read_bytes() == separate
        with connector(args, other, assistant.inspect("dsh", separate.decode()).entry) as call:
            assert call("memory_status")["mode"] == "ask"
            person = call("identity", task="练习")["conversation"]
            assert not call("recall", conversation=person, query="集合约定")["items"]
        print("PASS #305 DSH profile blocks, manual escaped entry preserved, other persona reconnects separately")
        assert dsh.read_bytes() == base and not codex.exists()
        assert not (folder / "另一套").exists() and not (folder / "另一个").exists()
        assert store.read().dump() == before == local_store(dest / "return/previous").read().dump()
        assert len(Persona(open_instance(dest / "return/complete")).dashboard()["pending"]) == 1
        with connector(args, active, settings.entry, refusal=True) as call:
            assert call is None
    print("PASS #305 real connection, alias, home changes, busy, Codex detached, retry, original and pending, frozen")


def missing_location(args, folder: Path):
    """功能名：复核助手卸载后的按钮出口。适用条件：独立临时位置和合成旧版样本。
    子功能：实际挂载后移开整个临时助手目录，点击真实按钮，模拟取消与本人确认，核对回执和副本。
    不适用条件：不移除日常目录，不自动批准记忆。
    """
    import tkinter as tk
    from tkinter import messagebox
    from lingshu import desktop

    folder.mkdir()
    env = sandbox(folder)
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, env))
        old, dest = folder / "旧版", quick_upgrade.location()
        assert dest.is_relative_to(folder)
        old.mkdir()
        before = local_store(old, create=True).read().dump()
        quick_upgrade.prepare(old, dest, quick_upgrade.review(old))
        active = transition.activate(old, dest)["path"]
        if args.bundle:
            stack.enter_context(patch.object(sys, "frozen", True, create=True))
            stack.enter_context(patch.object(sys, "executable", str(args.bundle / "灵枢.exe")))
        path = Path(env["DSH_HOME"]) / "cordis.patch.yml"
        assert path.parent.parent == folder and not path.parent.exists()
        assert assistant.setup(active, dict(host="dsh", action="connect"))["state"] == "ready"
        from scripts.v11_client import client
        with client(args, active, entry=assistant.inspect("dsh", path.read_bytes().decode()).entry) as call:
            assert call("memory_status")["mode"] == "ask"
        # 模拟整个助手位置不可达。保留临时配置和聊天归属文件，检查本人确认不会改写原件。
        from lingshu.adapters import persona_binding

        marker, rows = persona_binding.read(path, "dsh")
        assert len(rows) == 1 and rows[0][0] == 0
        saved = {item.name: item.read_bytes() for item in (path, marker)}
        parked = folder / "离线副本"
        assert path.parent.resolve().parent == folder.resolve() and not parked.exists()
        path.parent.rename(parked)
        assert not path.parent.exists()
        transition.rollback(old, dest)
        window = tk.Tk()
        window.withdraw()
        stack.callback(window.destroy)
        shell = desktop.Launcher(window)
        stack.callback(shell.service.stop)
        ask = stack.enter_context(patch.object(messagebox, "askyesno", side_effect=[False, True]))
        show = stack.enter_context(patch.object(messagebox, "showinfo"))
        error = stack.enter_context(patch.object(messagebox, "showerror"))
        stack.enter_context(patch.object(desktop.webbrowser, "open", return_value=True))
        for stage in ("cleanup", "returned"):
            button, = [item for row in shell.area.winfo_children() for item in row.winfo_children()
                       if isinstance(item, tk.Button) and item.cget("text") == "完成断开"]
            button.invoke()
            assert not error.called and ask.call_args.kwargs["default"] == "no"
            assert str(path.parent) in ask.call_args.kwargs["detail"] and not path.parent.exists()
            assert shell.upgrade_state == (dest, stage)
            if stage == "cleanup":
                assert not shell.url and not show.called and not (dest / "return/disconnected.json").exists()
        assert ask.call_count == 2 and show.call_count == 1 and "可能仍有连接" in show.call_args.kwargs["detail"]
        assert transition._read(dest / "return/disconnected.json") == {"checked": "holder_confirmed_missing"}
        assert shell.url and shell.service.server.session.store.path.parent == dest / "return/previous"
        assert local_store(old).read().dump() == before
        assert {item.name: item.read_bytes() for item in parked.iterdir()} == saved
    print("PASS #305 DSH setup, removed test home, Tk cancel default, holder confirmation, partial receipt, old view")
    print("PASS #305 detached original configuration and binding bytes unchanged")


def shipping(args, folder: Path):
    """功能名：验证交付件中没有联验开关。适用条件：已核对入口字节码的本次 Windows 包。
    子功能：两程序都拒绝旧选项，不创建测试目录，DSH 拒绝无效挂载后仍可连接普通七工具。
    不适用条件：不向未核实的历史程序传入可能主动操作的开关。
    """
    from scripts.v4_windows import check_entry

    folder.mkdir()
    env = sandbox(folder)
    for program in ("灵枢.exe", "lingshu-mcp.exe"):
        exe = args.bundle / program
        check_entry(exe)
        for flag in ("--v4-test-studio", "--v4-test-upgrade", "--v4-test-renewal", "--v4-self-test"):
            reply = subprocess.run([exe, flag], cwd=folder, env=env, input=b"", capture_output=True, timeout=30,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            assert reply.returncode == 2 and not reply.stdout and not list(folder.iterdir()), (program, flag)
    result = subprocess.run([args.bundle / "灵枢.exe", "--self-test"], cwd=folder, env=env,
                            input=b"", capture_output=True, timeout=30,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert result.returncode == 0 and not list(folder.iterdir())
    root = folder / "empty"
    rejected = {"command": str(args.bundle / "lingshu-mcp.exe"), "args": ["--v4-test-upgrade"]}
    with connector(args, root, rejected, refusal=True) as call:
        assert call is None and not root.exists()
    owner = Persona(open_instance(root, create=True))
    with connector(args, root) as call:
        assert call("memory_status")["mode"] == "ask"
        who = call("identity", task="外部验收")["conversation"]
        assert call("remember", conversation=who, title="隔离检查", content="样本")["status"] == "pending"
        assert call("recall", conversation=who, query="隔离检查")["status"] == "pending"
    state = owner.dashboard()
    assert len(state["pending"]) == 1 and not state["records"] and state["mode"] == "ask"
    print("PASS #302 frozen entry x2, eight flags refused, no writes, DSH refusal, seven tools, no approval")


def main():
    """功能名：顺序执行选定用例。适用条件：本机已准备 DSH 和 Node。
    子功能：新建临时目录，逐组重置测试材料。不适用条件：不写宿主目录或复用真实实例。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("node", type=Path)
    parser.add_argument("client", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--previous", type=Path, help="仅指公开的 1.0.10 Windows ZIP")
    parser.add_argument("--issue", choices=["303", "306", "304", "305", "302"])
    args = parser.parse_args()
    args.node, args.client = args.node.resolve(strict=True), args.client.resolve(strict=True)
    if args.bundle:
        args.bundle = args.bundle.resolve(strict=True)
    elif args.issue in ("304", "302"):
        parser.error(f"#{args.issue} 需要 --bundle 指定解压目录")
    manifest = args.client / "node_modules/@deepseek-ai/dsh-mcp-client/package.json"
    print("DSH client", json.loads(manifest.read_text(encoding="utf8"))["version"],
          "bundle" if args.bundle else "source", flush=True)
    with TemporaryDirectory(prefix="safety-") as folder:
        if args.issue in (None, "303"):
            credentials(args, Path(folder) / "session")
        if args.issue in (None, "306"):
            matching(args, Path(folder) / "jobs")
        if args.bundle and args.issue in (None, "304"):
            inventory(args, Path(folder) / "inventory")
        if args.issue in (None, "305"):
            retirement(args, Path(folder) / "rollback")
            missing_location(args, Path(folder) / "missing")
        if args.bundle and args.issue in (None, "302"):
            shipping(args, Path(folder) / "entry")


if __name__ == "__main__":
    main()
