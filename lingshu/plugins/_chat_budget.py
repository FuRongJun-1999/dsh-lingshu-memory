"""对话材料档位与补证。只处理当前授权索引。"""

from bisect import bisect_left
from collections import defaultdict
from dataclasses import replace
from itertools import zip_longest
from math import log
import re
from types import MappingProxyType

from ..kernel.parts import Document
from ._chat_association import choose, restricted
from ._chat_attention import _EXPLICIT, _PEOPLE, plan
from ._chat_index import Query as TurnQuery
from ._chat_lookup import _events, _rank
from ._chat_terms import terms
from .search import builtins

BUDGETS = MappingProxyType({"low": 3200, "medium": 16000, "high": 32000})
RANKERS = builtins().readers


def priority(question, user, reply):
    """功能名：决定补哪句回复。适用条件：对应用户原件已选入。子功能：核实话题重叠、承诺及问句。不适用条件：不能充当执行回执。"""
    overlap = len(terms(question) & terms(reply + " " + user))
    reason = bool(
        re.search(
            "提醒|答应|记着|说好|设定|下次|叫我|我会|改成|承诺|约定|记住|我来|记下|别忘",
            reply,
        )
    )
    return (
        2 * min(5, overlap) + 3 * reason + bool(re.search("你|怎么|[?？]|帮我", user))
    )


_PERSON = re.compile(
    r"父亲|母亲|爸爸|妈妈|我爸|我妈|朋友|同学|同事|同桌|老师|主管|师傅|同伴|经理|客户|室友|老板|姐姐|妹妹|哥哥|弟弟|答应|说好|约好|喜欢|不吃|偏爱|过敏|爱喝"
)
_METHOD = re.compile(
    r"步骤|流程|要先|以后|每次|如果|方法|原因|下次|做法|注意|记住|必须|诀窍|经验|规则|规定|不能|用法|只要|教训|原来|发现|终于|上回"
)


def shelves(ix, q, query):
    """功能名：从可见发言索引临时找地址。适用条件：只有对话前缀。子功能：用三个已注册的检索器分路找经历、人物线索、方法出处。不适用条件：不建立联系人或发布知识，不将词面推断写到账本。"""
    anchors = sorted(
        (len(ix.posts[k]), k) for k in query.keys if len(k) > 1 and k in ix.posts
    )
    freq = defaultdict(float)
    for count, k in anchors[:32]:
        for i, u, a in ix.posts[k][-160:]:
            if i <= q.cut:
                freq[i] += (1 if u else 0.55) * log(
                    (q.cut + 1) / min(count + 0.5, q.cut + 1)
                )
    groups = defaultdict(list)
    for i in sorted(freq, key=lambda j: (-freq[j], -j))[:160]:
        if restricted(ix, i):
            continue
        s = ix.rows[i]
        # 检索投影只提供原件地址。角色及资格须重新在原轮上判断。
        group = (
            "contacts"
            if _PERSON.search(s.user)
            else "library"
            if _METHOD.search(s.user)
            else "diary"
        )
        kind = {"library": "method", "diary": "message", "contacts": "profile"}[group]
        groups[group].append(
            Document(str(i), kind, "", s.user, "", (), ix.time[i], None, "normal")
        )
    paths = []
    for part, docs in groups.items():
        hits = RANKERS[part].rank(query.text[:256], tuple(docs), q.at)
        chosen = sorted(hits, key=lambda h: (-h.score, -int(h.id)))
        paths.append([int(h.id) for h in chosen[:30]])
    return [j for row in zip_longest(*paths) for j in row if j]


