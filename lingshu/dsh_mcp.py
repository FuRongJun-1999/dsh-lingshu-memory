"""DSH 单会话试接。宿主必须隔离每条连接，工具参数没有选库权。"""

import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from .desktop import session_for
from .kernel import Change, Horizon, Note, Rejected
from .kernel.model import check, key


def directory(home, session):
    """功能名：定位会话工作台。
    适用条件：宿主提供账户专用绝对目录和不可复用的会话编号。
    子功能：逐字节区分大小写，固定子目录名，不拼接外来路径。
    不适用条件：目录名不能认证调用者，禁止在不同账户间共享根目录。
    """
    check(home.is_absolute() and key(session), "binding")
    return home / hashlib.sha256(session.encode()).hexdigest()


class Channel:
    def __init__(self, home, session, *, writable=False):
        """功能名：绑定私有日记。
        适用条件：宿主已初始化当前会话。
        子功能：打开现有账本，限定来源和写入开关。
        不适用条件：不得从缺失账本回退到默认库。
        """
        self.engine = session_for("open", directory(home, session)).engine()
        self.writable = writable
        self.source = "dsh-" + directory(home, session).name

    def call(self, name, args):
        """功能名：记录工具陈述或查阅当前会话。
        适用条件：只处理当前连接的日记消息。
        子功能：按令牌重放，读取前过滤可用原件，交付前核对版本。
        不适用条件：不证明陈述属实，不发送归档、撤回或其他来源的记录。
        """
        check(type(args) is dict, "arguments")
        now = datetime.now(timezone.utc)
        view = self.engine.snapshot(Horizon(now, now))
        if name == "memory_write":
            check(
                self.writable
                and set(args) == {"token", "content"}
                and key(args["token"]),
                "write",
            )
            token = (
                "dsh-"
                + hashlib.sha256(
                    (self.source + ":" + args["token"]).encode()
                ).hexdigest()
            )
            previous = view.editions.get(token)
            stamp = previous.note.occurred if previous else now
            note = Note(
                token,
                "diary",
                "message",
                "DSH 工具陈述",
                args["content"],
                "DSH 会话",
                stamp,
                self.source,
            )
            receipt = self.engine.submit(
                (Change("add", note=note),), expected=view.head, token=token, known=now
            )
            return {
                "id": token,
                "duplicate": receipt.duplicate,
                "revision": receipt.revision,
            }
        exact = name == "memory_get"
        check(exact or name == "memory_read", "tool")
        check(set(args) == ({"id"} if exact else {"query"}), "arguments")
        term = args["id" if exact else "query"]
        check(
            key(term)
            if exact
            else type(term) is str and term.strip() and len(term) <= 128,
            "term",
        )
        allowed = view.readable()
        hits = []
        for id, row in reversed(view.editions.items()):
            n = row.note
            if id not in allowed or (n.source, n.part, n.kind) != (
                self.source,
                "diary",
                "message",
            ):
                continue
            if id == term if exact else term.casefold() in n.body.casefold():
                hits.append(
                    {
                        "id": id,
                        "content": n.body,
                        "origin": n.origin,
                        "source": n.source,
                    }
                )
                if len(hits) > 5:
                    break
        self.engine.validate(view)
        return {"hits": hits[:5], "truncated": len(hits) > 5}


async def serve(channel):
    """功能名：发布本地会话工具。
    适用条件：已绑定专用标准流及 MCP 2。
    子功能：声明参数和读写能力，统一拒绝无效请求。
    不适用条件：不暴露远程服务、管理操作或身份参数。
    """
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    specs = {
        "memory_read": (
            "按原文片段查本会话工具陈述，最多五条。陈述不代表事实。",
            ["query"],
        ),
        "memory_get": ("按编号核对本会话当前可读的工具陈述。", ["id"]),
    }
    if channel.writable:
        specs["memory_write"] = (
            "仅记录本会话工具陈述。重试须沿用同一令牌和正文。",
            ["token", "content"],
        )
    tools = [
        types.Tool(
            name=name,
            description=desc,
            inputSchema={
                "type": "object",
                "properties": {k: {"type": "string"} for k in fields},
                "required": fields,
                "additionalProperties": False,
            },
            annotations=types.ToolAnnotations(
                readOnlyHint=name != "memory_write",
                destructiveHint=False,
                openWorldHint=False,
            ),
        )
        for name, (desc, fields) in specs.items()
    ]

    async def list_tools(context, params):
        """功能名：枚举工具。适用条件：当前连接。子功能：隐藏禁写入口。不适用条件：不枚举会话。"""
        return types.ListToolsResult(tools=tools)

    async def call_tool(context, params):
        """功能名：交付结果。适用条件：工具调用。子功能：隔离内部错误。不适用条件：不将失败当作空结果。"""
        try:
            payload = channel.call(params.name, params.arguments)
            error = False
        except (Rejected, OSError, ValueError, TypeError):
            payload, error = {"status": "unavailable"}, True
        return types.CallToolResult(
            content=[types.TextContent(text=json.dumps(payload, ensure_ascii=False))],
            isError=error,
        )

    server = Server("lingshu-dsh", on_list_tools=list_tools, on_call_tool=call_tool)
    async with stdio_server() as streams:
        await server.run(*streams, server.create_initialization_options())


def main():
    """功能名：准备或启动私有通道。
    适用条件：可信宿主提供本地根目录和会话。
    子功能：单独初始化，正常启动只打开已有库。
    不适用条件：不接管旧库，不接受运行中切换会话。
    """
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--session", required=True)
    group = p.add_mutually_exclusive_group()
    group.add_argument("--init", action="store_true")
    group.add_argument("--write", action="store_true")
    a = p.parse_args()
    if a.init:
        folder = directory(a.home, a.session)
        folder.mkdir(mode=0o700)
        session_for("create", folder)
        print(folder)
        return
    asyncio.run(serve(Channel(a.home, a.session, writable=a.write)))


if __name__ == "__main__":
    main()
