"""仅在本机持有人点选后，复核并保存本次 Codex 只读事件。"""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import replace
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from time import monotonic

from ..kernel import Rejected
from ..kernel.model import check
from . import assistant, codex_prompt, persona_launch
from .durability import ExclusiveFileLock


def _native(program: Path, env: dict, work: Path) -> dict:
    """功能名：向本机 Codex 询问事件声明。适用条件：已定位正式程序、有独立空配置和隔离目录。
    子功能：仅在标准输入输出上初始化、读取 hooks/list，限时收回子进程。不适用条件：不建立聊天，不执行事件或模型调用。
    """
    proc = subprocess.Popen(
        [program, "app-server", "-c", "analytics.enabled=false"], cwd=work, env=env,
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    inbox = Queue(maxsize=64)

    def read():
        """功能名：有界读取应用协议。适用条件：只读探测进程。
        子功能：逐行入队，遇超长回复或断开终止。不适用条件：不记录应用日志。
        """
        for _ in range(64):
            line = proc.stdout.readline(65537)
            if not line or len(line) > 65536:
                line = b"{}"
            inbox.put(line)
            if line == b"{}":
                break

    worker = Thread(target=read, daemon=True)
    deadline = monotonic() + 7

    def request(method, params, number=None):
        """功能名：顺序执行本次查询。适用条件：调用者已固定方法和参数。
        子功能：只接受对应响应，拒绝服务端主动请求和错误。不适用条件：不处理授权问答。
        """
        command = dict(method=method, params=params)
        if number:
            command["id"] = number
        proc.stdin.write((json.dumps(command) + "\n").encode())
        proc.stdin.flush()
        while number:
            msg = json.loads(inbox.get(timeout=max(0, deadline - monotonic())))
            check(isinstance(msg, dict) and msg and "error" not in msg, "codex_review")
            if "id" in msg:
                check(msg["id"] == number and "method" not in msg, "codex_review")
                return msg["result"]

    try:
        worker.start()
        reply = request("initialize", dict(clientInfo=dict(name="lingshu", version="1"),
                                            capabilities=dict(experimentalApi=True)), 1)
        check(Path(reply["codexHome"]) == Path(env["CODEX_HOME"]), "codex_review")
        request("initialized", {})
        return request("hooks/list", dict(cwds=[str(work)]), 2)
    finally:
        try:
            proc.stdin.close()
            proc.wait(timeout=2)
        finally:
            if proc.poll() is None:
                proc.terminate()
                proc.wait(timeout=3)
            worker.join(2)
            proc.stdout.close()


def fingerprint(program: Path) -> str:
    """功能名：取得原生事件摘要。适用条件：持有人已审阅灵枢固定的只读规则。
    子功能：用无凭据、无服务、禁止外部连接的临时主目录单独检查声明来源、事件、工具、范围和摘要。
    不适用条件：不自行计算信任摘要，不批准其他事件，不覆盖禁用选项。
    """
    with TemporaryDirectory(prefix="lingshu-codex-review-") as tmp:
        env, work = persona_launch.environment(program, Path(tmp))
        env.update(GIT_ALLOW_PROTOCOL="file", GIT_TERMINAL_PROMPT="0", GIT_CONFIG_NOSYSTEM="1",
                   GIT_CONFIG_GLOBAL=os.devnull, HTTP_PROXY="http://127.0.0.1:1",
                   HTTPS_PROXY="http://127.0.0.1:1", ALL_PROXY="http://127.0.0.1:1")
        path = Path(env["CODEX_HOME"]) / "config.toml"
        path.parent.mkdir()
        original = codex_prompt.RULE.encode()
        path.write_bytes(original)
        entry, = _native(program, env, work)["data"]
        check(not entry["errors"] and path.read_bytes() == original, "codex_review")
        row, = [h for h in entry["hooks"] if h["source"] == "user"]
        check(Path(row["sourcePath"]) == path and row["eventName"] == "userPromptSubmit"
              and row["key"] == str(path) + ":user_prompt_submit:0:0"
              and row["handlerType"] == "mcpTool" and row["server"] == "lingshu"
              and row["tool"] == "recall" and row["timeoutSec"] == 3 and not row["isManaged"]
              and row["enabled"] and row["trustStatus"] == "untrusted", "codex_review")
        return row["currentHash"]


def change(root: Path, path: Path, stamp: str, enable: bool) -> dict:
    """功能名：确认或移除单条联想。适用条件：本机用户在当前连接上点选，已有受管服务。
    子功能：在原锁下重验快照、固定声明与宿主能力，原子写入并反查。禁用时不启动客户端。
    不适用条件：不编辑用户自建连接，不覆盖同名规则、停用选择或管理策略。
    """
    entry = assistant.host_entry(root, "codex")
    with ExitStack() as stack:
        book = assistant.assistant_targets.receipt(root)
        if book is not None:
            stack.enter_context(ExclusiveFileLock(book.with_name("upgrade.lock")))
        stack.enter_context(assistant._locked(path))
        check(not os.path.lexists(root / "v4-frozen.json"), "connection_changed")
        current = assistant._apply(path, "codex", "status", None, root, entry)
        check(current["state"] == "ready" and current["stamp"] == stamp, "connection_changed")
        raw = assistant._read(path)
        check(assistant._stamp(str(path), raw, assistant._linked(entry, path)) == stamp, "connection_changed")
        doc = assistant.inspect("codex", raw)
        check(doc.managed and bool(doc.approval) != enable, "connection_changed")
        if enable:
            settings = path.with_name("hooks.json")
            other = assistant._read(settings)
            if not codex_prompt.available(raw, other):
                return dict(current, association_error="disabled")
            program = persona_launch.runtime("codex", root)
            if not program:
                return dict(current, association_error="unsupported")
            approved = codex_prompt.approved(raw, path, fingerprint(program[0]))
            check(assistant._read(settings) == other, "connection_changed")
        else:
            approved = None
        new = assistant._verified(replace(doc, approval=approved), doc.entry, "codex")
        assistant._save(path, raw, new, "codex")
        return assistant._apply(path, "codex", "status", None, root, entry)


def request(root: Path, data: dict) -> dict:
    """功能名：本机工作台的确认入口。适用条件：本机服务已验证用户界面来源。
    子功能：仅接收固定按钮和旧版号，所有程序、文件及规则均在本机确定。不适用条件：不向 MCP 提供许可接口。
    """
    check(set(data) == {"action", "host", "stamp"} and data["host"] == "codex"
          and data["action"] in ("associate", "silence") and type(data["stamp"]) is str, "arguments")
    try:
        root = assistant._instance_location(root)
        path = assistant._location("codex", root)
        return change(root, path, data["stamp"], data["action"] == "associate")
    except (Rejected, OSError, RuntimeError, ValueError, Empty, KeyError, TypeError, subprocess.SubprocessError):
        status = assistant.setup(root, {"host": "codex", "action": "status"})
        return dict(status, association_error="changed" if status.get("stamp") != data["stamp"] else "unsupported")
