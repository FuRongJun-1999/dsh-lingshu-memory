"""离线复验冻结的 Ornn8 2.2 抽样及归档评分。无需凭据、模型或网络。"""
import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

DIRECT = ("contexts", "answers", "judgments")
NATURAL = ("turns", "judgments")


def offline(event, _):
    """功能名：阻断测试中的联网。适用条件：独立离线复核进程。
    子功能：拒绝套接字连接、外部命令和子进程。不适用条件：不替代数据来源和依赖审阅。
    """
    if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
        raise RuntimeError("offline replay")


def read(path):
    """功能名：读取评测清单。适用条件：已知的本机合成样本。
    子功能：只解析指定 JSON。不适用条件：不执行存档脚本。
    """
    return json.loads(path.read_text(encoding="utf8"))


def index(rows, fields=("id",)):
    """功能名：按题号索引。适用条件：同一抽样的输入、答卷或判分。
    子功能：拒绝重复题号或轮次。不适用条件：不丢弃未知题目。
    """
    result = {row["id"] if len(fields) == 1 else tuple(row[k] for k in fields): row for row in rows}
    assert len(result) == len(rows)
    return result


def freeze(bench, archive, sample, run):
    """功能名：固定同题输入。适用条件：官方发布数据和已冻结的 dev10 离线成绩。
    子功能：核对评测程序、题目、历史和封存答卷，返回摘要。不适用条件：不访问服务凭据或另抽题。
    """
    def digest(path):
        """功能名：计算文件摘要。适用条件：本次指定的只读样本。
        子功能：按原字节计算。不适用条件：不校验签发者。
        """
        return sha256(path.read_bytes()).hexdigest()

    paths = {"sample.json": archive / "sample.json", "scores.json": archive / "scores.json",
             "sealed-commitment.json": bench / "dataset/sealed-commitment.json"}
    for group, names in (("sealed", DIRECT), ("natural-sealed", NATURAL)):
        for name in names:
            key = f"{group}/{name}.jsonl"
            paths[key] = run / key
    for name, expected in sample["harness"].items():
        path = (bench / name).resolve()
        assert path.is_relative_to(bench / "harness") and digest(path) == expected, name
    seal = read(paths["sealed-commitment.json"])
    for name in ("exam-inputs", "answer-key", "natural-probes", "natural-key"):
        expected = seal["sealed_" + name.replace("-", "_") + "_sha256"]
        assert digest(bench / f"dataset/sealed/{name}.jsonl") == expected, name
    for name, expected in seal["histories_sha256"].items():
        assert digest(bench / f"dataset/histories/{name}.jsonl") == expected, name
    return {key: digest(path) for key, path in paths.items()}


def replay(reader, render, history, question, now, archive, ranks):
    """功能名：使用当前日记阅读器重算交付。适用条件：只给出截止点内的原话和当前问题。
    子功能：复刻原适配器的顺序、最近六轮与字符预算，逐字对照提示。不适用条件：不模拟生产聊天模型。
    """
    from lingshu.kernel.parts import Document

    docs = tuple(Document(str(i), "message", "", "用户：" + row["user"] + "\n小满：" + row["assistant"],
                          "", (), datetime.fromisoformat(row["time"]), None, "personal")
                 for i, row in enumerate(history, 1))
    ranked = sorted(reader.rank(question, docs, datetime.fromisoformat(now)),
                    key=lambda hit: (hit.score, int(hit.id)), reverse=True)
    order = [int(hit.id) for hit in ranked]
    values = [(hit.id, float(hit.score).hex(), hit.candidate_only) for hit in ranked]
    key = json.dumps([archive["id"], archive.get("k")])
    assert key not in ranks
    ranks[key] = sha256(json.dumps(values).encode()).hexdigest()
    assert len(order) == len(set(order)) and all(1 <= i <= len(history) for i in order)
    recent, hits = [], []

    def prompt(chosen, latest):
        """功能名：按原顺序渲染。适用条件：同题的候选与近期记录。
        子功能：只拼接已可见轮次。不适用条件：不读取答案或标注来选材。
        """
        return render([history[i-1] for i in sorted(chosen)], [history[i-1] for i in sorted(latest)], now)

    for turn in range(len(history), max(0, len(history) - 6), -1):
        if len(prompt([], recent + [turn])) > 1400:
            break
        recent.append(turn)
    for turn in order:
        if turn not in recent and len(prompt(hits + [turn], recent)) <= 3200:
            hits.append(turn)
        if len(hits) == 20:
            break
    text = prompt(hits, recent)
    meta = dict(hits=hits, recent=recent, top20=order[:20], count=len(order), chars=len(text))
    assert all(value == archive["meta"][key] for key, value in meta.items()), archive["id"]
    assert sorted(hits + recent) == archive["used_turns"] and len(text) <= 3200
    assert text == archive["prompt"] and sha256(text.encode()).hexdigest() == archive["prompt_sha256"]
    return len(text)


