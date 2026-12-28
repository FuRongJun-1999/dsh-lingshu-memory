"""用生成的配置调用解压后的 stdio，临时工作台与服务进程共用合成实例。"""
import argparse
import asyncio
import json
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from playwright.async_api import async_playwright, expect

if __package__:
    from .v4_qa import CPU_BROWSER, qa_command, sandbox
    from .v4_windows import version_id
else:
    from v4_qa import CPU_BROWSER, qa_command, sandbox
    from v4_windows import version_id

async def run(entry, second, page, env):
    """功能名：验证打包服务。适用条件：已启动同版合成工作台。
    子功能：实连两次并从浏览器批准、切换和交叉查询。不适用条件：不操作日常应用。
    """
    params = StdioServerParameters(**entry, env=env)
    names = {"identity", "recall", "remember", "memory_status", "update_memory", "forget", "reflect"}

    async def call(name, **data):
        """功能名：检查传输成功。适用条件：标准流已握手。
        子功能：分发工具调用并解析工具文本。不适用条件：不吞掉服务错误。
        """
        result = await client.call_tool(name, data)
        assert not result.is_error, result.content
        return json.loads(result.content[0].text)

    async def reject(name, why, **data):
        """功能名：核验明确拒绝。适用条件：隔离的标准客户端。
        子功能：核对错误标志、业务原因和暂停时的恢复提示。不适用条件：不把断开当作拒绝。
        """
        result = await client.call_tool(name, data)
        assert result.is_error
        expected = dict(status="rejected", reason=why)
        if why == "paused":
            expected["hint"] = "灵枢记忆已暂停。请告知用户，恢复前不要重试读写。"
        assert json.loads(result.content[0].text) == expected

    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        assert {tool.name for tool in (await client.list_tools()).tools} == names
        assert (await call("memory_status"))["mode"] == "ask"
        handle = (await call("identity", task="跨进程"))["conversation"]
        request = await call("remember", conversation=handle, title="雨天约定", content="大厅等候")
        assert request["status"] == "pending"
        assert not (await call("recall", conversation=handle, query="雨天约定"))["items"]
        await page.locator("#rail [data-id=inbox]").click()
        await page.locator("[data-v4=accept]").click()
        await expect(page.locator(".pr-card")).to_have_count(0)
        assert (await call("recall", conversation=handle, query="雨天约定"))["items"][0]["content"] == "大厅等候"
        await page.locator("#rail [data-id=persona]").click()
        await page.locator("[data-v4=full]").click()
        await expect(page.locator("[data-v4=full]")).to_be_disabled()
        assert (await call("memory_status"))["mode"] == "full"
        assert (await call("remember", conversation=handle, title="私有", content="仅本次", area="session"))["status"] == "saved"
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        other = (await call("identity", task="跨进程", resume=True))["conversation"]
        assert not (await call("recall", conversation=other, query="仅本次", cross=True))["items"]
        assert (await call("recall", conversation=other, query="雨天约定"))["items"][0]["id"] == request["id"]
        assert (await call("recall", conversation=handle, query="仅本次"))["items"]
        another = (await call("identity", task="外场"))["conversation"]
        assert not (await call("recall", conversation=another, query="雨天约定"))["items"]
        shared = await call("recall", conversation=another, query="雨天约定", cross=True)
        assert shared["items"][0]["task"] == "跨进程"
        assert not (await call("recall", conversation=another, query="仅本次", cross=True))["items"]
        await page.locator("[data-v4=ask]").click()
        await expect(page.locator("[data-v4=ask]")).to_be_disabled()
        assert (await call("forget", conversation=other, target=request["id"]))["status"] == "pending"
        first_id = (await call("memory_status"))["persona"]
        await page.locator("#rail [data-desk=more]").click()
        await page.locator("#desk-more [data-id=plugin]").click()
        pause = page.locator("[data-action=pause]")
        await pause.click()
        await expect(pause).to_contain_text("恢复记忆")
        assert await call("memory_status") == dict(mode="ask", persona=first_id, paused=True)
        await reject("identity", "paused", task="新工作")
        await reject("recall", "paused", conversation=handle, query="雨天约定")
        await reject("remember", "paused", conversation=handle, title="暂停", content="禁止写入")
        await pause.click()
        await expect(pause).to_contain_text("暂停记忆")
        assert await call("memory_status") == dict(mode="ask", persona=first_id, paused=False)
        diary = page.locator("[data-enable=diary]")
        for enabled in (False, True):
            previous = await diary.element_handle()
            await diary.click()
            await previous.wait_for_element_state("hidden")
            assert await diary.is_checked() == enabled
            rows = (await call("recall", conversation=handle, query="雨天约定"))["items"]
            if enabled:
                assert rows[0]["id"] == request["id"]
            else:
                assert not rows
                await reject("remember", "disabled", conversation=handle, title="停用", content="禁止写入")
        print("PASS cross-work, ask restored, pause/resume, disable/restore on live stdio")
    independent = StdioServerParameters(**second, env=env)
    async with stdio_client(independent) as streams, ClientSession(*streams) as client:
        await client.initialize()
        assert (await call("memory_status"))["persona"] != first_id
        stale = await client.call_tool("identity", dict(conversation=handle))
        assert stale.is_error and json.loads(stale.content[0].text)["status"] == "rejected"
        independent_id = (await call("identity", task="跨进程"))["conversation"]
        assert not (await call("recall", conversation=independent_id, query="雨天约定", cross=True))["items"]
        print("PASS separate persona, foreign handle refused")


