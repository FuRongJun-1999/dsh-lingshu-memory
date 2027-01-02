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


# 按新任务树的场景顺序，字符串每一位是对应任务的场景数。
S_COVERAGE = {
    1: {4: "222", 5: "222", 6: "221"},
    2: {1: "212", 2: "211", 3: "212"},
    3: {7: "222", 8: "112"},
    4: {9: "122", 10: "22", 11: "22", 12: "22"},
    5: {13: "22", 14: "21"},
}


def s_register() -> list[tuple[str, str]]:
    """功能名：生成 142 条验收顺序。适用条件：确认的 1.1.1 任务树。
    子功能：按阶段串接准备、功能、宿主版本、原有能力与整体验收。不适用条件：不推断任何项的完成状态。
    """
    order = [("S0", f"S0.{i}") for i in range(1, 5)]
    for stage, groups in S_COVERAGE.items():
        for group, sizes in groups.items():
            for n, size in enumerate(sizes, 1):
                order.extend((f"S{stage}", f"T{group:02}.{n}{suffix}") for suffix in "ab"[:int(size)])
        if stage == 3:
            order.extend(("S3", f"H{i}.{j}") for i in range(1, 9) for j in range(1, 6))
    order.extend(("S5", f"M{i}") for i in range(1, 8))
    order.extend(("S5", k) for k in FEEDBACK[:-1])
    order.extend(("S5", f"S5.{i}") for i in range(1, 5))
    return order


def check_s(plan: str, evidence: str) -> list[str]:
    """功能名：核实逐项记录与任务勾选。适用条件：S 任务树与双宿主证据。
    子功能：逐一验证场景、顺序、双端结果、复测依据与勾选，返回待办。不适用条件：不代替原渠道实测或判定模型行为。
    """
    rows = re.findall(r"^(S\d) \| (\S+) \| ([^|\n]+) \| (通过|未测|未通过|缺环境|按设计保留) \| (\S+)$", evidence, re.M)
    if [(stage, key) for stage, key, *_ in rows] != s_register():
        raise ValueError("S0–S5 需要全部 142 条记录，检查编号和顺序")
    tasks = re.findall(r"^- \[([ x])\] \*\*(\d\d\.\d)　[^\n]+\*\*$", plan, re.M)
    cases = re.findall(r"^\| (\d\d\.\d[a-b]) \| [^|\n]+ \| [^|\n]+ \|$", plan, re.M)
    if cases != [row[1][1:] for row in rows if row[1].startswith("T")]:
        raise ValueError("缺少 S 验收步骤或通过标准")
    if [no for _, no in tasks] != [case[:-1] for case in cases if case.endswith("a")]:
        raise ValueError("检查 37 个功能任务的顺序与完整性")
    proof = {}
    for section in re.split(r"^### ", evidence, flags=re.M)[1:]:
        title, _, body = section.partition("\n")
        name = title.partition(" ")[0]
        if name in proof:
            raise ValueError("重复的实测分组 " + name)
        if all(re.search(rf"^- {field}　\S.{{4,}}$", body, re.M)
               for field in ("实现", "命令", "DSH", "Codex", "边界")):
            proof[name] = set(re.findall(r"^- (\S+) 通过　\S.{4,}$", body, re.M))
    pending, passed = [], set()
    for stage, key, title, status, group in rows:
        if status != "通过":
            pending.append(f"{stage} {key} {title}（{status}）")
        elif key not in proof.get(group, set()):
            raise ValueError("S 缺少双端实测或具体结论 " + key)
        else:
            passed.add(key)
    for flag, no in tasks:
        if (flag == "x") != all("T" + case in passed for case in cases if case.startswith(no)):
            raise ValueError("任务勾选与场景证据不符 " + no)
    matrix = re.findall(r"^\| H([1-8]) · [^|]+ \| ((?:[^|\n]+ \| ){5})", plan, re.M)
    if [i for i, _ in matrix] != list("12345678"):
        raise ValueError("检查八版五路径")
    for i, line in matrix:
        for j, status in enumerate(line.split(" | ")[:-1], 1):
            if (status == "通过") != (f"H{i}.{j}" in passed):
                raise ValueError("兼容表和证据不符 " + i)
    return pending


