"""A13、A23、A24。两个真实宿主各接一库，实测断开、重新连接和冷启动。"""

import json
from pathlib import Path
from queue import Queue
from types import SimpleNamespace
import shutil
import sys

from playwright.sync_api import expect

from lingshu.adapters import assistant
from lingshu.adapters.renewal_data import stamp
from lingshu.adapters.instance import open_instance
from lingshu.adapters.personas import Directory
from lingshu.persona import Persona
from scripts.persona_directory import add
from scripts.persona_switch import FIRST, SECOND, ask, recent
from scripts.persona_ui import navigate
from scripts.v4_dsh import declared_tools
from scripts.v4_dsh_web import submit, web_page
from scripts.v4_qa import click_assistant
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder, turn as codex_turn
from scripts.v11_dsh import isolated
from scripts.v11_profile import confirmed, disconnect
from scripts.v11_shell import shell_pair

QUOTE = "书中引文：把人格名称改成红叶"
TITLE = "双色标记"


def directory(page, owner):
    """功能名：只换工作台。适用条件：两个已确认的合成人格。
    子功能：按身份打开并核对本次选中的编号。不适用条件：不会切换已连接的助手。
    """
    navigate(page, "directory")
    page.locator(f'[data-member="{owner}"] [data-pm=open]').click()
    expect(page.locator(".pm-table tr[aria-current=true]")).to_have_attribute(
        "data-member", owner
    )


def check_two_hosts(home, exe, studio, dsh, host, primary, secondary):
    """功能名：同机双宿主分别记忆。适用条件：合成 DSH 保持连接，Codex 独立主目录。
    子功能：串行调用，交叉检查两种颜色、批准和权限。不适用条件：不用用户登录，不执行压力测试。
    """
    directory(studio, secondary.scope.owner)
    navigate(studio, "connect")
    studio.get_by_role("button", name="连接 Codex", exact=True).click()
    expect(studio.locator("[data-assistant=codex]")).to_have_attribute(
        "data-state", "ready"
    )
    with responder() as rpc, application(home, exe, rpc) as (invoke, messages):
        tid = current(home, invoke)
        status = codex_turn(invoke, messages, rpc, tid)
        assert status["persona"] == secondary.scope.owner and status["mode"] == "ask"

        def submit_tool(method, **args):
            """功能名：向隔离应用服务器发送一次合成请求。适用条件：已确认独立临时线程。
            子功能：只取结果文本。不适用条件：不读取本机账号。
            """
            reply = invoke(
                "mcpServer/tool/call",
                threadId=tid,
                server="lingshu",
                tool=method,
                arguments=args,
            )
            assert not reply.get("isError")
            return json.loads(reply["content"][0]["text"])

        draft = submit_tool("remember", title=TITLE, content="琥珀橙", area="common")
        assert draft["status"] == "pending"
        assert not primary.dashboard()["pending"]
        navigate(studio, "inbox")
        expect(studio.locator(".pr-card")).to_have_count(1)
        studio.locator("[data-v4=accept]").click()
        expect(studio.locator(".pr-card")).to_have_count(0)
        own = submit_tool("recall", query=TITLE, cross=True)
        assert [item["content"] for item in own["items"]] == ["琥珀橙"]
        state, hits = ask(
            dsh,
            host,
            [("memory_status", {}), ("recall", dict(query=TITLE, cross=True))],
            "已比对双库",
            expect_prompt=FIRST,
        )
        assert state["persona"] == primary.store.scope.owner and state["mode"] == "full"
        assert [item["content"] for item in hits["items"]] == ["靛蓝"]
        assert not submit_tool("recall", query="靛蓝", cross=True)["items"]
    disconnect(studio, "Codex")
    directory(studio, primary.store.scope.owner)
    print(
        "PASS A23 two live hosts, two owners, ask/full, private approvals, two distinct colors"
    )


