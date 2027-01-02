"""I2 同构建恢复。只使用临时 Windows 用户、已核对的本地候选和两套隔离客户端。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory

from lingshu.adapters import assistant, persona_binding
from lingshu.adapters.dsh_home import ENTRY, LOCAL, PLUGIN
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_status import LinkState
from lingshu.adapters.release import VERSION
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v11_shell import _window
from scripts.v4_i_setup import launch_codex
from scripts.v4_qa import sandbox
from scripts.v4_s_repair import command, prepare, snapshot
from scripts.v4_t import trial_screen


def restore(home, new, old, expected):
    """功能名：运行真实助手恢复入口。适用条件：临时用户的本地新目录。
    子功能：核实返回码、逐端反馈和所选候选。不适用条件：不请求网络或执行旧目录内的程序。
    """
    env = sandbox(home)
    local = home / "AppData/Local"
    env["LOCALAPPDATA"] = str(local)
    reply = command(new / "灵枢.exe", env, "--restore-links", str(old))
    assert reply.returncode == expected, reply.returncode
    report = json.loads((local / "Lingshu/last-recovery.json").read_bytes())["value"]
    assert report["result"] == expected and Path(report["program"]) == new
    return sorted((row["host"], row["state"]) for row in report["assistants"])


def preserved(work, new, old):
    """功能名：保护原有设置。适用条件：空白环境、另一人格、其他服务和历史绑定。
    子功能：检查无意外建库或接入，专用入口不复活。不适用条件：不直接访问任一真实助手目录。
    """
    home = work / "empty"
    home.mkdir()
    assert not restore(home, new, old, 17)
    assert all(not (home / p).exists() for p in (".dsh", ".codex", "AppData/Local/Lingshu/default"))
    for name in ("other", "custom", "inactive"):
        home = work / name
        home.mkdir()
        root = home / ("private" if name == "other" else "AppData/Local/Lingshu/default")
        open_instance(root, create=True)
        files = prepare(home, old, root)
        for host, path in files.items():
            if name == "custom":
                doc = assistant.inspect(host, path.read_text("utf8"))
                entry = dict(doc.entry, command=str(work / "separate-service.exe"))
                path.write_bytes(assistant.inspect(host, doc.base).insert(host, entry).encode())
            elif name == "inactive":
                persona_binding.update(path, host, [[0, "1" * 64]])
        before = [snapshot(path) for path in (root, home / ".dsh", home / ".codex")]
        assert restore(home, new, old, 0) == [("codex", name), ("dsh", name)]
        assert before == [snapshot(path) for path in (root, home / ".dsh", home / ".codex")]
    print("PASS no new connections, separate persona, custom server, invalid binding unchanged")


def partial(home, new, old):
    """功能名：只接回可核实的一端。适用条件：同组入口冲突或清单无效。
    子功能：对照工作台逐端结果、核对停用文件和旁路撤销。不适用条件：不将原先未启用的入口自动激活。
    """
    from playwright.sync_api import expect

    home.mkdir()
    root = home / "AppData/Local/Lingshu/default"
    open_instance(root, create=True)
    files = prepare(home, old, root)
    shared = files["dsh"]
    profile = shared.parent / "profiles" / "web"
    primary, side = profile / shared.name, profile / LOCAL / shared.name
    side.parent.mkdir(parents=True)
    entry = assistant.inspect("dsh", assistant._read(shared)).entry
    entry = dict(entry, args=entry['args'][-4:])
    for path in (primary, side):
        path.write_bytes(assistant.inspect("dsh", "[]").insert("dsh", assistant._linked(entry, path)).encode())
    original = primary.read_bytes(), side.read_bytes()
    shared.write_bytes(json.dumps([dict(id=ENTRY, disabled=False)]).encode())
    valid = dict(private=True, name="dsh-profile-web", dsh=dict(profile=dict(bundles=[PLUGIN])),
                 dependencies={PLUGIN: VERSION})
    manifest = profile / "package.json"
    for count, content in enumerate((b"{}", b"{", json.dumps(valid).encode())):
        manifest.write_bytes(content)
        report = restore(home, new, old, 18)
        assert ("codex", "current" if count else "updated") in report and ("dsh", "unknown") in report
        assert original == (primary.read_bytes(), side.read_bytes())
        with _window(new / "lingshu-mcp.exe", home, True) as (url, _, _), trial_screen(url) as page:
            expect(page.locator('[data-assistant="dsh"]')).to_contain_text("重新检查 DSH")
            expect(page.locator('[data-assistant="codex"]')).to_contain_text("已设置")
    shared.write_bytes(json.dumps([dict(id=ENTRY, disabled=True)]).encode())
    assert restore(home, new, old, 0) == [("codex", "current"), ("dsh", "inactive"), ("dsh", "updated")]
    primary.write_bytes(b"[]")
    assert restore(home, new, old, 0) == [("codex", "current"), ("dsh", "inactive")]
    assert side.read_bytes() == original[1]
    print("PASS partial recovery and Windows panel, inactive plugin remains inactive after removing direct entry")


def live(args, home, old, choose):
    """功能名：验证已设置和真正接回。适用条件：同一个人格曾在另一份程序下使用。
    子功能：Windows 工作台检查旧响应失效、手动确认及两端新响应、原权限。不适用条件：不发送聊天或调用模型。
    """
    from playwright.sync_api import expect

    new = args.bundle
    other = home / "previous"
    home.mkdir()
    if choose:
        copytree(new, other)
    else:
        other.mkdir()
    root = home / "AppData/Local/Lingshu/default"
    owner = Persona(open_instance(root, create=True)).store.scope.owner
    files = prepare(home, other, root)
    links = [LinkState(root, host, path) for host, path in files.items()]
    for link in links:
        link.observed(response=link.revision())
        assert link.responded()
    before = snapshot(root)
    state = "choose" if choose else "updated"
    assert restore(home, new, old, 18 if choose else 0) == [("codex", state), ("dsh", state)]
    assert snapshot(root) == before and all(link.responded() == choose for link in links)
    with _window(new / "lingshu-mcp.exe", home, True) as (url, _, _), trial_screen(url) as page:
        panels = {host: page.locator(f'[data-assistant="{host}"]') for host in files}
        if choose:
            page.on("dialog", lambda dialog: dialog.accept())
        for host, panel in panels.items():
            if choose:
                expect(panel).to_contain_text("接回这个人格")
                panel.get_by_role("button", name="接回这个人格").click()
            expect(panel).to_contain_text("已设置")
            entry = assistant.inspect(host, assistant._read(files[host])).entry
            assert Path(entry["command"]).parent == new
        assert all(not link.responded() for link in links)
        entry = assistant.inspect("dsh", assistant._read(files["dsh"])).entry
        with client(options([args.node, args.dsh, new]), root, entry=entry) as send:
            result = send("memory_status")
            assert result["persona"] == owner and result["mode"] == "ask"
        expect(panels["dsh"]).to_contain_text("已连接", timeout=15000)
        expect(panels["codex"]).to_contain_text("已设置")
        assert launch_codex(home, args.codex) == owner
        expect(panels["codex"]).to_contain_text("已连接", timeout=15000)
        assert all(link.responded() for link in links)
    print("PASS", state, "old responses rejected, fresh DSH then Codex 7 tools, same persona, ask")


def main():
    """功能名：顺序运行 I2.6 至 I2.10 组合。适用条件：离线本地验收。
    子功能：分别覆盖另一份完整和损坏的程序。不适用条件：无需个人目录、账户或登录设置。
    """
    parser = argparse.ArgumentParser()
    for key in ("node", "dsh", "codex", "bundle"):
        parser.add_argument("--" + key, type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="ls-i-repair-") as tmp:
        work = Path(tmp)
        old = work / "start"
        old.mkdir()
        copyfile(args.bundle / "恢复完整程序.cmd", old / "恢复完整程序.cmd")
        preserved(work, args.bundle, old)
        partial(work / 'partial', args.bundle, old)
        for choose in (False, True):
            live(args, work / ("choose" if choose else "damaged"), old, choose)


if __name__ == "__main__":
    main()
