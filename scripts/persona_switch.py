"""M6 验证 DSH 和 Codex 真实会话的换接、归属与拒绝路径。"""

from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
import json
import os
import re
import sys

from playwright.sync_api import expect

from lingshu.adapters.instance import open_instance
from lingshu.adapters.personas import Directory
from lingshu.persona import Persona
from scripts.persona_baseline import observe_page
from scripts.persona_directory import add
from scripts.persona_ui import navigate
from scripts.v4_dsh_web import web_page
from scripts.v4_qa import click_assistant
from scripts.v11_client import options
from scripts.v11_dsh import isolated, turn
from scripts.v11_profile import confirmed, start_studio
from scripts.v11_codex import application, current, responder, turn as codex_turn

FIRST = "我是双桨，整理合成图册甲。"
SECOND = "我是双桨，整理合成图册乙。"
CHANGED = "我是双桨，已确认了合成图册新版本。"


def recent(page, answer, count):
    """功能名：从已恢复聊天核对合成应答。适用条件：只有指定数目的临时 DSH 对话。
    子功能：按已显示的消息确认，不依赖标题生成的时机。不适用条件：不读取日常聊天。
    """
    choices = page.get_by_role("treeitem").filter(
        has_not_text=re.compile("默认工作区|^新会话$|^新建会话$")
    )
    expect(choices).to_have_count(count, timeout=12000)
    for i in range(count):
        choice = choices.nth(i)
        choice.click()
        expect(choice).to_have_attribute("aria-selected", "true")
        try:
            expect(page.get_by_text(answer, exact=True).last).to_be_visible(
                timeout=1100
            )
            return
        except AssertionError:
            pass
    raise AssertionError("missing synthetic history")


def switch(pg, ident, host="DSH"):
    """功能名：在工作台单击切换。适用条件：两个人格与已存在的临时连接。
    子功能：模拟持有人点击，核对同名实例编号。不适用条件：不对真实系统助手执行更改。
    """
    navigate(pg, "directory")
    pg.locator(f'[data-member="{ident}"] [data-pm=open]').click()
    row = pg.locator(".pm-table tr[aria-current=true]")
    expect(row).to_have_attribute("data-member", ident)
    row.locator("[data-id=connect]").click()
    pg.once("dialog", lambda d: d.accept())
    pg.get_by_role("button", name=f"切换 {host} 连接", exact=True).click()
    expect(pg.locator(f"[data-assistant={host.lower()}]")).to_have_attribute(
        "data-state", "ready"
    )


def ask(page, host, calls, answer, *, new=False, expect_prompt=None, errors=()):
    """功能名：真实网页交换并检查自动注入。适用条件：人工合成的请求和固定回环应答。
    子功能：指定拒绝的次数，独立核对实际系统区。不适用条件：没有模型行为测评。
    """
    seen = []
    host.observe = lambda d: seen.append(
        [s for s in (FIRST, SECOND, CHANGED) if s in str(d.get("system"))]
    )

    def plan(r):
        """功能名：逐条返回合成请求。适用条件：一次测试对话。
        子功能：核实全部调用后停止。不适用条件：不主动选择工具。
        """
        return calls[len(r)] if len(r) < len(calls) else (None, answer)

    plan.expected_errors = errors
    data = turn(page, host, plan, new=new)
    if errors:
        # 已经交给原聊天的旧版文字可留在其历史中。绝不能将新库的人格和记忆给它。
        assert all(not set(x) - {FIRST} for x in seen) and seen
    elif not new and expect_prompt == CHANGED:
        assert all(SECOND not in x and set(x) & {FIRST, CHANGED} for x in seen) and seen
        print("growth existing window has update", CHANGED in seen[-1])
    else:
        assert seen and all(
            x == ([expect_prompt] if expect_prompt else []) for x in seen
        ), seen
    return data


def verify_codex(tmp, exe, pg, owner, b, chat, ids):
    """功能名：跨助手同人格授权和跨人格旧线程保护。适用条件：独立 Codex 真实应用服务器。
    子功能：读取 DSH 成果，切换后旧线程禁止读新库，恢复后身份不变。不适用条件：不会调用外部服务。
    """
    name = "Codex"
    pg.get_by_role("button", name="连接 Codex", exact=True).click()
    expect(pg.locator("[data-assistant=codex]")).to_have_attribute(
        "data-state", "ready"
    )
    with responder() as host:

        def call(tid, tool, **values):
            """功能名：应用服务器实际调用。适用条件：本测试建立的线程。
            子功能：解析只含合成资料的工具结果。不适用条件：不传模型元数据。
            """
            result = invoke(
                "mcpServer/tool/call",
                threadId=tid,
                server="lingshu",
                tool=tool,
                arguments=values,
            )
            return json.loads(result["content"][0]["text"])

        with application(tmp, exe, host) as (invoke, messages):
            tid = current(tmp, invoke)
            status = codex_turn(invoke, messages, host, tid)
            assert (
                status["persona"] == owner.store.scope.owner
                and status["chat_code"] != chat
                and status["mode"] == "full"
            )
            identified = call(tid, "identity", scene="面向普通用户只读审阅")
            assert identified["work_role"]["role"] == "普通使用者"
            found = call(tid, "recall", query="蓝色蜡笔", cross=True)
            assert {x["id"] for x in found["items"]} == ids
            assert not call(tid, "recall", query="私人标尺", cross=True)["items"]
        switch(pg, b.scope.owner, name)
        with application(tmp, exe, host) as (invoke, messages):
            prior = call(current(tmp, invoke, tid), "memory_status")
            assert prior.get("reason") == "other_persona", prior.get("reason")
            dest = current(tmp, invoke)
            dest_status = call(dest, "memory_status")
            assert dest_status.get("persona") == b.scope.owner, dest_status.get(
                "reason"
            )
            assert (
                dest_status["mode"] == "ask"
                and not call(dest, "recall", query="蓝色蜡笔", cross=True)["items"]
            )
        switch(pg, owner.store.scope.owner, name)
        with application(tmp, exe, host) as (invoke, messages):
            resumed = call(current(tmp, invoke, tid), "memory_status")
            assert resumed["chat_code"] == status["chat_code"]
            assert resumed["work_role"] == identified["work_role"]
            assert {x["id"] for x in call(tid, "recall", query="蓝色蜡笔", cross=True)["items"]} == ids
        print(
            "PASS Codex distinct work identity; cross-work allowed, private excluded; stale thread denied and restored"
        )