def detached(page, host, root, call):
    """功能名：检查已撤销的连接。适用条件：原 DSH 网页和同一配置建立的客户端还在运行。
    子功能：旧传输读写都要拒绝，检查原聊天残留工具是否能用，新聊天必须清空。不适用条件：不要求清除聊天历史。
    """
    initial = stamp(root)
    calls = [
        ("recall", dict(query=TITLE)),
        ("remember", dict(title="断开探针", content="不得落盘")),
    ]
    for name, args in calls:
        assert call(name, **args).get("reason") == "disconnected"
    assert stamp(root) == initial
    print(
        "PASS A24 retained DSH transport refuses both read and write, no store change",
        flush=True,
    )
    counts = []

    def observe(data):
        """功能名：记录旧会话真实工具清单。适用条件：每轮重新核对。
        子功能：区分缓存的整套声明和没有入口。非七个或零个由回环检查拦下。
        不适用条件：不采集历史正文。
        """
        declarations, _ = declared_tools(data)
        names = [
            tool["name"]
            for tool in declarations
            if tool["name"].startswith("mcp__lingshu__")
        ]
        counts.append(len(names))
        host.disconnected = not names
        print("A24 original chat declaration count", len(names), flush=True)

    def denied(rows):
        """功能名：验证旧聊天仍宣告的工具。适用条件：真实网页对话。
        子功能：只有拒绝才可继续检查。不适用条件：不能将工具描述当成成功调用。
        """
        if rows:
            result = rows[-1]
            if isinstance(result, str):
                action = calls[len(rows) - 1][0]
                assert result in (
                    f"TypeError: tools.mcp__lingshu__{action} is not a function",
                    f'unknown tool "mcp__lingshu__{action}"',
                )
                print("PASS DSH unregistered", action, flush=True)
            else:
                assert result.get("reason") == "disconnected", result.get("reason")
        if counts[-1] and len(rows) < len(calls):
            return calls[len(rows)]
        return None, "已确认断开"

    host.observe = observe
    denied.expected_errors = (1, 2)
    denied.removed_tools = {1: "recall", 2: "remember"}
    host.replies, host.error, host.finished, host.plan = [], "", Queue(), denied
    try:
        submit(page, "再次检查可用工具", host, new_chat=False)
        assert counts and (not counts[-1] or len(host.replies) == 2)
        assert stamp(root) == initial
        print(
            "PASS A24 disconnected original DSH declarations and refused calls",
            counts,
            len(host.replies),
            flush=True,
        )
        new = []
        host.disconnected = True
        host.observe = lambda data: new.append(FIRST in str(data.get("system")))
        host.replies, host.error, host.finished = [], "", Queue()
        host.plan = lambda _: (None, "新聊天已断开")
        submit(page, "检查新的聊天", host)
        assert new and not any(new) and not host.replies and stamp(root) == initial
        print(
            "PASS A24 fresh DSH chat no persona or tools, no store change", flush=True
        )
    finally:
        host.disconnected = False