def addresses(ix, q, items, base):
    """功能名：按当前话题寻找跨会话原件。适用条件：固定前缀。子功能：低频词、近况、多入口和同段经历合并。不适用条件：不把同时间或同词解释成同一事实。"""
    thread = " ".join(
        [ix.rows[i].user for i in range(max(q.cut + 1, len(ix) - 3), len(ix) + 1)]
        + [q.text]
    )
    query = TurnQuery.parse(thread, q.at, q.cut)
    branches = [ix.rank(q, items), _events(ix, query, _rank(ix, query))[:160]]
    rel = defaultdict(float)
    edges = defaultdict(float)
    prior = {}
    for i in range(max(1, q.cut - 55), q.cut + 1):
        prior[i] = (1 + ix.weight[i]) / (10 + q.cut - i)
    for rank, i in enumerate(dict.fromkeys(base[:12] + branches[1][:10])):
        if i > q.cut or restricted(ix, i):
            continue
        for j in (i + 1, i - 1, i + 2, i - 2, i + 3, i - 3):
            if (
                0 < j <= q.cut
                and abs(ix.rows[i].turn - ix.rows[j].turn) == abs(i - j)
                and abs((ix.time[i] - ix.time[j]).total_seconds()) <= 1800
            ):
                edges[j] += (1 + ix.weight[j]) / (6 + rank) / (1 + abs(i - j))
        for k, j in enumerate(ix.related(i, query.keys, 12)):
            if j <= q.cut:
                rel[j] += 1 / (rank + 5) / (k + 3)
        keys = sorted(
            (len(ix.posts[t]), t)
            for t in ix.tokens[i]
            if len(t) > 1 and 1 < len(ix.posts[t]) <= 60 and t in ix.rows[i].user
        )
        for count, t in keys[:12]:
            for j, u, _ in ix.posts[t]:
                if u and j <= q.cut and j != i:
                    rel[j] += (
                        (1 + ix.weight[j])
                        * log((len(ix) + 1) / count)
                        / (8 + rank)
                        / (count + 5)
                    )
    branches.extend(sorted(d, key=lambda i: (-d[i], -i)) for d in (rel, edges, prior))
    old = list(
        dict.fromkeys(
            base[:7]
            + [i for row in zip_longest(*branches) for i in row if i and i <= q.cut]
        )
    )[:280]
    episodes = defaultdict(float)
    for rank, i in enumerate(old[:65]):
        if restricted(ix, i):
            continue
        for j in range(max(i - 5, 1), min(q.cut, i + 5) + 1):
            if i == j or abs(ix.rows[i].turn - ix.rows[j].turn) != abs(i - j):
                continue
            age = abs((ix.time[i] - ix.time[j]).total_seconds())
            if age <= 2400:
                episodes[j] += (
                    (1 + ix.weight[j])
                    / (8 + rank)
                    / (1 + abs(i - j))
                    / (1 + age / 1800)
                )
    secondary = sorted(episodes, key=lambda i: (-episodes[i], -i))
    return list(
        dict.fromkeys(
            old[:14] + [j for row in zip_longest(old, secondary) for j in row if j]
        )
    )[:600]


def supplement(ix, q, found, max_chars, header):
    """功能名：按档位补全原话。适用条件：已核对主材料。子功能：补充材料前置，提醒与当前对话留在尾部。不适用条件：不补静默、争议或预算不足的结果。"""
    if found.status != "ready" or found.disputed_turns:
        return found
    lines = [header]
    space = max_chars - len(found.prompt)
    used = set(found.used_turns)
    replies = set()
    pending = []

    for turn in found.used_turns:
        i = bisect_left(ix.rows, turn, 1, q.cut + 1, key=lambda v: v.turn)
        if i > q.cut:
            continue
        row = ix.rows[i]
        if row.turn not in used or not row.assistant:
            continue
        if row.user + "\n我答：" + row.assistant in found.prompt:
            replies.add(row.turn)
        elif not restricted(ix, i):
            pending.append((priority(q.text, row.user, row.assistant), i))
    for _, i in sorted(pending, reverse=True):
        row = ix.rows[i]
        extra = "\n〔第" + str(row.turn) + "轮，助手回复〕" + row.assistant
        if len(extra) > space:
            continue
        space -= len(extra)
        lines.append(extra)
        replies.add(row.turn)
    if space > 90:
        thread, asking, _, quiet, items, _, _ = plan(ix, q, max_chars)
        if not quiet and (
            asking
            or _PEOPLE.search(thread)
            or _EXPLICIT.search(thread)
            or q.past
            or items
            or len(ix) > q.cut
        ):
            query = TurnQuery.parse(thread, q.at, q.cut)
            plain = [
                j for j in ix.matches(query) if j <= q.cut and not restricted(ix, j)
            ][:90]
            for phase in range(2):
                if space < 32:
                    break
                extra_order = (
                    plain
                    if phase == 0
                    else [i for i in shelves(ix, q, query) if i not in plain]
                )
                # 新地址只用于补证，保留原有材料。每个入口可指向同段事件的解释。
                others = []
                for i in extra_order[:35]:
                    for j in (
                        *ix.related(i, query.keys, 6),
                        i - 1,
                        i + 1,
                        i - 2,
                        i + 2,
                    ):
                        if 0 < j <= q.cut and not restricted(ix, j):
                            if abs(j - i) <= 2 and (
                                abs((ix.time[j] - ix.time[i]).total_seconds()) > 1800
                                or abs(ix.rows[j].turn - ix.rows[i].turn) != abs(j - i)
                            ):
                                continue
                            others.append(j)
                candidates = list(dict.fromkeys(extra_order + others))
                _, held, disputed = choose(ix, q, candidates, automatic=True)
                for i in candidates:
                    row = ix.rows[i]
                    if i in held or i in disputed or restricted(ix, i):
                        continue
                    extra = ""
                    if row.turn not in used:
                        extra = f"\n〔第{row.turn}轮，{row.time}，用户〕" + row.user
                    if row.assistant and row.turn not in replies:
                        extra += f"\n〔第{row.turn}轮，助手回复〕" + row.assistant
                    if not extra:
                        continue
                    if len(extra) > space:
                        continue
                    lines.append(extra)
                    space -= len(extra)
                    used.add(row.turn)
                    if row.assistant:
                        replies.add(row.turn)
    lines.append(found.prompt[len(header) :])
    return replace(found, prompt="".join(lines), used_turns=tuple(sorted(used)))
