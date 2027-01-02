"""在临时主目录核对 Windows 插件、直连、断开与重连。仅使用工具协议。"""

from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import os
import sys

from lingshu.adapters import assistant
from lingshu.adapters.dsh_home import ENTRY, PLUGIN, LOCAL
from lingshu.adapters.instance import open_instance
from lingshu.adapters.release import VERSION
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder
from scripts.v4_qa import sandbox
from scripts.v4_s_repair import command


def launch_codex(home, executable):
    """功能名：实连独立 Codex。适用条件：隔离主目录已写入受管设置。
    子功能：启动新线程、核对七工具和当前人格权限。不适用条件：不触发任何模型轮次。
    """
    with responder() as stub, application(home, executable, stub) as (invoke, _):
        tid = current(home, invoke)
        response = invoke("mcpServer/tool/call", threadId=tid, server="lingshu", tool="memory_status", arguments={})
        result = json.loads(response["content"][0]["text"])
        assert not stub.turn and not response.get("isError") and result["mode"] == "ask"
        return result["persona"]


def exercise(args, home, method):
    """功能名：分别从直连和插件开始。适用条件：同一份隔离 Windows 候选。
    子功能：重复激活、修复、设置、断开并核对另一助手的权限和人格。不适用条件：不写当前用户的任何助手配置。
    """
    env = sandbox(home)
    exe = args.bundle / "lingshu-mcp.exe"
    root = home / "Lingshu/default"
    instance = Persona(open_instance(root, create=True))
    secondary = Persona(open_instance(home / "independent", create=True))
    other = secondary.store.scope.owner
    profile = home / ".dsh/profiles/web"
    profile.mkdir(parents=True)
    main = profile / "cordis.patch.yml"
    side = profile / LOCAL / main.name
    meta = dict(private=True, name="dsh-profile-web", dsh=dict(profile=dict(bundles=[PLUGIN])),
                dependencies={PLUGIN: VERSION, "unrelated": "1"})
    manifest = profile / "package.json"
    manifest.write_bytes(json.dumps(meta).encode())
    main.write_bytes(json.dumps([dict(id=ENTRY, disabled=False)]).encode())
    original = main.read_bytes(), manifest.read_bytes()
    expected = instance.store.scope.owner

    def trigger():
        """功能名：交给冻结入口激活。适用条件：临时主目录中的专用配置。
        子功能：使用同包实际程序并检查退出码。不适用条件：不调用宿主聊天或个人配置。
        """
        reply = command(exe, env, "--dsh-plugin", str(profile))
        assert reply.returncode == 0, reply.returncode
        return json.loads(reply.stdout)

    def manage(host, action, **extra):
        """功能名：走工作台的正式操作。适用条件：程序路径和助手主目录均已指定。
        子功能：由实际候选生成连接内容。不适用条件：不提交任意外部路径或访问令牌。
        """
        with (patch.dict(os.environ, env), patch.object(sys, "frozen", True, create=True),
              patch.object(sys, "executable", str(exe))):
            return assistant.setup(root, dict(host=host, action=action, **extra))

    for _ in range(2):
        assert manage("codex", "connect")["state"] == "ready"
    assert launch_codex(home, args.codex) == expected
    codex = home / ".codex/config.toml"
    preserved = codex.read_bytes()
    if method == "plugin":
        assert trigger() == trigger() and side.is_file()
    dest = side if method == "plugin" else main
    for turn in range(2):
        option, = manage("dsh", "status")["choices"]
        result = manage("dsh", "connect", target=option["target"])
        assert result["state"] == "ready", result
        before = dest.read_bytes()
        assert trigger().get("skip", False) == (method == "direct")
        assert dest.read_bytes() == before
        assert manage("dsh", "connect", target=option["target"])["state"] == "ready"
        entry = assistant.inspect("dsh", assistant._read(dest)).entry
        assert sum(assistant.inspect("dsh", assistant._read(f)).entry is not None
                   for f in (main, side, home / ".dsh" / main.name)) == 1
        with client(options([args.node, args.dsh, args.bundle]), root, entry=entry) as call:
            state = call("memory_status")
            assert state["mode"] == "ask" and state["persona"] == expected
            if turn == 1:
                # 模拟 DSH 将受管插入项写成多行。保留其他项、标记和原参数。
                text = before.decode()
                row = next(line for line in text.splitlines() if '"insert":' in line)
                data = row.removeprefix("- ").removesuffix(",")
                formatted = text.replace(row, row.replace(data, json.dumps(json.loads(data), indent=4, ensure_ascii=False)))
                assert formatted != text
                dest.write_bytes(formatted.encode())
                assert call("memory_status")["persona"] == expected
        if turn == 1:
            assert manage("dsh", "disconnect", stamp=result["stamp"], target=option["target"])["state"] == "changed"
            result, = manage("dsh", "status")["choices"]
            assert result["state"] == "ready" and dest.read_bytes() == formatted.encode()
            assert assistant.inspect("dsh", formatted).entry == entry
            with client(options([args.node, args.dsh, args.bundle]), root, entry=entry) as call:
                assert call("memory_status")["persona"] == expected
            print("PASS", method, "same managed entry after DSH reflow and restart, stale disconnect rejected")
        for _ in range(2):
            reply = manage("dsh", "disconnect", stamp=result["stamp"], target=option["target"])
            assert reply["state"] in ("available", "changed"), reply
            assert trigger().get("skip") and not assistant.inspect("dsh", assistant._read(dest)).entry
        assert (main.read_bytes(), manifest.read_bytes()) == original
        assert not any(home.rglob("cordis.patch.yml.lock")) and not codex.with_name("config.toml.lock").exists()
        assert codex.read_bytes() == preserved
        print("PASS", method, turn + 1, "repeated connection, single live entry, disabled after disconnect")
    assert launch_codex(home, args.codex) == expected
    assert other == secondary.store.scope.owner != expected and not secondary.dashboard()["records"]
    if method == "direct":
        # 模拟另一套能被工作台识别的 DSH，所有文件仍留在临时目录。
        env["DSH_HOME"] = str(home / "old")
        assert manage("dsh", "connect")["state"] == "ready"
        with (patch.object(assistant, "_location", return_value=home / "old/cordis.patch.yml"),
              patch.object(assistant, "web_homes", return_value=[(home / ".dsh", "试验网页版")])):
            env["DSH_HOME"] = ""
            repair = next(i for i in manage("dsh", "status")["choices"] if i["state"] == "repair")
            keys = dict(target=repair["target"], stamp=repair["stamp"])
            assert manage("dsh", "repair", **keys)["state"] == "ready"
            repaired = main.read_bytes()
            assert manage("dsh", "repair", **keys)["state"] == "changed"
            assert main.read_bytes() == repaired and not (home / "old/cordis.patch.yml").exists()
        with client(options([args.node, args.dsh, args.bundle]), root,
                    entry=assistant.inspect("dsh", assistant._read(main)).entry) as call:
            assert call("memory_status")["persona"] == expected
        assert launch_codex(home, args.codex) == expected and codex.read_bytes() == preserved
        print("PASS repair twice, original location removed, both assistants on expected persona")


def main():
    """功能名：实测两个入口。适用条件：CPU 隔离的 Windows 机器。
    子功能：逐组生成空白助手环境并顺序释放。不适用条件：不使用实际账户或云端。
    """
    parser = ArgumentParser()
    for option in ("bundle", "node", "dsh", "codex"):
        parser.add_argument("--" + option, required=True, type=Path)
    args = parser.parse_args()
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        parser.error("需要既有设备屏蔽和断言")
    for method in ("direct", "plugin"):
        with TemporaryDirectory(prefix="ls-link-") as tmp:
            exercise(args, Path(tmp), method)


if __name__ == "__main__":
    main()
