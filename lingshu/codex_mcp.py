"""在已安装灵枢的独立 Python 环境中启动只读 Codex 适配器。"""

import argparse
import asyncio
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from .adapters.journal import FileStore
from .kernel import Engine, Ledger, Rejected, Scope
from .kernel.ledger import canonical
from .kernel.model import check, text
from .plugins import checklist, turn_receipt
from .plugins.project_recall import MAX_KEY_LENGTH, MAX_KEYS, recall
from .plugins.search import builtins
from .studio.mcp import CHECK_TOOL, TOOL, serve


@dataclass(frozen=True)
class _Batch:
    """只保留本次调用的不可变版本，不持有文件端口。"""

    scope: Scope
    ledger: Ledger

    def read(self):
        """功能名：批内复用已核对的账本。
        适用条件：同一查询内的内置本地检索器，所有材料仍在进程内。
        子功能：每个部件按同一份不可变账本计算，继续执行内核范围检查。
        不适用条件：不能跨请求缓存，不能代替交付前对文件库的再次核对。
        """
        return self.ledger

    def write(self, changes, *, expected, token, known):
        """功能名：拒绝批内写入。
        适用条件：任何试图向查询快照写入的操作。
        子功能：在触及持久库前返回只读拒绝。
        不适用条件：不提供临时写入、确认或重试。
        """
        raise Rejected("read_only")


def _read_batch(
    store,
    registry,
    *,
    event,
    queries,
    now,
    max_bytes=8192,
    show_titles=False,
    sheet=None,
):
    """功能名：按一次调用核对两次文件账本。
    适用条件：单人启动器已绑定内置纯检索器，批内无外发或写入。
    子功能：按整单或关键词取材，序列化后再读账本。变化时整批作废。
    不适用条件：不用于远程排序、流式交付或跨轮缓存，不能撤销已发出的材料。
    """
    log = store.read()
    engine = Engine(_Batch(log.scope, log), store.scope, registry)
    if sheet is not None:
        check(queries is None and not show_titles, "queries")
        packet = checklist.read(
            engine, event=event, ident=sheet, now=now, max_bytes=max_bytes
        )
    else:
        packet = recall(
            engine,
            event=event,
            queries=queries,
            now=now,
            max_bytes=max_bytes,
            show_titles=show_titles,
        )
    output = canonical(packet)
    check(store.read().head == log.head, "stale_snapshot")
    return output


def config(args, checkpoint):
    """功能名：生成绑定本机解释器的项目配置片段。
    适用条件：已从独立环境安装工作台与可选依赖，已核对资料库及当前摘要。
    子功能：固定解释器、目录、部件、事项、预算和历史锚点，清单模式只列整单工具。
    不适用条件：不写配置文件，不替使用者同意读取，不让模型选择资料库。
    """
    command = [
        "-I",
        "-X",
        "utf8",
        "-B",
        "-m",
        "lingshu.codex_mcp",
        "--workspace",
        str(args.workspace.absolute()),
        "--project",
        args.project,
        "--owner",
        args.owner,
        "--event=" + args.event,
        "--checkpoint",
        checkpoint,
        "--bytes",
        str(args.bytes),
        "--parts",
        *args.parts,
    ]
    if args.show_titles:
        command.append("--show-titles")
    if args.checklist is not None:
        command.extend(["--checklist", args.checklist])
    settings = {
        "command": sys.executable,
        "args": command,
        "enabled_tools": [CHECK_TOOL if args.checklist is not None else TOOL],
        "required": True,
    }
    lines = ["[mcp_servers.lingshu_studio]"]
    for key, value in settings.items():
        lines.append(key + " = " + canonical(value).replace("\x7f", "\\u007f"))
    return "\n".join(lines)


