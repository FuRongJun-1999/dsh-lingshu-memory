"""M4。工作台处置合成灵魂冲突，真实 DSH、Codex 分开检查，禁止模型和日常目录。"""

from contextlib import ExitStack, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import json
import os
import sys

from playwright.sync_api import expect

from lingshu.adapters import assistant
from lingshu.adapters.instance import open_instance, catalog
from lingshu.adapters.persona_access import entries
from lingshu.persona import Persona
from scripts.persona_baseline import WORDS, LEGACY, observe_page
from scripts.persona_sources import legacy
from scripts.persona_ui import navigate
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import click_assistant
from scripts.v11_client import client, options
from scripts.v11_codex import application, current, responder
from scripts.v11_dsh import isolated, turn
from scripts.v11_profile import confirmed, start_studio


@contextmanager
def fixture(opts, plugin, body=LEGACY):
    """功能名：同一临时工作台上的两款助手。适用条件：已安装的审定测试插件与空白目录。
    子功能：只写合成内容，接入后出现旧文件并记录页面错误。不适用条件：不接触日常助手。
    """
    with (
        isolated(opts.node, opts.client) as (folder, host, env, browser, cli),
        ExitStack() as stack,
    ):
        url, home = start_studio(stack, folder, opts.bundle)
        if opts.bundle:
            env.update(DSH_HOME=str(home / ".dsh"), CODEX_HOME=str(home / ".codex"))
            stack.enter_context(
                patch.dict(os.environ, {k: env[k] for k in ("DSH_HOME", "CODEX_HOME")})
            )
        assert (
            Path(env["DSH_HOME"]).parent == home
            and Path(env["CODEX_HOME"]) == home / ".codex"
        )
        root = home / "Lingshu/default"
        owner = Persona(open_instance(root))
        confirmed(owner, "edit", prompt=WORDS)
        pg = browser.new_page(viewport=dict(width=1190, height=810))
        errors = []
        pg.on("pageerror", lambda e: errors.append(str(e)))
        click_assistant(pg, url, "DSH")
        (link,) = entries(root, "dsh")
        entry = assistant.inspect("dsh", assistant._read(link.path)).entry
        file, config = legacy(
            Path(env["DSH_HOME"]), plugin.resolve().as_uri(), nested=False
        )
        file.write_text(body, encoding="utf8")
        before = (file.read_bytes(), config.read_bytes())
        expect(pg.locator("[data-choice=review]")).to_be_visible(timeout=9500)
        yield SimpleNamespace(**locals())
        assert before[0] == file.read_bytes()
        if before[1] != config.read_bytes():
            from lingshu.adapters.assistant_document import _yaml

            raw = config.read_text(encoding="utf8")
            # DSH 自己记录首次欢迎页的版本并将 JSON 重新排版为 YAML。
            head, *extra = _yaml(raw)[0]
            assert [head] == json.loads(before[1])
            assert all(
                r.get("id") == "ui-settings-general"
                and r.get("name") == "@deepseek-ai/dsh-client-ui-settings-general"
                and set(r.get("config", {})) == {"welcomeNoticeVersion"}
                for r in extra
            )
            print(
                "PASS original plugin row unchanged, only DSH welcome-page state added"
            )
        assert not errors, errors[:2]


def check_codex(ctx, exe):
    """功能名：另一真实助手在冲突期间调用。适用条件：完全隔离的 Codex 应用服务。
    子功能：核对同一实例和版本、工具和身份。不适用条件：没有真实模型推理。
    """
    ctx.pg.get_by_role("button", name="连接 Codex", exact=True).click()
    expect(ctx.pg.locator("[data-assistant=codex]")).to_have_attribute(
        "data-state", "ready"
    )
    with responder() as host, application(ctx.home, exe, host) as (invoke, _):
        tid = current(ctx.home, invoke)
        result = invoke(
            "mcpServer/tool/call",
            threadId=tid,
            server="lingshu",
            tool="memory_status",
            arguments={},
        )
        data = json.loads(result["content"][0]["text"])
        assert data["persona_version"] == ctx.owner.profile_version()
        assert data["persona"] == ctx.owner.store.scope.owner and data["mode"] == "ask"
    print("PASS Codex independent status and version during DSH conflict")


