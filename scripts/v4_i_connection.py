"""I4.4 真实助手回执、重连和离开管理页面。"""
from __future__ import annotations

from contextlib import ExitStack
from pathlib import Path
import os

from playwright.sync_api import expect

from lingshu.adapters import assistant
from lingshu.adapters.instance import open_instance
from lingshu.adapters.persona_status import LinkState
from lingshu.persona import Persona
from scripts.v11_client import client, options
from scripts.v4_i_setup import launch_codex
from scripts.v4_s_views import screen


def connection(args, work):
    """功能名：重连时只认新回执。适用条件：独立主目录和空白合成人格。
    子功能：连接管理页原位等候真实七工具，断开重接验证旧回执无效，离开后观察停止。
    不适用条件：不启用模型、日常助手或外网，不在真实资料中切换连接。
    """
    name = "DSH" if args.dsh else "Codex"
    host = name.lower()
    bundle = args.bundle
    with ExitStack() as stack:
        if args.bundle:
            from shutil import copytree
            from scripts.v11_shell import shell_pair
            from scripts.v4_t import trial_screen

            # 由成品首次启动创建默认实例，正常退出并重开，不用源码预先造好用户目录。
            bundle = copytree(bundle, work / bundle.name)
            launch = stack.enter_context(shell_pair(bundle / "lingshu-mcp.exe", work))
            with launch() as (_, first, _):
                root = first / "AppData/Local/Lingshu/default"
                expected = open_instance(root).scope.owner
            url, home, _ = stack.enter_context(launch())
            assert home == first and open_instance(root).scope.owner == expected
            pg = stack.enter_context(trial_screen(url))
        else:
            root = work / "profile/AppData/Local/Lingshu/default"
            owner = Persona(open_instance(root, create=True))
            expected = owner.store.scope.owner
            pg = stack.enter_context(screen(owner))
            home = Path(os.environ["USERPROFILE"])
            assert home == Path(os.environ["LOCALAPPDATA"]) and home / ".codex" == Path(os.environ["CODEX_HOME"])
        path = home / (".dsh/cordis.patch.yml" if args.dsh else ".codex/config.toml")
        assert not path.exists()
        link = LinkState(root, host, path)
        seen = []

        def trace(req):
            """功能名：按助手统计连接页请求。适用条件：隔离浏览器。子功能：只记动作名。不适用条件：不记录配置内容。"""
            if req.url.endswith("/api") and req.method == "POST":
                data = req.post_data_json
                if data.get("command") == "assistant" and data.get("input", {}).get("host") == host:
                    seen.append(data["input"]["action"])

        pg.on("request", trace)
        pg.locator("#rail [data-id=connect]").click()
        section = pg.locator(f"[data-assistant={host}]")
        note = section.locator("small[role=status]").first
        detach = section.get_by_role("button", name="断开 " + name, exact=True)
        pg.on("dialog", lambda dialog: dialog.accept())
        old = None
        for step in range(2):
            section.get_by_role("button", name="连接 " + name, exact=True).click()
            expect(detach).to_be_enabled()
            expect(note).to_contain_text("已设置")
            assert path.is_file() and not link.responded()
            if step:
                assert old is not None and link.revision() != old
                pg.wait_for_timeout(3100)
                expect(note).not_to_contain_text("已连接")
                pg.locator("#rail [data-id=contacts]").click()
                expect(pg.locator("[data-pc-list]")).to_be_visible()
                count = len(seen)
                pg.wait_for_timeout(3850)
                assert len(seen) == count, seen
                pg.locator("#rail [data-id=connect]").click()
                expect(note).to_contain_text("已设置")
            old = link.revision()
            before = len(seen)
            if args.dsh:
                entry = assistant.inspect(host, path.read_text("utf8")).entry
                cli = [args.node, args.dsh] + ([bundle] if bundle else [])
                with client(options(cli), root, entry=entry) as call:
                    result = call("memory_status")
                    assert result["mode"] == "ask"
                    persona = result["persona"]
            else:
                persona = launch_codex(home, args.codex)
            assert persona == expected
            if bundle:
                from scripts.v4_qa import installed_response
                installed_response(link, bundle / "lingshu-mcp.exe", args.bundle)
            else:
                assert link.responded()
            expect(note).to_contain_text("已连接。已核对七个工具", timeout=11500)
            expect(detach).to_be_enabled()
            assert len(seen) > before and set(seen[before:]) == {"status"}, seen
            detach.click()
            expect(section.get_by_role("button", name="连接 " + name, exact=True)).to_be_enabled()
        print("PASS I4.4", name, "same-page status twice, old receipt rejected, no polling after navigation",
              seen, flush=True)
