"""只核对获准的冻结副本。汇总事件和保留缺口，逐行依据只交给同进程核验者。"""

import argparse
from pathlib import Path

from .adapters import frozen
from .history_scan import scan
from .kernel.ledger import canonical


def main():
    """功能名：输出历史复核计数。适用条件：外置冻结清单。
    子功能：只交付固定类别、数量和摘要。不适用条件：向模型返回原始历史。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--digest", required=True)
    args = parser.parse_args()
    try:
        files = frozen.inventory(args.root, args.manifest, args.digest)
        _, report = scan(files)
        report["manifest_sha256"] = args.digest
        print(canonical(report))
    except (OSError, ValueError, OverflowError, RecursionError, MemoryError):
        print('{"activation":"BLOCK","status":"BLOCK","written":0}')
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
