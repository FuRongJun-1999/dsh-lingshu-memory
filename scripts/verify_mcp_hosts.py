"""只对已安装的工程版和临时合成个人库做跨宿主协议验收。"""

import asyncio
from contextlib import AsyncExitStack, redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib
from unittest.mock import patch

if __name__ == "__main__" and not __debug__:
    raise SystemExit("请启用断言")

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lingshu.adapters.journal import FileStore
from lingshu.adapters.proposal_box import ProposalBox
from lingshu.codex_inbox import review
from lingshu.kernel import Scope

EVENT = "周末 读书会"
TITLE = "核对提醒"


def generate(path, *options, denied=False):
    """功能名：以已安装解释器导出配置。
    适用条件：独立合成资料库。
    子功能：检查失败路径无可供粘贴的半份配置。
    不适用条件：不访问真实宿主配置。
    """
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            "-X",
            "utf8",
            "-m",
            "lingshu.codex_mcp",
            "--workspace",
            str(path),
            "--event",
            EVENT,
            "--print-config",
            *options,
        ],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf8",
        timeout=30,
        shell=False,
    )
    if denied:
        assert result.returncode == 2 and result.stdout == ""
    else:
        assert result.returncode == 0, result.stderr
    return result.stdout


async def exchange(services, box):
    """功能名：两个独立进程完成新增、修订和回查。
    适用条件：测试进程只用本机合成库模拟持有人输入。
    子功能：查验权限、提案、拒绝、快照、回执、差异与前身。
    不适用条件：不代替桌面软件或真实人员身份验收。
    """
    async with AsyncExitStack() as stack:
        clients = {}
        for name, tool in (
            ("lingshu_studio", "recall"),
            ("lingshu_proposals", "propose_memory"),
        ):
            spec = services[name]
            assert spec["command"] == sys.executable
            io = await stack.enter_async_context(
                stdio_client(
                    StdioServerParameters(command=spec["command"], args=spec["args"])
                )
            )
            client = await stack.enter_async_context(ClientSession(*io))
            await client.initialize()
            (only,) = (await client.list_tools()).tools
            assert only.name == tool and only.annotations.read_only_hint == (
                tool == "recall"
            )
            clients[tool] = client
            for forbidden in (
                "approve",
                "write",
                "recall" if tool != "recall" else "propose_memory",
            ):
                assert (await client.call_tool(forbidden, {})).is_error

        async def call(data=None, failed=False):
            """功能名：从标准流获取一次工具结果。
            适用条件：按工具选择独立服务。
            子功能：先判错误标志再解码。
            不适用条件：不处理远程连接。
            """
            key = "recall" if data is None else "propose_memory"
            reply = await clients[key].call_tool(
                key, {"queries": [TITLE]} if data is None else data
            )
            assert reply.is_error == failed
            return json.loads(reply.content[0].text)

        before = await call()
        assert before["sources"] == []
        data = dict(
            head=before["head"],
            title=TITLE,
            body="核对原事项。",
            source="合成手册第一条",
            when="同一事项",
            why="避免同名误改",
        )
        for extra in (dict(approve=True), dict(event="外部"), dict(owner="other")):
            await call(dict(data, **extra), failed=True)
        assert not box.pending()
        proposal = await call(data)
        assert proposal["status"] == "pending" and await call(data) == proposal
        assert await call() == before
        with (
            redirect_stdout(StringIO()),
            patch(
                "builtins.input", side_effect=["1", "yes " + proposal["proposal"][:12]]
            ),
        ):
            review(box)
        old = await call()
        (item,) = old["sources"]
        assert (
            item["body"].startswith(data["body"])
            and (await call(data))["status"] == "committed"
        )
        change = dict(data, target=item["id"], body="先按事项编号核对，再检查日期。")
        assert (await call(change, failed=True))["status"] == "stale_snapshot"
        change["head"] = old["head"]
        second = await call(change)
        assert second["status"] == "pending" and await call() == old
        output = StringIO()
        with (
            redirect_stdout(output),
            patch(
                "builtins.input", side_effect=["1", "yes " + second["proposal"][:12]]
            ),
        ):
            review(box)
        assert (
            "-" + data["body"] in output.getvalue()
            and "+" + change["body"] in output.getvalue()
        )
        (new,) = (await call())["sources"]
        assert new["body"].startswith(change["body"]) and new["id"] != item["id"]
        assert new["revision"] > item["revision"]
        assert box.store.read().commits[-1].changes[0].target == item["id"]
        assert box.pending() == {}


def verify(path, fmt):
    """功能名：核对配置边界及工具行为。
    适用条件：三类宿主格式各用独立库。
    子功能：默认只读，明确允许图书馆才可配候选；固定资料拒绝追加。
    不适用条件：不发送数据给模型，不修改现役资料。
    """
    box = ProposalBox(FileStore(path, Scope("local", "owner"), create=True), EVENT)
    opts = ["--format", fmt]
    load = tomllib.loads if fmt == "toml" else json.loads
    key = {"toml": "mcp_servers", "vscode": "servers", "mcpServers": "mcpServers"}[fmt]
    readonly = load(generate(path, *opts))[key]
    assert list(readonly) == ["lingshu_studio"]
    if fmt == "toml":
        assert load(generate(path))[key] == readonly
        for args in (
            [],
            ["--parts", "diary"],
            ["--parts", "library", "--checklist", "a"],
            ["--parts", "library", "--work-pin", "a"],
            ["--parts", "library", "--episode", "a"],
        ):
            generate(path, *args, "--with-proposals", denied=True)
    services = load(generate(path, *opts, "--parts", "library", "--with-proposals"))[
        key
    ]
    assert set(services) == {"lingshu_studio", "lingshu_proposals"}
    for label, spec in services.items():
        args = spec["args"]
        assert args[args.index("--checkpoint") + 1] == box.store.read().head
        assert "--event=" + EVENT in args and str(path) in args
        if fmt == "toml":
            assert spec["enabled_tools"] == (
                ["recall"] if label == "lingshu_studio" else ["propose_memory"]
            )
        else:
            assert set(spec) == (
                {"command", "args", "type"} if fmt == "vscode" else {"command", "args"}
            )
            assert spec.get("type", "stdio") == "stdio"
    assert not box.path.exists()
    asyncio.run(exchange(services, box))
    print(fmt, "PASS")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        for name in ("toml", "mcpServers", "vscode"):
            verify(Path(folder) / ("个人 库 " + name), name)
