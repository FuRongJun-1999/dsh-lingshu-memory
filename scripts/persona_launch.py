"""用真实 DSH 与本机工作台验证按键开启独立新聊天。固定合成回环，禁止模型或真实账号。"""

from contextlib import ExitStack
import json
import os
from pathlib import Path
from shutil import copyfile
from queue import Queue
import re
import sys
from unittest.mock import patch

from playwright.sync_api import expect

from lingshu.adapters import persona_launch
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_choices import private_path
from lingshu.adapters.personas import Directory
from lingshu.persona import Persona
from scripts.persona_directory import add
from scripts.persona_switch import FIRST, SECOND, ask
from scripts.persona_ui import navigate
from scripts.v11_client import options
from scripts.v11_profile import start_studio, confirmed
from scripts.v11_dsh import isolated


def discover(folder, root, cli, exe):
    """功能名：验证不依赖当前终端的入口发现。适用条件：Windows 本机程序和全新安装目录。
    子功能：复制已指定的程序与必要清单到隔离目录，测试无入口、可识别入口和错误版本。
    不适用条件：只读版本和路径，不执行复制件、不接触日常助手的配置。
    """
    program = folder / "applications"
    local = folder / "local"
    home = folder / "fresh"
    node = program / "nodejs/node.exe"
    node.parent.mkdir(parents=True)
    copyfile(cli[0], node)
    release = json.loads((cli[1].parents[1] / "package.json").read_bytes())
    target = home / ("dsh-" + release["version"]) / "node_modules/@deepseek-ai/dsh"
    manifest = target / "package.json"
    runner = target / "lib/bin.js"
    runner.parent.mkdir(parents=True)
    copyfile(cli[1], runner)
    spec = dict(ProgramFiles=str(program), LOCALAPPDATA=str(local), DSH_HOME=str(home),
                APPDATA=str(folder / "roaming"))
    with patch.dict(os.environ, spec):
        assert persona_launch.runtime("dsh", root) is None
        manifest.write_text(json.dumps(dict(release, version="0.0.0")), "utf8")
        assert persona_launch.runtime("dsh", root) is None
        copyfile(cli[1].parents[1] / "package.json", manifest)
        assert persona_launch.runtime("dsh", root) == (node, runner)
        assert persona_launch.runtime("codex", root) is None
        if exe:
            codex = local / "OpenAI/Codex/bin/9c1a8c5d/codex.exe"
            codex.parent.mkdir(parents=True)
            copyfile(exe, codex)
            assert persona_launch.runtime("codex", root) == (codex,)
    print("PASS isolated runtime lookup, absent host, wrong DSH version, accepted real installs")


