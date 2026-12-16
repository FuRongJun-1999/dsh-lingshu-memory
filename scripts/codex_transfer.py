"""六组研发接力实验的材料生成器。只处理随代码提供的合成事项。"""

import hashlib
import sqlite3
from contextlib import closing
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path

from lingshu.adapters.journal import MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Scope
from lingshu.kernel.ledger import canonical, loads
from lingshu.plugins.project_recall import recall
from lingshu.plugins.search import builtins, clean, tokens

AT = datetime(2026, 1, 2, 8, tzinfo=UTC)
MODES = ("empty", "history", "text", "vector", "studio", "assisted")
HERE = Path(__file__).resolve().parent


def scenarios():
    """功能名：读入三项业务和一份单条件变化的对照。
    适用条件：使用随程序提供的合成记录与对应的余弦分数文件。
    子功能：核对语料摘要、版本替换、四个题目和每个分数的对象与范围。
    不适用条件：不能混用其他语料的向量，也不接收外部会话文件。
    """
    raw = (HERE / "codex_transfer_cases.json").read_text("utf8")
    evidence = loads((HERE / "codex_transfer_scores.json").read_text("utf8"))
    if hashlib.sha256(raw.encode()).hexdigest() != evidence["sha256"]:
        raise ValueError("corpus_mismatch")
    source = loads(raw)
    if set(source["tasks"]) != {"A", "A2", "B", "C"} or set(evidence["scores"]) != set(
        source["tasks"]
    ):
        raise ValueError("task_set")
    cases = {}
    for name, data in source["tasks"].items():
        if "base" in data:
            key, revised = data["replace"]
            data = deepcopy(source["tasks"][data["base"]])
            (record,) = [item for item in data["log"] if item[0] == key]
            record[2] = revised
        ids = {r[0] for r in data["log"]}
        scores = evidence["scores"][name]
        if (
            len(ids) != len(data["log"])
            or len(ids) != 9
            or len(data["queries"]) != 4
            or len(scores) != 4
            or len(set(data["queries"])) != 4
        ):
            raise ValueError("case_shape")
        for row in scores:
            if set(row) != ids or not all(
                type(v) in (float, int) and -1 <= v <= 1 for v in row.values()
            ):
                raise ValueError("score_shape")
        cases[name] = dict(data, scores=scores, budget=source["budget"])
    return cases


def history(case, store):
    """功能名：把合成会话中已标明的动作顺序提交到工作台。
    适用条件：单项试验、空白存储，动作和直接引用由出题方事先给定。
    子功能：按原编号登记普通陈述、换版、反证、撤回和带依据的结论。
    不适用条件：没有从自然语言自动提取关系，不用于日常持有人授权。
    """
    reader = Engine(store, store.scope, builtins("exact"))
    if store.read().commits:
        raise ValueError("nonempty")
    for key, title, body, *links in case["log"]:
        op, target = links if links else ("add", None)
        if op not in {"add", "against", "change", "withdraw", "basis"}:
            raise ValueError("action")
        if op == "withdraw":
            change = Change("withdraw", target, utterance=body)
        else:
            note = Note(
                key,
                "library",
                "claim",
                title,
                body,
                case["scope"],
                AT,
                "message-" + key,
                paths=((target,),) if op == "basis" else (),
                against=(target,) if op == "against" else (),
            )
            change = (
                Change("change", target, note)
                if op == "change"
                else Change("add", note=note)
            )
        reader.submit(
            (change,), expected=store.read().head, token="step-" + key, known=AT
        )
    return reader


def text_hits(case):
    """功能名：建立中文双字全文检索对照。
    适用条件：本机 SQLite 提供 FTS5，材料和查询均为本实验固定短文本。
    子功能：标题、原话分别取相邻双字，按 BM25 取每题前两条，同分优先较新记录。
    不适用条件：不判断版本、反证、撤回或语义同义关系。
    """
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE VIRTUAL TABLE ft USING fts5(body)")
        for _, title, body, *_ in case["log"]:
            db.execute(
                "INSERT INTO ft VALUES (?)",
                (" ".join(sorted(tokens(title) | tokens(body))),),
            )
        found = set()
        for q in case["queries"]:
            expr = " OR ".join(
                '"' + token.replace('"', '""') + '"' for token in sorted(tokens(q))
            )
            for (idx,) in db.execute(
                "SELECT rowid FROM ft WHERE ft MATCH ? ORDER BY bm25(ft), rowid DESC LIMIT 2",
                (expr,),
            ):
                found.add(case["log"][idx - 1][0])
        return found