def evidence(keys, contexts, items):
    """功能名：计算标注证据覆盖。适用条件：有证据位置的直接问答。
    子功能：对照最近轮次、相关排序与最终交付。不适用条件：无证据的题目不作遗漏。
    """
    result = {}
    for mode in ("prompt", "recent", "top20"):
        count = Counter()
        for key in items:
            expected = set(keys[key]["evidence_turns"] or [])
            if keys[key]["kind"] != "main" or not expected:
                continue
            row = contexts[key]
            seen = set(row["used_turns"] if mode == "prompt" else row["meta"][mode])
            count["all" if expected <= seen else "partial" if expected & seen else "miss"] += 1
        result[mode] = dict(count)
    return result


def verify(bench, sample, run, scores, reader):
    """功能名：复核直接问答与自然多轮。适用条件：冻结文件全部匹配。
    子功能：先检查各轮材料再复核旧答卷、误用及成本。不适用条件：不声称获得新模型成绩或测过完整题库。
    """
    sys.path.insert(0, str(bench / "harness"))
    from bench22 import natural, release, runner, scoring, systems

    dataset = bench / "dataset"
    sealed = dataset / "sealed"
    histories = release.load_histories(dataset)
    questions = index(release.jl(sealed / "exam-inputs.jsonl"))
    contexts, answers, reviews = [index(release.jl(run / f"sealed/{name}.jsonl")) for name in DIRECT]
    assert contexts.keys() == answers.keys() == reviews.keys() == set(sample["direct"])
    assert len(contexts) == len(sample["direct"]) == 68
    ranks = {}
    chars = 0
    for key in sample["direct"]:
        item = questions[key]
        assert "rubric" not in item and "reference_answer" not in item
        ctx = contexts[key]
        assert (ctx["persona"], ctx["cutoff_turn"]) == (item["persona"], item["cutoff_turn"])
        history = histories[item["persona"]][:item["cutoff_turn"]]
        assert not ctx["leak_turns_after_cutoff"] and len(history) == item["cutoff_turn"]
        chars += replay(reader, systems.render, history, item["question"], item["now"], ctx, ranks)
    print("PASS direct prompts", len(contexts), "characters", chars, flush=True)
    probes, marks = natural.load_natural(sealed, "sealed")
    chosen = index([row for row in probes if row["id"] in sample["natural"]])
    turns, judges = [index(release.jl(run / f"natural-sealed/{name}.jsonl"), ("id", "k")) for name in NATURAL]
    assert len(chosen) == len(sample["natural"]) == 56 and chosen.keys() == set(sample["natural"])
    assert turns.keys() == judges.keys() and len(turns) == 99
    total = count = 0
    for key, item in chosen.items():
        history = histories[item["persona"]][:item["cutoff_turn"]] + (item.get("tail") or [])
        for step, cue in enumerate(item.get("script") or [item["probe"]]):
            row = turns[key, step]
            assert row["visible_until"] == len(history) and not row["leak_turns_after_visible"]
            assert (row["user"], row["time"], row["persona"]) == (cue["user"], cue["time"], item["persona"])
            total += replay(reader, systems.render, history, cue["user"], cue["time"], row, ranks)
            count += 1
            # 仅在当前提示通过复核后，才把该轮旧答加入下一轮的可见历史。
            history.append(dict(cue, assistant=row["answer"]))
    assert count == len(turns) and scores["checked_prompts"] == count + len(contexts)
    print("PASS natural prompts", len(chosen), "scripts", count, "turns", total, "characters", flush=True)
    keys = index(release.jl(sealed / "answer-key.jsonl"))
    delivery = evidence(keys, contexts, sample["direct"])
    assert all(scores["evidence"]["both"][k] == v for k, v in delivery.items())
    passed = {}
    for key, review in reviews.items():
        answer = answers[key]
        assert not answer["leak_turns_after_cutoff"] and answer["prompt_sha256"] == contexts[key]["prompt_sha256"]
        assert review["answer_sha256"] == sha256(answer["answer"].encode()).hexdigest()
        assert review["judge_prompt_sha256"] == runner.JUDGE_SHA
        passed[key] = scoring.judge_pass(review["judge"])
        assert passed[key] == review["pass"]
    direct = {}
    for persona, old in scores["direct"].items():
        batch = [dict(keys[k], **questions[k]) for k in sample["direct"] if questions[k]["persona"] == persona]
        units = scoring.build_units(batch)
        score = scoring.board_scores(units, passed)["A"]
        ok = sum(scoring.unit_pass(u, passed) for u in units)
        answers_ok = sum(passed[q["id"]] for q in batch)
        assert len(units) == old["n_units"] and round(score, 2) == old["A"]
        assert ok == old["passed_units"] and answers_ok == old["passed_answers"]
        direct[persona] = dict(score=score, units=len(units), passed=ok, answers_ok=answers_ok)
    for (key, _), row in judges.items():
        assert row["judge_sha"] == natural.JUDGE_SHA
        assert row["score"] == natural.turn_score(marks[key], row["judge"])
    summary, individual = natural.aggregate(list(chosen.values()), marks,
        [judges[k] for k in sorted(judges)], [turns[k] for k in sorted(turns)])
    assert individual.keys() == chosen.keys()
    for name in ("A_nat", "recall_rate", "restraint_rate", "fabrication_rate"):
        assert abs(summary[name] - scores["natural"][name]) < 1e-8
    weighted = (sum(x["score"] for x in direct.values()) + 2 * summary["A_nat"]) / 4
    assert abs(weighted - scores["weighted_A"]) < 1e-8
    misuse = {name: sum(bool(row["judge"][name]) for row in reviews.values())
              for name in ("forbidden_hit", "tempting_hit", "unknown_asserted")}
    mistakes = {name: sum(bool(row["judge"][name]) for row in judges.values())
                for name in ("forbidden_recalled", "fabrication_raw", "fabrication")}
    assert mistakes["fabrication"] == scores["natural"]["confirmed"]
    print(json.dumps(dict(delivery=delivery, archived_direct=direct, direct_flags=misuse,
                          natural_flags=mistakes, archived_natural=summary["A_nat"],
                          archived_weighted=weighted, archived_cost_cny=scores["meter"]["meter"],
                          archived_calls=scores["meter"]["calls"], new_calls=0, new_cost_cny=0), sort_keys=True))
    return ranks