T_IDS = [f"T{i}.{j+1}" for i, count in enumerate((5, 5, 6, 6, 6, 7, 6, 7, 7, 5))
         for j in range(count)] + [f"R{i:02}" for i in range(1, 26)]


def check_contacts(plan: str, evidence: str) -> list[str]:
    """功能名：校验 60 个联系人任务与 25 个回归项。适用条件：任务树和独立实测页。
    子功能：复用逐组字段检查并拒绝勾选缺少证据的行。不适用条件：证据真实性仍需人工核对。
    """
    return check_batch(plan + "\n" + evidence, T_IDS, r"T\d+\.\d+|R\d{2}", "联系人")


I_IDS = [f"I{stage}.{k}" for stage, size in enumerate((5, 12, 10, 18, 5, 8))
         for k in range(1, size + 1)]


def check_issues(plan: str, evidence: str) -> list[str]:
    """功能名：检查十项反馈的施工顺序与两端证据。适用条件：I0 至 I5 的任务和验收页。
    子功能：核对每一组实现、命令、双端记录和逐项结论。不适用条件：不能认证实测本身的真实性。
    """
    rows = re.findall(r"^- \[([ x])\] (I\d\.\d+) ([^｜\n]+｜[^\n]+)$", plan, re.M)
    if [key for _, key, _ in rows] != I_IDS:
        raise ValueError("检查十项反馈的 58 个验收条件及顺序")
    results = set()
    for block in re.split(r"^### ", evidence, flags=re.M)[1:]:
        title, _, detail = block.partition("\n")
        fields = ("版本", "实现", "命令", "DSH", "Codex", "边界")
        if not all(re.search(rf"^- {name}　\S.{{4,}}$", detail, re.M) for name in fields):
            continue
        for key in re.findall(r"^- (I\d\.\d+) 通过　\S.{4,}$", detail, re.M):
            if key in results or key not in I_IDS or not title.startswith(key.split(".")[0] + " "):
                raise ValueError("I 验收编号重复或分组错误 " + key)
            results.add(key)
    for flag, key, _ in rows:
        if (flag == "x") != (key in results):
            raise ValueError("I 勾选与双端证据不符 " + key)
    return [key + " " + note for flag, key, note in rows if flag == " "]


B_IDS = [f"B{i}.{j+1}" for i, count in enumerate((4, 4, 4, 4, 5, 4, 4))
         for j in range(count)]


def check_backups(plan: str, evidence: str) -> list[str]:
    """功能名：核对备份保护任务树。适用条件：按阶段回填的双端记录。
    子功能：复查编号、执行顺序、证据字段与双端结果。不适用条件：不代替独立设备验收。
    """
    pending = check_batch(plan + "\n" + evidence, B_IDS, r"B\d+\.\d+", "备份保护")
    flags = re.findall(r"^- \[([x ])\] B\d+\.\d+ ", plan, re.M)
    if flags != sorted(flags, reverse=True):
        raise ValueError("备份保护应从首个空项续接")
    for section in re.split(r"^### ", evidence, flags=re.M)[1:]:
        if " 通过　" in section and not all(
            re.search(rf"^- {host}　\S.{{3,}}$", section, re.M) for host in ("DSH", "Codex")
        ):
            raise ValueError("备份保护缺 DSH 或 Codex 实测")
    return pending


J_COUNTS = (8, 3, 5, 6, 5, 6, 6, 6, 7, 7, 7, 7, 6, 5)
J_ISSUES = (357, 355, 356, 359, 354, 358, 350, 347, 346, 345, 349, 348)
J_IDS = [f"J{i}.{n}" for i, count in enumerate(J_COUNTS) for n in range(1, count + 1)]


