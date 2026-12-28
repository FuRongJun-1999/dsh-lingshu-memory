"""真实 Python SDK stdio 子进程；不读取日常宿主配置。"""
import asyncio
import json
from pathlib import Path
import tempfile
import tomllib
from unittest import TestCase, skipUnless
from importlib.util import find_spec

from lingshu.adapters.connection import configuration
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona


@skipUnless(find_spec("mcp"), "requires MCP SDK")
class MCPTests(TestCase):
    def test_wire(self):
        """功能名：验证配置语法等价。适用条件：本机有 MCP SDK。
        子功能：比较三种格式并实连标准流。不适用条件：不写宿主设置。
        """
        with tempfile.TemporaryDirectory(prefix="灵枢 初次使用 ") as tmp:
            root = Path(tmp)
            owner = Persona(open_instance(root, create=True))
            entry = json.loads(configuration(root))["mcpServers"]["lingshu"]
            self.assertEqual(tomllib.loads(configuration(root, "toml"))["mcp_servers"]["lingshu"], entry)
            self.assertEqual(json.loads(configuration(root, "vscode"))["servers"]["lingshu"], entry)
            asyncio.run(self.exercise(entry, owner))

    async def exercise(self, entry, owner):
        """功能名：核对跨进程使用。适用条件：拥有隔离实例和连接参数。
        子功能：发现工具、审批、跨窗及重连。不适用条件：不调用外部模型。
        """
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client
        params = StdioServerParameters(**entry)

        async def invoke(tool, **data):
            """功能名：取得工具结果。适用条件：已完成协议握手。
            子功能：拒绝错误响应后解码首个文本块。不适用条件：不处理预期失败的反例。
            """
            response = await client.call_tool(tool, data)
            self.assertFalse(response.is_error, response.content)
            return json.loads(response.content[0].text)

        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            self.assertEqual({tool.name for tool in (await client.list_tools()).tools},
                             {"identity", "recall", "remember", "memory_status", "update_memory", "forget", "reflect"})
            self.assertEqual((await invoke("memory_status"))["mode"], "ask")
            a = (await invoke("identity", task="合成工作"))["conversation"]
            b = (await invoke("identity", task="合成工作", resume=True))["conversation"]
            draft = await invoke("remember", conversation=a, title="雨天", content="大厅")
            self.assertEqual(draft["status"], "pending")
            self.assertEqual((await invoke("recall", conversation=b, query="雨天"))["items"], [])
            owner.batch(owner.dashboard()["pending"], True)
            self.assertEqual((await invoke("recall", conversation=b, query="雨天"))["items"][0]["content"], "大厅")
            owner.switch("full", 0)
            self.assertEqual((await invoke("memory_status"))["mode"], "full")
            saved = await invoke("remember", conversation=a, title="个人便签", content="回电", area="session")
            self.assertEqual(saved["status"], "saved")
            self.assertEqual((await invoke("recall", conversation=b, query="回电", cross=True))["items"], [])
            other = await invoke("update_memory", conversation=a, target=draft["id"], title="雨天", content="二楼")
            self.assertEqual(other["status"], "saved")
            self.assertEqual((await invoke("reflect", conversation=a, basis=[other["id"]], condition="雨天",
                                           title="核查", content="先查楼层"))["status"], "saved")
            for name, args in [("switch", {}), ("identity", {"conversation": "1"*64}),
                               ("recall", {"query": "大厅"}), ("forget", {"target": saved["id"], "conversation": b})]:
                self.assertTrue((await client.call_tool(name, args)).is_error)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            self.assertEqual((await invoke("identity", conversation=a))["task"], "合成工作")
            self.assertEqual(len((await invoke("recall", conversation=a, query="回电"))["items"]), 1)
            self.assertEqual((await invoke("forget", conversation=a, target=saved["id"]))["status"], "saved")
            owner.switch("ask", 1)
            self.assertEqual((await invoke("forget", conversation=a, target=other["id"]))["status"], "pending")
