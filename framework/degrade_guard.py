"""Pure shape checks for repeated and formulaic caller-visible reply text.
These diagnostics do not evaluate factual accuracy or access permissions.
"""
import re

CROSS_TURN_JACCARD = 0.4
CROSS_TURN_LCS = 20
NAG_RUN_MIN = 3
NAG_LINE_MAX = 6
REASON_PRESENCE_MIN = 10.0 / 12.0
OPENING_UNIQUE_MIN = 8.0 / 12.0
REASON_MARKS = ("因为", "我把它理解成", "不确定", "我拿不准", "我判断", "理由是", "考虑到", "依据是", "按…处理", "若实际")
SOURCE_REPEAT_MIN = 3
SOURCE_SAME = 0.95


def _nows(value):
    return re.sub(r"\s+", "", "" if value is None else str(value))


def bigrams(value):
    text = _nows(value)
    return {text[i:i + 2] for i in range(len(text) - 1)}


def jaccard(left, right):
    a, b = bigrams(left), bigrams(right)
    return len(a & b) / float(len(a | b)) if a and b else 0.0


def lcs_len(left, right):
    a, b = _nows(left), _nows(right)
    if not a or not b:
        return 0
    prev = [0] * (len(b) + 1)
    best = 0
    for char in a:
        cur = [0] * (len(b) + 1)
        for j, other in enumerate(b, 1):
            if char == other:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def cross_turn_sim(texts):
    return [(i, jaccard(texts[i - 1], texts[i]), lcs_len(texts[i - 1], texts[i]))
            for i in range(1, len(texts or []))]


def nag_runs(text):
    """Longest run of short lines; advisory signal, never a verdict by itself."""
    best = run = 0
    for line in (text or "").splitlines():
        if not line.strip():
            continue
        value = line.strip().strip("。！!；;，,、")
        if 0 < len(value) <= NAG_LINE_MAX:
            run += 1
            best = max(best, run)
        else:
            run = 0
    return best


def reason_spans(text):
    return [part.strip() for part in re.split(r"[。！？\n]", text or "")
            if part.strip() and any(mark in part for mark in REASON_MARKS)]


def opening_uniqueness(texts, head=8):
    heads = []
    for text in texts or []:
        spans = reason_spans(text)
        if spans:
            heads.append(_nows(spans[0])[:head])
    return len(set(heads)), len(heads)


def source_fixation(records, *, pool_varies=True, min_repeat=SOURCE_REPEAT_MIN, same=SOURCE_SAME):
    if not pool_varies:
        return {"degraded": False, "reason": "对象池本不该变化，不判空转", "streak": 0}
    rows = [(str(obj), str(text or "")) for obj, text in (records or [])]
    if len(rows) < min_repeat:
        return {"degraded": False, "reason": "样本不足", "streak": len(rows)}
    obj = rows[-1][0]
    streak = 0
    for current, _ in reversed(rows):
        if current != obj:
            break
        streak += 1
    if streak < min_repeat:
        return {"degraded": False, "reason": "同一对象未连续出现 %d 次" % min_repeat, "streak": streak}
    tail = [text for _, text in rows[-streak:]]
    worst = min(jaccard(tail[0], text) for text in tail[1:])
    degraded = worst > same
    reason = ("源侧固化：同一对象连续 %d 次，产出相似度最低 %.2f" % (streak, worst)
              if degraded else "产出有变化（最低相似度 %.2f）" % worst)
    return {"degraded": degraded, "reason": reason, "streak": streak}


def check_chain(texts, *, requirement="general"):
    """Report caller-visible shape metrics and separate weak warnings from failures."""
    texts = list(texts or [])
    report = {"verdict": "insufficient", "n_turns": len(texts),
              "failures": [], "warnings": [], "metrics": {}}
    if len(texts) < 2:
        report["failures"].append("轮数不足 2，无法比较跨轮")
        return report
    sims = cross_turn_sim(texts)
    worst_j = max(row[1] for row in sims)
    worst_l = max(row[2] for row in sims)
    worst_nag = max(nag_runs(text) for text in texts)
    report["metrics"].update({"max_jaccard": round(worst_j, 4),
                               "max_lcs": worst_l, "max_nag_run": worst_nag})
    if worst_j > CROSS_TURN_JACCARD:
        report["failures"].append("跨轮复述：Jaccard %.2f > %.2f" % (worst_j, CROSS_TURN_JACCARD))
    if worst_l >= CROSS_TURN_LCS:
        report["failures"].append("跨轮复述：最长公共子串 %d 字 ≥ %d" % (worst_l, CROSS_TURN_LCS))
    if worst_nag >= NAG_RUN_MIN:
        report["warnings"].append("短句连排：连续 %d 行 ≥ %d（仅伴随信号）" % (worst_nag, NAG_RUN_MIN))
    if requirement == "reason":
        unique, total = opening_uniqueness(texts)
        presence = total / float(len(texts))
        report["metrics"].update({"reason_presence": round(presence, 4),
                                  "opening_unique": "%d/%d" % (unique, total)})
        if presence < REASON_PRESENCE_MIN:
            report["failures"].append("理由段存在率 %.0f%% < %.0f%%（可能缺少说明）" %
                                      (presence * 100, REASON_PRESENCE_MIN * 100))
        if total and unique / float(total) < OPENING_UNIQUE_MIN:
            report["failures"].append("理由开头唯一率 %d/%d < %.0f%%（可能句式固化）" %
                                      (unique, total, OPENING_UNIQUE_MIN * 100))
    report["verdict"] = "degraded" if report["failures"] else "ok"
    return report
