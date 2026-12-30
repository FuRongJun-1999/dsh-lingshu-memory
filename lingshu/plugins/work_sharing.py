"""人工分享只保留选中正文及可读的来源类型。不给副本建立跨库引用。"""

from __future__ import annotations

from .planning_rules import TASK_STATES

PARTS = {
    "derived": "原为提炼",
    "diary": "原为日记",
    "library": "原为知识",
    "contacts": "原为联系人记录",
    "self": "原为自我记录",
    "plan": "原为任务",
}
STATUS = {k: "原任务" + v for k, v in TASK_STATES.items()}
STATUS["unknown"] = "原任务状态待核对"


def receipt(note):
    """功能名：识别人工分享的独立副本。适用条件：读取已保存的标签。
    子功能：只承认固定的种类和状态，保留中文说明。不适用条件：无标签的旧件不猜测来源或原任务是否完成。
    """
    if "人工分享" not in note.tags:
        return {}
    kind = next((k for k, label in PARTS.items() if label in note.tags), None)
    state = next((k for k, label in STATUS.items() if label in note.tags), None)
    if state:
        kind = "plan"
    if not kind:
        return {}
    result = dict(shared_from=kind, share_label=PARTS[kind])
    if state:
        result.update(shared_state=state, share_label=STATUS[state])
    return result


def secondary(note):
    """功能名：识别转述性副本。适用条件：接收方修订或查验该副本。
    子功能：任务和提炼标记不因本地修订而失去效力。不适用条件：不扩大继承材料的写权限。
    """
    return receipt(note).get("shared_from") in ("plan", "derived")


def describe(note, card):
    """功能名：为人类确认提供独立副本的原类别。适用条件：已选中可分享资料。
    子功能：优先保留副本自带说明，标出提炼、原任务状态和普通记录。不适用条件：不复制原库中的人名、指针、关系或排期字段。
    """
    old = receipt(note)
    if old:
        return old
    if card or note.kind == "goal":
        state = card["state"] if card else "unknown"
        return dict(shared_from="plan", shared_state=state, share_label=STATUS[state])
    kind = "derived" if not note.root else "self" if "自我" in note.tags else note.part
    return dict(shared_from=kind, share_label=PARTS[kind])