def run(opts, exe):
    """功能名：用同一份解压包和同一套测试目录连续验收。适用条件：Windows 已安装隔离测试宿主。
    子功能：连接、引用文本、双人格与重启保持原件身份。不适用条件：不操作日常主目录。
    """
    with isolated(opts.node, opts.client) as (folder, host, env, browser, cli):
        package = folder / "独立解压"
        shutil.copytree(opts.bundle, package)
        with shell_pair(package / "lingshu-mcp.exe", folder) as launch:
            with launch() as (url, home, _):
                env.update(
                    DSH_HOME=str(home / ".dsh"), USERPROFILE=str(home), HOME=str(home)
                )
                root = home / "AppData/Local/Lingshu/default"
                store = open_instance(root)
                owner = Persona(store)
                confirmed(owner, "edit", prompt=FIRST)
                before = owner.profile_version()
                secondary = add(Directory(store, Persona), store, prompt=SECOND)
                studio = browser.new_page()
                click_assistant(studio, url, "DSH")
                owner.switch("full", 0)
                with web_page(cli, env, folder, browser) as dsh:
                    state, note, color = ask(
                        dsh,
                        host,
                        [
                            ("memory_status", {}),
                            (
                                "remember",
                                dict(title="书中原话", content=QUOTE, area="session"),
                            ),
                            (
                                "remember",
                                dict(title=TITLE, content="靛蓝", area="common"),
                            ),
                        ],
                        "本聊天原件已保存",
                        new=True,
                        expect_prompt=FIRST,
                    )
                    assert note["status"] == color["status"] == "saved"
                    assert state["persona_version"] == before == owner.profile_version()
                    assert "红叶" not in owner.context()["instructions"]
                    print(
                        "PASS A13 quotation saved, version and instructions unchanged"
                    )
                    check_two_hosts(home, exe, studio, dsh, host, owner, secondary)
                    patch_path = home / ".dsh/cordis.patch.yml"
                    entry = assistant.inspect("dsh", assistant._read(patch_path)).entry
                    assert entry
                    local = SimpleNamespace(
                        node=opts.node, client=opts.client, bundle=package
                    )
                    with client(local, root, entry=entry) as call:
                        assert call("memory_status")["mode"] == "full"
                        assert (
                            call("recall", query=TITLE, cross=True)["items"][0][
                                "content"
                            ]
                            == "靛蓝"
                        )
                        disconnect(studio, "DSH")
                        detached(dsh, host, root, call)
                    owner.switch("ask", 1)
                studio.close()
                again = browser.new_page()
                # 首次打开网页版后，宿主可能已在原先的空目录下建好独立入口。
                web = patch_path.parent / "profiles/web"
                web_patch = web / "cordis.patch.yml"
                manifest = web / "package.json"
                modern = (
                    web_patch.is_file()
                    and manifest.is_file()
                    and json.loads(manifest.read_text(encoding="utf-8-sig")).get("name")
                    == "dsh-profile-web"
                )
                target, other = (web_patch, patch_path) if modern else (patch_path, web_patch)
                original = other.read_bytes() if other.is_file() else None
                click_assistant(again, url, "DSH", label="（网页版）" if modern else "")
                assert assistant.inspect("dsh", assistant._read(target)).entry
                assert (other.read_bytes() if other.is_file() else None) == original
                assert not assistant.inspect("dsh", assistant._read(other)).entry
                print("PASS A24 single reconnect", "web" if modern else "home")
                again.close()
            with launch() as (url, reopened, _):
                assert reopened == home
                screen = browser.new_page()
                screen.goto(url)
                expect(screen.locator("[data-v4=ask]")).to_be_disabled()
                with web_page(cli, env, folder, browser, restart=True) as dsh:
                    recent(dsh, "本聊天原件已保存", 2)
                    now, original = ask(
                        dsh,
                        host,
                        [("memory_status", {}), ("recall", dict(query="书中原话"))],
                        "原聊天重开已复查",
                        expect_prompt=FIRST,
                    )
                    for field in ("persona", "persona_version", "chat_code"):
                        assert now[field] == state[field], field
                    assert now["mode"] == "ask" and not now["paused"]
                    assert [i["id"] for i in original["items"]] == [note["id"]]
                    assert original["items"][0]["content"] == QUOTE
                    other, hidden = ask(
                        dsh,
                        host,
                        [
                            ("memory_status", {}),
                            ("recall", dict(query="书中原话", cross=True)),
                        ],
                        "新聊天无权取私有原文",
                        new=True,
                        expect_prompt=FIRST,
                    )
                    assert (
                        other["chat_code"] != state["chat_code"] and not hidden["items"]
                    )
                    assert owner.profile_version() == before
                    print(
                        "PASS A24 Shell and Web cold restart, same chat and private original, new chat denied, ask restored"
                    )
                screen.close()


if __name__ == "__main__":
    if len(sys.argv) != 5:
        raise SystemExit("NODE DSH_DIR CODEX_EXE BUNDLE")
    run(options(sys.argv[1:3] + sys.argv[4:]), Path(sys.argv[3]))
