"""原件用途只供显示。两个保护标记分别从持有人登记读取，沿同一原件的合法修订承接。"""
from __future__ import annotations

import re

from ..kernel.model import check
from ..kernel.protection import flags, SERIES, LABELS


def purpose(n):
    """功能名：用通俗名称说明用途。适用条件：原件列表与详情。
    子功能：优先取明确的约定类别，区别长期要求与一次履行，其余沿用知识库或日记类别。不适用条件：不加权、改分类、推定保护或核实。
    """
    if n.kind in ("agreement", "promise"):
        return "约定"
    body = n.body[:180].strip()
    if n.kind in ("message", "claim", "event"):
        if re.search(r"(?:已(?:经)?|刚刚|刚才|按时)(?:交|提交|履行|完成|发送|办完|上交|兑现)", body):
            return "记录"
        if re.search(r"^(?:约定|以后都|今后都|每(?:个)?(?:周|星期|年|月|日|天|晚|次)|逢|定于每|双方同意)", body) or n.title.startswith("约定"):
            return "约定"
    if n.part == "library" and n.kind == "claim" and "自我" not in n.tags:
        return "重要知识"
    return "记录"


def show(directory, item):
    """功能名：显示原件约束。适用条件：本机工作台已取得该版可见性。
    子功能：单列用途、保护及可操作状态。不适用条件：不把历史或其他人格的标记用于现行原件。
    """
    note = directory.live[item].note
    chain = [r.note.id for r in directory.versions[item]]
    policy = flags(directory.book, chain)
    proof = directory.view.proofs.get(note.id)
    blocked = note.id in directory.view.disputes or item in directory.disputed
    protectable = (note.role == "normal" and note.kind in ("message", "event", "claim", "profile")
                   and note.id == chain[-1] and not note.archive_only and not note.against
                   and "自我" not in note.tags and not directory.inactive(directory.placement(item)["matter"])
                   and not blocked and policy is not None)
    reason = ""
    if blocked or proof and (proof.objections or proof.belief in ("conflict", "refuted")):
        reason = "存在不同说法，请先核对原文和反证。"
    elif note.complete:
        reason = "原件已有核对结果。" if proof and proof.use == "ready" else "请先核对当前原件的使用条件。"
    elif policy is None or policy["immutable"]:
        reason = "暂时无法核对保护状态。" if policy is None else "此原件不可覆盖，不能直接保存核实版本。"
    elif note.paths or "转述副本" in note.tags or note.origin not in ("observed", "stated"):
        reason = "请先核对直接来源。引用、推测或转述不能在这里确认。"
    elif not protectable or not proof or proof.use != "incomplete" or note.trial or not note.root:
        reason = "请从原件对应的事项或任务中核对。"
    label = ("已核实" if note.complete and note.id.startswith("desk.review.") and proof and proof.use == "ready"
             else "待核实" if not note.complete and not blocked else "")
    return dict(purpose=purpose(note), protection=policy, protectable=protectable,
                can_verify=not reason, verification=label, verify_reason=reason)


def mark(directory, params):
    """功能名：在持有人工作台保护或解除一项限制。适用条件：当前原件可用，原有状态已展示。
    子功能：一次只改一项，沿用整理预览、确认和修订历史。不适用条件：不接受模型操作、第三档权限或绕过错版。
    """
    check(directory.who is None and set(params) == {"operation", "target", "field", "value"}
          and type(params["value"]) is bool and type(params["field"]) is str
          and params["field"] in LABELS and type(params["target"]) is str, "arguments")
    target, field = params["target"], params["field"]
    item = directory.roots.get(target)
    check(item in directory.live and directory.live[item].note.id == target and directory.valid(item), "stale_target")
    seen = show(directory, item)
    check(seen["protectable"], "protected")
    chain = [r.note.id for r in directory.versions[item]]
    current = flags(directory.book, chain, watch=True)
    check(current is not None and current[field] is not params["value"], "stale_snapshot")
    text = ("设为" if params["value"] else "解除") + "「" + LABELS[field] + "」"
    current[field] = params["value"]
    record = dict(locator=dict(id=item, revision=len(chain)), **current)
    directory.book.put(SERIES, item, dict(edition=target, flags=record))
    directory.book.preview.extend([directory.live[item].note.title, text, "不改变核实状态、读写范围或原文。"])
    directory.book.receipt.update(record_id=item, edition=target)
