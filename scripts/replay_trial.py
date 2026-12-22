"""离线复核十一轮历史计分和 714 题显式材料，不发送数据或读取参考答案。"""

import argparse
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from lingshu.plugins.chat_recall import Conversation, Turn


def replay(folder):
    """功能名：复跑公开旧卷。适用条件：冻结题库。子功能：按人物隔离前缀并核对摘要。不适用条件：不生成答案。"""
    questions = [
        json.loads(s)
        for s in (folder / "exam-inputs.jsonl").read_text("utf8").splitlines()
        if s.strip()
    ]
    if len(questions) != 714 or len({q["id"] for q in questions}) != 714:
        raise ValueError("exam")
    prompts = []
    for key in ("P01", "P12", "P14", "P16", "P17", "P20"):
        raw = (folder / "histories" / (key + ".jsonl")).read_bytes()
        history = [json.loads(s) for s in raw.splitlines() if s.strip()]
        stream = Conversation(key)
        prev = 0
        for q in sorted(
            (r for r in questions if r["persona"] == key),
            key=lambda r: r["cutoff_turn"],
        ):
            stop = q["cutoff_turn"]
            if (
                not 0 < stop <= len(history)
                or sha256(raw).hexdigest() != q["history_sha256"]
            ):
                raise ValueError("history")
            if stop > prev:
                stream.extend(
                    key,
                    tuple(
                        Turn(r["轮次"], r["逻辑时间"], r["用户消息"], r["助手回复"])
                        for r in history[prev:stop]
                    ),
                )
                prev = stop
            out = stream.lookup(
                key, q["question"], now=datetime.fromisoformat(q["now"]), max_chars=3200
            )
            if len(out.prompt) > 3200 or any(n > stop for n in out.used_turns):
                raise ValueError("cutoff")
            prompts.append(out.prompt)
    digest = sha256(
        json.dumps(prompts, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    print(len(prompts), digest)
    if digest != "99c7f67ec79322304476833943e687e756e36b400505bb45604106b7942a019c":
        raise ValueError("material mismatch")


def main():
    """功能名：复算总分。适用条件：已公布分项。子功能：按权重汇总，可选重放。不适用条件：不重判。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exam", type=Path)
    args = parser.parse_args()
    # 按 README 列表排列。三项为已计入成本的短对话、长对话、自然对话分数。
    for name, short, long, natural in (
        ("tail16", 59.233134110997256, 64.51, 59.26146542561127),
        ("relaxed", 59.85313411099725, 63.35, 62.28943898115878),
        ("relaxed2", 58.94313411099725, 62.87, 61.130425489622624),
        ("relaxed3", 60.883134110997254, 63.56, 61.522362738230505),
        ("standard1", 59.07313411099725, 63.24, 60.15292372189987),
        ("standard2", 61.58313411099725, 62.38, 60.28288096313064),
        ("standard3", 59.68313411099725, 63.86, 60.13893207779894),
        ("guard1", 60.68313411099725, 61.79, 56.161727032988445),
        ("guard2", 61.28313411099725, 62.45, 56.78838803764202),
        ("guard3", 60.75313411099725, 64.29, 58.23706982602616),
        ("baseline", 42.439129859159365, 46.5, 61.13751907857287),
    ):
        print(name, f"{(short + long + 2 * natural) / 4:.6f}")
    for passed in (691, 690):
        print(passed, f"{passed / 714:.2%}")
    if args.exam:
        replay(args.exam)


if __name__ == "__main__":
    main()