def check_j(plan, decisions, evidence):
    """功能名：核对 J 轮反馈。适用条件：任务、已选设计及分阶段双端记录齐备。
    子功能：检查顺序、选项、各项实际观察及回归边界。不适用条件：不能替代复测。
    """
    rows = re.findall(r"^- \[([ x])\] (J\d+\.\d+) [^｜\n]+｜\S.+$", plan, re.M)
    if [key for _, key in rows] != J_IDS:
        raise ValueError("J 任务编号、验收条件或顺序不完整")
    expected = [
        (f"{i:02}-{n}", "A" if (i, n) in {(1, 1), (11, 7)} else "C")
        for i in range(1, 13) for n in range(1, J_COUNTS[i] + 1)
    ]
    if re.findall(r"^- (\d+-\d+) ([A-Z])　\S.+$", decisions, re.M) != expected:
        raise ValueError("J 轮 71 个产品决定与确认不符")
    for page in plan, decisions:
        if re.findall(r"^## J(\d+) .+issues/(\d+)\)$", page, re.M) != [
            (str(i), str(issue)) for i, issue in enumerate(J_ISSUES, 1)
        ]:
            raise ValueError("J 轮反馈对应错误")
    passed = []
    for block in re.split(r"^### ", evidence, flags=re.M)[1:]:
        title, _, body = block.partition("\n")
        for name in ("版本", "实现", "命令", "DSH", "Codex", "回归", "边界"):
            if not re.search(rf"^- {name}　\S.{{4,}}$", body, re.M):
                raise ValueError(f"{title} 缺少{name}记录")
        for key, state, detail in re.findall(r"^- (J\d+\.\d+) (\S+)　(.+)$", body, re.M):
            if state != "通过" or not title.startswith(key.partition(".")[0] + " ") or len(detail) < 5:
                raise ValueError(f"{key} 结论与阶段不符")
            passed.append(key)
    if [key for flag, key in rows if flag == "x"] != passed or passed != J_IDS[:len(passed)]:
        raise ValueError("J 项目跳项，或勾选状态与实测结果不一致")
    return J_IDS[len(passed):]


def main():
    """功能名：显示验收进度。适用条件：工程内各轮任务树与实测可读。
    子功能：列出首项，严格检查遇缺口返回失败。不适用条件：不自动勾选任务。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    j = check_j(*[(ROOT / f"docs/V4_J_{name}.md").read_text(encoding="utf-8")
                  for name in ("TASKS", "DECISIONS", "CHECKS")])
    print(f"J 轮任务 {len(J_IDS) - len(j)}/{len(J_IDS)}（产品决定 71 项）")
    if j:
        print("J 首个未通过项", j[0])
    issues = check_issues((ROOT / "docs/V4_I_TASKS.md").read_text(encoding="utf-8"),
                          (ROOT / "docs/V4_I_CHECKS.md").read_text(encoding="utf-8"))
    print(f"十项反馈与回归 {len(I_IDS) - len(issues)}/{len(I_IDS)}")
    if issues:
        print("I 首个未通过项", issues[0])
    backups = check_backups((ROOT / "docs/V4_B_TASKS.md").read_text(encoding="utf-8"),
                            (ROOT / "docs/V4_B_CHECKS.md").read_text(encoding="utf-8"))
    print(f"备份保护 {len(B_IDS)-len(backups)}/{len(B_IDS)}")
    if backups:
        print("B 首个未通过项", backups[0])
    contacts = check_contacts((ROOT / "docs/V4_T_TASKS.md").read_text(encoding="utf-8"),
                              (ROOT / "docs/V4_T_CHECKS.md").read_text(encoding="utf-8"))
    print(f"1.1.2 联系人和文档回归 {len(T_IDS)-len(contacts)}/{len(T_IDS)}")
    if contacts:
        print("首个未通过项", contacts[0])
    current_s = check_s((ROOT / "docs/V4_S_TASKS.md").read_text(encoding="utf-8"),
                        (ROOT / "docs/V4_S_CHECKS.md").read_text(encoding="utf-8"))
    print(f"1.1.1 双端与专项 {len(s_register()) - len(current_s)}/{len(s_register())}")
    if current_s:
        print("S 首个未通过项", current_s[0])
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
    unverified = j or issues or backups or contacts or current_s or feedback or association or missing or pending or current
    return int(args.strict and bool(unverified))


if __name__ == "__main__":
    raise SystemExit(main())
