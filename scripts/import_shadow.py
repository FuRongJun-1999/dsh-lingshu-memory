"""只读迁入已停写的旧影子库副本。预览计划后用同一摘要确认。"""

import argparse
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.shadow_archive import snapshot  # noqa: E402


def main():
    """功能名：将受限的旧库摘录迁入工作台。
    适用条件：旧单人影子库离线副本、独立的工作台目录、完整源码历史。
    子功能：仅把明确的两端路径和确认摘要交给固定的迁入器，保留旧校验和幂等回执。
    不适用条件：旧 DSH Markdown 库、受管账户、自动执行或开设旧服务。
    """
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--confirm")
    args = parser.parse_args()
    try:
        with snapshot() as base:
            command = [
                sys.executable, "-I", "-X", "utf8", "-B", "scripts/import_shadow.py",
                "--source", str(args.source.absolute()), "--workspace", str(args.workspace.absolute()),
            ]
            if args.confirm is not None:
                command.append("--confirm=" + args.confirm)
            return subprocess.run(command, cwd=base, shell=False).returncode
    except (OSError, ValueError, RuntimeError):
        print("迁入中止。请核对冻结源码与目录，见 docs/SINGLE_JOURNAL.md。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
