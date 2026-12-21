"""只核对获准的冻结副本。汇总事件和保留缺口，逐行依据只交给同进程核验者。"""

import argparse
from pathlib import Path

from .adapters import frozen
from .history_scan import scan
from .network_scan import network
from .kernel.ledger import canonical


def inspect(files):
    """功能名：联合核对历史和关系。适用条件：持有人提供只读清单。
    子功能：仅输出固定计数和证据摘要。不适用条件：生成活跃库和交付旧原文。
    """
    history, audit = scan(files)
    _, report = network(files, history)
    return dict(
        report,
        format="legacy-network/1",
        history_sha256=audit["sha256"],
        gaps=audit["gaps"],
        activation="BLOCK",
        written=0,
    )


def main():
    """功能名：输出依赖复核计数。适用条件：外置冻结清单。
    子功能：只交付固定类别、数量和摘要。不适用条件：向模型返回原始关系。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--digest", required=True)
    args = parser.parse_args()
    try:
        files = frozen.inventory(args.root, args.manifest, args.digest)
        report = inspect(files)
        report["manifest_sha256"] = args.digest
        print(canonical(report))
    except (OSError, ValueError, OverflowError, RecursionError, MemoryError):
        print('{"activation":"BLOCK","status":"BLOCK","written":0}')
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
