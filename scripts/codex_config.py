"""功能名：把历史脚本名转交给 1.0。
适用条件：调用者明确指定 --workspace。
子功能：保留工作台参数，旧库指令在启动前拒绝。
不适用条件：创建或维护影子库、推断授权或自动迁移。
"""
from pathlib import Path
import sys


if __name__ == "__main__":
    if not any(arg == "--workspace" or arg.startswith("--workspace=") for arg in sys.argv[1:]) or any(
        arg == "--root" or arg.startswith("--root=") for arg in sys.argv[1:]
    ):
        sys.exit("此入口仅支持 1.0 的 --workspace。旧库请先阅读 docs/SINGLE_JOURNAL.md。")
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from lingshu.codex_mcp import main
    sys.argv.append("--print-config")
    raise SystemExit(main())