def compare(pg):
    """功能名：进入双栏核对。适用条件：一个明确的合成冲突。
    子功能：查看双方全文、固定约束与四个选择。不适用条件：不自动授权。
    """
    pg.locator("[data-choice=review]").click()
    modal = pg.get_by_role("dialog", name="选择助手人格")
    expect(modal).to_contain_text(WORDS)
    expect(modal).to_contain_text(LEGACY)
    for tag in ("old", "use", "both", "defer"):
        expect(modal.locator(f"[data-pick={tag}]")).to_be_visible()
    return modal


def test(opts, plugin, exe):
    """功能名：复测冲突、撤销与暂停。适用条件：独立的实际 DSH 和真实应用服务。
    子功能：七工具、暂停、重开、过时确认、单来源交付、复发。不适用条件：不把固定回答认作模型行为。
    """
    with fixture(opts, plugin) as ctx:
        pg, link = ctx.pg, ctx.link
        managed = link.path.read_bytes()
        modal = compare(pg)
        if os.getenv("PERSONA_UI_OUTPUT"):
            pg.screenshot(
                path=str(Path(os.environ["PERSONA_UI_OUTPUT"]) / "conflict.png")
            )
        modal.locator("[data-pick=defer]").click()
        expect(modal).to_have_count(0)
        with client(opts, ctx.root, entry=ctx.entry) as call:
            for name in (
                "identity",
                "memory_status",
                "recall",
                "remember",
                "update_memory",
                "reflect",
                "forget",
            ):
                failure = call(name)
                assert failure.get("reason") == "persona_conflict", (
                    name,
                    failure.get("reason"),
                )
        with catalog(ctx.owner.store) as db:
            assert db.execute("SELECT COUNT(*) FROM conversations").fetchone()[0] == 0
        pg.reload()
        expect(pg.locator("[data-held=true]")).to_be_visible()
        assert link.read()["hold"]
        print("PASS paused all seven, no new identity; defer persists through reload")
        check_codex(ctx, exe)
        with web_page(ctx.cli, ctx.env, ctx.folder, ctx.browser) as page:
            assert observe_page(page, ctx.host) == (0, 1, 0)
        navigate(pg, "connect")
        modal = compare(pg)
        modal.locator("[data-pick=use]").click()
        ctx.file.write_text(LEGACY + "\n改版。", encoding="utf8")
        modal.locator("[data-pick=confirm]").click()
        expect(modal.locator("[role=status]")).to_contain_text("重新核对")
        assert link.summary()["conflict"]
        modal.locator("[data-pick=close]").click()
        ctx.file.write_bytes(ctx.before[0])
        navigate(pg, "directory")
        modal = compare(pg)
        modal.locator("[data-pick=use]").click()
        modal.locator("[data-pick=confirm]").click()
        expect(pg.locator(".pm-notice")).to_contain_text("等待新聊天")
        assert link.summary()["waiting"]
        with web_page(ctx.cli, ctx.env, ctx.folder, ctx.browser, restart=True) as page:
            assert observe_page(page, ctx.host) == (1, 0, 1)
            (status,) = turn(
                page,
                ctx.host,
                lambda r: ("memory_status", {}) if not r else (None, "合成启动成功"),
            )
            assert (
                status["persona"] == ctx.owner.store.scope.owner
                and status["persona_version"] == ctx.owner.profile_version()
            )
            expect(pg.locator(".pm-notice")).to_contain_text(
                "已应用你的选择", timeout=9000
            )
            assert link.summary(ctx.owner.profile_version())["delivered"]
            ctx.file.write_text(LEGACY + "\n新内容。", encoding="utf8")
            assert observe_page(page, ctx.host)[0] == 0
            assert link.summary()["conflict"]
            ctx.file.write_bytes(ctx.before[0])
            assert link.summary()["conflict"]
        assert managed == link.path.read_bytes()
        print(
            "PASS stale preview rejected, only approved system prompt after restart, version checked; changed source re-blocked"
        )


if __name__ == "__main__":
    test(options(sys.argv[1:3] + sys.argv[5:]), Path(sys.argv[3]), Path(sys.argv[4]))