async def main():
    """功能名：验收解压目录。适用条件：本机提供测试浏览器和 SDK。
    子功能：验证默认位置受阻时自检失败，再验证正常自检、服务握手和工作台联调。不适用条件：不替代独立新手。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    folder = parser.parse_args().bundle.resolve()
    start = monotonic()
    with TemporaryDirectory(prefix="灵枢 免安装 ") as tmp:
        env = sandbox(tmp)
        def launch(program, *args):
            """功能名：在隔离目录启动试用程序。适用条件：测试已提供包目录。
            子功能：重设应用目录、隐藏窗口并检查退出状态。不适用条件：不执行日常启动操作。
            """
            result = subprocess.run([folder / program, *args], capture_output=True, cwd=tmp,
                                    env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=65)
            assert result.returncode == 0, result.stderr[-500:]
            return result.stdout

        blocked = Path(tmp) / "不可用的应用目录"
        blocked.write_bytes(b"fixture")
        first = qa_command(folder / "灵枢.exe", "first")
        denied = subprocess.run(first, capture_output=True,
                                cwd=tmp, env=dict(env, LOCALAPPDATA=str(blocked)),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=30)
        assert denied.returncode == 10 and blocked.read_bytes() == b"fixture", denied.returncode
        assert not (Path(tmp) / "Lingshu").exists()
        print("PASS blocked application folder stops the independent QA check without fallback")
        launch("灵枢.exe", "--self-test")
        subprocess.run(first, cwd=tmp, env=env, check=True, timeout=65,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        print("PASS independent QA driver, first use, reopen and backup")
        root = Path(tmp) / "首个实例"
        config = launch("lingshu-mcp.exe", "--instance", root, "--init", "--print-config", "mcpServers")
        entry = json.loads(config)["mcpServers"]["lingshu"]
        assert Path(entry["command"]) == folder / "lingshu-mcp.exe"
        studio = await asyncio.create_subprocess_exec(
            *qa_command(Path(entry["command"]), "studio"), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, cwd=tmp, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            url = (await asyncio.wait_for(studio.stdout.readline(), timeout=30)).decode("ascii").strip()
            assert url.startswith("http://127.0.0.1:")
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch(args=CPU_BROWSER)
                page = await browser.new_page()
                page.set_default_timeout(5500)
                await page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
                    value: { writeText: async text => { window.copied = text; } }
                });""")
                await page.goto(url)
                await page.locator("#rail [data-id=connect]").click()
                await page.locator(".pr-advanced summary").click()
                await expect(page.locator(".pr-advanced textarea")).to_have_value(re.compile(r'"mcpServers"'))
                await page.locator(".pr-card button").click()
                copied = json.loads(await page.evaluate("window.copied"))["mcpServers"]["lingshu"]
                assert copied["command"] == entry["command"] and copied["args"][0] == "--instance"
                assert len(copied["args"]) == 2 and copied["args"][1] != str(root)
                async with stdio_client(StdioServerParameters(**copied, env=env)) as streams, ClientSession(*streams) as client:
                    accepted = await client.initialize()
                    assert accepted.server_info.version == version_id() and accepted.server_info.name == "lingshu"
                    print("PASS stdio server", accepted.server_info.name, accepted.server_info.version)
                    assert len((await client.list_tools()).tools) == 7
                await page.locator("#rail [data-id=persona]").click()
                await run(copied, entry, page, env)
                await browser.close()
        finally:
            studio.stdin.close()
            assert await asyncio.wait_for(studio.wait(), timeout=15) == 0
    print("PASS Tk self-test, UTF-8 config, stdio x2, browser approval, switch, reconnect, isolation",
          round(monotonic()-start, 2), "s (automation)")


if __name__ == "__main__":
    asyncio.run(main())
