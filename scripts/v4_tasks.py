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


SIZES = (6, 8, 8, 12, 12, 11, 11, 14, 9, 12, 10, 10, 12, 9)
RELEASE = [f"R{stage}.{row+1}" for stage, size in enumerate(SIZES) for row in range(size)]
SCENARIOS = [f"A{n:02}" for n in range(1, 25)]


def check_release(plan: str, evidence: str, scenarios: str) -> list[str]:
    """功能名：核对本轮目标和逐项验收。适用条件：1.1.0 的树、场景和证据原文。
    子功能：拒绝漏号、缺预期、漏场景、缺 DSH 读数或缺边界的勾选。不适用条件：不能代替复跑和人工核查。
    """
    rows = re.findall(r"^- \[([x ])\] (R\d+\.\d+) ([^｜\n]+｜[^\n]+)$", plan, re.M)
    if [key for _, key, _ in rows] != RELEASE:
        raise ValueError("检查 144 项的编号、先后顺序和验收条件")
    cases = re.findall(r"^\| (A\d+) \| [^|\n]+ \| [^|\n]+ \|$", scenarios, re.M)
    if cases != SCENARIOS:
        raise ValueError("检查 A01 至 A24 的操作与预期")
    proofs = set()
    for block in re.split(r"^## ", evidence, flags=re.M)[1:]:
        title, _, detail = block.partition("\n")
        if not re.match(r"^R\d+\.\d+\b", title):
            continue
        fields = ("版本环境", "实现内容", "复跑命令", "DSH 实测", "未覆盖")
        if all(re.search(rf"^- {key}　\S.{{3,}}$", detail, re.M) for key in fields):
            for key in re.findall(r"\bR\d+\.\d+\b", title):
                if re.search(rf"^- {re.escape(key)} 通过　\S.{{4,}}$", detail, re.M):
                    proofs.add(key)
    gaps = [key for flag, key, _ in rows if flag == "x" and key not in proofs]
    if gaps:
        raise ValueError("缺本轮逐项 DSH 实测 " + ", ".join(gaps))
    return [f"{key} {item}" for flag, key, item in rows if flag == " "]


def main():
    """功能名：显示验收进度。适用条件：工程内 P、R 两份任务树与共用实测可读。
    子功能：列出首项，严格检查遇缺口返回失败。不适用条件：不自动勾选任务。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    plan, evidence = [(ROOT / "docs" / name).read_text(encoding="utf-8")
                      for name in ("V4_TASKS.md", "V4_CHECKS.md")]
    current = check_release((ROOT / "docs/V4_ISSUE_TASKS.md").read_text(encoding="utf-8"), evidence,
                            (ROOT / "docs/V4_REGRESSION.md").read_text(encoding="utf-8"))
    print(f"1.1.0 DSH 逐项实测 {len(RELEASE)-len(current)}/{len(RELEASE)}")
    if current:
        print("本轮首个未通过项", current[0])
    pending = check_tree(plan, evidence)
    print(f"V4 实测登记 {len(IDS)-len(pending)}/{len(IDS)}")
    if pending:
        print("V4 历史待补", pending[0])
    return int(args.strict and bool(pending or current))


if __name__ == "__main__":
    raise SystemExit(main())