def ranked(scores, available):
    """功能名：在指定候选内排列语义相似度。
    适用条件：输入为已核对过编号的一行分数及允许的候选。
    子功能：按余弦值降序排列，同分以材料中的先后顺序逆序排定。
    不适用条件：不把分数当证据，不从候选之外加入原件。
    """
    recent_first = list(available)[::-1]
    return sorted(recent_first, key=scores.__getitem__, reverse=True)


def by_title(case, engine):
    """功能名：只为原题未命中的项寻找可能的真实标题。
    适用条件：本机固定合成账本、连续匹配、已知四题的本地语义分数。
    子功能：只在可读范围内选领先候选，按真实标题重查并核对来源、版本和整包字节数。
    不适用条件：不覆盖争议、多义和超额，不把语义联想直接升级为事实。
    """
    args = {"event": case["scope"], "now": AT, "max_bytes": case["budget"]}
    questions = case["queries"]
    packet = recall(engine, queries=questions, **args)
    if "results" not in packet:
        return packet
    view = engine.snapshot(Horizon(AT, AT))
    eligible = view.readable(case["scope"])
    pool = [row[0] for row in case["log"] if row[0] in eligible]
    queries = questions.copy()
    changes = {}
    for i, (outcome, scores) in enumerate(
        zip(packet["results"], case["scores"], strict=True)
    ):
        if outcome["status"] != "unknown":
            continue
        order = ranked(scores, pool)
        if not order or scores[order[0]] < 0.42:
            continue
        if len(order) > 1 and scores[order[0]] - scores[order[1]] < 0.03:
            continue
        title = view.live[order[0]].title
        if clean(title) not in {clean(x) for x in queries}:
            queries[i] = title
            changes[i] = order[0]
    if not changes:
        return packet
    expanded = recall(engine, queries=queries, **args)
    if "results" not in expanded:
        return packet
    if expanded.get("head") != view.head or view.head != packet["head"]:
        raise ValueError("changed")
    for i, item in enumerate(expanded["results"]):
        if i not in changes:
            if item != packet["results"][i]:
                return packet
        elif item.get("id") != changes[i] or item["status"] != "found":
            return packet
        else:
            item["related_title"] = item["query"]
            item["query"] = questions[i]
    return expanded if len(canonical(expanded).encode()) <= case["budget"] else packet


def materials(case, mode):
    """功能名：按同一字节上限生成六种材料。
    适用条件：同一业务的提问、消息、预算与向量分数在试验前已冻结。
    子功能：保留原语序和消息号，去重检索结果，逐条校验历史大小，工作台交付整组证据。
    不适用条件：只用于预先调阅的比较，不代表模型主动调用、全库导入或真实用户收益。
    """
    if mode not in MODES:
        raise ValueError("mode")
    if mode == "empty":
        return {}
    if mode in ("studio", "assisted"):
        e = history(case, MemoryStore(Scope("exercise", "owner")))
        if mode == "assisted":
            return by_title(case, e)
        return recall(
            e,
            event=case["scope"],
            queries=case["queries"],
            now=AT,
            max_bytes=case["budget"],
        )
    ids = [row[0] for row in case["log"]]
    selected = set(ids)
    if mode == "text":
        selected = text_hits(case)
    elif mode == "vector":
        selected = {key for s in case["scores"] for key in ranked(s, ids)[:2]}
    rows = []
    for key, title, body, *_ in reversed(case["log"]):
        if key in selected:
            trial = [{"id": key, "title": title, "body": body}, *rows]
            if len(canonical({"sources": trial}).encode()) <= case["budget"]:
                rows = trial
    return {"sources": rows}
