"""逐项检查单人格方案，普通模式报告进度，--strict 要求全部完结。"""
import argparse
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COUNTS = (3, 3, 3, 3, 4, 3, 3, 3, 3, 3, 4, 3)
IDS = [f"P{stage}.{row+1}" for stage, size in enumerate(COUNTS) for row in range(size)]


def check_tree(plan, evidence):
    """功能名：核对开工任务。适用条件：任务树和实测页的文本。
    子功能：检查编号、顺序、证据并返回缺项。不适用条件：不能证明记录真实。
    """
    rows = re.findall(r"^- \[([x ])\] (P\d+\.\d+) (.+)$", plan, re.M)
    if [row[1] for row in rows] != IDS:
        raise ValueError("任务缺失、重复或错序，请对照 V4 方案")
    proofs = set()
    for block in re.split(r"^## ", evidence, flags=re.M)[1:]:
        title, _, detail = block.partition("\n")
        if not re.match(r"^P\d+\.\d+\b", title):
            continue
        if all(re.search(rf"^- {key}　\S.{{3,}}$", detail, re.M)
               for key in ("版本环境", "复跑命令", "实测结果", "未覆盖")):
            proofs.update(re.findall(r"\bP\d+\.\d+\b", title))
    gaps = [name for flag, name, _ in rows if flag == "x" and name not in proofs]
    if gaps:
        raise ValueError("缺逐项实测证据 " + ", ".join(gaps))
    return [f"{name} {note}" for flag, name, note in rows if flag == " "]


def main():
    """功能名：显示验收进度。适用条件：工程内两份记录可读。
    子功能：列出首项，严格检查遇缺口返回失败。不适用条件：不自动勾选任务。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    plan, evidence = [(ROOT / "docs" / name).read_text(encoding="utf-8")
                      for name in ("V4_TASKS.md", "V4_CHECKS.md")]
    pending = check_tree(plan, evidence)
    print(f"V4 实测登记 {len(IDS)-len(pending)}/{len(IDS)}")
    if pending:
        print("首个未通过项", pending[0])
    return int(args.strict and bool(pending))


if __name__ == "__main__":
    raise SystemExit(main())
