"""J6 独立工作台校验及宿主两层配置的实测。没有推理。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import expect
from lingshu.adapters import assistant, dsh_home
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_status import LinkState
from lingshu.adapters.release import VERSION
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder
from scripts.v4_qa import sandbox
from scripts.v4_s_views import screen


LOADER = """
const [where,home,patchPath,id,pkg]=process.argv.slice(1)
const boot=require(where);
const base={insert:[{id,name:pkg,disabled:true}]}
const rows=boot.readProfilePatches('dsh',{home,patchPath,overlayPaths:[],telemetryDisabledEnv:'1'},
    {layers:[{patches:[base]}]})
const chosen=boot.composeEntries([rows]).find(v=>v.id===id)
console.log(JSON.stringify({on:chosen.disabled===false}))
"""


def order(c):
    """功能名：两层开关的宿主对照。适用条件：已安装的离线 DSH。
    子功能：由真实加载包合成每一种组合。不适用条件：不根据文件名推测实际顺序。
    """
    assert c.send("memory_status")["mode"] == "full"
    if not c.opts.dsh:
        return
    with TemporaryDirectory() as work:
        home = Path(work)
        profile = home / "profiles/web"
        profile.mkdir(parents=True)
        manifest = dict(private=True, name="dsh-profile-web", dsh=dict(profile=dict(bundles=[dsh_home.PLUGIN])),
                        dependencies={dsh_home.PLUGIN: VERSION})
        (profile / "package.json").write_bytes(json.dumps(manifest).encode())
        for flags in range(4):
            for place, bit in ((profile, 1), (home, 2)):
                row = dict(id=dsh_home.ENTRY, disabled=bool(flags & bit))
                (place / "cordis.patch.yml").write_bytes(json.dumps([row]).encode())
            params = [c.opts.node, "-e", LOADER, c.opts.dsh / "node_modules/@deepseek-ai/dsh-app-boot",
                      home, profile / "cordis.patch.yml", dsh_home.ENTRY, dsh_home.PLUGIN]
            output = subprocess.check_output(params, cwd=home, env=sandbox(home), timeout=12)
            assert json.loads(output)["on"] == dsh_home.enabled(profile, assistant._read) == (flags < 2)
    print("four real DSH combinations including contradictory layers")


def discovery(c):
    """功能名：空白接入和本次发现。适用条件：隔离的两个工作台与客户端。
    子功能：不用提示词，核实助手名称、人格、工具及旧回执。不适用条件：不宣称持续在线，不启动模型。
    """
    before = c.send("memory_status")
    host, name = ("dsh", "DSH") if c.opts.dsh else ("codex", "Codex")
    with TemporaryDirectory() as work:
        root = Path(work) / "new"
        owner = Persona(open_instance(root, create=True))
        with screen(owner) as page:
            home = Path(os.environ["USERPROFILE"])
            path = assistant._location(host, root)
            assert path.is_relative_to(home) and not path.exists()
            page.locator("#rail [data-id=connect]").click()
            panel = page.locator(f"[data-assistant={host}]")
            panel.get_by_role("button", name="连接 " + name, exact=True).click()
            note = panel.locator("small[role=status]").first
            expect(note).to_contain_text("已设置")
            link = LinkState(root, host, path)
            assert not link.status()
            if host == "dsh":
                with client(options([c.opts.node, c.opts.dsh]), root, entry=assistant.inspect(host, assistant._read(path)).entry):
                    assert link.status(owner.profile_version()) == "listed", link.status()
            else:
                with responder() as stub, application(home, c.opts.codex, stub) as (invoke, _):
                    current(home, invoke)
                    assert link.status(owner.profile_version()) == "listed" and not stub.turn
            expect(note).to_contain_text("尚未查询记忆状态", timeout=11000)
            assert not link.responded() and not link.read().get("called")
            assert not owner.dashboard()["records"] and not owner.dashboard()["pending"]
            old = path.read_bytes()
            link.note(assistant=None)
            check = page.locator("[data-check-links]")
            check.click()
            expect(note).to_contain_text("还未核实")
            link.note(assistant=host)
            assert link.status("other") == "restart"
            path.write_bytes(old + b"\n")
            assert not link.status()
            check.click()
            expect(note).not_to_contain_text("已连接")
            assert path.read_bytes() == old + b"\n"
    assert c.send("memory_status")["persona"] == before["persona"]


CASES = (order, discovery)
