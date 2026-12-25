"""比较仍有效的并列偏好。已有纠正、换版和临时例外仍由内核解释。"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from ..kernel import Change
from ..kernel.ledger import Edition, digest
from ..kernel.model import check, key, short
from .catalog_records import annotation
from .experience import Experience
from .experience_records import citation, current, normalized

CHOICE = ("contacts", "preference_choice")
PREFERENCE = ("contacts", "preference")
LIMIT = 32


def label(row: Edition, field: str) -> str | None:
    """功能名：识别一条偏好的对象或场合标记。
    适用条件：标签使用“对象：林舟”或“场合：出差”的约定。
    子功能：无标签保持空值，空标签或多义标签退回待核。
    不适用条件：凭正文猜测对象、身份或用途。
    """
    values = set()
    for tag in row.note.tags:
        name, colon, value = tag.replace("：", ":", 1).partition(":")
        if colon and name.strip() == field:
            values.add(value.strip())
    if not values:
        return ""
    if len(values) != 1 or not short(next(iter(values)), 48):
        return None
    return next(iter(values))


def recommendation(rows: list[tuple[str, Edition]]) -> tuple[str | None, str]:
    """功能名：为一组并列偏好给出参考顺序。
    适用条件：同一事项、题名、对象和当前适用的场合。
    子功能：先查具体场合，再看生效时刻。同刻分歧不猜测，提交顺序不作为依据。
    不适用条件：直接改变现有偏好、覆盖旧规则或扩大读取范围。
    """
    specific = [row for occasion, row in rows if occasion]
    peers = specific or [row for _, row in rows]
    newest = max(row.note.occurred for row in peers)
    top = [row.note for row in peers if row.note.occurred == newest]
    if len({n.body for n in top}) > 1:
        return None, "tie"
    if specific and len(peers) < len(rows):
        reason = "specific_recency" if len(peers) > len(top) else "specific"
    else:
        reason = "recency"
    return min(n.id for n in top), reason


class Preferences:
    """一份读视图里的待核差异。临时例外、事实争议和非当前版本不在此处重新裁定。"""

    def __init__(self, book: Experience):
        """功能名：列出并列的偏好差异与已确认选择。
        适用条件：已启用联系人、图书馆和同一事项。
        子功能：按题名、对象与场合分组，通用项只与该对象的单个场合比较。
        不适用条件：对不同人物、不同具体场合或无法回查的旧说法自动整合。
        """
        self.book = book
        self.enabled = {PREFERENCE, CHOICE} <= book.view.enabled
        self.groups = {}
        self.prior = {}
        if not self.enabled:
            return
        for row, data in current(book.view, book.event, CHOICE):
            check(
                set(data) == {"id", "selection", "members", "fingerprint", "basis"}
                and key(data["id"])
                and key(data["selection"])
                and key(data["fingerprint"])
                and type(data["members"]) is list
                and all(key(k) for k in data["members"])
                and data["selection"] in data["members"]
                and short(data["basis"], 240),
                "integrity",
            )
            check(data["id"] not in self.prior, "integrity")
            self.prior[data["id"]] = (row, data)
        partitions = defaultdict(lambda: defaultdict(list))
        for row in book.sources.values():
            n = row.note
            if (n.part, n.kind) != PREFERENCE or row.override_of:
                continue
            person, when = label(row, "对象"), label(row, "场合")
            if person is None or when is None:
                ref = digest(["unclear", n.id])
                self.groups[ref] = dict(
                    id=ref,
                    title=n.title,
                    person=person,
                    when=when,
                    count=1,
                    status="incomplete",
                    reason="labels",
                    target=n.id,
                )
                continue
            partitions[(n.title, person)][when].append(row)
        for (title, person), scoped in partitions.items():
            common = scoped.get("", [])
            for when, local in scoped.items():
                total = len(local) + (len(common) if when else 0)
                if total < 2:
                    continue
                ref = digest([book.event, title, person, when])
                group = dict(
                    id=ref,
                    title=local[0].note.title,
                    person=person,
                    when=when,
                    count=total,
                )
                if total > LIMIT:
                    self.groups[ref] = dict(
                        **group, status="incomplete", reason="limit"
                    )
                    continue
                rows = [(when, r) for r in local]
                if when:
                    rows.extend(("", r) for r in common)
                if len({r.note.body for _, r in rows}) < 2:
                    continue
                self.groups[ref] = self._compare(group, rows)

    def _compare(self, group: dict, rows: list[tuple[str, Edition]]) -> dict:
        """功能名：将建议和裁定绑定到完整的可读集合。
        适用条件：已过滤失效项，一组不超过三十二条。
        子功能：核对成员、场合、来源、原文和生效时间，证据变动后重新待裁定。
        不适用条件：将过时的选择带到新一组记录中。
        """
        rows.sort(
            key=lambda pair: (bool(pair[0]), pair[1].note.occurred, pair[1].note.id),
            reverse=True,
        )
        recommended, reason = recommendation(rows)
        entries = [
            dict(
                **citation(r),
                body=r.note.body,
                when=when,
                occurred=r.note.occurred.isoformat(),
            )
            for when, r in rows
        ]
        token = digest([group, entries, recommended, reason])
        outcome = None
        prior = None
        if group["id"] in self.prior:
            previous, data = self.prior[group["id"]]
            prior = previous.note.id
            if digest([token, previous.predecessor]) == data["fingerprint"] and data[
                "members"
            ] == [x["id"] for x in entries]:
                outcome = dict(
                    id=previous.note.id,
                    revision=previous.revision,
                    at=previous.known.isoformat(),
                    selection=data["selection"],
                    basis=data["basis"],
                )
        return dict(
            **group,
            entries=entries,
            recommended=recommended,
            reason=reason,
            fingerprint=digest([token, prior]),
            status="decided" if outcome else "pending",
            decision=outcome,
        )

    def summary(self, query: str) -> list[dict]:
        """功能名：只取可见差异的摘要。
        适用条件：用户在本事项中查偏好。
        子功能：只查标题，差异大组不截成可裁决的小组，原件按需调阅。
        不适用条件：用搜索词筛掉同组的相反意见。
        """
        return [
            {k: v for k, v in g.items() if k not in ("entries", "fingerprint")}
            for g in self.groups.values()
            if query in normalized(g["title"])
        ]

    def detail(self, ident: str) -> dict:
        """功能名：查看一组偏好的完整依据。
        适用条件：组仍可读且没有截断。
        子功能：交付表述和来源及建议理由。不适用条件：通过旧名称找回已撤回的内容。
        """
        check(
            key(ident)
            and ident in self.groups
            and self.groups[ident]["status"] != "incomplete",
            "preference",
        )
        return self.groups[ident]

    def decide(self, token: str, at: datetime, data: dict) -> Change:
        """功能名：单独登记偏好裁定。
        适用条件：用户查看完整组后明确选择某一条并填写理由。
        子功能：校验成员和预览指纹，保留裁定版本链，不改任一原始偏好。
        不适用条件：凭建议默认同意、签发授权、代替原件纠正或永久切换。
        """
        check(
            set(data) == {"id", "selection", "fingerprint", "basis"}
            and short(data["basis"], 240),
            "preference",
        )
        group = self.detail(data["id"])
        members = [i["id"] for i in group["entries"]]
        check(
            data["selection"] in members
            and data["fingerprint"] == group["fingerprint"],
            "unreviewed",
        )
        prior = None
        if data["id"] in self.prior:
            row, _ = self.prior[data["id"]]
            prior, at = row.note.id, row.note.occurred
        return annotation(
            self.book.view.scope,
            token,
            *CHOICE,
            "偏好裁定",
            self.book.event,
            at,
            dict(**data, members=members),
            prior,
        )
