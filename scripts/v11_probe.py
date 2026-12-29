"""只用于临时宿主的上下文回显夹具。无文件输入、无实际记忆读写、无交付入口。"""

import asyncio
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__" and not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lingshu.adapters.host_chat import session
from lingshu.persona_mcp import TOOLS

MARKER = "灵枢测试人格·海棠校样员-公元三千年"


async def serve():
    """功能名：观测七工具调用路径。适用条件：临时配置、合成会话、无模型。
    子功能：发布确定的测试人格，验证真实来源，回显比对用摘要和进程编号。不适用条件：无用户审批、未读写真实库。
    """
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    async def listing(context, params):
        """功能名：测试发现。适用条件：仅本夹具的标准流。
        子功能：提供同名工具用于链路测试。不适用条件：不能用其结果代替正式读写验收。
        """
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=name,
                    description="合成会话验证 " + name,
                    inputSchema={
                        "type": "object",
                        "properties": {},
                        "additionalProperties": False,
                    },
                    annotations=types.ToolAnnotations(
                        readOnlyHint=True, destructiveHint=False, openWorldHint=False
                    ),
                )
                for name in TOOLS
            ]
        )

    async def call(context, params):
        """功能名：测量宿主实交元数据。适用条件：临时服务端正常收到一次空参调用。
        子功能：只返回会话摘要、字段名和进程编号。不适用条件：不打印宿主配置或元数据内容。
        """
        meta = params.meta or {}
        if not isinstance(meta, dict):
            meta = meta.model_dump(by_alias=True, mode="json", exclude_none=True)
        source = session(meta)
        assert not params.arguments
        proof = (
            sha256((source.key + source.anchor).encode()).hexdigest()
            if source
            else None
        )
        result = dict(
            keys=sorted(meta),
            proof=proof,
            host=source.host if source else None,
            proc=os.getpid(),
        )
        return types.CallToolResult(
            content=[types.TextContent(text=json.dumps(result))], isError=False
        )

    server = Server(
        "lingshu",
        version="1.1.0",
        instructions=MARKER,
        on_list_tools=listing,
        on_call_tool=call,
    )
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit(1)
    asyncio.run(serve())
