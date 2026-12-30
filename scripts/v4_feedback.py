"""在独立的 DSH 会话或 Codex app-server 中逐条运行试用反馈。只调工具，不发送推理请求。"""

from __future__ import annotations

from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from lingshu.adapters.assistant import _linked, host_entry
from lingshu.adapters.codex_approval import fingerprint
from lingshu.adapters.codex_prompt import approved
from lingshu.adapters.assistant_document import inspect
from lingshu.adapters.instance import open_instance
from lingshu.persona import Persona
from scripts.v4_feedback_cases import CASES, Checks, received
from scripts.v11_client import client, options


@contextmanager
def tools(args, root, *, association=False):
    """功能名：启动独立的工具协议端。适用条件：本脚本新建的临时实例。
    子功能：DSH 真正加载插件，Codex 用专有临时主目录，仅直调七工具。不适用条件：点选接入和首答注入由 v4_association 另测。
    """
    if args.dsh:
        opts = options([args.node, args.dsh] + ([args.bundle] if args.bundle else []))
        with client(opts, root) as send:
            yield send
        return
    from scripts.v11_codex import application, current, responder

    with TemporaryDirectory(prefix="trial-host-") as temp, responder() as host:
        home = Path(temp)
        path = home / ".codex/config.toml"
        path.parent.mkdir()
        entry = host_entry(root, "codex")
        if args.bundle:
            entry = dict(
                command=str(args.bundle / "lingshu-mcp.exe"),
                args=["--codex", "--instance", str(root)],
            )
        raw = inspect("codex", None).insert("codex", _linked(entry, path))
        if association:
            raw = approved(raw, path, fingerprint(args.codex)).append(raw)
        path.write_bytes(raw.encode())
        with application(home, args.codex, host) as (invoke, _):
            if association:
                rules = invoke("hooks/list", cwds=[str(home)])["data"][0]["hooks"]
                assert any(
                    rule.get("server") == "lingshu"
                    and rule["trustStatus"] == "trusted"
                    and rule["enabled"]
                    for rule in rules
                )
            chats = {}

            def send(tool, *, chat="a", **kwargs):
                """功能名：取得工具原回执。适用条件：运行中的离线应用服务。
                子功能：跨轮沿用真实 threadId，明确核对拒绝或成功。不适用条件：不启动模型或触发用户消息。
                """
                if chat not in chats:
                    chats[chat] = current(home, invoke)
                result = invoke(
                    "mcpServer/tool/call",
                    threadId=chats[chat],
                    server="lingshu",
                    tool=tool,
                    arguments=kwargs,
                )
                data = json.loads(result["content"][0]["text"])
                if result.get("isError"):
                    assert data.get("status") == "rejected", (tool, data)
                return data

            yield send
            assert not host.turn


def main():
    """功能名：逐项回放合成案例。适用条件：已关闭 GPU，宿主已安装。
    子功能：每个案例创建独立实例，接收端单独开宿主，按实记录工具调用数。不适用条件：不作性能压力测试或真实资料迁移。
    """
    if not __debug__ or os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("请保留 GPU 禁用设置并启用断言")
    parser = ArgumentParser(description=__doc__)
    host = parser.add_mutually_exclusive_group(required=True)
    host.add_argument("--dsh", type=Path)
    host.add_argument("--codex", type=Path)
    parser.add_argument("--node", type=Path)
    parser.add_argument("--bundle", type=Path)
    parser.add_argument("--only", nargs="+", choices=CASES)
    args = parser.parse_args()
    if (
        args.dsh
        and not args.node
        or args.bundle
        and not (args.bundle / "lingshu-mcp.exe").is_file()
    ):
        parser.error("DSH 需要 --node。安装件请用 --bundle 指向完整解压文件夹。")
    print(
        "DSH" if args.dsh else "Codex",
        "bundle" if args.bundle else "source",
        flush=True,
    )
    for case in args.only or CASES:
        with TemporaryDirectory(prefix="trial-case-") as folder:
            root = Path(folder) / "instance"
            owner = Persona(open_instance(root, create=True))
            with tools(args, root, association=case == "dates") as send:
                checks = Checks(owner, send)
                result = getattr(checks, case)()
            if case == "sharing":
                dest, hidden = result
                assert dest.resolve().is_relative_to(Path(folder).resolve())
                with tools(args, dest, association=True) as other:
                    print(
                        "PASS B10",
                        received(Persona(open_instance(dest)), other, hidden),
                        "destination calls",
                        flush=True,
                    )
            print("PASS", CASES[case], case, checks.calls, "source calls", flush=True)


if __name__ == "__main__":
    main()
