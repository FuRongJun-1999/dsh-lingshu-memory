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


PERSONA = [f"M{stage}.{n}" for stage, count in enumerate((5,6,7,7,9,10,9,11,9,13))
           for n in range(1,count+1)]


def check_persona(plan: str, evidence: str) -> list[str]:
    """功能名：登记 M 阶段的逐项证据。适用条件：任务树与实测正文分开存放。
    子功能：检查编号、顺序、边界和每项 DSH 读数，首答另需盲测、反例和边界证据。不适用条件：不据此推断实际行为。
    """
    rows = re.findall(r"^- \[([ x])\] (M\d+\.\d+) ([^｜\n]+｜[^\n]+)$",plan,re.M)
    if [k for _,k,_ in rows]!=PERSONA:
        raise ValueError("M0–M9 应有 86 项，检查编号、顺序与验收条件")
    passed=set()
    for block in re.split(r"^## ",evidence,flags=re.M)[1:]:
        title,_,body=block.partition("\n")
        fields=("版本环境","实现内容","复跑命令","DSH 实测","未覆盖")
        if not all(re.search(rf"^- {field}　\S.{{3,}}$",body,re.M) for field in fields):
            continue
        for key in re.findall(r"\bM\d+\.\d+\b",title):
            if key=="M8.9" and not all(re.search(rf"^- {field}　\S.{{5,}}$",body,re.M)
                                       for field in ("独立作答","答前零工具","反例结果","模型边界")):
                continue
            if re.search(rf"^- {re.escape(key)} 通过　\S.{{4,}}$",body,re.M):
                passed.add(key)
    gaps=[key for flag,key,_ in rows if flag=="x" and key not in passed]
    if gaps:
        raise ValueError("缺人格管理逐项实测 "+" ".join(gaps))
    return [f"{key} {note}" for flag,key,note in rows if flag==" "]


ASSOCIATION = "C0.1 C1.1 C1.2 C2.1 C2.2 C3.1 C3.2 C4.1".split()
FEEDBACK = [f"D{i}" for i in range(1, 9)] + [f"B{i:02}" for i in range(1, 16)]


def check_batch(plan: str, expected: list[str], key_pattern: str, name: str) -> list[str]:
    """功能名：核对单页任务和实测。适用条件：同页任务树与验收记录。
    子功能：比对验收条件、分组证据和逐项结论。不适用条件：不判定宿主实测的真伪。
    """
    rows = re.findall(rf"^- \[([x ])\] ({key_pattern}) ([^｜\n]+｜[^\n]+)$", plan, re.M)
    if [row[1] for row in rows] != expected:
        raise ValueError(name + "任务缺项或错序")
    proofs = set()
    for block in re.split(r"^### ", plan, flags=re.M)[1:]:
        title, _, detail = block.partition("\n")
        if all(re.search(rf"^- {key}　\S.{{3,}}$", detail, re.M)
               for key in ("实现", "命令", "实测", "边界")):
            for key in re.findall(rf"\b{key_pattern}\b", title):
                if re.search(rf"^- {re.escape(key)} 通过　\S.{{4,}}$", detail, re.M):
                    proofs.add(key)
    if any(flag == "x" and key not in proofs for flag, key, _ in rows):
        raise ValueError("缺" + name + "逐项验收记录")
    return [f"{key} {note}" for flag, key, note in rows if flag == " "]


def check_association(plan: str) -> list[str]:
    """功能名：核对自动联想。适用条件：C 工作树。
    子功能：保留原有检查入口和精确编号。不适用条件：其他批次。
    """
    return check_batch(plan, ASSOCIATION, r"C\d+\.\d+", "自动联想")


def check_entry_audit(audit: str, baseline: str):
    """功能名：避免只查旧模块就宣称接通。适用条件：功能对照表和旧基线。
    子功能：核对编号、去向、入口边界及旧操作分组。不适用条件：不替代源码和真实客户端复验。
    """
    expected = re.findall(r"^\| (F\d+) \|", baseline, re.M)
    rows = re.findall(r"^\| (F\d+) \| [^|\n]+ \| (可用|部分|保留|补接|未提供) \| [^|\n]+ \|$", audit, re.M)
    if len(expected) != 46 or [r[0] for r in rows] != expected or rows[-1][1] != "未提供":
        raise ValueError("旧入口对照缺项、乱序或范围不明")
    for group, size in (("cg", 40), ("stg", 5), ("mdcg_", 32)):
        entries = [item for names in re.findall(rf"^\| {group} \| ([a-z_ ]+) \|", audit, re.M)
                   for item in names.split()]
        if len(entries) != len(set(entries)) or len(entries) != size:
            raise ValueError("旧入口操作数不符 " + group)


def main():
    """功能名：显示验收进度。适用条件：工程内 P、R、M 任务树与实测可读。
    子功能：列出首项，严格检查遇缺口返回失败。不适用条件：不自动勾选任务。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    feedback = check_batch((ROOT / "docs/V4_FEEDBACK.md").read_text(encoding="utf-8"),
                           FEEDBACK, r"[BD]\d+", "试用反馈")
    print(f"两轮反馈及收尾 {len(FEEDBACK)-len(feedback)}/{len(FEEDBACK)}")
    if feedback:
        print("反馈首个未通过项", feedback[0])
    association = check_association((ROOT / "docs/V4_ASSOCIATION.md").read_text(encoding="utf-8"))
    check_entry_audit((ROOT / "docs/V4_ENTRY_AUDIT.md").read_text(encoding="utf-8"),
                      (ROOT / "docs/V4_BASELINE.md").read_text(encoding="utf-8"))
    print(f"联想与双端验收 {len(ASSOCIATION)-len(association)}/{len(ASSOCIATION)}")
    if association:
        print("C 首个未通过项", association[0])
    plan, evidence = [(ROOT / "docs" / name).read_text(encoding="utf-8")
                      for name in ("V4_TASKS.md", "V4_CHECKS.md")]
    missing = check_persona((ROOT / "docs/V4_PERSONA_TASKS.md").read_text(encoding="utf-8"),
                            (ROOT / "docs/V4_PERSONA_CHECKS.md").read_text(encoding="utf-8"))
    print(f"人格管理 DSH 逐项实测 {len(PERSONA)-len(missing)}/{len(PERSONA)}")
    if missing:
        print("M 首个未通过项", missing[0])
    current = check_release((ROOT / "docs/V4_ISSUE_TASKS.md").read_text(encoding="utf-8"), evidence,
                            (ROOT / "docs/V4_REGRESSION.md").read_text(encoding="utf-8"))
    print(f"1.1.0 DSH 逐项实测 {len(RELEASE)-len(current)}/{len(RELEASE)}")
    if current:
        print("本轮首个未通过项", current[0])
    pending = check_tree(plan, evidence)
    print(f"V4 实测登记 {len(IDS)-len(pending)}/{len(IDS)}")
    if pending:
        print("V4 历史待补", pending[0])
    return int(args.strict and bool(feedback or association or missing or pending or current))


if __name__ == "__main__":
    raise SystemExit(main())
