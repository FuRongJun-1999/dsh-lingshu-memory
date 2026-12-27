"""用生成的配置调用解压后的 stdio，临时工作台与服务进程共用合成实例。"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from playwright.async_api import async_playwright, expect



async def run(entry, page, env):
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
        other = (await call("identity", task="跨进程"))["conversation"]
        assert not (await call("recall", conversation=other, query="仅本次", cross=True))["items"]
        assert (await call("recall", conversation=other, query="雨天约定"))["items"][0]["id"] == request["id"]
        assert (await call("recall", conversation=handle, query="仅本次"))["items"]
        await page.locator("[data-v4=ask]").click()
        await expect(page.locator("[data-v4=ask]")).to_be_disabled()
        assert (await call("forget", conversation=other, target=request["id"]))["status"] == "pending"


async def main():
    """功能名：验收解压目录。适用条件：本机提供测试浏览器和 SDK。
    子功能：自检、复制配置、联调再关闭工作台。不适用条件：不替代独立新手。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    folder = parser.parse_args().bundle.resolve()
    start = monotonic()
    with TemporaryDirectory(prefix="灵枢 免安装 ") as tmp:
        env = {k: v for k, v in os.environ.items() if k.upper() in
               {"SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "PATHEXT", "COMSPEC"}}
        env.update(PATH=str(Path(os.environ["SYSTEMROOT"]) / "System32"), TEMP=tmp, TMP=tmp,
                   HOME=tmp, USERPROFILE=tmp, LOCALAPPDATA=tmp, APPDATA=tmp)
        def launch(program, *args):
            """功能名：在隔离目录启动试用程序。适用条件：测试已提供包目录。
            子功能：重设应用目录、隐藏窗口并检查退出状态。不适用条件：不执行日常启动操作。
            """
            result = subprocess.run([folder / program, *args], capture_output=True, cwd=tmp,
                                    env=env,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=65)
            assert result.returncode == 0, result.stderr[-500:]
            return result.stdout

        launch("灵枢.exe", "--self-test")
        launch("灵枢.exe", "--v4-self-test")
        root = Path(tmp) / "首个实例"
        config = launch("lingshu-mcp.exe", "--instance", root, "--init", "--print-config", "mcpServers")
        entry = json.loads(config)["mcpServers"]["lingshu"]
        assert Path(entry["command"]) == folder / "lingshu-mcp.exe"
        studio = await asyncio.create_subprocess_exec(
            entry["command"], "--v4-test-studio", stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, cwd=tmp, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            url = (await asyncio.wait_for(studio.stdout.readline(), timeout=30)).decode("ascii").strip()
            assert url.startswith("http://127.0.0.1:")
            async with async_playwright() as playwright:
                browser = await playwright.chromium.launch()
                page = await browser.new_page()
                page.set_default_timeout(5500)
                await page.add_init_script("""Object.defineProperty(navigator, 'clipboard', {
                    value: { writeText: async text => { window.copied = text; } }
                });""")
                await page.goto(url)
                await page.locator("#rail [data-id=connect]").click()
                await page.wait_for_function("document.querySelector('.pr textarea')?.value")
                await page.locator(".pr-card button").click()
                copied = json.loads(await page.evaluate("window.copied"))["mcpServers"]["lingshu"]
                assert copied["command"] == entry["command"] and copied["args"][0] == "--instance"
                assert len(copied["args"]) == 2 and copied["args"][1] != str(root)
                async with stdio_client(StdioServerParameters(**copied, env=env)) as streams, ClientSession(*streams) as client:
                    await client.initialize()
                    assert len((await client.list_tools()).tools) == 7
                await page.locator("#rail [data-id=persona]").click()
                await run(copied, page, env)
                await browser.close()
        finally:
            studio.stdin.close()
            assert await asyncio.wait_for(studio.wait(), timeout=15) == 0
    print("PASS Tk self-test, UTF-8 config, stdio x2, browser approval, switch, reconnect, isolation",
          round(monotonic()-start, 2), "s (automation)")


if __name__ == "__main__":
    asyncio.run(main())
