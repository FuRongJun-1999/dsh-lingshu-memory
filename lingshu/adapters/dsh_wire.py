"""DSH 标准流传输。宿主只注入本连接的工具能力与调用函数。"""

import json
from collections.abc import Callable

Invoke = Callable[[str, dict], dict]


def _properties(name: str, fields: list[str], *, records=False) -> dict:
    """功能名：声明各记忆工具的输入字段。
    适用条件：通道已选定工具名称与必填的文本字段。
    子功能：为复核补充原话与近期轮次，为写入补充可选用途、别名和功能名。
    不适用条件：不让模型指定记录身份，字段声明不能代替运行时校验。
    """
    schema = {k: {"type": "string"} for k in fields}
    if records:
        if name == "memory_get":
            schema["version"] = {"type": "string"}
        if name in ("memory_read", "memory_recall"):
            schema.update(
                since={"type": "string", "format": "date"},
                through={"type": "string", "format": "date"},
                date_by={"type": "string", "enum": ["known", "occurred"]},
                observation_position={"type": "string", "maxLength": 128},
                observation_tool={"type": "string", "maxLength": 128},
                applicable_on={"type": "string", "format": "date"},
                purpose={"type": "string", "maxLength": 64},
            )
        if name in ("memory_write", "memory_edit"):
            kind = ["string", "null"] if name == "memory_edit" else "string"
            schema.update(
                purpose={"type": kind, "maxLength": 64},
                occurred_on={"type": kind, "format": "date"},
            )
        if name in ("memory_write", "memory_read", "memory_recall"):
            schema["part"] = {
                "type": "string",
                "enum": ["library", "diary", "contacts"],
            }
        return schema
    if name == "cg":
        schema.update(
            op={"type": "string", "enum": ["read"]},
            query={"type": "string"},
            node_id={"type": "string"},
        )
    if name == "memory_review":
        schema.update(
            originals={"type": "array", "maxItems": 512, "items": {"type": "string"}},
            recent={"type": "integer", "minimum": 0, "maximum": 8},
            mode={"enum": ["associate", "lookup"], "type": "string"},
        )
    if name == "memory_write":
        schema["recall"] = {
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "function_name": {"type": "string", "maxLength": 64},
                "purposes": {
                    "type": "array",
                    "maxItems": 16,
                    "items": {"type": "string", "maxLength": 48},
                },
                "aliases": {
                    "type": "array",
                    "maxItems": 16,
                    "items": {"type": "string", "minLength": 2, "maxLength": 48},
                },
            },
        }
    return schema


def specifications(
    *,
    indexed: bool,
    writable: bool,
    managed: bool,
    review: bool,
    legacy: bool = False,
    records: bool = False,
) -> dict[str, tuple[str, list[str]]]:
    """功能名：列出本连接可用的工具及必填参数。
    适用条件：启动器根据通道绑定给出明确的布尔值。
    子功能：受管记录按独立写权增加工具，旧受管通道保持只读，显式查证与主动调阅分开。
    不适用条件：不给工具提供审阅升格入口，不从工具参数推断权限。
    """
    if not all(
        type(flag) is bool
        for flag in (indexed, writable, managed, review, legacy, records)
    ):
        raise ValueError("capabilities")
    if records:
        if not managed or legacy or indexed or review:
            raise ValueError("capabilities")
        specs = {
            "memory_read": (
                "按原文查证，未验证只作线索。用途精确匹配。日期含首尾，known 为本版记入日（UTC），occurred 为明确发生日。",
                ["query"],
            ),
            "memory_get": ("按号读原文，可给出版本。旧版只供回看。", ["id"]),
            "memory_next": ("用本连接的短期游标续读。", ["cursor"]),
            "memory_history": ("按号查看受管版本和审阅依据。", ["id"]),
            "memory_recall": (
                "主动调阅，只选当前已核准的记录。用途精确匹配，日期默认按本版记入日（UTC）。不得据此自动执行。",
                ["query"],
            ),
        }
        if writable:
            specs.update(
                memory_write=(
                    "新建未验证记录。原样重试使用同一令牌。",
                    ["token", "part", "title", "content"],
                ),
                memory_edit=(
                    "按读到的确切版本订正，结果回到未验证。",
                    ["token", "id", "expected", "title", "content"],
                ),
                memory_withdraw=(
                    "按指定版本撤回本条和历史的读取资格。",
                    ["token", "id", "expected"],
                ),
            )
        return specs
    if (
        (managed and writable)
        or (review and not managed)
        or (legacy and (not managed or review))
    ):
        raise ValueError("capabilities")
    specs = {
        "memory_read": (
            "按原文、功能名、用途、记录角色和别名找候选。以原文核对。"
            if indexed
            else "按原文片段查私有日记与授权发布库，最多五条。陈述不代表事实。",
            ["query"],
        ),
        "memory_get": ("按编号核对当前授权可读的记录。", ["id"]),
    }
    if managed:
        if review:
            specs["memory_review"] = (
                "仅宿主核对本事项的授权原件，不自动采信。",
                ["matter", "query"],
            )
        specs["memory_next"] = ("按当前授权续读下一页。", ["cursor"])
        specs["memory_history"] = (
            "查当时和现在均可读的相同记录。",
            ["query", "valid_at", "known_by"],
        )
    if writable:
        specs["memory_write"] = (
            "仅记录本会话陈述。可附 recall 编目，重试须沿用同一令牌、正文与编目。",
            ["token", "content"],
        )
    if legacy:
        specs.update(
            cg=(
                "迁移查证。仅 op=read，query 与 node_id 二选一。按灵枢 1.0 回执读取。",
                ["op"],
            ),
            mdcg_search=("查指定批次的转述，只接受 query，返回 1.0 回执。", ["query"]),
            mdcg_recall=("查转述候选，只接受 query，不沿用旧预算和排序。", ["query"]),
            mdcg_get=("按旧号核对本批转述，返回 1.0 引用。", ["node_id"]),
        )
    return specs


