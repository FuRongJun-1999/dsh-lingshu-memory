"""只用原有合成会话和标准流检查 Rust 的 DSH 通道，不读取实际宿主配置。"""
from contextlib import contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

if not __debug__:
    raise SystemExit("请启用断言后再运行原生互验")

if __package__:
    from .verify_native_workflows import canonical
else:
    from verify_native_workflows import canonical
from test_dsh_mcp import PrivateDiary, PublishedDiaries
from test_dsh_receipt import Isolation, authority
from lingshu.adapters import issued_access
from lingshu.dsh_mcp import Channel
from lingshu.plugins.legacy_requests import Bridge


@contextmanager
def pipe(exe, case, session, *args):
    """功能名：启动一个临时读写通道。适用条件：测试刚刚创建的独立资料库。
    子功能：每次检查握手、工具清单、回包与退出码。不适用条件：不启动助手客户端。
    """
    cmd = [str(exe), "dsh-mcp", "--home", str(case.home), "--session", session, *args]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, encoding="utf8") as proc:
        serial = 0

        def send(method, params, note=False):
            """功能名：派发协议行。适用条件：服务存活。子功能：核对编号。不适用条件：重连。"""
            nonlocal serial
            data = dict(jsonrpc="2.0", method=method, params=params)
            if not note:
                serial += 1
                data["id"] = serial
            proc.stdin.write(canonical(data) + "\n")
            proc.stdin.flush()
            if not note:
                line = proc.stdout.readline()
                assert line, proc.stderr.read()
                reply = json.loads(line)
                assert reply["id"] == serial, reply
                return reply["result"]

        def call(name, args, denied=False):
            """功能名：核查业务结果。适用条件：合成输入。子功能：拒绝时不可泄露细节。不适用条件：远程连接。"""
            reply = send("tools/call", dict(name=name, arguments=args))
            assert reply["isError"] == denied, (name, reply)
            result = json.loads(reply["content"][0]["text"])
            if denied:
                assert result in (dict(status="unavailable"), dict(status="invalid_request"))
            return result

        try:
            send("initialize", dict(protocolVersion="2025-11-25", capabilities={},
                                    clientInfo=dict(name="fixture", version="1")))
            send("notifications/initialized", {}, True)
            tools = send("tools/list", {})["tools"]
            names = [row["name"] for row in tools]
            assert "memory_read" in names and len(set(names)) == len(names)
            yield call, set(names)
        finally:
            proc.stdin.close()
            assert proc.wait(timeout=10) == 0, proc.stderr.read()


def static(exe):
    """功能名：读写个人会话和共享发布库。适用条件：两代实现使用同一合成账本。
    子功能：核对去重、自动编目、归档和静态范围的编号。不适用条件：不代用户登记权限。
    """
    c = PrivateDiary()
    try:
        c.setUp()
        with pipe(exe, c, "A", "--write") as (call, tools):
            assert tools == {"memory_read", "memory_write", "memory_get"}
            assert call("memory_write", c.args) == dict(c.first, duplicate=True)
            call("memory_write", dict(c.args, content="冲突"), True)
            assert call("memory_get", c.ref) == c.a.call("memory_get", c.ref)
            c.test_archive()
            assert not call("memory_get", c.ref)["hits"]
        with pipe(exe, c, "a") as (call, tools):
            assert "memory_write" not in tools
            call("memory_write", c.args, True)
            call("memory_get", dict(c.ref, session="A"), True)
            assert not call("memory_get", c.ref)["hits"]
        with pipe(exe, c, "A", "--write", "--auto-file", "--writer-role", "笔记员") as (call, _):
            data = dict(token="again", content="我的青桥调研在周三继续", recall=dict(
                aliases=["蓝桥"], function_name="展馆日程", purposes=["行程"]))
            ref = Channel(c.home, "A", writable=True, auto_file=True, writer_role="笔记员")
            out = call("memory_write", data)
            assert not out["duplicate"] and ref.call("memory_write", data) == dict(out, duplicate=True)
            data = dict(data, token="another", content="行程确定")
            old = ref.call("memory_write", data)
            assert call("memory_write", data) == dict(old, duplicate=True)
            for query in ("青桥", "行程", "展馆日程", "蓝桥"):
                assert call("memory_read", dict(query=query)) == ref.call("memory_read", dict(query=query))
    finally:
        c.doCleanups()
    c = PublishedDiaries()
    try:
        c.setUp()
        with pipe(exe, c, "A", "--scope-home", str(c.home), "--domain", "team",
                  "--read-scope", c.scopes[0], *("--read-scope=" + s for s in c.scopes[1:])) as (call, _):
            page = call("memory_read", dict(query="青桥"))
            assert page == c.search(c.a)
            for hit in page["hits"]:
                ref = dict(id=hit["id"])
                assert call("memory_get", ref) == c.a.call("memory_get", ref)
    finally:
        c.doCleanups()


def managed(exe, legacy):
    """功能名：受管读取逐次比对。适用条件：签发、转述、追加与撤权都在临时库。
    子功能：核对双时间、游标、旧号直读和回执损坏的影响范围。不适用条件：不读私有记录。
    """
    c = Isolation()
    try:
        c.setUp()
        c.populate()
        extra = ["--legacy-ticket", c.b.ticket, "--legacy-tenant", "tenant"] if legacy else []
        options = ["--account", "site", "--subject", "u", "--require-issued", "--indexed", *extra]
        old = c.reader(indexed=True, bridge=Bridge(c.b.ticket, "tenant") if legacy else None)
        with pipe(exe, c, "s", *options) as (call, tools):
            assert ("mdcg_search" in tools) == legacy and "memory_write" not in tools

            def compare(op, data, before=None):
                """功能名：核对整页和一次性分页标记。适用条件：已绑定双方通道。
                子功能：比较内容及下一页可用性。不适用条件：跨进程复用标记。
                """
                left = old.call(op, data)
                right = call(op, before or data)
                a, b = left.pop("cursor", None), right.pop("cursor", None)
                assert left == right and bool(a) == bool(b), (op, left, right)
                return a, b

            query = dict(query="云雀")
            a, b = compare("memory_read", query)
            assert a and b
            compare("memory_next", dict(cursor=a), dict(cursor=b))
            call("memory_next", dict(cursor=b), True)
            now = datetime.now(timezone.utc).isoformat()
            compare("memory_history", dict(query, valid_at=now, known_by=now))
            compare("memory_read", dict(query="晴空"))
            if legacy:
                for name in ("mdcg_search", "mdcg_recall"):
                    compare(name, query)
                compare("mdcg_get", dict(node_id="old-0"))
                compare("cg", dict(query, op="read"))
                call("cg", dict(op="write", query="云雀"), True)
            raw = c.receipt.read_bytes()
            c.receipt.write_bytes(b"{")
            if legacy:
                call("mdcg_get", dict(node_id="old-0"), True)
            else:
                compare("memory_read", dict(query="晴空"))
                compare("memory_read", query)
            c.receipt.write_bytes(raw)
            _, cursor = compare("memory_read", query)
            issued_access.issue(c.home, authority(revision=2, projects={}), expected=c.policy.stamp)
            call("memory_next", dict(cursor=cursor), True)
            if legacy:
                call("mdcg_get", dict(node_id="old-0"), True)
            else:
                compare("memory_read", query)
    finally:
        c.doCleanups()


if __name__ == "__main__":
    target = Path(sys.argv[1]).resolve(strict=True)
    static(target)
    for mode in (False, True):
        managed(target, mode)
    print("原生 DSH 标准流已通过合成私账、共享范围、受管记录、转述、分页和撤权互验。")