def run(opts, exe):
    """功能名：两个人格、两次切换与重开。适用条件：真实 DSH，测试工作台连接。
    子功能：旧会话与未调工具的聊天双向拒绝，切回原人格找回工作和资料，成长不换身份。不适用条件：不占用日常配置。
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
        a = open_instance(home / "Lingshu/default")
        owner = Persona(a)
        confirmed(owner, "edit", prompt=FIRST)
        group = Directory(a, Persona)
        b = add(group, a, name="双桨", prompt=SECOND)
        pg = browser.new_page()
        click_assistant(pg, url, "DSH")
        owner.switch("full", 0)
        with web_page(cli, env, folder, browser) as page:
            first, saved, again, other, private = ask(
                page,
                host,
                [
                    ("identity", {"scene": "编写代码"}),
                    (
                        "remember",
                        dict(title="题甲", content="蓝色蜡笔甲", matter="插图"),
                    ),
                    ("identity", {"scene": "编写代码"}),
                    (
                        "remember",
                        dict(title="题乙", content="蓝色蜡笔乙", matter="图版"),
                    ),
                    (
                        "remember",
                        dict(title="私有", content="私人标尺", area="session"),
                    ),
                ],
                "原聊天已留记号",
                new=True,
                expect_prompt=FIRST,
            )
            assert (
                first["chat_code"] == again["chat_code"]
                and private["status"] == "saved"
            )
            assert all(x["status"] == "saved" for x in (saved, other))
            assert first["work_role"]["role"] == again["work_role"]["role"] == "开发者"
            chat = first["chat_code"]
            observe_page(page, host)
        assert len(owner.dashboard()["conversations"]) == 1
        print(
            "PASS DSH first, two matters one identity and extra conversation with no tools"
        )
        switch(pg, b.scope.owner)
        with web_page(cli, env, folder, browser, restart=True) as page:
            for answer in ("原聊天已留记号", "已收取离线样本"):
                recent(page, answer, 2)
                failed = ask(
                    page,
                    host,
                    [
                        ("recall", dict(query="蓝色蜡笔", cross=True)),
                        ("remember", dict(title="越界", content="拒绝这条")),
                    ],
                    "已拒绝此前对话" + answer,
                    errors=(1, 2),
                )
                assert all(x.get("reason") == "other_persona" for x in failed), [
                    x.get("reason") for x in failed
                ]
            assert not Persona(b).dashboard()["conversations"]
            fresh, empty = ask(
                page,
                host,
                [("memory_status", {}), ("recall", dict(query="蓝色蜡笔", cross=True))],
                "新聊天已核对",
                new=True,
                expect_prompt=SECOND,
            )
            assert (
                fresh["mode"] == "ask"
                and fresh["persona"] == b.scope.owner
                and fresh["chat_code"] != chat
                and not empty["items"]
            )
        print(
            "PASS old chats denied before first read, write, prompt or identity; fresh DSH verified"
        )
        switch(pg, a.scope.owner)
        with web_page(cli, env, folder, browser, restart=True) as page:
            recent(page, "原聊天已留记号", 3)
            result, held = ask(
                page,
                host,
                [("memory_status", {}), ("recall", dict(query="私人标尺"))],
                "同人格恢复",
                expect_prompt=FIRST,
            )
            assert (
                result["chat_code"] == chat and held["items"][0]["id"] == private["id"]
            )
            assert result["work_role"] == first["work_role"]
            confirmed(owner, "edit", prompt=CHANGED)
            changed, notes = ask(
                page,
                host,
                [("identity", {}), ("recall", dict(query="蓝色蜡笔"))],
                "核对成长",
                expect_prompt=CHANGED,
            )
            assert changed["chat_code"] == chat and len(notes["items"]) == 2
            assert changed["work_role"] == first["work_role"]
            assert {x["id"] for x in notes["items"]} == {saved["id"], other["id"]}
            after, = ask(page, host, [("recall", {"kind":"history", "target":saved["id"]})],
                         "核对原作者", expect_prompt=CHANGED)
            assert after["revisions"][0]["author"] == chat
            (fresh,) = ask(
                page,
                host,
                [("memory_status", {})],
                "已加载成长版本",
                new=True,
                expect_prompt=CHANGED,
            )
            assert (
                fresh["persona_version"] == owner.profile_version()
                and fresh["chat_code"] != chat
            )
            recent(page, "原聊天已留记号", 4)
            (older,) = ask(
                page,
                host,
                [("memory_status", {})],
                "旧窗口仍要提醒",
                expect_prompt=CHANGED,
            )
            assert older["chat_code"] == chat and "refresh" in older
        print(
            "PASS original identity, private note, two work results and new prompt survive growth"
        )
        verify_codex(home, exe, pg, owner, b, chat, {saved["id"], other["id"]})


if __name__ == "__main__":
    run(options(sys.argv[1:3] + sys.argv[4:]), Path(sys.argv[3]))
