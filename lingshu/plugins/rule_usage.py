"""只对人工采纳的参考规则计算使用层级。原始记忆的可见性、热度和权限留在原处。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from ..kernel import Change
from ..kernel.model import check, key, short
from .catalog_records import annotation
from .experience import Experience
from .experience_records import current, normalized

USE = ("library", "rule_use")
WARM = timedelta(days=30)
COLD = timedelta(days=90)


@dataclass(frozen=True)
class Timeline:
    """第一个时刻是采纳，后续均为持有人主动登记的实际引用。"""

    times: tuple[datetime, ...]

    def state(self, now: datetime) -> dict:
        """功能名：从最后一次使用计算现阶段。
        适用条件：原件、提名和裁定均已重新核对。
        子功能：整满 30 天停提示，整满 90 天软归档。用绝对时间消除跨时区偏差。
        不适用条件：更改原件、可信度或访问授权。
        """
        last = self.times[-1]
        gap = now.astimezone(UTC) - last.astimezone(UTC)
        check(gap >= timedelta(0), "time")
        level = "archived" if gap >= COLD else "warm" if gap >= WARM else "hot"
        return dict(
            level=level, last=last.isoformat(), days=gap.days, uses=len(self.times) - 1
        )


class Rules:
    """同一事项、同一版本的派生参考。没有明确适用条件时不提示。"""

    def __init__(self, book: Experience):
        """功能名：读出仍有依据的参考规则。
        适用条件：当前事项与持有人账本。
        子功能：按采纳版本而非标题聚合明确引用，忽略失效版本。
        不适用条件：读页面、搜索命中或打开预览自动回温。
        """
        self.book = book
        self.enabled = USE in book.view.enabled
        anchors = {
            k: [book.rows[k].known]
            for k, n in book.nominations.items()
            if n.state == "promoted"
        }
        for row, data in current(book.view, book.event, USE):
            check(
                set(data) == {"rule", "basis"}
                and key(data["rule"])
                and short(data["basis"], 240),
                "integrity",
            )
            ident = data["rule"]
            if ident in anchors:
                check(row.revision > book.rows[ident].revision, "integrity")
                anchors[ident].append(row.known)
        self.lines = {k: Timeline(tuple(seq)) for k, seq in anchors.items()}
        self.states = {
            k: line.state(book.view.horizon.valid_at) for k, line in self.lines.items()
        }

    def suggest(self, when: str, limit: int = 3) -> list[dict]:
        """功能名：复盘时按场合提示仍常用的参考规则。
        适用条件：持有人明确填写了本次场合。
        子功能：只选已采纳、条件相同且有证据的热层规则，最近使用排在前面。
        不适用条件：泛化场合、注入普通事实检索或批准执行。
        """
        check(short(when, 200) and type(limit) is int and 1 <= limit <= 12, "condition")
        if not self.enabled:
            return []
        result = []
        for ident in sorted(
            self.lines,
            key=lambda k: (self.lines[k].times[-1], self.book.rows[k].revision),
            reverse=True,
        ):
            if self.states[ident]["level"] != "hot":
                continue
            target = self.book.nominations[ident].selection
            lesson = self.book.lessons[target]
            if normalized(lesson.when) == normalized(when):
                result.append(
                    dict(
                        id=ident,
                        lesson=lesson.lesson,
                        when=lesson.when,
                        target=lesson.target,
                    )
                )
                if len(result) == limit:
                    break
        return result

    def mark(self, token: str, at: datetime, data: dict) -> Change:
        """功能名：登记一次实际引用。
        适用条件：持有人选中了仍可追溯的规则并填写本次用途。
        子功能：把用途和规则版本记在独立管理记录，重复令牌不重复计数。
        不适用条件：凭访问记录或后台事件延长寿命。
        """
        check(
            self.enabled
            and set(data) == {"rule", "basis"}
            and key(data["rule"])
            and data["rule"] in self.lines
            and short(data["basis"], 240),
            "rule_use",
        )
        return annotation(
            self.book.view.scope, token, *USE, "引用参考规则", self.book.event, at, data
        )
