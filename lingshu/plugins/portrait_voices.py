"""说话人、原话的对象与实际经历。只生成阅读提示，不把转述当作命令。"""
from __future__ import annotations

import re

SPEECH = re.compile(r"(?:说(?:过|道)?|提到|转述|写道|表示|告诉我|介绍|称|指出)[，,：: ]*[“「『‘\"]?$")
RELAY = re.compile(r"^(?:说|转述|提到|告诉我|称|表示|写道|听说|介绍|说过|说到)[，,：: ]*[“「『‘\"]?$")
AMBIGUOUS = re.compile(r"(?:告诉|通知|提醒|转告|问|对|向|跟).{1,20}?(?:说|表示)?[，,：: ]*[他她](?!们)")
SELF = re.compile(r"(?:告诉|提醒|转告|对|向|跟).{1,20}?(?:说|表示)?[，,：: ]*自己")
COMMAND = re.compile(r"记住|建卡|建档|忘记|删除记忆|改变人格|修改人格|批准|切换权限")
INDIRECT = re.compile(r"(?:让|要|要求|叫|嘱咐|托|请|命令|委托|希望)(?:我|我们|(?:这位)?助手|灵枢|AI|他|她)(?:去|帮忙|帮他|替他|帮她|替她|一定要|务必|帮我|替我|把|先){0,3}")
NEW_SUBJECT = re.compile(
    r"^(?:隔壁|对面|旁边|楼上|楼下|邻居|另一方|那边|团队|校方|大家|有人|他们|她们|我们|对方|我方|对手|主办方|群里|现场人员|[一-龥A-Za-z0-9]{1,10}(?:部门|团队|小组|代表|公司|同事|老师|人员|负责人|单位|组织|班级|工作室|项目组|委员会))"
)
CONTINUES = re.compile(
    r"^(?:他|她|其本人|本人|自己|还|也|又|并|就|已经|已|继续|仍|随后|接着|然后|最后|最终|终于|按时|如期|未|没|不|独自|一起|共同|亲自|决定|告诉|参加|完成|提交|交付|负责|答应|去了|去|住|搬|喜欢|擅长|准备|计划|过敏|约定|承诺|延期|取消|到场|出席|当选|收到|发来|改为|交了|写了|补交|返回|回到|在|于)"
)


def switch_subject(part):
    """功能名：辨认没有姓名的换人。适用条件：前一句已经定位到具体人物。
    子功能：核对地点、机构与新主语，保留连续行为。不适用条件：不从未知名词造人物。
    """
    start = re.sub(r"^(?:当天|今天|昨天|明天|次日|第二天|过后|随后|然后|后来|当晚|接着|最后|但是|不过|同时|早上|下午|晚上|又|还|也|并)+[，, ]*", "", part)
    if NEW_SUBJECT.match(start):
        return True
    action = re.search(r"完成|提交|交付|签署|交了|确认|宣布|出了|答应|承诺|取消|负责", start)
    return bool(action and action.start() and not CONTINUES.match(start))


def channel(text):
    """功能名：保留原话来源。适用条件：只分析获准查阅的分句和紧邻的引语。
    子功能：区分本人陈述和具名转述，保留提供者。不适用条件：不猜测来源链中缺失的人。
    """
    from .portrait_names import find_names
    hits = find_names(text)
    if not hits:
        return None
    first = hits[0]
    tail = text[first.end:]
    if len(hits) > 1 and any(h.name != first.name for h in hits[1:]):
        other = next(h for h in hits[1:] if h.name != first.name)
        if RELAY.fullmatch(text[first.end:other.start]):
            return "third_party", first.name
    if SELF.search(tail) or re.match(r"(?:说|表示|告诉我)[，,：: ]*[“「『‘\"]?(?:自己|我|他|她)", tail):
        return "self_report", first.name
    return None


def perspective(note):
    """功能名：标记个人经历的来路。适用条件：可读的原件提到明确的行动者或叙事背景。
    子功能：区分助手工作、听闻、阅读、假设及讲述者经历。不适用条件：不把记录者、阅读者当经历者。
    """
    labels = []
    for part in re.split(r"[。；;！!？?\n，,]", note.body):
        if not part.strip():
            continue
        if re.search(r"小说|虚构|故事里|举例|假设|如果|假如|推演|模拟", part):
            role = "虚构或推演"
        elif note.origin == "retold":
            role = "转述材料"
        elif re.search(r"(?:灵枢|助手|AI)(?:已|曾|刚|亲自|已经|帮忙|协助|为我){0,3}(?:整理|编写|汇总|参加|跟进|记录|提交|核对|修改|制作|完成|执行)", part):
            role = "助手参与"
        elif re.search(r"(?:灵枢|助手|AI).{0,6}(?:读到|阅读|看过|看了|查阅|读了)", part):
            role = "助手阅读"
        elif re.search(r"(?:灵枢|助手|AI).{0,6}(?:听说|听取|听到|得知|获知)", part):
            role = "助手听取"
        elif re.search(r"(?:用户|讲述者|持有人|^我)(?:本人|自己|亲自|曾|去|在|当|到|参加|完成|旅行|游览|出发|搬|去过|昨天|上周|今年|去年)", part):
            role = "讲述者经历"
        elif re.search(r"据说|听说|转述|告诉我|他人|第三方|别人说", part):
            role = "他人转述"
        else:
            continue
        if role not in labels:
            labels.append(role)
    return {"experience_context": labels} if labels else {}


def claims(entries):
    """功能名：区分转述、先后变化与争议。适用条件：同一人物已授权的纪事。
    子功能：同人复述不增加独立来源，同一偏好明确改变才转历史。不适用条件：不核准事实，不把不同兴趣当成矛盾。
    """
    reported, likes = {}, {}
    for row in entries:
        if row["origin"] == "third_party":
            token = (row.get("reported_by"), row["statement"], row["kind"])
            row["independent_confirmation"] = False
            if token in reported and reported[token] != row["edition"]:
                row["same_report"] = reported[token]
            else:
                reported[token] = row["edition"]
            continue
        if row["kind"] not in ("experience", "person_info") or row["origin"] not in ("observed", "self_report"):
            continue
        for m in re.finditer(r"(不再|不|开始|改为|改成)?喜欢([^，。；;！？\n]{1,32})", row["statement"]):
            subject = (m[2].removesuffix("了").strip(), row["kind"])
            if not subject[0]:
                continue
            negative = m[1] in ("不", "不再")
            if subject in likes:
                previous, denial, changed = likes[subject]
                if denial != negative:
                    if changed and (previous["when"] or previous["at"]) > (row["when"] or row["at"]):
                        row["historical"] = True
                    else:
                        row["check"] = previous["check"] = "同一偏好有不同说法，请核对时间和原件。"
            else:
                likes[subject] = row, negative, m[1] in ("不再", "开始", "改为", "改成")
