"""安装包的真实 stdio 验收。所有输入均由进程在空临时目录中创建。"""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

if __name__ == "__main__" and not __debug__:
    raise SystemExit("验收需要启用断言")

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client

from lingshu.adapters.journal import FileStore
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.kernel import Horizon, Scope
from lingshu.plugins.contact_records import Person, annotate
from lingshu.studio.managed import ManagedStudio
from lingshu.studio.session import Session


async def exchange(args, name, invalidate, *, managed=False):
    """功能名：启动独立的六问工具并复核返回。
    适用条件：已安装本版 wheel 及可选 MCP 依赖。
    子功能：协议握手、唯一工具、拒绝换人及写入，原进程重查失效来源。
    不适用条件：不加载真实配置或发起模型调用。
    """
    config = StdioServerParameters(
        command=sys.executable,
        args=["-I", "-B", "-X", "utf8", "-m", "lingshu.self_mcp", *args],
    )
    async with stdio_client(config) as streams, ClientSession(*streams) as client:
        await client.initialize()
        (tool,) = (await client.list_tools()).tools
        assert tool.name == "read_self" and tool.annotations.read_only_hint
        assert tool.input_schema == dict(
            type="object", properties={}, additionalProperties=False
        )
        for action, request in (
            ("read_self", {"subject": "other"}),
            ("read_self", {"when": "private"}),
            ("self_confirm", {}),
            ("recall", {}),
            ("memory_write", {}),
        ):
            assert (await client.call_tool(action, request)).is_error
        reply = await client.call_tool("read_self", {})
        assert not reply.is_error
        output = json.loads(reply.content[0].text)
        assert not output["action_authorized"] and "editor" not in output
        first, *rest = output["questions"]
        assert first["entries"][0]["title"] == name
        assert len(rest) == 5 and all(q["status"] == "unknown" for q in rest)
        assert "未确认材料" not in reply.content[0].text
        invalidate()
        again = await client.call_tool("read_self", {})
        assert (
            name not in again.content[0].text
            and "未确认材料" not in again.content[0].text
        )
        if managed:
            assert (
                not again.is_error
                and json.loads(again.content[0].text)["questions"][0]["status"]
                == "unknown"
            )
        else:
            assert again.is_error and json.loads(again.content[0].text) == {
                "status": "unavailable"
            }


def select(call, token, query):
    """功能名：模拟本机用户通过两步操作选择一个人物。
    适用条件：合成工作台有唯一满足查询的候选。
    子功能：使用工作台给出的选择凭据，重新提交同一版。
    不适用条件：程序不能替真实持有人决定。
    """
    head = call("self_view")["editor"]["head"]
    (item,) = call("self_candidates", head=head, facet="identity", query=query)[
        "options"
    ]
    call(
        "self_confirm",
        head=head,
        token=token,
        confirmed=True,
        pin=dict(facet="identity", slot=0, when="", selection=item["selection"]),
    )
    return item["selection"]["id"]


async def personal(folder):
    """功能名：验证个人六问的固定人物绑定。
    适用条件：仅两名合成人物和一个测试事项。
    子功能：在连接存续期间切换人物，旧绑定必须停止交付。
    不适用条件：不读取个人历史。
    """
    s = Session(FileStore(folder, Scope("local", "owner"), create=True))
    now = s.now()
    engine = s.engine()
    view = engine.snapshot(Horizon(now, now))
    notes = tuple(
        annotate(view, key, Person(name, "测试", ()))
        for key, name in (("a", "合成甲"), ("b", "未确认材料"))
    )
    engine.submit(notes, token="people", known=now, expected=view.head)

    def call(action, **params):
        """功能名：走个人工作台接口。
        适用条件：范围和配置已绑定。
        子功能：固定事项。
        不适用条件：不调用 MCP 进行编辑。
        """
        return s.request(dict(op=action, event="书目", params=params, config=s.config))

    person = select(call, "first", "合成甲")
    await exchange(
        ["personal", "--workspace", str(folder), "--event", "书目", "--person", person],
        "合成甲",
        lambda: select(call, "change", "未确认材料"),
    )


async def managed(folder):
    """功能名：验证跨会话确认与即时撤回。
    适用条件：空白合成账户，持有人和模型是不同操作人。
    子功能：终端负责签发，工作台确认，宿主取回，撤回后用原连接复查。
    不适用条件：不将持有人密钥传入只读进程。
    """
    folder.mkdir(mode=0o700)
    path = folder.parent / "test.key"
    auth = LocalAuthority(folder, "test", "lin", path, mode="new")
    rows = [
        dict(
            session=sid,
            operator=op,
            subject="atlas",
            subject_kind="ai",
            operator_kind=kind,
            maintain=False,
            grants={"self:atlas": rights, "session:" + sid: []},
        )
        for sid, op, kind, rights in (
            ("desk", "lin", "human", ["write", "review"]),
            ("host", "atlas", "ai", []),
        )
    ]
    auth.confirm(auth.preview(None, dict(rows=rows, retire=[]))[0], None)
    store = Records(folder, "test", "atlas", "desk")
    ui = ManagedStudio(store, holder_key_file=path)
    scope = "self:atlas"
    row = store.submit(
        "add",
        token="add",
        scope=scope,
        title="合成乙",
        part="contacts",
        purpose="自我说明",
        content="校对助手",
    )
    current = store.submit(
        "verify",
        token="checked",
        scope=scope,
        id=row["id"],
        expected=row["version"],
        basis="合成复核",
        evidence="登记单",
    )

    def call(action, **params):
        """功能名：走本机受管窗口。
        适用条件：合成账户。
        子功能：通过 JSON 请求选择已核准版本。
        不适用条件：不直接写入六问表。
        """
        error, raw = ui.request_json(
            json.dumps(dict(op="managed", action=action, params=params)).encode()
        )
        assert not error
        return json.loads(raw)

    select(call, "holder", "合成乙")
    await exchange(
        [
            "managed",
            "--home",
            str(folder),
            "--account",
            "test",
            "--subject",
            "atlas",
            "--session",
            "host",
        ],
        "合成乙",
        lambda: store.submit(
            "withdraw",
            token="end",
            scope=scope,
            id=row["id"],
            expected=current["version"],
        ),
        managed=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        asyncio.run(personal(root / "personal"))
        asyncio.run(managed(root / "managed"))
    print("SELF VIEW MCP PASS · personal, managed")
