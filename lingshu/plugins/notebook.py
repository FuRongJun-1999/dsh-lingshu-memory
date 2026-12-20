"""在持有人当前能看到的原件上摘录和标记阅读位置。

摘录存版本和字符范围，读时按原件还原。标题、会话名与相似文字均不能代替原版本。
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from ..kernel.ledger import Edition, digest
from ..kernel.model import check, key, short, text
from .catalog_records import Files, decode

KINDS = ("excerpt", "bookmark")
CATEGORIES = ("key", "goal", "constraint", "progress", "question", "next")


@dataclass(frozen=True)
class Comment:
    category: str = "key"
    remark: str = ""
    locator: str = ""
    follow: str = ""
    done: bool = False

    def __post_init__(self):
        """功能名：检查个人批注。
        适用条件：给定类别、办理状态和可选的说明文字。
        子功能：区分类别和布尔值，分别核对出处、备注与后续建议的格式和长度。
        不适用条件：不自动核实出处，不执行后续建议。
        """
        check(
            self.category in CATEGORIES
            and type(self.done) is bool
            and (self.locator == "" or short(self.locator, 512))
            and (self.remark == "" or text(self.remark, 2000))
            and (self.follow == "" or text(self.follow, 600)),
            "annotation",
        )

    @classmethod
    def parse(cls, data):
        """功能名：读取一份批注输入。
        适用条件：批注由字段映射给出，可省略可选项。
        子功能：拒绝未声明字段，用默认值补缺后交给批注自身校验。
        不适用条件：不从原文推断类别和完成状态。
        """
        check(
            type(data) is dict and data.keys() <= cls.__annotations__.keys(),
            "annotation",
        )
        return cls(**data)


@dataclass(frozen=True)
class Anchor:
    start: int
    end: int
    fingerprint: str

    @classmethod
    def select(cls, note, start, quote):
        """功能名：定位指定原文中的逐字引文。
        适用条件：持有人已经选定确切版本、起始字符和所见文字。
        子功能：核对起点与逐字内容，保存左闭右开的字符区间及整条记录摘要。
        不适用条件：不搜索替代位置，不把相同字句自动改指另一版本。
        """
        check(
            type(start) is int
            and start >= 0
            and text(quote, 16000)
            and note.body[start : start + len(quote)] == quote,
            "quote",
        )
        return cls(start, start + len(quote), digest(asdict(note)))

    def resolve(self, note, fingerprint):
        """功能名：从绑定版本读回引文。
        适用条件：调用者已计算目标原件的摘要。
        子功能：核对起止类型、区间和摘要，按字符切片并检查引文长度与内容格式。
        不适用条件：遇到换版或越界时不按近似文本补猜。
        """
        check(
            type(self.start) is type(self.end) is int
            and 0 <= self.start < self.end <= len(note.body)
            and self.fingerprint == fingerprint,
            "quote",
        )
        quote = note.body[self.start : self.end]
        check(text(quote, 16000), "quote")
        return quote

    def lines(self, body):
        # 回车和换行相邻时合算一次换行。行尾换行符计入原来那一行。
        """功能名：换算引文所在的原文行号。
        适用条件：原文和字符区间已经一致性核对。
        子功能：以一为首行，合并成对的回车换行，按首字符与末字符所在行计算。
        不适用条件：不根据界面自动折行或字节偏移计算。
        """
        breaks = [m.end() for m in re.finditer(r"\r\n?|\n", body)]
        return [1 + sum(p <= i for p in breaks) for i in (self.start, self.end - 1)]


@dataclass(frozen=True)
class Excerpt:
    anchor: Anchor
    comment: Comment
    session: str | None

    @classmethod
    def read(cls, data):
        """功能名：还原一条摘录的定位和批注。
        适用条件：已读出包含定位、批注和会话的管理记录。
        子功能：检查字段集合和可选会话编号，建立定位对象并解析批注。
        不适用条件：定位还须与确切版本及摘要核对，本步不读取引文。
        """
        check(
            type(data) is dict
            and set(data) == {"anchor", "comment", "session"}
            and (data["session"] is None or key(data["session"]))
            and type(data["anchor"]) is dict
            and set(data["anchor"]) == {"start", "end", "fingerprint"},
            "annotation",
        )
        return cls(
            Anchor(**data["anchor"]), Comment.parse(data["comment"]), data["session"]
        )


def _live(row):
    """功能名：筛选当前未归档的版本。
    适用条件：已有视图中的版本记录。
    子功能：同时检查有效状态与归档标志。
    不适用条件：不验证依据齐备性或可转述资格。
    """
    return row.state == "live" and not row.archived


def _status(view, target):
    """功能名：判定摘录来源当前可怎样查看。
    适用条件：目标原件仍在本次视图。
    子功能：依次检查归档、版本、争议与可读性，符合条件的独立转述消息另行标记。
    不适用条件：不把手动转述当作已核实事实，其余不确定项留待核对。
    """
    n = target.note
    if target.archived:
        return "archived"
    if target.state != "live":
        return target.state
    if n.id in view.disputes:
        return "disputed"
    if n.id in view.readable():
        return "current"
    if (
        n.origin == "retold"
        and n.kind == "message"
        and n.part == "diary"
        and n.complete
        and not n.references
    ):
        return "retold"
    return "review"


@dataclass(frozen=True)
class Entry:
    row: Edition
    target: Edition
    excerpt: Excerpt
    status: str
    quote: str

    @property
    def bound(self):
        """功能名：确定摘录当前所属会话。
        适用条件：已对照摘录原绑定和原件当前编目。
        子功能：绑定未移动时返回原会话，已移动时先解除在续接单中的归属。
        不适用条件：不自动把旧批注转入新会话。
        """
        return self.excerpt.session if self.status != "moved" else None

    def card(self):
        """功能名：生成摘录的持有人展示卡。
        适用条件：已核对目标版本、逐字引文和批注。
        子功能：列出原件编号、版本、来源性质、发生与保存时间、行号、字符区间和当前状态。
        不适用条件：不修改原件，不把展示卡当作对外使用的批准。
        """
        note = self.target.note
        anchor = self.excerpt.anchor
        return {
            "id": self.row.note.id,
            "source": note.source,
            "target": note.id,
            "origin": note.origin,
            "title": note.title,
            "event": note.event,
            "revision": self.target.revision,
            "time": note.occurred,
            "saved": self.row.note.occurred,
            "updated": self.row.known,
            "session": self.bound,
            "status": self.status,
            "start": anchor.start,
            "end": anchor.end,
            "lines": anchor.lines(note.body),
            "quote": self.quote,
            "comment": asdict(self.excerpt.comment),
        }

    def matches(self, phrase):
        """功能名：在摘录和来源说明中找字词。
        适用条件：查询已由上层去除首尾空白并折叠大小写。
        子功能：空词匹配全部，其他词逐项检查标题、事项、来源编号、引文及个人批注。
        不适用条件：不搜索摘录之外的原文，不做语义扩展。
        """
        n = self.target.note
        c = self.excerpt.comment
        return not phrase or any(
            phrase in x.casefold()
            for x in (
                n.title,
                n.event,
                n.source,
                self.quote,
                c.remark,
                c.locator,
                c.follow,
            )
        )


class Notebook:
    """按持有人当前视图关联笔记。不可见版本不贡献标签和计数。"""

    def __init__(self, view):
        """功能名：从同一持有人视图重新建立笔记本。
        适用条件：图书馆摘录功能已启用。
        子功能：汇合编目、原件与有效管理记录，按版本复查范围和引文，登记书签、会话和计数。
        不适用条件：不恢复视图中已无来源的摘录，不为已移动条目自动改绑。
        """
        check(("library", "excerpt") in view.enabled, "unavailable")
        self.view = view
        self.files = Files(view)
        self.groups = defaultdict(list)
        self.positions = {}
        self.entries = {}
        self.latest = {}
        self.counts = Counter()
        self.spans = set()
        for row in view.history:
            sid = self.session(row.note.id)
            if sid and _live(row):
                self.groups[sid].append(row)
                self.latest[sid] = row.revision
        fingerprints = {}
        for row in view.controls:
            n = row.note
            if n.part != "library" or n.kind not in KINDS or not _live(row):
                continue
            payload = decode(view.scope, row)
            if n.kind == "bookmark":
                check(
                    type(payload) is dict
                    and set(payload) == {"target"}
                    and key(payload["target"])
                    and n.event not in self.positions,
                    "annotation",
                )
                self.positions[n.event] = (row, payload["target"])
                continue
            target = view.editions.get(n.event)
            if not target:
                continue
            ex = Excerpt.read(payload)
            check(target.revision <= row.revision, "quote")
            if n.event not in fingerprints:
                fingerprints[n.event] = digest(asdict(target.note))
            quote = ex.anchor.resolve(target.note, fingerprints[n.event])
            span = (n.event, ex.anchor)
            check(span not in self.spans, "duplicate_excerpt")
            self.spans.add(span)
            status = (
                "moved"
                if self.session(n.event) != ex.session
                else _status(view, target)
            )
            item = Entry(row, target, ex, status, quote)
            self.entries[n.id] = item
            if item.bound and item.bound in self.groups:
                self.counts[item.bound] += 1
                self.latest[item.bound] = max(self.latest[item.bound], row.revision)
        for sid in self.groups:
            if self.position(sid):
                self.latest[sid] = max(
                    self.latest[sid], self.positions[sid][0].revision
                )

    def session(self, target):
        """功能名：查原件当前的会话编号。
        适用条件：给定精确版本编号和本次有效编目。
        子功能：读取这版原件的会话分类，未绑定时返回空值。
        不适用条件：不通过名称相近、出现日期或正文猜测会话。
        """
        filing = self.files.items.get(target)
        return filing.session.id if filing and filing.session else None

    def position(self, sid):
        """功能名：查看会话书签是否仍可用。
        适用条件：已经重建本次书签和版本映射。
        子功能：只返回仍为有效、未归档且仍属原会话的目标编号。
        不适用条件：不沿版本链自动改指其他原文。
        """
        if sid in self.positions:
            _, target = self.positions[sid]
            row = self.view.editions.get(target)
            if row and _live(row) and self.session(target) == sid:
                return target
        return None

    def name(self, sid):
        """功能名：核对并读取会话名称。
        适用条件：调用者给定会话编号，当前会话有实际原件。
        子功能：检查编号与会话分组，再读登记名称。
        不适用条件：不显示缺少当前原件的旧会话名称。
        """
        check(key(sid) and sid in self.groups, "session_missing")
        return self.files.names["session", sid]

    def timeline(self, sid, start, limit):
        """功能名：取一页会话原件地址。
        适用条件：上层已经核对会话、起始位置与页长。
        子功能：有明确起点时照用，否则优先从书签开始，没有书签时显示末页，并统计书签后的条数。
        不适用条件：不交付整条正文，不自动更新阅读进度。
        """
        rows = self.groups[sid]
        position = self.position(sid)
        index = next((i for i, r in enumerate(rows) if r.note.id == position), None)
        if start is None:
            start = index if index is not None else max(len(rows) - limit, 0)
        return {
            "position": position,
            "newer": len(rows) - index - 1 if position else None,
            "index": index,
            "total": len(rows),
            "start": start,
            "rows": [
                {
                    "target": r.note.id,
                    "title": r.note.title,
                    "time": r.note.occurred,
                    "revision": r.revision,
                }
                for r in rows[start : start + limit]
            ],
        }

    def browse(
        self,
        *,
        session=None,
        target=None,
        phrase="",
        category=None,
        state="all",
        offset=0,
        start=None,
        limit=16,
    ):
        """功能名：分页查看个人摘录和会话位置。
        适用条件：持有人给定会话、版本、词句、类别或状态条件。
        子功能：检查范围后倒序筛选，分页返回摘录，同时给出会话列表和指定会话的原件地址页。
        不适用条件：不把历史、转述和争议项自动加入续接单，不改变办理状态。
        """
        check(
            (phrase == "" or text(phrase, 256))
            and (category is None or category in CATEGORIES)
            and state in ("all", "open", "done", "review")
            and type(limit) is int
            and 1 <= limit <= 50
            and type(offset) is int
            and offset >= 0
            and (
                start is None
                or (session is not None and type(start) is int and start >= 0)
            )
            and (target is None or key(target)),
            "filters",
        )
        if session is not None:
            self.name(session)
        term = phrase.strip().casefold()
        selected = []
        for item in reversed(self.entries.values()):
            c = item.excerpt.comment
            if (
                (session is None or item.bound == session)
                and (target is None or item.target.note.id == target)
                and (category is None or category == c.category)
                and (
                    state == "all"
                    or state == ("done" if c.done else "open")
                    or (state == "review" and item.status != "current")
                )
                and item.matches(term)
            ):
                selected.append(item)
        return {
            "sessions": [
                {
                    "id": k,
                    "name": self.name(k),
                    "count": len(self.groups[k]),
                    "notes": self.counts[k],
                    "position": self.position(k),
                }
                for k in sorted(self.groups, key=self.latest.get, reverse=True)
            ],
            "count": len(self.entries),
            "total": len(selected),
            "entries": [
                {**e.card(), "filed_session": self.session(e.target.note.id)}
                for e in selected[offset : offset + limit]
            ],
            "timeline": self.timeline(session, start, limit) if session else None,
        }
