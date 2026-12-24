"""从检索、日期及对话测试中采集可复现的输入和原版返回值。"""
from contextlib import ExitStack
from dataclasses import asdict, is_dataclass
from datetime import date, datetime
from functools import wraps
import json
import sys
import unittest
from unittest.mock import patch

from verify_native_workflows import ROOT, TraceResult, current
from lingshu.plugins import _chat_index, chat_dates, chat_recall, turn_signals
from lingshu.plugins.recall_cues import CueQuery
from lingshu.plugins import _chat_attention as attention, _chat_association as associations
from lingshu.plugins import _chat_lookup as lookup

TESTS = (
    "test_compound_recall", "test_recall_cues", "test_context_review",
    "test_chat_budget", "test_chat_lookup", "test_chat_recall",
    "test_turn_session", "test_turn_window", "test_activation",
    "test_turn_sizes", "test_lingshu_recall", "test_context_recall",
    "test_context_recall_policy", "test_shared_recall", "test_project_recall",
)


def encode(x):
    """功能名：测试数据转码。适用条件：有序参数和日期。
    子功能：将不可变集合排序并还原字段。不适用条件：不接收回调、用户身份或持久连接。
    """
    if is_dataclass(x):
        return asdict(x)
    if isinstance(x, (date, datetime)):
        return x.isoformat()
    if isinstance(x, (set, frozenset)):
        return sorted(x)
    raise TypeError(type(x))


def capture():
    """功能名：记录检索基线。适用条件：脚本内启动的指定合成测试。
    子功能：只追踪明确输入和输出，重复题目合并到一组。不适用条件：不进入用户资料库。
    """
    entries = {}
    grouped = {}
    init, score = CueQuery.__init__, CueQuery.score
    signal = turn_signals.interpret
    dates = chat_dates.cues
    read = chat_recall.Conversation._read

    def save(kind, data, *, dedupe=True):
        """功能名：保留一种测试输入。适用条件：可传输的合成数据。
        子功能：保存首次出现的位置。不适用条件：不重复存储相同大样本。
        """
        out = json.dumps(data, default=encode, ensure_ascii=False, separators=(",", ":"))
        entries.setdefault((kind, out, 0 if dedupe else len(entries)), current.get())

    @wraps(init)
    def query(q, phrase):
        """功能名：还原原始提问。适用条件：原版线索检索器。
        子功能：仅加测试标识。不适用条件：不改写检索器的计算字段。
        """
        init(q, phrase)
        q.original_phrase = phrase

    @wraps(score)
    def measure(q, body, filing, *, labels=()):
        """功能名：记录命中。适用条件：旧版已计算得分。
        子功能：合并同一查找的索引和扫描两条路径。不适用条件：不解释原件身份。
        """
        result = score(q, body, filing, labels=labels)
        group = grouped.setdefault((current.get(), q.original_phrase), {})
        group[(body, filing, labels)] = result
        return result

    @wraps(signal)
    def interpret(message):
        """功能名：记录话题信号。适用条件：合成单轮输入。
        子功能：保留分句与静默条件。不适用条件：不创建检索记录。
        """
        result = signal(message)
        save("signal", dict(query=message, result=result))
        return result

    @wraps(dates)
    def cues(user, spoken, assistant="", calendar=None):
        """功能名：记录日期提示。适用条件：合成发言与本地日期。
        子功能：记录普通农历回调返回的指定日期。不适用条件：不推算测试以外的农历。
        """
        calls = []

        def lunar(*args):
            """功能名：观测测试回调。适用条件：显式传入。
            子功能：记住参数与换算结果。不适用条件：不在缺失时生成映射。
            """
            out = calendar(*args)
            calls.append([*args, out])
            return out

        result = dates(user, spoken, assistant, lunar if calendar is not None and callable(calendar) else calendar)
        save("dates", dict(query=dict(user=user, spoken=spoken, assistant=assistant,
                                      lunar=calls), result=result))
        return result

    @wraps(read)
    def recall(c, binding, question, **kw):
        """功能名：记录读取前缀。适用条件：标准会话和显式提问。
        子功能：现场对话与历史分开，保留每种预算的完整结果。不适用条件：不序列化未知换算器。
        """
        before = c._index.rows[1:]
        result = read(c, binding, question, **kw)
        if c._lunar is None and c._binding == binding and (before or kw.get("recent")):
            mirror = chat_recall.Conversation("synthetic")
            mirror.extend("synthetic", (*before, *kw.get("recent", ())))
            ix = mirror._index
            q = _chat_index.Query.parse(question, kw["now"], len(before))
            due = ix.due(q)
            args = dict(history=before, question=question, **kw)
            plan = attention.plan(ix, q, kw["max_chars"])
            save("due", dict(query=args, result=dict(plan=plan, calendar=attention.calendar_only(ix, q))))
            other = chat_recall._other(ix, q, plan[4])
            if plan[6]:
                other = other[:24]
            chosen, held, disputes = associations.choose(ix, q, other, automatic=plan[6] or bool(plan[4]))
            save("association", dict(query=args, result=dict(order=other, chosen=list(chosen.items()),
                                                             held=held, disputes=disputes)))
            ranked = lookup._rank(ix, q)
            save("lookup", dict(query=args, result=dict(order=ranked, events=lookup._events(ix, q, ranked))))
            save("index", dict(query=dict(history=before, question=question, **kw),
                               result=dict(due=due, matches=ix.matches(q),
                                           aliases=ix.aliases(q), rank=ix.rank(q, due))))
        if c._lunar is None:
            save("chat", dict(query=dict(history=before, question=question,
                                         stale=c._binding != binding, **kw), result=result))
        return result

    modules = sys.argv[1:] or TESTS
    if not all(name in TESTS for name in modules):
        raise ValueError("只能选择已登记的仓库测试")
    with ExitStack() as stack:
        for obj, field, adapter in (
            (CueQuery, "__init__", query), (CueQuery, "score", measure),
            (turn_signals, "interpret", interpret), (_chat_index, "interpret", interpret),
            (chat_dates, "cues", cues), (chat_recall, "cues", cues),
            (chat_recall.Conversation, "_read", recall),
        ):
            stack.enter_context(patch.object(obj, field, adapter))
        suite = unittest.defaultTestLoader.loadTestsFromNames(modules)
        result = unittest.TextTestRunner(resultclass=TraceResult, verbosity=0).run(suite)
    folder = ROOT / ".work"
    folder.mkdir(exist_ok=True)
    with (folder / "recall.jsonl").open("w", encoding="utf8") as stream:
        for (case, phrase), group in grouped.items():
            data = {"case": case, "action": "cue", "query": phrase,
                    "result": [[*k, v] for k, v in group.items()]}
            print(json.dumps(data, default=encode, ensure_ascii=False, separators=(",", ":")), file=stream)
        for (kind, raw, _), case in entries.items():
            print(json.dumps(dict(case=case, action=kind, **json.loads(raw)),
                             ensure_ascii=False, separators=(",", ":")), file=stream)
    print(f"检索题 {len(grouped)} 组，命中判定 {sum(map(len, grouped.values()))} 次，其他对话请求 {len(entries)} 次。")
    return result.wasSuccessful()


if __name__ == "__main__":
    sys.exit(0 if capture() else 1)
