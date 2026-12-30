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
    def test_tool_guidance(self):
        """功能名：只看公开说明和单次错误就能补齐会话参数。适用条件：隔离实例与标准流 SDK。
        子功能：核对五项工具、缺一项或多项、原会话重试和无副作用。不适用条件：不评价模型理解能力。
        """
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            owner = Persona(open_instance(root, create=True))
            entry = json.loads(configuration(root))["mcpServers"]["lingshu"]
            asyncio.run(self.guidance(entry, owner))

    async def guidance(self, entry, owner):
        """功能名：检查工具清单和拒绝回执。适用条件：测试数据和一次性服务。
        子功能：核对会话与计划说明，验证额外字段及凭据不会被复述。不适用条件：不切换权限或请求批准。
        """
        from mcp.client.session import ClientSession
        from mcp.client.stdio import StdioServerParameters, stdio_client

        async with stdio_client(StdioServerParameters(**entry)) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t for t in (await client.list_tools()).tools}
            self.assertEqual(len(tools), 7)
            first = tools["identity"].description
            self.assertTrue(all(key in first for key in ("task", "conversation", "recall", "remember")))
            identity = await client.call_tool("identity", {"task": "合成校对"})
            original = json.loads(identity.content[0].text)
            token = original["conversation"]
            self.assertTrue(original["new_conversation"])
            self.assertIn("新会话", original["hint"])
            other = json.loads((await client.call_tool("identity", {"task": "校样"})).content[0].text)
            self.assertTrue(other["new_conversation"])
            self.assertIn("沿用", other["hint"])
            self.assertNotIn(original["task"], str(other))
            self.assertNotIn(token, str(other))
            check = await client.call_tool("memory_status", {"conversation": token})
            self.assertFalse(check.is_error)
            current = json.loads(check.content[0].text)
            self.assertEqual(current["task"], original["task"])
            self.assertEqual(current["chat_code"], original["chat_code"])
            self.assertNotIn(token, check.content[0].text)
            self.assertNotIn("receipt", current)
            self.assertIn("工作名", tools["memory_status"].description)
            self.assertIn("plan", tools["remember"].input_schema["properties"]["part"]["enum"])
            self.assertIn("part=plan", tools["remember"].description)
            self.assertIn("计划日历", tools["recall"].description)
            marker = "只在请求中出现的合成字段"
            for name in ("recall", "remember", "update_memory", "forget", "reflect"):
                with self.subTest(tool=name):
                    spec = tools[name]
                    required = spec.input_schema["required"]
                    self.assertEqual(required[0], "conversation")
                    for key in [*required, "identity", "task", "索要"]:
                        self.assertIn(key, spec.description)
                    response = await client.call_tool(name, {})
                    self.assertTrue(response.is_error)
                    err = json.loads(response.content[0].text)
                    self.assertEqual((err["status"], err["reason"]), ("rejected", "arguments"))
                    self.assertEqual(err["missing"][:len(required)], required)
                    for key in [*required, "identity", "task"]:
                        self.assertIn(key, err["hint"])

            for name, args, missing in [
                ("recall", {"query": marker, "limit": 10}, ["conversation"]),
                ("recall", {"conversation": token}, ["query"]),
                ("recall", {"query": marker, marker: token}, ["conversation"]),
                ("remember", {"conversation": token, "title": marker}, ["content"]),
                ("remember", {"part": "plan", "conversation": token}, ["title"]),
                ("remember", {"part": "person", "name": marker}, ["conversation"]),
                ("remember", {"part": "person", "conversation": token}, ["name"]),
                ("update_memory", {"conversation": token, "title": marker}, ["content", "target"]),
                ("forget", {"pending_only": True}, ["conversation", "target"]),
                ("reflect", {"conversation": token, "title": marker, "content": marker}, ["basis", "condition"]),
                ("memory_status", {"receipt": marker}, ["conversation"]),
            ]:
                with self.subTest(tool=name, fields=missing):
                    response = await client.call_tool(name, args)
                    self.assertTrue(response.is_error)
                    body = response.content[0].text
                    self.assertTrue(marker not in body and token not in body)
                    err = json.loads(body)
                    self.assertEqual(err["missing"], missing)
                    self.assertTrue(all(key in err["hint"] for key in missing))
            for call in ({}, {"task": marker, "conversation": token}):
                invalid = await client.call_tool("identity", call)
                self.assertTrue(invalid.is_error)
                self.assertIn("二选一", json.loads(invalid.content[0].text)["hint"])
            wrong = await client.call_tool("remember", {"conversation": token, "part": "contacts", "name": marker})
            self.assertTrue(wrong.is_error)
            self.assertIn("part=person", json.loads(wrong.content[0].text)["hint"])
            extra = await client.call_tool("recall", {"conversation": token, "query": marker, marker: token})
            self.assertTrue(extra.is_error)
            body = extra.content[0].text
            self.assertTrue(marker not in body and token not in body)
            self.assertNotIn("missing", json.loads(body))
            for fields in (dict(title="两\n行"), dict(source_date="2032-06-03"), dict(content="")):
                args = {"conversation": token, "part": "plan", "title": marker, "content": marker, **fields}
                invalid = await client.call_tool("remember", args)
                self.assertTrue(invalid.is_error)
                error = invalid.content[0].text
                self.assertTrue(token not in error and marker not in error)
                self.assertIn("计划", json.loads(error)["hint"])
            self.assertEqual(owner.dashboard()["pending"], [])
            self.assertFalse((await client.call_tool("memory_status", {})).is_error)
            ok = await client.call_tool("recall", {"conversation": token, "query": marker})
            self.assertFalse(ok.is_error)
            self.assertEqual(json.loads(ok.content[0].text)["items"], [])
            one = await client.call_tool("remember", {"conversation": token, "part": "plan", "title": "核对样书"})
            self.assertFalse(one.is_error)
            self.assertEqual(json.loads(one.content[0].text)["status"], "pending")
            self.assertEqual(owner.dashboard()["pending"][0]["data"]["content"], "核对样书")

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
            info = await client.initialize()
            self.assertIn("无法自动核对来源", info.instructions)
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
            auto = await invoke("recall", conversation=b, kind="associate", cue="雨天在哪集合？")
            self.assertIn("大厅", auto["reference"])
            self.assertTrue(auto["items"][0]["reference_only"])
            self.assertNotIn(a, auto["reference"])
            self.assertNotIn(b, auto["reference"])
            self.assertEqual("", (await invoke("recall", conversation=b, kind="associate", cue="书法"))["reference"])
            for args in (dict(kind="associate", cue="雨天", cross=True), dict(kind="associate"),
                         dict(cue="雨天", query="雨天")):
                self.assertTrue((await client.call_tool("recall", dict(conversation=b, **args))).is_error)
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
