"""独立复用 1.1.3 发布时的固定样本。核对场次正确性，不计性能。"""
from datetime import datetime, UTC
from hashlib import sha256
import itertools
import json
import random

from lingshu.adapters.persona_materials import notes
from lingshu.kernel.parts import Document
from lingshu.plugins import term_search

HASH = "9b9c2798bec93a7962f02469c92bcf07dfa99223959c748ef6f282d5cf83dc22"
EVENTS = (("航模赛", "模型飞机比赛"), ("手工坊", "手工制作训练"), ("青瓷展", "青花瓷器展览"),
          ("越野跑", "山地越野跑步"), ("风筝会", "春季风筝交流会"), ("读书会", "少年阅读活动"),
          ("弓箭课", "射箭练习课"), ("天文营", "夜间观星营地"))


def materials():
    """功能名：按原次序重建活动和问题。适用条件：固定样本摘要与原版相同。
    子功能：64 个地区各八项活动各八场，按固定种子抽 24 与 32 组。不适用条件：不载入真实数据。
    """
    regions = list(dict.fromkeys(a + b for a in "柳云木平朔岛云泉玉" for b in "台帆涧堤堡桥港渡"))
    axes = list(itertools.product(regions, range(len(EVENTS)), range(1, 9)))
    assert len(axes) == len(set(axes)) == 4096
    rng = random.Random(20270101)
    rng.shuffle(axes)
    docs = []
    for place, e, n in axes:
        title, body = EVENTS[e]
        gate = rng.choice("东南西北") + str(rng.randrange(10, 98))
        docs.append((f"{place}{title}通知", f"{place}第{n}场{body}，集合地点为{gate}门，签到码{rng.randrange(1000000, 9999999)}。"))
    assert sha256(json.dumps(docs, ensure_ascii=False).encode()).hexdigest() == HASH
    return docs, axes, rng.sample(range(4096), 56)


def questions(axes, sample):
    """功能名：复用两组次序和活动别名对照。适用条件：索引与原件已核实。
    子功能：活动和地区在序数两侧或之前。不适用条件：不确认活动别名等价。
    """
    for i, idx in enumerate(sample):
        place, e, n = axes[idx]
        for kind in (("中文", "数字", "别名") if i < 24 else ("中文", "数字")):
            num = str(n) if kind == "数字" else "一二三四五六七八"[n-1]
            event = EVENTS[e][int(kind != "别名")]
            query = (f"{place}第{num}场{event}的碰头地点" if i < 24
                     else f"我要参加{place}的{event}，第{num}场到哪儿集合？")
            yield idx, kind, query


def rank():
    """功能名：原始双字与场次修正对照。适用条件：不经助手的同一份固定原件。
    子功能：对比全部候选、标志、上限、唯一首位。不适用条件：不测端到端。
    """
    docs, axes, sample = materials()
    at = datetime(2027, 1, 1, tzinfo=UTC)
    items = tuple(Document(str(i), "message", t, b, "", (), at, None, "personal") for i, (t, b) in enumerate(docs))
    counts = {}
    for index, kind, query in questions(axes, sample):
        old = term_search.anchored(query, items, at)
        new = term_search.word_anchored(query, items, at)
        assert [(m.id, m.candidate_only) for m in old] == [(m.id, m.candidate_only) for m in new]
        assert all(a.score <= b.score <= a.score + 1 for a, b in zip(old, new, strict=True))
        if kind != "中文":
            assert old == new
        winners = sorted(new, key=lambda m: -m.score)
        hit = winners[0].id == str(index) and winners[0].score > winners[1].score
        if kind == "中文":
            assert hit, query
        key = kind + ("24" if index in sample[:24] else "32")
        counts[key] = counts.get(key, 0) + int(hit)
    print("rank", HASH, counts, flush=True)


def host(c):
    """功能名：在同样的大样本上端到端确认首件。适用条件：临时人格的两个真实宿主依次执行。
    子功能：核对中文数字两组的完整正文、原始编号和地点。不适用条件：不以别名作为准确命中。
    """
    docs, axes, sample = materials()
    with c.owner.store.lock:
        ids = notes(c.owner, [("diary", t, b) for t, b in docs], "独立活动",
                    labels=[("合成活动原件", "raw")] * len(docs))
    totals = {"中文": 0, "数字": 0, "别名": 0}
    for i, kind, q in questions(axes, sample):
        row = c.one(query=q, limit=1, cross=True, channel="raw")
        if kind == "别名":
            assert row.get("reference_only") and not row["session"]["current"], q
        else:
            assert row["id"] == ids[i] and (row["title"], row["content"]) == docs[i], (q, row["content"])
            assert row["session"]["current"] and set(row["session"]["checks"].values()) == {"一致"}
        totals[kind] += 1
    assert totals == {"中文": 56, "数字": 56, "别名": 24}
    print("4096 fixed", HASH, totals, flush=True)


if __name__ == "__main__":
    rank()
