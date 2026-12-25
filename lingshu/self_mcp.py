"""为当前主体单独启动一个只读六问服务。宿主在进程外固定范围。"""

import argparse
import asyncio
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from .adapters.journal import FileStore
from .adapters.records import Records
from .adapters.self_view import read_self
from .kernel import Engine, Horizon, Scope
from .kernel.ledger import canonical
from .kernel.model import check, key, text
from .kernel.self_view import context
from .plugins.search import builtins
from .plugins.self_view import Personal
from .studio.mcp import SELF_TOOL, serve


def bind(args):
    """功能名：固定六问读取对象。
    适用条件：宿主选择一份个人事项或一名受管主体的已签发会话。
    子功能：固定读取范围和条件，逐次核对原件与授权。
    不适用条件：不接受持有人密钥、自动建库或模型参数切换。
    """
    when = context(args.when)
    if args.mode == "managed":
        check(args.home.is_absolute(), "binding")
        store = Records(args.home, args.account, args.subject, args.session)
        return lambda: read_self(store, when)

    check(args.workspace.is_absolute() and text(args.event, 96), "binding")
    scope = Scope(args.project, args.owner)
    event, person = args.event, args.person
    check(key(person), "binding")
    engine = Engine(
        FileStore(args.workspace, scope, checkpoint=args.checkpoint), scope, builtins()
    )

    def read():
        """功能名：读取当前个人六问。
        适用条件：已固定事项和接收场合。
        子功能：核对双时间，交付前复核同一账本。
        不适用条件：不支持历史回溯和编辑。
        """
        now = datetime.now(UTC)
        view = engine.snapshot(Horizon(now, now))
        board = Personal(view, event)
        check(board.me is not None and board.me.id == person, "unavailable")
        result = board.display(when)
        engine.validate(view)
        return result

    return read


def main():
    """功能名：启动六问的标准输入输出服务。
    适用条件：安装本版工作台并配置只读宿主。
    子功能：本地预览或只公布一个无参数读取工具，超预算整包暂缓。
    不适用条件：不兼任授权台或候选提交通道。
    """
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_subparsers(dest="mode", required=True)
    personal = modes.add_parser("personal", allow_abbrev=False)
    personal.add_argument("--workspace", type=Path, required=True)
    personal.add_argument("--owner", default="owner")
    personal.add_argument("--project", default="local")
    personal.add_argument("--event", required=True)
    personal.add_argument(
        "--person", required=True, help="「我是谁」依据中的完整人物编号"
    )
    personal.add_argument("--checkpoint")
    managed = modes.add_parser("managed", allow_abbrev=False)
    managed.add_argument("--home", type=Path, required=True)
    for k in ("account", "subject", "session"):
        managed.add_argument("--" + k, required=True)
    for mode in (personal, managed):
        mode.add_argument("--when", default="", help="仅叠加完全相符的场合")
        mode.add_argument(
            "--preview", action="store_true", help="在本机查看实际将交付的内容"
        )
        mode.add_argument(
            "--bytes", type=int, default=65536, help="整包 UTF-8 字节上限"
        )
    args = parser.parse_args()
    try:
        check(1024 <= args.bytes <= 1048576, "budget")
        read = bind(args)
    except (ValueError, OSError, RuntimeError):
        parser.error("请核对资料库绝对路径、绑定、用途及预算")

    def respond(_):
        """功能名：按一次当前授权交付六问。
        适用条件：已确定的无参数只读请求。
        子功能：限制总字节数，异常返回通用拒绝。
        不适用条件：不返回截断正文、历史答案或内部异常细节。
        """
        try:
            result = canonical(read())
            if len(result.encode("utf8")) > args.bytes:
                return '{"status":"budget"}', True
            return result, False
        except (OSError, ValueError, RuntimeError, OverflowError, KeyError, TypeError):
            return '{"status":"unavailable"}', True

    if args.preview:
        output, error = respond(None)
        print(output)
        return int(error)
    try:
        sdk = version("mcp").split(".")
        if len(sdk) < 2 or sdk[0] != "2" or not sdk[1].isdigit() or int(sdk[1]) < 3:
            parser.error("需要 MCP Python SDK 2.3 或更高的 2.x 版本")
        asyncio.run(
            serve(respond, version("lingshu-memory"), 0, 0, False, work=SELF_TOOL)
        )
    except ImportError:
        parser.error("请在独立环境安装包含 mcp 可选依赖的当前工作台")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
