"""离线交付对照。合成历史逐轮视作单独的已许可日记，只测选材，不打模型分。"""

import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import sys
from time import perf_counter

from lingshu.kernel.parts import Document
from lingshu.plugins import association, search
from scripts.v4_replay import freeze, index, offline, read


def delivered(reader, history, message, now, *, automatic, recent, key):
    """功能名：在相同日记、上限和时间下对照选材。适用条件：合成轮次已按可见时点裁切。
    子功能：按公共基础排名取前十二条，分别整件按预算直接给出、执行新版过滤。只交付用户一侧的原话。
    不适用条件：不计入存储、审批、宿主或模型执行时间，不评价助手机器回答。
    """
    clues = association.query(message, datetime.fromisoformat(now)) if automatic else None
    phrase = clues.phrase if clues else "" if automatic else message.strip()[-256:]
    docs = tuple(Document(str(i), "message", "", row["user"], "", (), datetime.fromisoformat(row["time"]),
                          None, "personal") for i, row in enumerate(history, 1))
    ranked = reader.rank(phrase, docs, datetime.fromisoformat(now)) if phrase else []
    hits = sorted(ranked, key=lambda hit: (hit.score, int(hit.id)), reverse=True)
    rows, refs = [], {}
    for hit in hits[:12]:
        i = int(hit.id)
        assert 1 <= i <= len(history)
        row = history[i - 1]
        rid = "ai." + sha256(hit.id.encode()).hexdigest()
        refs[rid] = i
        rows.append(dict(id=rid, part="diary", title="", content=row["user"], saved_by="approved",
                         occurred=row["time"], use="incomplete", channel="raw", basis=[]))
    if automatic:
        result = association.select(clues, rows, set()) if clues else dict(status="silent", items=[])
        chosen = recent.fresh(key, result)["items"]
    else:
        chosen = []
        for row in rows:
            item = {k: v for k, v in row.items() if k not in ("channel", "basis")}
            item["reference_only"] = True
            if len(association.render([*chosen, item]).encode()) <= association.MAX_BYTES:
                chosen.append(item)
            if len(chosen) >= association.MAX_ITEMS:
                break
    size = len(association.render(chosen).encode())
    assert size <= 2048 and len(chosen) <= 3
    return {refs[item["id"]] for item in chosen}, size


def main():
    """功能名：比较无自动带入、原话直接检索与本轮交付。适用条件：与旧答卷复核一致的本地冻结清单。
    子功能：答案标签只在所有选材结束后读入，分别统计证据覆盖、应沉默题的带入和提示预算。
    不适用条件：不报告模型回忆率，不在真实库中写入或运行付费判分。
    """
    if not __debug__:
        raise SystemExit("请启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bench", "archive", "lock"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--holdout", action="store_true",
                        help="选取 dev10 未用过的全部自然脚本以及按题号摘要排序的 136 道直接问题")
    args = parser.parse_args()
    sys.addaudithook(offline)
    sample = read(args.archive / "sample.json")
    run = args.archive / "runs/bench22/sample/dev10"
    assert freeze(args.bench, args.archive, sample, run) == read(args.lock)
    data = args.bench / "dataset"
    sealed = data / "sealed"
    sys.path.insert(0, str(args.bench / "harness"))
    from bench22 import release

    history = release.load_histories(data)
    questions = index(release.jl(sealed / "exam-inputs.jsonl"))
    probes = index(release.jl(sealed / "natural-probes.jsonl"))
    if args.holdout:
        used = {key.split("/")[0] for key in sample["direct"]}
        candidates = [k for k in questions if k.split("/")[0] not in used]
        sample = dict(direct=sorted(candidates, key=lambda k: sha256(k.encode()).digest())[:136],
                      natural=sorted(probes.keys() - set(sample["natural"])))
        assert len(sample["direct"]) == 136 and len(sample["natural"]) == 480
    print("groups", len(sample["direct"]), len(sample["natural"]), flush=True)
    reader = search.builtins("related").readers["diary"]
    answers = {}
    for label in ("off", "raw", "auto"):
        recent = association.Recent()
        results = {}
        start = perf_counter()
        for group in ("direct", "natural"):
            for key in sample[group]:
                q = (questions if group == "direct" else probes)[key]
                visible = history[q["persona"]][:q["cutoff_turn"]] + (q.get("tail") or [])
                script = [dict(user=q["question"], time=q["now"])] if group == "direct" else q.get("script") or [q["probe"]]
                for i, step in enumerate(script):
                    results[group, key, i] = (set(), 0) if label == "off" else delivered(
                        reader, visible, step["user"], step["time"], automatic=label == "auto", recent=recent, key=key)
                    visible.append(step)
        assert len(results) == (1027 if args.holdout else 167)
        answers[label] = results
        print(label, "seconds", round(perf_counter()-start, 2), "bytes", sum(n for _, n in results.values()),
              "max", max(n for _, n in results.values()), flush=True)
    direct = index(release.jl(sealed / "answer-key.jsonl"))
    natural = index(release.jl(sealed / "natural-key.jsonl"))
    for label, results in answers.items():
        counts = Counter()
        for (group, key, _), (seen, _) in results.items():
            if group == "direct":
                mark = direct[key]
                evidence = set(mark["evidence_turns"] or [])
                if mark["kind"] != "main" or not evidence:
                    continue
                tag = "direct"
            else:
                mark = natural[key]
                tag = mark["class"]
                evidence = set(map(int, re.findall(r"第(\d+)轮", mark["evidence"])))
            counts[tag + "_turns"] += 1
            counts[tag + "_sent"] += bool(seen)
            counts[tag + "_matched"] += bool(evidence & seen)
        print(label, json.dumps(dict(counts), sort_keys=True))


if __name__ == "__main__":
    main()
