"""工作现场用的管理记录。持有人保存的说明、派单和回报均不参加证据推导。"""

import re
from dataclasses import dataclass

from ..kernel.ledger import digest
from ..kernel.model import check, key
from .catalog_records import annotation, decode
from .planning_rules import label, normalize

KIND = ("library", "workpoint")
TITLES = {
    "brief": "任务说明",
    "pin": "当前任务",
    "job": "分工单",
    "return": "分工回报",
    "cancel": "收回分工",
    "review": "分工复核",
}
ROLES = ("person", "program", "agent", "workflow")
NEEDS = ("fact", "rule", "measure", "sample", "trial", "repeat")


def brief(data):
    """功能名：检查一项可以跨会话阅读的任务说明。
    适用条件：目标版本已另行选择，持有人写明长期目的或旧版理由，以及下一步。
    子功能：分开新旧说明，限制等待条件、最多八个有分工的候选、最多八个有类型且不重复的必要引用。
    不适用条件：不解析指令，不认证人名或程序，不从文字推测未声明的前提。
    """
    check(
        type(data) is dict
        and set(data) in (
            {"purpose", "next", "wait", "candidates", "needs"},
            {"why", "next", "wait", "candidates", "needs"},
        )
        and label(data.get("purpose", data.get("why")), 320)
        and label(data["next"], 240)
        and (data["wait"] is None or label(data["wait"], 160))
        and type(data["needs"]) is list
        and len(data["needs"]) <= 8
        and type(data["candidates"]) is list
        and len(data["candidates"]) <= 8,
        "work_brief",
    )
    seen = set()
    for need in data["needs"]:
        check(
            type(need) is dict
            and set(need) == {"id", "role"}
            and need["role"] in NEEDS
            and key(need["id"])
            and need["id"] not in seen,
            "work_need",
        )
        seen.add(need["id"])
    names = set()
    for who in data["candidates"]:
        check(
            type(who) is dict
            and set(who) == {"kind", "name", "skill"}
            and who["kind"] in ROLES
            and label(who["name"], 48)
            and label(who["skill"], 96)
            and normalize(who["name"]) not in names,
            "work_candidate",
        )
        names.add(normalize(who["name"]))
    return data


def returned(data):
    """功能名：登记一份待复核的回报。
    适用条件：已知派单号，持有人另填本次来源和摘要。
    子功能：区分交回成果与报告受阻，检查来源标识和可选的交付物摘要。
    不适用条件：不从回报生成实测或确认，不把受阻当作交付。
    """
    check(
        type(data) is dict
        and set(data) - {"sha256"} == {"state", "summary", "source"}
        and data["state"] in ("submitted", "blocked")
        and key(data["source"])
        and label(data["summary"], 320)
        and (
            "sha256" not in data
            or data["state"] == "submitted"
            and fingerprint(data["sha256"])
        ),
        "work_return",
    )
    return data


def fingerprint(value):
    """功能名：检查绑定摘要的表示。
    适用条件：已有一个预期为完整摘要的值。
    子功能：核对六十四位小写十六进制。
    不适用条件：不校验外部文件或签名。
    """
    return type(value) is str and re.fullmatch("[0-9a-f]{64}", value) is not None


def allocation(person, minutes, choices):
    """功能名：核定一张分工单的接手人和预算。
    适用条件：候选名单已经核对。
    子功能：只承认名单内的确切名称和一至一千四百四十分钟的整数，返回登记的分工。
    不适用条件：不探测在线状态，不向外部发送任务或消耗配额。
    """
    check(
        type(minutes) is int and 1 <= minutes <= 1440,
        "work_minutes",
    )
    selected = next((c for c in choices if c["name"] == person), None)
    check(selected is not None, "work_candidate")
    return selected


@dataclass(frozen=True)
class Record:
    ident: str
    revision: int
    data: dict
    row: object


