"""从本事项的一次成功试验摘录步骤。草稿只供持有人审阅。"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from datetime import datetime

from ..kernel import Change
from ..kernel.ledger import canonical, digest
from ..kernel.model import check, key, short, text
from . import assets
from .catalog_records import annotation
from .experience import Experience
from .experience_records import citation, current, normalized
from .learning import learn

DRAFT = ("library", "skill_nomination")
REQUIRED = {DRAFT, ("library", "asset"), ("diary", "trial")}


def _steps(values) -> bool:
    """功能名：核对草稿步骤。
    适用条件：候选与技能包使用相同的条数和长度上限。
    子功能：逐行检查，拒绝空值与重复步骤。不适用条件：不运行任何文本。
    """
    return (
        type(values) is list
        and 1 <= len(values) <= 12
        and all(short(v, 240) for v in values)
        and len(set(values)) == len(values)
    )


def numbered(body: str) -> list[str]:
    """功能名：保守摘录连续编号的原话。
    适用条件：整段原文每个非空行恰为一步。
    子功能：只去编号和首尾空白，遇到跳号、夹叙或超长整段退回人工填写。
    不适用条件：不从散文猜步骤或适用边界。
    """
    result = []
    for line in body.splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([1-9][0-9]?)[.、．)]\s*(.+)", line.strip())
        if not match or int(match[1]) != len(result) + 1:
            return []
        result.append(match[2].strip())
    return result if _steps(result) else []


@dataclass(frozen=True)
class Draft:
    target: str
    steps: list[str]
    boundary: str

    @classmethod
    def parse(cls, data: dict) -> Draft:
        """功能名：接收一次显式技能提名。
        适用条件：只有原试验编号、逐行步骤和限制。
        子功能：核对字段全集，名称和版本从原件读取。不适用条件：不接受客户端指定结论。
        """
        check(
            type(data) is dict
            and set(data) == {"target", "steps", "boundary"}
            and key(data["target"])
            and _steps(data["steps"])
            and text(data["boundary"], 480),
            "recipe",
        )
        return cls(**data)


class Nominations:
    def __init__(self, book: Experience):
        """功能名：从当前原件和持有人裁定还原技能草稿。
        适用条件：同一事项本机可读的成功学习例。
        子功能：回查来源与状态，按方法和版次查重，关联实际技能的复核状态。
        不适用条件：不把检查组或迁移组作为提名入口，不展示已失去来源的草稿。
        """
        check(REQUIRED <= book.view.enabled, "unavailable")
        self.book = book
        self.seeds = {
            k: row
            for k, row in book.sources.items()
            if (t := row.note.trial)
            and t.split == "learn"
            and t.passed
            and short(t.method, 80)
        }
        self.reserved = set()
        self.drafts = {}
        for row, data in current(book.view, book.event, DRAFT):
            check(set(data) == {"draft", "decision"}, "integrity")
            draft = Draft.parse(data["draft"])
            decision = data["decision"]
            check((decision is None) == (row.predecessor is None), "integrity")
            if decision is not None:
                check(
                    type(decision) is dict
                    and set(decision) == {"state", "basis", "asset", "fingerprint"}
                    and short(decision["basis"], 240)
                    and key(decision["fingerprint"])
                    and (
                        decision["state"] == "approved"
                        and key(decision["asset"])
                        or decision["state"] == "rejected"
                        and decision["asset"] is None
                    ),
                    "integrity",
                )
            if draft.target not in self.seeds:
                continue
            origin = self.seeds[draft.target]
            trial = origin.note.trial
            self.reserved.add((normalized(trial.method), trial.version))
            self.drafts[row.note.id] = dict(
                id=row.note.id,
                name=trial.method,
                version=trial.version,
                source=citation(origin),
                at=row.known.isoformat(),
                revision=row.revision,
                steps=draft.steps,
                boundary=draft.boundary,
                state=decision["state"] if decision else "pending",
                decision=decision,
            )

    def origins(self, term: str) -> list[dict]:
        """功能名：列出可摘录的成功试验。
        适用条件：当前事项、关键词已规范化。
        子功能：按标题或方法筛选，标记已提名的版本。不适用条件：不读取其他事项的正文。
        """
        return [
            dict(
                **citation(row),
                name=t.method,
                version=t.version,
                available=(normalized(t.method), t.version) not in self.reserved,
            )
            for row in sorted(
                self.seeds.values(), key=lambda r: r.revision, reverse=True
            )
            if (t := row.note.trial)
            and (term in normalized(t.method) or term in normalized(row.note.title))
        ]

    def seed(self, ident: str) -> dict:
        """功能名：回读提名依据并预填步骤。
        适用条件：持有人选定学习组的成功记录。
        子功能：附原文、观察条件、原件位置和可编辑摘录。不适用条件：不写入草稿。
        """
        check(key(ident) and ident in self.seeds, "source")
        row = self.seeds[ident]
        return dict(
            **citation(row),
            body=row.note.body,
            trial=asdict(row.note.trial),
            steps=numbered(row.note.body),
        )

    def propose(self, token: str, at: datetime, data: dict) -> Change:
        """功能名：生成待审草稿。
        适用条件：原件仍可读且持有人明确填写适用限制。
        子功能：锁定试验版本，每版只提一次。不适用条件：不生成可用技能。
        """
        draft = Draft.parse(data)
        check(draft.target in self.seeds, "source")
        trial = self.seeds[draft.target].note.trial
        check(
            (normalized(trial.method), trial.version) not in self.reserved, "duplicate"
        )
        return annotation(
            self.book.view.scope,
            token,
            *DRAFT,
            "技能草稿",
            self.book.event,
            at,
            dict(draft=asdict(draft), decision=None),
        )

    def find(self, term: str) -> list[dict]:
        """功能名：列出提名与裁定。
        适用条件：只查当前事项。
        子功能：用技能目录重算可用性，保留当时批准与当前状态的区别。
        不适用条件：不把曾经批准视作持续有效。
        """
        rows = [
            d
            for d in reversed(self.drafts.values())
            if any(term in normalized(s) for s in (d["name"], *d["steps"]))
        ]
        if not any(d["state"] == "approved" for d in rows):
            return rows
        states = {a.id: a.status for a in assets.catalog(self.book.view)}
        return [
            dict(d, active=states.get(d["decision"]["asset"]) == "ready")
            if d["state"] == "approved"
            else d
            for d in rows
        ]

    def _prepare(
        self, ident: str
    ) -> tuple[dict, assets.Recipe | None, assets.Audit | None]:
        """功能名：核对本机试验并计算裁定的精确范围。
        适用条件：待审草稿、当前事项和全部本机学习与留出原件。
        子功能：先限可见范围和整组预算，再核对反例、独立检查及同名技能，绑定本次所见全部材料。
        不适用条件：不把转移试验混入本机依据，不根据结论截取有利样本。
        """
        check(key(ident) and ident in self.drafts, "draft")
        item = self.drafts[ident]
        check(item["state"] == "pending", "decided")
        book = self.book
        view = book.view
        name, version = item["name"], item["version"]
        skill = next(
            (s for s in learn(view) if (s.name, s.version) == (name, version)), None
        )
        ids = skill.training + skill.held if skill else ()
        recipe = report = None
        rows = []
        required = gaps = ()
        if not ids or any(k not in book.sources for k in ids):
            status = "recheck"
        elif len(ids) > 32:
            status = "limit"
        else:
            for k in ids:
                row = book.sources[k]
                rows.append(
                    dict(
                        **citation(row),
                        body=row.note.body,
                        trial=asdict(row.note.trial),
                    )
                )
            if len(canonical(rows).encode("utf-8")) > 131072:
                status, rows = "limit", []
            elif any(
                (r.note.part, r.note.kind) == ("library", "asset")
                and normalized(r.note.event) == normalized(name)
                for r in view.controls
            ):
                status = "existing"
            else:
                status = skill.status
                required, gaps = skill.conditions, skill.gaps
                if status == "candidate":
                    recipe = assets.extract(
                        view,
                        name=name,
                        version=version,
                        steps=tuple(item["steps"]),
                        boundary=item["boundary"],
                    )
                    report = assets.audit(view, recipe, mode="local")
                    status = report.status
                    if (
                        status == "review"
                        and assets.placement(view, recipe, report, mode="local").action
                        != "create"
                    ):
                        status = "existing"
        preview = dict(
            draft=item, status=status, observations=rows, required=required, gaps=gaps
        )
        fingerprint = digest(
            [
                view.head,
                sorted(view.enabled),
                preview,
                report.fingerprint if report else None,
            ]
        )
        return dict(**preview, fingerprint=fingerprint), recipe, report

    def preview(self, ident: str) -> dict:
        """功能名：出示草稿复核清单。
        适用条件：持有人打开一份待审提名。
        子功能：返回本次原件和指纹，说明能否首建。不适用条件：不泄露其他事项材料。
        """
        return self._prepare(ident)[0]

    def decide(self, token: str, at: datetime, data: dict) -> tuple[Change, ...]:
        """功能名：在同一次提交内记录裁定与首次批准的本机技能。
        适用条件：持有人提供当前清单、明确选择和理由。
        子功能：重新核验原件和指纹，批准仅限首次通过已有复验的本机技能，驳回不生成资产。
        不适用条件：不续签、替换、改写已有技能，不执行命令或修改权限。
        """
        check(
            set(data) == {"id", "state", "basis", "fingerprint"}
            and data["state"] in ("approved", "rejected")
            and short(data["basis"], 240),
            "decision",
        )
        ident = data["id"]
        packet, recipe, report = self._prepare(ident)
        check(data["fingerprint"] == packet["fingerprint"], "unreviewed")
        view = self.book.view
        changes = ()
        dest = None
        if data["state"] == "approved":
            check(packet["status"] == "review", "unreviewed")
            changes = (
                assets.approval_change(
                    view,
                    recipe,
                    mode="local",
                    previous=None,
                    fingerprint=report.fingerprint,
                    now=at,
                ),
            )
            dest = recipe.id
        item = packet["draft"]
        draft = Draft(item["source"]["id"], item["steps"], item["boundary"])
        decision = dict(
            state=data["state"],
            basis=data["basis"],
            asset=dest,
            fingerprint=data["fingerprint"],
        )
        updated = annotation(
            view.scope,
            token,
            *DRAFT,
            "技能草稿",
            self.book.event,
            at,
            dict(draft=asdict(draft), decision=decision),
            ident,
        )
        return (updated, *changes)
