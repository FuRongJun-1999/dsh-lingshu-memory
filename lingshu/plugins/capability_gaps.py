"""工具、资料与宿主能力缺口。显式登记，不抓取运行时日志，不代发工单。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime

from ..kernel import Change
from ..kernel.model import check, key, short, text
from .catalog_records import annotation
from .experience import Experience
from .experience_records import citation, current, normalized

GAP = ("library", "capability_gap")
CATEGORIES = {
    "tool_error": "ERRORS",
    "outdated_knowledge": "ERRORS",
    "missing_feature": "FEATURE_REQUESTS",
}


@dataclass(frozen=True)
class Report:
    kind: str
    title: str
    detail: str
    evidence: str | None

    def __post_init__(self):
        """功能名：限定一件由用户报告的能力缺口。
        适用条件：工具失败、资料过期、宿主缺少能力三种情况。
        子功能：逐字段核对现象、标题和可选的发现依据。
        不适用条件：用缺口说明当认证结果或自动收集私密日志。
        """
        check(
            type(self.kind) is str
            and self.kind in CATEGORIES
            and short(self.title, 96)
            and text(self.detail, 1200)
            and (self.evidence is None or key(self.evidence)),
            "gap",
        )

    @classmethod
    def parse(cls, data: dict) -> Report:
        """功能名：解析缺口的原始四项。
        适用条件：持有人表单或已核对的管理记录。
        子功能：拒绝夹入完成状态、授权或外部指令。
        不适用条件：将未知类别折算为已知故障。
        """
        check(type(data) is dict and set(data) == set(cls.__annotations__), "gap")
        return cls(**data)


class Gaps:
    def __init__(self, book: Experience):
        """功能名：还原当前缺口清单。
        适用条件：管理记录和附带的原件在同一事项。
        子功能：发现依据不可用时暂停交付，结案依据失效时隐藏结论、重新待核。
        不适用条件：凭描述自动结案、自动提议规则或改变权限。
        """
        check(GAP in book.view.enabled, "unavailable")
        self.book = book
        self.records = {}
        self.rows = {}
        for row, data in current(book.view, book.event, GAP):
            check(set(data) == {"report", "resolution"}, "integrity")
            report = Report.parse(data["report"])
            source = report.evidence
            if source and source not in book.sources:
                continue
            status, basis = "open", None
            resolution = data["resolution"]
            check((resolution is None) == (row.predecessor is None), "integrity")
            if resolution is not None:
                check(
                    type(resolution) is dict
                    and set(resolution) == {"evidence", "result"}
                    and key(resolution["evidence"])
                    and short(resolution["result"], 240),
                    "integrity",
                )
                latest = book.sources.get(resolution["evidence"])
                status = "recheck"
                if latest and latest.revision < row.revision:
                    status = "resolved"
                    basis = dict(result=resolution["result"], source=citation(latest))
            ident = row.note.id
            self.rows[ident] = row
            self.records[ident] = dict(
                id=ident,
                channel=CATEGORIES[report.kind],
                at=row.note.occurred.isoformat(),
                revision=row.revision,
                known=row.known.isoformat(),
                kind=report.kind,
                title=report.title,
                detail=report.detail,
                source=citation(book.sources[source]) if source else None,
                status=status,
                resolution=basis,
            )

    def find(self, term: str) -> list[dict]:
        """功能名：按类别或内容查缺口。
        适用条件：已限定事项，查询词已规范化。
        子功能：保留每件的状态和来源，按登记版本逆序列出。
        不适用条件：从这张清单统计未经授权的账户或精确的故障率。
        """
        return [
            r
            for r in reversed(self.records.values())
            if any(
                term in normalized(r[k]) for k in ("title", "detail", "channel", "kind")
            )
        ]

    def register(self, token: str, at: datetime, data: dict) -> Change:
        """功能名：登记待核错误或功能请求。
        适用条件：持有人明确提交，所附来源可回查。
        子功能：固定原始描述和来源版本。没有证据时仍可记录问题。
        不适用条件：从一次观察直接生成正式知识。
        """
        item = Report.parse(data)
        check(item.evidence is None or item.evidence in self.book.sources, "source")
        return annotation(
            self.book.view.scope,
            token,
            *GAP,
            "能力缺口",
            self.book.event,
            at,
            dict(report=asdict(item), resolution=None),
        )

    def resolve(self, token: str, data: dict) -> Change:
        """功能名：将后续复验回执附到原缺口。
        适用条件：当次发现之后另行登记了一份同事项可读原件。
        子功能：拒绝自证、引用旧结果和重复结案。复验件失效后允许持有人再核对。
        不适用条件：用结案登记替代技术验证或修改宿主。
        """
        check(
            set(data) == {"id", "evidence", "result"}
            and key(data["id"])
            and data["id"] in self.records
            and key(data["evidence"])
            and short(data["result"], 240),
            "gap",
        )
        ident = data["id"]
        item = self.records[ident]
        row = self.rows[ident]
        result = self.book.sources.get(data["evidence"])
        check(
            item["status"] != "resolved" and result and result.revision > row.revision,
            "gap_evidence",
        )
        check(result.note.occurred >= row.known, "gap_evidence")
        report = Report(
            item["kind"],
            item["title"],
            item["detail"],
            item["source"]["id"] if item["source"] else None,
        )
        return annotation(
            self.book.view.scope,
            token,
            *GAP,
            "能力缺口",
            self.book.event,
            row.note.occurred,
            dict(
                report=asdict(report),
                resolution=dict(result=data["result"], evidence=data["evidence"]),
            ),
            ident,
        )
