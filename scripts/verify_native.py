"""只用合成目录，在原版和独立 Rust 可执行文件间验证资料格式。"""
from datetime import datetime, date, timedelta
import argparse
from http.client import HTTPConnection
import re
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check_activity(executable, original):
    """功能名：双向核对分离的搜索记录。适用条件：一次性合成库。
    子功能：旧实现启用、原生服务写入，旧实现读回并清除。不适用条件：不访问已运行的本机服务。
    """
    from lingshu.studio.session import Session

    old = Session(original)
    state = old.request({"op": "state"})
    head = state["head"]
    toggle = old.request(dict(op="heat", head=head, config=old.config,
                              input=dict(action="enable", epoch=state["heat"]["epoch"])))
    server = subprocess.Popen([str(executable), "studio", "--workspace", str(original.path.parent)],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding="utf8")
    try:
        origin = server.stdout.readline().strip().rstrip("/")
        assert re.fullmatch(r"http://127[.]0[.]0[.]1:\d+", origin)
        connection = HTTPConnection(origin.split("//")[1], timeout=10)
        connection.request("GET", "/")
        page = connection.getresponse().read().decode("utf8")
        key = re.search(r'name="lingshu-session" content="([^"]+)"', page).group(1)

        def request(**kw):
            """功能名：验证本轮服务。适用条件：临时端口与页面令牌。
            子功能：校验状态和编码。不适用条件：不能重用其它会话。
            """
            connection.request("POST", "/api", json.dumps(kw).encode(), {
                "Origin": origin, "X-Lingshu": key, "Content-Type": "application/json"})
            response = connection.getresponse()
            data = json.loads(response.read())
            assert response.status == 200, data
            return data

        fresh = request(op="state")
        assert fresh["heat"] == toggle and toggle["persistent"]
        demand = dict(phrase="合成查询", mode="related", order="all", filters={},
                      limit=5, bytes=4096)
        request(op="heat", head=head, config=fresh["config"],
                input=dict(action="search", token="test-search", epoch=toggle["epoch"],
                           warm=True, query=demand))
        report = old.request(dict(op="heat", head=head, config=old.config, input=dict(action="inspect")))
        assert report["recent"][0]["query"]["phrase"] == demand["phrase"]
        old.request(dict(op="heat", head=head, config=old.config,
                         input=dict(action="clear", epoch=toggle["epoch"])))
        assert not request(op="state")["heat"]["enabled"]
        assert original.read().head == head
        connection.close()
    finally:
        server.terminate()
        server.wait(timeout=10)
        server.stdout.close()


