"""从当前联系人视图提取图的最小数据，不推导额外的关系。"""

from __future__ import annotations
from .portrait_history import SELF
from .portrait_projection import token


def snapshot(index):
    """功能名：构造关系网与共同经历。适用条件：已用当前持有人或会话许可构造名录。
    子功能：复用双向来源、避免重复边、按同一事件合并参与者。不适用条件：不将转述或同场视作关系。
    """
    people = index.people
    nodes = {
        k: dict(
            id=k, code=index.codes[k], name=s.name, caption=s.caption, aliases=s.aliases
        )
        for k, s in index.cards.items()
    }
    links = {}
    events = {}
    entries = index.journal.entries()
    for k in index.cards:
        if k in people.cards:
            entries[k].extend(people.item(i) for i in people.members[k])
        from .portrait_links import combine
        for row in combine(index.d, entries[k]):
            if row["kind"] == "person_info":
                continue
            meta = {
                name: row.get(name) or ""
                for name in (
                    "at",
                    "when",
                    "time_label",
                    "place",
                    "path",
                    "state",
                    "topic",
                )
            }
            meta.update(
                source=k, entry=row["id"], proof=[s["title"] for s in row["sources"]]
            )
            if row["kind"] == "relation":
                if not row.get("recognized") or row["origin"] in ("inference", "third_party") or (
                    row["origin"] == "legacy" and not row["verified"]
                ):
                    continue
                if (
                    row["left"] == row["right"]
                    or row["left"] not in nodes
                    or row["right"] not in nodes
                    and row["right"] not in SELF
                ):
                    continue
                if row["right"] in SELF:
                    who = row["right"]
                    nodes[who] = dict(
                        id=who,
                        name=SELF[who],
                        caption="原话所指",
                        aliases=[],
                        speaker=True,
                    )
                links.setdefault(
                    row["id"],
                    dict(
                        **meta,
                        left=row["left"],
                        right=row["right"],
                        symmetric=row["symmetric"],
                        label=row["label"],
                        reverse=row.get("reverse"),
                        ended=row["ended"],
                        end_documented=row.get("end_documented", row.get("maintained") or not row.get("automatic")),
                    ),
                )
            elif row["kind"] == "experience" and row.get("joint", True):
                event = row.get("event_id") or token(
                    "event", row["sources"][0]["id"], row["topic"]
                )
                group = events.setdefault(event, dict(**meta, id=event, people={}))
                group["people"][k] = row["role"] or "原文提及"
    return dict(
        nodes=list(nodes.values()),
        links=list(links.values()),
        events=[r for r in events.values() if len(r["people"]) >= 2],
    )