def respond(
    invoke: Invoke, names: frozenset[str], name: str, arguments: dict | None
) -> tuple[str, bool]:
    """功能名：按本连接的工具表转交一次调用并生成文本回执。
    适用条件：宿主已经绑定回调和本连接公布的工具名。
    子功能：只转发已公布的工具，确认返回对象能编码为不含非有限数的 UTF-8 JSON。
    不适用条件：不接管业务校验，拒绝或读写出错时只报不可用，不把错误当成空命中。
    """
    if type(name) is str and name in names and type(arguments) is dict:
        try:
            result = invoke(name, arguments)
            if type(result) is not dict:
                raise TypeError("result")
            body = json.dumps(result, ensure_ascii=False, allow_nan=False)
            body.encode("utf-8")  # 在传输前拒绝无法发送的孤立代理码。
            return body, False
        except (OSError, ValueError, TypeError, RuntimeError):
            pass
    return '{"status": "unavailable"}', True


async def serve(
    invoke: Invoke,
    *,
    indexed: bool,
    writable: bool,
    managed: bool,
    review: bool,
    legacy: bool = False,
    records: bool = False,
) -> None:
    """功能名：在本地标准流上发布一组固定的 DSH 工具。
    适用条件：宿主已绑定专用调用函数及通道能力，已安装 MCP 2。
    子功能：从同一份声明生成工具列表和派发范围，服务本次连接直至流关闭。
    不适用条件：不打开记忆库，不识别调用人，不在连接中途增补工具。
    """
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    specs = specifications(
        indexed=indexed,
        writable=writable,
        managed=managed,
        review=review,
        legacy=legacy,
        records=records,
    )
    names = frozenset(specs)
    tools = [
        types.Tool(
            name=name,
            description=desc,
            inputSchema={
                "type": "object",
                "properties": _properties(name, fields, records=records),
                "required": fields,
                **(
                    {"oneOf": [{"required": ["query"]}, {"required": ["node_id"]}]}
                    if name == "cg"
                    else {}
                ),
                "additionalProperties": False,
            },
            annotations=types.ToolAnnotations(
                readOnlyHint=name
                not in ("memory_write", "memory_edit", "memory_withdraw"),
                destructiveHint=name in ("memory_edit", "memory_withdraw"),
                openWorldHint=False,
            ),
        )
        for name, (desc, fields) in specs.items()
    ]

    async def list_tools(context, params):
        """功能名：列出本连接公布的记忆工具。
        适用条件：宿主已按通道类型、复核范围和写入开关组装工具表。
        子功能：按初始化时的名称、描述与输入约束返回可见工具。
        不适用条件：不列出会话或授权库，不保证具体调用仍有资格。
        """
        return types.ListToolsResult(tools=tools)

    async def call_tool(context, params):
        """功能名：把通道处理结果交给本地调用方。
        适用条件：标准流收到工具名和参数，宿主已绑定本连接。
        子功能：将正常结果编码为中文可读的文本，把预期拒绝、读写和参数错误标记为不可用。
        不适用条件：不把失败包装成空命中，不向调用者转交上述异常详情。
        """
        text, error = respond(invoke, names, params.name, params.arguments)
        return types.CallToolResult(
            content=[types.TextContent(text=text)], isError=error
        )

    server = Server("lingshu-dsh", on_list_tools=list_tools, on_call_tool=call_tool)
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())