def check_inbox(executable, original):
    """功能名：核对原候选编号与原生标准流。适用条件：隔离的临时库。
    子功能：两端交换新增、订正、回执及项目查询。不适用条件：不访问已安装的客户端。
    """
    import tomllib
    from lingshu.adapters.journal import FileStore
    from lingshu.adapters.proposal_box import ProposalBox
    from lingshu.adapters.recall_heat import HeatHistory

    event = "原生验收"
    box = ProposalBox(original, event)
    head = original.read().head
    scope = original.scope
    options = ["--workspace", str(original.path.parent), "--owner", scope.owner,
               "--project", scope.project, "--event", event, "--checkpoint", head]
    config = subprocess.run([str(executable), "codex-mcp", *options, "--print-config"],
                            check=True, capture_output=True, encoding="utf8", timeout=10)
    binding = tomllib.loads(config.stdout)["mcp_servers"]["lingshu_studio"]
    assert Path(binding["command"]).samefile(executable) and binding["enabled_tools"] == ["recall"]

    def call(name, data, extra=()):
        """功能名：启动隔离的协议服务。适用条件：测试工具与已核对的参数。
        子功能：在管道内发送一次请求。不适用条件：不改动终端设置。
        """
        args = [*binding["args"], *extra] if name == "recall" else ["codex-inbox", "serve", *options]
        lines = [
            dict(id=1, method="initialize", params=dict(protocolVersion="2025-11-25",
                 capabilities={}, clientInfo=dict(name="probe", version="1"))),
            dict(method="notifications/initialized"),
            dict(id=2, method="tools/list"),
            dict(id=3, method="tools/call", params=dict(name=name, arguments=data)),
        ]
        raw = "".join(json.dumps(dict(row, jsonrpc="2.0")) + "\n" for row in lines)
        result = subprocess.run([str(executable), *args], input=raw, check=True,
                                capture_output=True, encoding="utf8", timeout=10)
        init, tools, reply = map(json.loads, result.stdout.splitlines())
        assert init["id"] == 1
        assert [tool["name"] for tool in tools["result"]["tools"]] == [name]
        if name == "recall":
            tool = tools["result"]["tools"][0]
            assert tool["annotations"]["readOnlyHint"] == ("--heat-dir" not in extra)
        assert not reply["result"]["isError"], reply
        return json.loads(reply["result"]["content"][0]["text"])

    data = dict(head=head, title="检验单", body="先读清单", source="合成手册",
                when="演习", why="核对范围")
    pending = call("propose_memory", data)
    assert box.pending() == {pending["proposal"]: data}
    assert box.propose(data) == pending
    assert not call("recall", dict(queries=[data["title"]]))["sources"]
    receipt = box.decide(pending["proposal"], True)
    assert call("propose_memory", data)["status"] == "committed"
    source, = call("recall", dict(queries=[data["title"]]))["sources"]
    # 原生写入、参考端重读并合并上一时间桶，再用全新标准流连接检查标题热度。
    with TemporaryDirectory(prefix="合成调阅-") as folder:
        directory = Path(folder).resolve()
        extra = ["--value-route", "--show-titles", "--heat-dir", str(directory)]
        record = call("recall", dict(queries=[data["title"]]), extra)
        assert record["routing"][0]["heat"] == 0
        bound = FileStore(original.path.parent, scope, checkpoint=head)
        log = bound.read()
        history = HeatHistory(directory, bound, event, ("diary", "library", "contacts"), True)
        path, = directory.glob("*.json")
        assert path == history.path
        raw = path.read_text(encoding="utf8")
        assert all(word not in raw for word in (event, data["title"], data["body"], source["id"]))
        at = datetime.fromisoformat(json.loads(raw)["marks"][0][1])
        key = history.token(source["id"])
        assert history.sync(log, at) == [(key, at)]
        earlier = at - timedelta(minutes=15)
        assert history.sync(log, earlier, [source["id"]]) == [(key, earlier), (key, at)]
        merged = path.read_bytes()
        reopened = call("recall", dict(queries=[]), extra)
        assert reopened["title_hints"] == [data["title"]]
        assert 0 < reopened["routing"][0]["heat"] < 1
        assert path.read_bytes() == merged and original.read().head == log.head
    changed = dict(data, head=receipt["head"], target=source["id"], body="先核对封面")
    assert box.propose(changed) == call("propose_memory", changed)


def check_help(executable):
    """功能名：核对一级和嵌套命令。适用条件：仓库中的原版解析器和编译的本机命令。
    子功能：逐个检查帮助选项及标准流。不适用条件：不把原版解析器引入安装包。
    """
    from lingshu.__main__ import parser as command_parser

    def visit(command, path):
        """功能名：检查一层帮助。适用条件：已知命令路径。
        子功能：枚举当前选项后检查嵌套层。不适用条件：不执行操作本身。
        """
        if path:
            output = subprocess.run([str(executable), *path, "--help"], check=True,
                                    capture_output=True, encoding="utf8", timeout=10)
            assert not output.stderr and " ".join(["lingshu", *path]) in output.stdout
            expected = {flag for action in command._actions for flag in action.option_strings
                        if flag.startswith("--") and flag != "--help"}
            actual = set(re.findall(r"--[a-z][a-z-]*", output.stdout)) - {"--help"}
            assert actual == expected, (path, actual ^ expected)
        for action in command._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, child in action.choices.items():
                    visit(child, [*path, name])

    visit(command_parser(), [])