def main():
    """功能名：运行同题复核。适用条件：本机有官方数据、抽测目录及旧评分。
    子功能：冻结与复跑分开执行，隔离实例只加载阅读器。不适用条件：不导入个人库或生成新答卷。
    """
    if not __debug__:
        raise SystemExit("验收需要启用断言")
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("bench", "archive", "lock"):
        parser.add_argument(name, type=lambda p: Path(p).resolve())
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--baseline", type=Path, help="只读的旧版可信检出，用原引擎生成分值基线")
    parser.add_argument("--ranks", type=Path, help="旧引擎写出逐轮有序分值摘要，候选逐轮核对")
    args = parser.parse_args()
    sys.addaudithook(offline)
    sample = read(args.archive / "sample.json")
    run = args.archive / "runs/bench22/sample/dev10"
    hashes = freeze(args.bench, args.archive, sample, run)
    if args.freeze:
        with args.lock.open("x", encoding="utf8", newline="\n") as handle:
            json.dump(hashes, handle, indent=2, sort_keys=True)
    assert read(args.lock) == hashes
    print("archive", sha256(args.lock.read_bytes()).hexdigest(), "sample", hashes["sample.json"], flush=True)
    if args.freeze:
        return
    with TemporaryDirectory() as tmp:
        if args.baseline:
            root = args.baseline.resolve()
            sys.path.insert(0, str(root))
            from lingshu.plugins import search
            assert Path(search.__file__).resolve().is_relative_to(root / "lingshu")
            reader = search.builtins("related").readers["diary"]
        else:
            from lingshu.adapters.instance import open_instance
            from lingshu.persona import Persona
            app = Persona(open_instance(Path(tmp), create=True))
            reader = app.engine.registry.readers["diary"]
        ranks = verify(args.bench, sample, run, read(args.archive / "scores.json"), reader)
    if args.ranks:
        if args.baseline:
            with args.ranks.open("x", encoding="utf8", newline="\n") as handle:
                json.dump(ranks, handle, sort_keys=True)
        assert ranks == read(args.ranks)
        print("PASS ranked IDs, exact scores and candidate flags", len(ranks),
              sha256(args.ranks.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
