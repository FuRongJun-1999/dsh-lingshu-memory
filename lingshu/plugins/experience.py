"""经验复盘。每个事项单独计算，持有人显式核对后才有非执行的参考规则。"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import asdict, replace
from datetime import datetime

from ..kernel import Change
from ..kernel.ledger import Edition, digest
from ..kernel.model import check, key, short
from ..kernel.proof import View
from . import knowledge
from .catalog_records import annotation
from .experience_records import (
    DRAFT,
    REVIEW,
    RULES,
    THRESHOLD,
    Lesson,
    Nomination,
    current,
)


class Experience:
    """仅收录仍可回查的经验。原件、纠正前像和复盘中任一失效都停止展示整组。"""

    def __init__(self, view: View, event: str):
        """功能名：按当前原件重放复盘与提名。
        适用条件：个人工作台已固定事项和图书馆部件。
        子功能：按编号稳定枚举合格来源，按类别与条件归组，保留驳回记录以避免反复提名。
        不适用条件：将复盘转入事实池或替代持有人授权。
        """
        check(short(event, 96) and {REVIEW, DRAFT} <= view.enabled, "unavailable")
        self.view, self.event = view, event
        # 可读编号是集合。先固定次序，确保同版并列的原件、试验和偏好重启后仍在同一页。
        self.sources = {
            k: view.editions[k]
            for k in sorted(view.readable(event))
            if view.live[k].root and not view.live[k].against
        }
        self.lessons: dict[str, Lesson] = {}
        self.groups: dict[str, list[str]] = defaultdict(list)
        self.nominations: dict[str, Nomination] = {}
        self.rows: dict[str, Edition] = {}
        self.reserved = set()
        registered = {}
        for row, data in current(view, event, REVIEW):
            ident = row.note.id
            lesson = registered[ident] = Lesson.restore(data)
            if not self._visible(lesson):
                continue
            self.lessons[ident] = lesson
            self.rows[ident] = row
            if lesson.before:
                self.groups[lesson.group].append(ident)
        for row, data in current(view, event, DRAFT):
            draft = Nomination.parse(data)
            check((draft.state == "pending") == (row.predecessor is None), "integrity")
            for member in draft.members:
                if member in registered:
                    self.reserved.add(registered[member].identity)
                    if draft.reason == "threshold":
                        self.reserved.add(registered[member].group)
            if not all(k in self.lessons for k in draft.members):
                continue
            if draft.reason == "threshold":
                self._check_group(draft.members)
            self.rows[row.note.id] = row
            self.nominations[row.note.id] = draft

    def _visible(self, entry: Lesson) -> bool:
        """功能名：复核纠正前后的精确编号。
        适用条件：派生复盘指向同一事项原件。
        子功能：纠错必须有未撤回、未归档的直接前像，普通改版不能算纠错。
        不适用条件：自动用下一版原件续证。
        """
        row = self.sources.get(entry.target)
        if row is None or row.corrected != bool(entry.before):
            return False
        if not entry.before:
            return True
        old = self.view.editions.get(entry.before)
        return bool(
            old
            and not old.archived
            and old.state == "superseded"
            and old.note.event == self.event
            and row.predecessor == entry.before
        )

    def _check_group(self, members: tuple[str, ...]) -> None:
        """功能名：核对阈值的计数单位。
        适用条件：按版本登记过的多条纠错。
        子功能：拒绝混入非纠错、同一版本或其他场合的条目。
        不适用条件：把三次纠错说成三个独立核验人。
        """
        items = [self.lessons[k] for k in members]
        check(
            all(item.before for item in items)
            and len({item.target for item in items}) == THRESHOLD
            and len({item.group for item in items}) == 1,
            "nomination",
        )

    def _proposal(self, token: str, at: datetime, proposal: Nomination) -> Change:
        """功能名：提名一条待核规则。
        适用条件：选中的教训和来源版本都可复查。
        子功能：把提名作为独立版本与触发它的复盘一并提交。
        不适用条件：提名本身不改变检索准入。
        """
        return annotation(
            self.view.scope, token, *DRAFT, "规则提名", self.event, at, asdict(proposal)
        )

    def record(self, token: str, at: datetime, data: dict) -> tuple[Change, ...]:
        """功能名：从一份原件登记三段复盘。
        适用条件：用户明示类别、场合、背景、反思和教训。
        子功能：从账本取前一版。第三项不同纠正产生一份待审提名，重试不增加计数。
        不适用条件：从沉默、重复打开或普通变更推断纠正。
        """
        check(
            type(data) is dict and "before" not in data and key(data.get("target")),
            "lesson",
        )
        row = self.sources.get(data["target"])
        check(row is not None, "source")
        item = Lesson.parse(
            {**data, "before": row.predecessor if row.corrected else None}
        )
        check(self._visible(item), "source")
        check(
            not any(
                i.target == item.target
                and (i.group == item.group or i.identity == item.identity)
                for i in self.lessons.values()
            ),
            "duplicate_lesson",
        )
        change = annotation(
            self.view.scope, token, *REVIEW, "三段复盘", self.event, at, item.payload()
        )
        prior = self.groups.get(item.group, ())
        if (
            not item.before
            or len(prior) < THRESHOLD - 1
            or item.group in self.reserved
            or item.identity in self.reserved
        ):
            return (change,)
        members = (*prior[-(THRESHOLD - 1) :], change.note.id)
        if any(self.lessons[k].identity in self.reserved for k in members[:-1]):
            return (change,)
        draft = Nomination("threshold", members, change.note.id)
        return change, self._proposal(token, at, draft)

    def nominate(self, token: str, at: datetime, ident: str) -> Change:
        """功能名：持有人单独提名一条教训。
        适用条件：经验未被提名，当前仍能查到原件。
        子功能：手工提名标明单件来源，已有决定不重开。
        不适用条件：跳过二次确认或自动执行。
        """
        check(key(ident) and ident in self.lessons, "lesson")
        item = self.lessons[ident]
        check(item.identity not in self.reserved, "already_nominated")
        return self._proposal(token, at, Nomination("manual", (ident,), ident))

    def preview(self, ident: str, selection: str) -> dict:
        """功能名：交付待裁定教训和逐件原文。
        适用条件：从当前提名中选一条具体教训。
        子功能：复用知识草稿和分层证据检查，显示每次前后差异，固定本次选择与来源。
        不适用条件：将原件齐备当成多条教训彼此相同。
        """
        check(key(ident) and ident in self.nominations, "nomination")
        draft = self.nominations[ident]
        check(draft.state == "pending" and selection in draft.members, "decision")
        selected = self.lessons[selection]
        ids = tuple(self.lessons[k].target for k in draft.members)
        request = knowledge.Draft(
            self.event, selected.topic, selected.lesson, (ids,), max_bytes=262144
        )
        proof = knowledge.preview(self.view, request)
        check(proof.status == "review", "incomplete")
        entries = []
        for mid in draft.members:
            item = self.lessons[mid]
            doc = item.document(mid, self.view)
            doc["corrections"] = len(self.groups.get(item.group, ()))
            for ref in doc["lineage"]:
                ref["body"] = self.view.editions[ref["id"]].note.body
            entries.append(doc)
        return dict(
            entries=entries,
            fingerprint=digest([ident, selection, proof.fingerprint, entries]),
            destination=RULES,
            action_authorized=False,
        )

    def decide(self, request: dict, token: str) -> Change:
        """功能名：将人工裁定登记为提名的新版本。
        适用条件：待审提名、教训、原文和预览摘要仍一致，持有人明确给出判断与依据。
        子功能：采纳到图书馆参考规则或记为驳回，保留待审版、来源和决定。
        不适用条件：签发权限、执行规则、自动替换已有知识或重开终态。
        """
        check(
            set(request) == {"id", "selection", "state", "basis", "fingerprint"}
            and request["state"] in ("promoted", "rejected"),
            "decision",
        )
        rid, selection = request["id"], request["selection"]
        proof = self.preview(rid, selection)
        check(request["fingerprint"] == proof["fingerprint"], "unreviewed")
        choice = replace(
            self.nominations[rid],
            selection=selection,
            state=request["state"],
            basis=request["basis"],
            destination=RULES if request["state"] == "promoted" else None,
            proof=proof["fingerprint"],
        )
        old = self.rows[rid].note
        return annotation(
            self.view.scope,
            token,
            *DRAFT,
            "规则提名",
            self.event,
            old.occurred,
            asdict(choice),
            old.id,
        )