def check_native(executable):
    """功能名：双向交叉验收本机资料。
    适用条件：已编译的 Rust 命令和受信任的原版检出。
    子功能：验证双方建库、追加、历史链、旧版升级及损坏拒绝。
    不适用条件：不进入个人目录或宿主配置。
    """
    from lingshu.adapters.journal import FileStore, LOCAL_SCOPE
    from lingshu.demo import examples
    from lingshu.kernel import Change, Note
    from lingshu.kernel.ledger import Ledger

    check_help(executable)

    def invoke(*args, body=None, valid=True):
        """功能名：执行一次原生命令。适用条件：本次临时资料库。
        子功能：核对退出码、数据格式和错误边界。不适用条件：不使用命令解释器。
        """
        result = subprocess.run(
            [str(executable), *map(str, args)], input=json.dumps(body, ensure_ascii=False),
            capture_output=True, encoding="utf8", timeout=60, shell=False,
        )
        assert (result.returncode == 0) == valid, (args[0], result.stderr[:100])
        return json.loads(result.stdout if valid else result.stderr)

    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        a, b, c = (root / name for name in ("原版", "原生", "内联"))
        old = FileStore(a, LOCAL_SCOPE, create=True)
        for index, (when, batch) in enumerate(examples(date(2025, 1, 7))):
            old.write(batch, expected=old.read().head, token=f"demo-{index}", known=when)
        current = old.read()
        first = invoke("status", "--workspace", a)
        assert first["head"] == current.head and first["revision"] == 6
        note = dict(id="rt", part="diary", kind="event", event="验证", title="两次复验",
                    body="合成内容\r\n下一行", occurred="2025-02-01T12:00:00+08:00", source="test")
        out = invoke("submit", "--workspace", a, "--expected", current.head, "--token", "cross",
                     body=[{"op": "add", "note": note, "utterance": "原话"}])
        assert old.read().head == out["digest"]
        assert old.read().commits[-1].changes[0].note.body == note["body"]
        initial = invoke("init", "--workspace", b)
        assert initial["head"] == Ledger(LOCAL_SCOPE).head
        back = FileStore(b, LOCAL_SCOPE)
        now = datetime.fromisoformat(note["occurred"])
        bnote = Note(**dict(note, occurred=now))
        commit = back.write((Change("add", note=bnote),), expected=initial["head"],
                            known=now, token="reverse")
        assert invoke("lookup", "--workspace", b, "--token", "reverse")["head"] == commit.digest
        check_activity(executable, back)
        check_inbox(executable, back)
        c.mkdir(mode=0o700)
        (c / "journal.json").write_bytes(current.dump().encode("utf8"))
        assert invoke("status", "--workspace", c)["storage"] == "inline_readonly"
        plan = invoke("originals", "personal", "plan", "--home", c)
        invoke("originals", "personal", "apply", "--home", c, "--expect", "x", valid=False)
        assert (c / "journal.json").read_bytes() == current.dump().encode("utf8")
        invoke("originals", "personal", "apply", "--home", c, "--expect", plan["ticket"])
        assert FileStore(c, LOCAL_SCOPE).read().dump() == current.dump()
        md = next((c / "originals").rglob("*.md"))
        blob = md.read_bytes()
        md.write_bytes(blob[:-1] + bytes([blob[-1] ^ 1]))
        invoke("status", "--workspace", c, valid=False)
    print("原版与 Rust 双向读写、候选箱、标准流、搜索隔离、内联升级、错误票据和等长原件篡改测试均已通过。")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser()
    parser.add_argument("executable", type=Path)
    check_native(parser.parse_args().executable.resolve(strict=True))