def main(opts, exe=None):
    """功能名：从工作台按钮真正新开 DSH。适用条件：临时目录里可使用本机已装的 DSH。
    子功能：将浏览器交接定向到隔离浏览器，检查空白页、真实七工具和断开。不适用条件：不运行外部浏览器或用户服务。
    """
    assert not opts.bundle
    with (
        isolated(opts.node, opts.client) as (folder, host, env, browser, cli),
        ExitStack() as stack,
    ):
        url, home = start_studio(stack, folder, None)
        a = open_instance(home / "Lingshu/default")
        if os.name == "nt":
            discover(folder, a.path.parent, cli, exe)
        confirmed(Persona(a), "edit", prompt=FIRST)
        group = Directory(a, Persona)
        b = add(group, a, "双桨", SECOND)
        base = persona_launch.environment
        handoff = Queue()
        children = []

        def guarded(program, location):
            """功能名：仅为当前测试 DSH 启用回环应答。适用条件：临时工作区和指定的本机程序。
            子功能：复查隔离环境，不传真实认证参数。不适用条件：不改变产品入口。
            """
            child, work = base(program, location)
            assert child["DSH_HOME"] == str(location) and str(location).startswith(
                str(folder)
            )
            assert child["CUDA_VISIBLE_DEVICES"] == "-1"
            assert not any(
                k in child
                for k in ("DEEPSEEK_API_KEY", "OPENAI_API_KEY", "NODE_OPTIONS")
            )
            child.update(
                {
                    k: env[k]
                    for k in (
                        "NODE_OPTIONS",
                        "DEEPSEEK_BASE_URL",
                        "DEEPSEEK_API_KEY",
                        "TEMP",
                        "TMP",
                    )
                }
            )
            return child, work

        def intercept(url):
            """功能名：接收浏览器交接。适用条件：只允许临时回环网页。
            子功能：在隔离浏览器继续测试。不适用条件：不显示或写入连接地址。
            """
            assert re.match(r"^http://127\.0\.0\.1:\d+/", url)
            handoff.put(url)
            return True

        job = persona_launch.job_for

        def record(child):
            """功能名：跟踪当前启动的独立网页。适用条件：本次临时工作台。
            子功能：断开后复查本次进程退出。不适用条件：不读其他进程。
            """
            children.append(child)
            return job(child)

        stack.enter_context(
            patch.object(persona_launch, "runtime", return_value=tuple(cli))
        )
        stack.enter_context(patch.object(persona_launch, "environment", guarded))
        stack.enter_context(
            patch.object(persona_launch.webbrowser, "open_new_tab", intercept)
        )
        stack.enter_context(patch.object(persona_launch, "job_for", record))
        pg = browser.new_page()
        pg.goto(url)
        navigate(pg, "directory")
        pg.set_default_timeout(18000)
        marker = pg.locator(".pm-table tr[aria-current=true]")
        for position, store in enumerate((b, a)):
            pg.locator(f'tr[data-member="{store.scope.owner}"] [data-pm=chat]').click()
            pg.locator("[data-pm=launch][data-host=dsh]").click()
            expect(marker).to_have_attribute(
                "data-member", store.scope.owner, timeout=30000
            )
            target = handoff.get(timeout=3)
            page = browser.new_page(locale="zh-CN")
            origin = target.split("/", 3)[2]
            page.route(
                "**/*",
                lambda route: (
                    route.continue_()
                    if route.request.url.startswith("http://" + origin + "/")
                    else route.abort()
                ),
            )
            page.goto(target, wait_until="domcontentloaded")
            page.get_by_role("button", name="继续", exact=True).click()
            expect(page.get_by_role("treeitem", name="默认工作区")).to_be_visible(
                timeout=16000
            )
            draft = page.get_by_role("textbox", name=re.compile("^描述你"))
            expect(draft).to_be_editable(timeout=13000)
            assert not draft.inner_text().strip()
            (status,) = ask(
                page,
                host,
                [("memory_status", {})],
                "新入口已核对",
                new=True,
                expect_prompt=(SECOND, FIRST)[position],
            )
            assert status["persona"] == store.scope.owner and status["mode"] == "ask"
            assert private_path(store.path.parent, "dsh").is_file()
            assert not (Path(env["DSH_HOME"]) / "cordis.patch.yml").exists()
            page.close()
            pg.once("dialog", lambda d: d.accept())
            pg.locator("[data-choice=detach]").click()
            expect(pg.locator("[data-choice=detach]")).to_have_count(0, timeout=8000)
            assert (
                children[-1].poll() is not None
                and not private_path(store.path.parent, "dsh").exists()
            )
            print(
                "PASS private DSH",
                position + 1,
                "empty editor, isolated prompt and seven tools, disconnect and exit",
            )

        with patch.object(persona_launch, "runtime", return_value=None):
            pg.locator("tr[aria-current=true] [data-pm=chat]").click()
            pg.locator("[data-pm=launch][data-host=codex]").click()
            expect(pg.locator("[data-pm-note]")).to_contain_text("未能自动打开")
            assert not private_path(a.path.parent, "codex").exists()
        print("PASS missing host remains unconfigured, clear fallback")
        if exe:
            from scripts import v11_codex

            with (
                patch.object(persona_launch, "runtime", return_value=(exe,)),
                patch.object(persona_launch, "environment", base),
                patch.object(persona_launch, "interactive") as terminal,
            ):
                pg.locator("[data-pm=launch][data-host=codex]").click()
                expect(pg.locator("[data-choice=detach]")).to_be_visible()
                terminal.assert_called_once()
                program, work, private = terminal.call_args.args
                assert program == (exe,) and private["CODEX_HOME"] != env["CODEX_HOME"]
                assert not (Path(env["CODEX_HOME"]) / "config.toml").exists()
                from scripts.v4_association import CUE, TITLE, check

                pg.once("dialog", lambda d: d.accept())
                pg.get_by_role("button", name="允许独立 Codex 自动联想", exact=True).click()
                expect(pg.get_by_role("button", name="停止独立 Codex 自动联想", exact=True)).to_be_visible()
                fixture = Persona(a)
                ident = fixture.agent("identity", {"task": "测试读书会"})["conversation"]
                sample = "雨天独立入口测试，签到桌在小楼中厅"
                fixture.agent("remember", dict(conversation=ident, title=TITLE, content=sample, area="common"))
                fixture.batch(fixture.dashboard()["pending"], True)
                offline = v11_codex.offline(work)
                offline.update(
                    {
                        k: private[k]
                        for k in (
                            "CODEX_HOME",
                            "DSH_HOME",
                            "HOME",
                            "USERPROFILE",
                            "APPDATA",
                            "LOCALAPPDATA",
                        )
                    }
                )
                with (
                    patch.object(v11_codex, "offline", return_value=offline),
                    v11_codex.responder() as server,
                ):
                    with v11_codex.application(work, exe, server) as (invoke, msg):
                        tid = v11_codex.current(work, invoke)
                        rows = []
                        server.observe = rows.append
                        status = v11_codex.turn(invoke, msg, server, tid, text=CUE)
                        check(rows, sample, CUE, True, "independent Codex")
                        assert (
                            status["persona"] == a.scope.owner
                            and FIRST in server.context
                        )
                        assert SECOND not in server.context and status["mode"] == "ask"
                pg.get_by_role("button", name="停止独立 Codex 自动联想", exact=True).click()
                expect(pg.get_by_role("button", name="允许独立 Codex 自动联想", exact=True)).to_be_visible()
                assert not (Path(env["CODEX_HOME"]) / "config.toml").exists()
                pg.once("dialog", lambda d: d.accept())
                pg.locator("[data-choice=detach]").click()
                expect(pg.locator("[data-choice=detach]")).to_have_count(0)
                print(
                    "PASS isolated Codex handoff to real app-server, distinct home, seven tools and exact prompt"
                )


if __name__ == "__main__":
    main(options(sys.argv[1:3]), Path(sys.argv[3]) if len(sys.argv) > 3 else None)
