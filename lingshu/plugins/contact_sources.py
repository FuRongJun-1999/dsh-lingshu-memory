"""联系人和人物经历共用的原件资格检查，只消费本次视图。"""

from __future__ import annotations

SOURCE_KINDS = {
    ("contacts", "profile"),
    ("contacts", "agreement"),
    ("contacts", "preference"),
    ("contacts", "promise"),
    ("diary", "message"),
    ("diary", "event"),
    ("diary", "feedback"),
    ("library", "claim"),
}


def source_ok(view, id, matter):
    """功能名：判断一份原件能否作为指定事项的关系依据。
    适用条件：提供当前视图、来源编号和事项。
    子功能：按本次可读集合、事项、根记录标志及允许的部件和类别逐项核对。
    不适用条件：不采纳推断、其他事项或仅有地址的材料。
    """
    if id not in view.readable():
        return False
    n = view.live[id]
    return n.event == matter and n.root and (n.part, n.kind) in SOURCE_KINDS


def category(view, id, matter):
    """功能名：区分资料、承诺、互动和待核推断。
    适用条件：原件可能用于人物资料指针或经历展示。
    子功能：先按原件资格分类，再对推断单独核对事项、归档、完整性、反证和全部引用。
    不适用条件：推断只作带标记的线索，不能充当关系原件。
    """
    if source_ok(view, id, matter):
        n = view.live[id]
        if n.kind == "profile" and n.origin == "stated":
            return "profile"
        if n.kind == "promise":
            return "promise"
        return "interaction"
    n = view.live.get(id)
    if (
        n is not None
        and n.event == matter
        and not view.editions[id].archived
        and n.complete
        and not view.proofs[id].objections
        and n.origin == "inferred"
        and n.paths
        and all(source_ok(view, dep, matter) for dep in n.references)
    ):
        return "inference"
    return None