def main():
    """功能名：组装指定事项的工作台 MCP 服务或打印接入配置。
    适用条件：本机持有人提供已有单人库、可公开给模型的事项和已启用部件。
    子功能：校验范围及历史，启动只读传输、打印配置、预览核对单或复核一次答复。
    不适用条件：不创建、迁移或修改账本，不提供身份认证，不替用户授权上传资料。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--event", required=True, help="仅查询这一事项，按原名匹配")
    parser.add_argument("--project", default="local")
    parser.add_argument("--owner", default="owner")
    parser.add_argument("--checkpoint")
    parser.add_argument(
        "--bytes", type=int, default=8192, help="单次结果文本的 UTF-8 字节上限"
    )
    parser.add_argument("--parts", nargs="+", default=["diary", "library", "contacts"])
    parser.add_argument(
        "--checklist", help="绑定持有人保存的核对单编号，只开放整单查询"
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--preview", action="store_true", help="在本机预览这份核对单的完整回执"
    )
    mode.add_argument(
        "--verify-run",
        action="store_true",
        help="从标准输入核对一次 Codex JSONL 工具回执和直接引用",
    )
    mode.add_argument(
        "--print-config", action="store_true", help="核对现有库并打印项目 TOML 后退出"
    )
    parser.add_argument(
        "--show-titles",
        action="store_true",
        help="主动允许返回本事项的少量标题线索，可能包含争议标题",
    )
    args = parser.parse_args()
    bound = args.checklist is not None
    if (args.verify_run or args.preview) and not bound:
        parser.error("预览或复核必须指定 --checklist")
    if bound and args.show_titles:
        parser.error("核对单模式不能另查标题")
    if not (args.preview or args.verify_run):
        try:
            product_version = version("lingshu-memory")
            sdk_version = version("mcp")
        except ImportError:
            parser.error("请先在独立环境安装当前工作台及 codex 可选依赖")
        series = sdk_version.split(".")
        if (
            len(series) < 2
            or series[0] != "2"
            or not series[1].isdigit()
            or int(series[1]) < 3
        ):
            parser.error("需要 MCP Python SDK 2.3 或更高的 2.x 版本")
    try:
        check(text(args.event, 96) and 256 <= args.bytes <= 65536, "options")
        scope = Scope(args.project, args.owner)
        registry = builtins("exact").subset(tuple(args.parts))
        store = FileStore(args.workspace, scope, checkpoint=args.checkpoint)
        if args.print_config:
            head = store.read().head
            if bound:
                checklist.read(
                    Engine(store, scope, registry),
                    event=args.event,
                    ident=args.checklist,
                    now=datetime.now(UTC),
                    max_bytes=args.bytes,
                    expected=head,
                )
            print(config(args, head))
            return 0
    except (ValueError, OSError, RuntimeError):
        parser.error("请检查现有工作台资料库、范围、历史锚点及预算")

    def respond(queries):
        """功能名：按启动时绑定的条件取得当前结果。
        适用条件：本机工具传入至多六个不同的关键词，绑定核对单时不接受参数。
        子功能：使用当前时间读取，区分无效输入、快照变化与运行时不可用。
        不适用条件：不把异常当成没找到，不传输原始异常文本或部分结果。
        """
        try:
            output = _read_batch(
                store,
                registry,
                event=args.event,
                queries=queries,
                now=datetime.now(UTC),
                max_bytes=args.bytes,
                show_titles=args.show_titles,
                sheet=args.checklist,
            )
            return output, False
        except Rejected as exc:
            status = {
                "queries": "invalid_request",
                "stale_snapshot": "retry",
                "checklist_unavailable": "checklist_unavailable",
            }.get(str(exc), "unavailable")
            return canonical({"status": status}), True
        except (OSError, ValueError, RuntimeError, OverflowError):
            return '{"status":"unavailable"}', True

    if args.verify_run or args.preview:
        # 先读完这一轮，答案出来后才按当前时点复核，避免提前锁定旧条件。
        raw = (
            sys.stdin.buffer.read(turn_receipt.MAX_LOG_BYTES + 1)
            if args.verify_run
            else None
        )
        output, failed = respond(None)
        if failed or args.preview:
            print(output)
            return 1 if failed else 0
        result = turn_receipt.verify(raw, output, CHECK_TOOL)
        print(canonical(result))
        return 0 if result["status"] == "checked" else 1

    try:
        asyncio.run(
            serve(
                respond,
                product_version,
                MAX_KEYS,
                MAX_KEY_LENGTH,
                args.show_titles,
                checklist=bound,
            )
        )
    except ImportError:
        parser.error("请在独立 Python 环境中安装当前工作台及 codex 可选依赖")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
