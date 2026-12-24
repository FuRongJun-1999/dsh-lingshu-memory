"""只公开候选提交。没有审批、列表、编辑账本或执行链接的工具。"""


async def serve(submit, limits):
    """功能名：向本机 MCP 宿主提供单个提案工具。
    适用条件：本机显式启用独立标准输入输出服务。
    子功能：公开字段限制和写入边界，未知工具不调用宿主。
    不适用条件：不复用只读工具的批准策略，不传递审批能力。
    """
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    descriptions = {
        "head": "本轮 recall 返回的完整 head",
        "title": "便于重新查找的短标题",
        "body": "将来可独立复用的一条具体经验，单行",
        "source": "可独立核对的出处，例如公开文档链接及章节",
        "when": "适用范围、版本、例外或失效条件",
        "why": "值得保留或修订的原因，仅供持有人审阅",
        "target": "仅修订时提供，来自 recall 的当前原件完整 id",
    }
    name = "propose_memory"
    tool = types.Tool(
        name=name,
        description=(
            "只在本项目允许时，先 recall 查重，再提一条有出处、可跨会话复用的经验。"
            "修订本工具已保存的经验需提供 target 和替换后的完整内容。不可复制聊天或凭据。"
            "pending 仅表示候选已在本机明文暂存，提醒持有人核对，不能声称已入库。"
        ),
        inputSchema={
            "type": "object",
            "required": list(limits),
            "additionalProperties": False,
            "properties": {
                k: {
                    "type": "string",
                    "description": v,
                    "minLength": 1,
                    "maxLength": limits.get(k, 96),
                }
                for k, v in descriptions.items()
            },
        },
        annotations=types.ToolAnnotations(
            readOnlyHint=False,
            destructiveHint=False,
            idempotentHint=True,
            openWorldHint=False,
        ),
    )

    async def list_tools(context, params):
        """功能名：列出工具。适用条件：本机会话。
        子功能：只列出提案。不适用条件：不列审批入口。
        """
        return types.ListToolsResult(tools=[tool])

    async def call_tool(context, params):
        """功能名：分发提案。适用条件：收到标准工具调用。
        子功能：核对工具名并交回状态。不适用条件：不接收审批指令。
        """
        payload, failed = (
            submit(params.arguments)
            if params.name == name
            else ('{"status":"invalid_request"}', True)
        )
        return types.CallToolResult(
            content=[types.TextContent(text=payload)], isError=failed
        )

    server = Server(
        "lingshu-proposals",
        version="1",
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())
