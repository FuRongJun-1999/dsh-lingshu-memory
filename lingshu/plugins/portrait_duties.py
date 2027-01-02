"""只在原话成立的场合显示分工。历史原件始终保留。"""
from __future__ import annotations

import re

ACTION = re.compile(r"(?:负责|承担|主导|担任|接手|主持|主管)(?:了|起|的是)?([^，,。；;！!？?、\n]{1,36})")
TRANSFER = re.compile(r"改由|改为由|转交给|改交给|换成|改为|转由|接替|接手")
DOUBT = re.compile(r"尚待|待定|未定|待确认|猜测|推测|如果|假如|据称|听说|转述|据说|传言|有人说|也许|似乎|大概|可能|或许|是否|能否|好像|据传|[？?]|吗$")
PAST = re.compile(r"以前|之前|原先|当年|去年|过去|从前|上次|上周|曾经|曾负责|曾担任|原来|已经卸任")
DENIED = re.compile(r"并非|不是|并未|并不|不归|不再|不会|未曾|不属于|与.{0,12}无关|没(?:有|能)?|无需|不用|拒绝|否认|取消|作废|不负责|未负责|并无|不承担|不担任|不愿")
INTENT = re.compile(r"(?:打算|愿意|希望|想要|想|拟|计划|准备|建议|考虑|应当|将来|可能要|愿|有意)(?:来|去|由|让|要|主动|担任|负责|承担)|自荐")
ABILITY = re.compile(r"(?:能|可以|能够|有能力|擅长|适合|有资格)(?:够|来|去|胜任|独立)?(?:负责|承担|担任|主导|主持|接手)|有能力|具备.{0,10}能力")


def condition(text):
    """功能名：区分分工是否成立。适用条件：已限定到同一人的分句及引语背景。
    子功能：既看动作前也看动作后，识别否定、转述、历史、能力和意向。不适用条件：不通过词语判断权限。
    """
    if not ACTION.search(text):
        return ""
    for pattern, mark in ((DENIED, "已否定"), (DOUBT, "待核对"), (PAST, "过去"),
                          (INTENT, "意向"), (ABILITY, "能力")):
        if pattern.search(text):
            return mark
    return ""


def reassigned(output, dated, index):
    """功能名：处理明确改派。适用条件：已按实际时间排好的同一事项、同一职责。
    子功能：只将有明确替代证据的旧职责标为历史，保留其他分工和所有原件。不适用条件：不覆盖手工关系、待核对线索和别的事项。
    """
    current = {}
    events = {}
    for person, entries in output.items():
        for row in entries:
            if row["kind"] in ("experience", "person_info") and row["origin"] == "observed":
                events.setdefault((row["event_id"], person), []).append(row)
    from ..kernel.ledger import digest
    for _, paper, num, line, names, _, _ in dated:
        event = "event." + digest([paper.root, num])[:32]
        matter = index.d.placement(paper.root)["matter"]
        for person in set(names.values()):
            entries = events.get((event, person), ())
            for row in entries:
                text = row["statement"]
                match = ACTION.search(text)
                if not match or row.get("check") or condition(text):
                    continue
                slot = (matter, match[1].strip().removesuffix("工作").removesuffix("的"))
                owners = current.setdefault(slot, {})
                if TRANSFER.search(text) or (len(set(names.values())) == 1 and TRANSFER.search(line)):
                    for other in list(owners):
                        if other != person:
                            for previous in owners.pop(other):
                                previous.update(historical=True, duty_state="已改派", replaced_by=event)
                owners.setdefault(person, []).append(row)