class Records:
    """一次视图里同一事项的操作索引。切换当前任务不会删除原有说明和派单。"""

    def __init__(self, view, event):
        """功能名：按事项回放持有人明确登记的工作记录。
        适用条件：允许读取任务、排期与工作现场，且事项按完整原名匹配。
        子功能：核对印记、版本、操作顺序和归属，恢复各任务说明、唯一固定项与逐次派单。
        不适用条件：不补写缺失记录，不把同名事项以外的资料带入本次交接。
        """
        self.view, self.event = view, event
        self.pin = None
        self.briefs, self.jobs, self.history = {}, {}, {}
        self.returns, self.reviews, self.cancelled = {}, {}, {}
        versions = {}
        for row in view.controls:
            n = row.note
            if (n.part, n.kind) != KIND or n.event != event:
                continue
            if row.state not in ("live", "superseded") or row.archived:
                continue
            data = decode(view.scope, row)
            check(
                type(data) is dict
                and type(data.get("op")) is str
                and TITLES.get(data["op"]) == n.title
                and key(data.get("target")),
                "work_record",
            )
            record = Record(n.id, row.revision, data, row)
            op, target = data["op"], data["target"]
            fields = data.keys() - {"op", "target"}
            if op == "brief":
                check(
                    fields == {"brief", "basis"} and fingerprint(data["basis"]),
                    "work_record",
                )
                brief(data["brief"])
                versions[n.id] = record
                if row.state == "live":
                    check(target not in self.briefs, "work_record")
                    self.briefs[target] = record
            elif op == "pin":
                check(fields == {"brief"}, "work_record")
                self._version(versions, data)
                if row.state == "live":
                    check(self.pin is None, "work_record")
                    self.pin = record
            elif op == "job":
                check(
                    fields
                    == {"brief", "person", "minutes", "number", "conditions", "sample"}
                    and type(data["sample"]) is bool
                    and type(data["number"]) is int
                    and fingerprint(data["conditions"]),
                    "work_record",
                )
                details = self._version(versions, data)
                allocation(data["person"], data["minutes"], details["candidates"])
                series = self.history.setdefault(target, [])
                check(data["number"] == len(series) + 1, "work_record")
                series.append(record)
                self.jobs[n.id] = record
            else:
                check(key(data.get("job")), "work_record")
                job = self.jobs.get(data["job"])
                check(
                    job
                    and job.data["target"] == target
                    and job.revision < row.revision,
                    "work_record",
                )
                if op == "cancel":
                    check(
                        fields == {"job", "reason"}
                        and label(data["reason"], 160)
                        and job.ident not in self.cancelled
                        and job.ident not in self.returns,
                        "work_record",
                    )
                    self.cancelled[job.ident] = record
                elif op == "return":
                    check(
                        fields == {"job", "report", "current"}
                        and type(data["current"]) is bool
                        and job.ident not in self.returns,
                        "work_record",
                    )
                    returned(data["report"])
                    self.returns[job.ident] = record
                else:
                    check(
                        fields == {"job", "report"}
                        and key(data["report"])
                        and job.ident in self.returns
                        and self.returns[job.ident].revision < row.revision,
                        "work_record",
                    )
                    self.reviews[job.ident] = record

    @staticmethod
    def _version(versions, data):
        """功能名：查找操作当时使用的任务说明。
        适用条件：正在依账本次序读取固定记录或分工单。
        子功能：核对所指的确切版本已出现且属于同一目标。
        不适用条件：不能把后来补写的说明用于解释旧派单。
        """
        check(key(data["brief"]), "work_record")
        version = versions.get(data["brief"])
        check(version and version.data["target"] == data["target"], "work_record")
        return version.data["brief"]

    def change(self, token, when, op, target, *, prior=None, **fields):
        """功能名：把一项持有人决定编码成控制记录。
        适用条件：已核对目标和本次操作的字段。
        子功能：区分同批操作的编号，换版沿用原时间并绑定上一版。
        不适用条件：不直接提交账本，不把派单、摘要等注册成事实。
        """
        return annotation(
            self.view.scope,
            digest(["workpoint/1", token, op]),
            *KIND,
            TITLES[op],
            self.event,
            prior.row.note.occurred if prior else when,
            {"op": op, "target": target, **fields},
            prior.ident if prior else None,
        )
