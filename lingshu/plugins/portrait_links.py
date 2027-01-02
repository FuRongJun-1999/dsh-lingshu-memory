"""统一展示联系人关系。归并只在当前已经获准查看的来源之内发生。"""
from __future__ import annotations

import re

from .portrait_safety import relation_key


def original_matter(d, ref, *, through=None):
    """功能名：定位建立关系时的事项。适用条件：当前仍可查看原件。
    子功能：新登记以业务范围为准，历史按当时位置回查。不适用条件：不通过旧位置授予读权。
    """
    root = d.roots.get(ref, ref)
    current = d.placement(root)["matter"]
    versions = [v for v in d.book.history.get(("record", root), ())
                if v["values"].get("matter") and (not through or v["at"] <= through)]
    if not versions:
        return current
    initial = versions[-1 if through else 0]["values"]["matter"]
    return initial if initial in d.matters else current


def key_for(row):
    """功能名：核对同一段关系。适用条件：端点已还原为当前联系人编号。
    子功能：同段判断使用逻辑事项及方向。不适用条件：不用于识别人本身。
    """
    return relation_key(row["left"], row["right"], row["label"], row["symmetric"],
                        row.get("relation_matter", row["matter"]))


def confirmed(d, row):
    """功能名：检查双方关系的承认依据。适用条件：已核验同范围内的来源。
    子功能：客观身份、方向和相互承认分别判断，评价、愿望和传言不作承认。不适用条件：不据此认证真人。
    """
    if row["origin"] in ("third_party", "inference") or row.get("check"):
        return False
    if row["origin"] == "legacy":
        return row.get("verified", False)
    if row["label"] not in ("朋友", "好友", "好朋友", "挚友", "闺蜜", "恋人", "情侣"):
        return True
    # 本人明确说「我的朋友」只保留一条指向讲述者的原话，不补对方的表态。
    if not row["symmetric"]:
        return row.get("right") == "speaker.user" and row.get("automatic") and not row.get("maintained")
    names = (row["left_label"], "我" if row["right"] == "speaker.user" else row["right_label"])
    if names[0] == names[1]:
        return False
    label = re.escape(row["label"])
    for src in row["sources"]:
        note = d.view.live.get(src["id"])
        if not note or note.origin == "retold":
            continue
        for phrase in re.split(r"[。；;！!？?\n]", note.body):
            if re.search(r"听说|据说|有人说|转述|传闻|希望|想要|想成为|单方|觉得|推测|认为|不|没有|拒绝|可能|假如|若是|如果|比如|例如|虚构|并非", phrase):
                continue
            for left, right in (names, names[::-1]):
                pair = re.escape(left) + r"(?:和|与|跟|、)(?:那位|之前的|上次的|刚才说的)?" + re.escape(right)
                if re.search(pair + r"(?:双方|两人|二人|彼此|相互|互相|都|共同|已经|已|确认|承认|认可|对方|正式|一直|互认|为|成为了?|是|成了){1,8}"
                             + label + r"(?=$|[，,、了])", phrase):
                    return True
    return False


def combine(d, rows):
    """功能名：将同段关系的独立依据集中展示。适用条件：已过滤无效、不可见及私有来源。
    子功能：保留作者、原号与各阶段，分开结束后的重建。不适用条件：不改写账本或抹去冲突。
    """
    visible, grouped = [], {}
    for row in rows:
        if row["kind"] != "relation":
            visible.append(row)
            continue
        grouped.setdefault(key_for(row), []).append(row)
    for group in grouped.values():
        phases = sorted({r["ended"] for r in group if r.get("ended")})
        stages = {}
        for row in sorted(group, key=lambda r: (r["at"], r["id"])):
            until = row.get("ended") or next((day for day in phases if day >= row["at"]), None)
            stage = stages.setdefault(until, [])
            stage.append(row)
        for until, stage in stages.items():
            agreed = [r for r in stage if confirmed(d, r)]
            chosen = next((r for r in (agreed or stage) if r.get("ended")), (agreed or stage)[0])
            row = dict(chosen, ended=until, recognized=bool(agreed))
            if not agreed:
                row["check"] = row.get("check") or "尚未核对双方的说法，仅作线索。"
            if len(stage) > 1:
                row["support"] = [dict(id=r["id"], author=r["author"], at=r["at"],
                                       origin=r["origin"], recognized=r in agreed) for r in stage]
                sources = {}
                for r in stage:
                    for source in r["sources"]:
                        if source["id"] not in sources or "content" in source:
                            sources[source["id"]] = source
                row["sources"] = list(sources.values())
            visible.append(row)
    return visible
