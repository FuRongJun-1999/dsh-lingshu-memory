"""DSH 单会话试接。宿主必须隔离每条连接，工具参数没有选库权。"""

import argparse
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from itertools import islice, zip_longest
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


def scope_directory(home, domain, scope):
    """功能名：定位独立发布库。
    适用条件：宿主指定域、发布根目录和一个已授权范围。
    子功能：区分域、范围类型及对象，目录与任何私有会话分开。
    不适用条件：编号不能证明成员资格，也不从域名推断公开权限。
    """
    check(
        isinstance(home, Path)
        and home.is_absolute()
        and key(domain)
        and type(scope) is str,
        "binding",
    )
    kind, _, subject = scope.partition(":")
    check(
        scope == "public" or (kind in ("shared", "project", "self") and key(subject)),
        "binding",
    )
    digest = hashlib.sha256(f"{domain}:{scope}".encode()).hexdigest()
    return home / ("scope-" + digest)


def _matches(view, label, namespace, term, exact):
    """功能名：从一份工作台挑出可交付的原文。
    适用条件：已有当前双时间视图和绑定范围。
    子功能：复用可读集合，发布库引用按范围隔离，私库沿用原有编号。
    不适用条件：不向外提供发布目录、原始内部编号或管理记录。
    """
    allowed = view.readable()
    needle = term if exact else term.casefold()
    for id, row in reversed(view.editions.items()):
        n = row.note
        if id not in allowed or (not exact and needle not in n.body.casefold()):
            continue
        if label == "session":
            if (n.source, n.part, n.kind) != (namespace, "diary", "message"):
                continue
            ref = id
            source = namespace
        else:
            if n.role == "control":
                continue
            source = (
                "src-" + hashlib.sha256(f"{namespace}:{n.source}".encode()).hexdigest()
            )
            # 同名发布库重建后，旧引用不能悄悄指向同号的新正文。
            stamp = f"{source}:{id}:{row.known.isoformat()}:{n.body}"
            ref = "pub-" + hashlib.sha256(stamp.encode()).hexdigest()
        if not exact or ref == term:
            yield {
                "id": ref,
                "content": n.body,
                "origin": n.origin,
                "source": source,
                "scope": label,
                "part": n.part,
                "kind": n.kind,
            }


def _interleave(streams):
    """功能名：轮流选取命中项。适用条件：每路可迭代。子功能：跳过空路。不适用条件：不裁定真假。"""
    for row in zip_longest(*streams):
        yield from (item for item in row if item is not None)


class Channel:
    def __init__(
        self, home, session, *, writable=False, scope_home=None, domain=None, scopes=()
    ):
        """功能名：绑定一份私库和显式授权的发布库。
        适用条件：所有工作台均已初始化，范围由可信宿主选定。
        子功能：限定私库写入，拒绝重复、超额或不完整范围。
        不适用条件：任一库缺失时不回退，不改变其他库的内容。
        """
        check(type(scopes) is tuple and len(scopes) <= 8, "binding")
        check(scopes or (scope_home is None and domain is None), "binding")
        paths = [scope_directory(scope_home, domain, s) for s in scopes]
        check(len(set(paths)) == len(paths), "binding")
        folder = directory(home, session)
        self.engine = session_for("open", folder).engine()
        self.writable = writable
        self.source = "dsh-" + folder.name
        self.publications = tuple(
            (s.partition(":")[0], p.name, session_for("open", p).engine())
            for s, p in zip(scopes, paths)
        )

    def call(self, name, args):
        """功能名：记录工具陈述或查阅当前会话。
        适用条件：私库限本通道日记，发布库限已授权范围。
        子功能：按令牌重放，读取前过滤可用原件，交付前核对版本。
        不适用条件：不证明陈述属实，不发送归档、撤回或未授权记录。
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
        snapshots = [(self.engine, view)]
        groups = {"session": [_matches(view, "session", self.source, term, exact)]}
        for label, namespace, engine in self.publications:
            other = engine.snapshot(view.horizon)
            snapshots.append((engine, other))
            groups.setdefault(label, []).append(
                _matches(other, label, namespace, term, exact)
            )
        ordered = [
            _interleave(groups[label])
            for label in ("session", "shared", "project", "public", "self")
            if label in groups
        ]
        hits = list(islice(_interleave(ordered), 6))
        for engine, snapshot in snapshots:
            engine.validate(snapshot)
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
            "按原文片段查私有日记与授权发布库，最多五条。陈述不代表事实。",
            ["query"],
        ),
        "memory_get": ("按编号核对当前授权可读的记录。", ["id"]),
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
    """功能名：初始化工作台或启动授权通道。
    适用条件：可信宿主提供本地根目录和会话。
    子功能：单独初始化，正常启动只打开已有库。
    不适用条件：不接管旧库，不接受运行中切换会话。
    """
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--home", type=Path, required=True)
    p.add_argument("--session")
    p.add_argument("--domain")
    p.add_argument("--scope-home", type=Path)
    p.add_argument("--read-scope", action="append", default=[])
    group = p.add_mutually_exclusive_group()
    group.add_argument("--init", action="store_true")
    group.add_argument("--init-scope")
    group.add_argument("--write", action="store_true")
    a = p.parse_args()
    if a.init or a.init_scope is not None:
        if (
            a.read_scope
            or a.scope_home is not None
            or (a.init and a.domain is not None)
            or (not a.init and a.session is not None)
        ):
            p.error("初始化只能选择一个目标库")
        folder = (
            directory(a.home, a.session)
            if a.init
            else scope_directory(a.home, a.domain, a.init_scope)
        )
        folder.mkdir(mode=0o700)
        session_for("create", folder)
        print(folder)
        return
    asyncio.run(
        serve(
            Channel(
                a.home,
                a.session,
                writable=a.write,
                scope_home=a.scope_home,
                domain=a.domain,
                scopes=tuple(a.read_scope),
            )
        )
    )


if __name__ == "__main__":
    main()
