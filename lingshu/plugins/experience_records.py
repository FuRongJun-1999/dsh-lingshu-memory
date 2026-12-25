"""本机复盘只引用原件版本。派生记录是持有人管理数据，不能成为事实的支撑。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable
from unicodedata import normalize

from ..kernel.ledger import Edition, digest
from ..kernel.model import check, key, short, text
from ..kernel.proof import View
from .catalog_records import decode

REVIEW = ("library", "retrospect")
DRAFT = ("library", "nomination")
THRESHOLD = 3
RULES = "library/rules"


def normalized(value: str) -> str:
    """功能名：对照持有人填写的类别和教训。
    适用条件：同一事项中的有限短文本。
    子功能：统一兼容字符、大小写与空白，保存时仍用原文。
    不适用条件：推断同义词、合并场合或认证人物。
    """
    return " ".join(normalize("NFKC", value).casefold().split())


def current(
    view: View, event: str, kind: tuple[str, str]
) -> Iterable[tuple[Edition, dict]]:
    """功能名：打开一类当前的管理记录。
    适用条件：部件启用且事项完全相同。
    子功能：跳过归档、失效版本，校验登记摘要后解码。
    不适用条件：把管理记录当作原始证据。
    """
    for row in view.controls:
        n = row.note
        if (
            (n.part, n.kind) == kind
            and n.event == event
            and row.state == "live"
            and not row.archived
        ):
            data = decode(view.scope, row)
            check(type(data) is dict, "integrity")
            yield row, data


def citation(row: Edition) -> dict:
    """功能名：列出可以回查的原件版本。
    适用条件：调用者已按事项、时间和部件核查可见性。
    子功能：给出记录号、来源号、标题、部件和提交序号。
    不适用条件：用引用代替原件或对引用内容作真伪判断。
    """
    n = row.note
    return dict(
        id=n.id, title=n.title, part=n.part, source=n.source, revision=row.revision
    )


@dataclass(frozen=True)
class Lesson:
    target: str
    before: str | None
    topic: str
    when: str
    context: str
    reflection: str
    lesson: str

    def __post_init__(self):
        """功能名：核对三段复盘和分类。
        适用条件：一份当前原件，纠错时另附其前一版。
        子功能：限制类别、适用条件、背景、反思和教训的独立长度。
        不适用条件：从反思自动撰写教训。
        """
        check(
            key(self.target)
            and (self.before is None or key(self.before) and self.before != self.target)
            and short(self.topic, 64)
            and short(self.when, 200)
            and text(self.context, 1200)
            and text(self.reflection, 1200)
            and short(self.lesson, 480),
            "lesson",
        )

    @property
    def group(self) -> str:
        """功能名：按纠错类别及适用条件计数。
        适用条件：已限定项目、持有人、事项。
        子功能：保留两个字段的边界和具体场合。
        不适用条件：由词面接近推断为同一类型。
        """
        return digest([normalized(self.topic), normalized(self.when)])

    @property
    def identity(self) -> str:
        """功能名：识别同一句教训的重复提名。
        适用条件：适用条件和教训都由持有人明示。
        子功能：改类别名称也不能反复推荐同一教训。
        不适用条件：认定改写后的两段话同义。
        """
        return digest([normalized(self.when), normalized(self.lesson)])

    @classmethod
    def parse(cls, value: dict) -> Lesson:
        """功能名：核对复盘记录的三个组成部分。
        适用条件：来自持有人输入或已经校验摘要的管理记录。
        子功能：逐字段验收，拒绝夹带决策、权限或得分。
        不适用条件：修复格式错误的记录。
        """
        check(type(value) is dict and set(value) == set(cls.__annotations__), "lesson")
        return cls(**value)

    def payload(self) -> dict:
        """功能名：保存派生通道和原件版本链。
        适用条件：已核对原件的三段复盘。
        子功能：固定派生标记和来源顺序，正文只存一次。
        不适用条件：替代交付前的原件重查。
        """
        return dict(
            channel="derived",
            lineage=[k for k in (self.before, self.target) if k],
            **asdict(self),
        )

    @classmethod
    def restore(cls, data: dict) -> Lesson:
        """功能名：核对已登记复盘的通道和来源链。
        适用条件：已验证摘要的持有人记录。
        子功能：核对字段、来源与先后次序，禁止以事实通道出现。
        不适用条件：读入旧版自由文本。
        """
        item = cls.parse(
            {k: v for k, v in data.items() if k not in ("channel", "lineage")}
        )
        check(data == item.payload(), "integrity")
        return item

    def document(self, ident: str, view: View) -> dict:
        """功能名：展示派生教训及来源。
        适用条件：当前原件和适用的纠错前像均能回查。
        子功能：明确分开背景、反思、教训，保留当时版本的引用。
        不适用条件：把被订正内容当成当前答案。
        """
        refs = [citation(view.editions[k]) for k in (self.before, self.target) if k]
        return dict(id=ident, channel="derived", lineage=refs, **asdict(self))


@dataclass(frozen=True)
class Nomination:
    reason: str
    members: tuple[str, ...]
    selection: str
    state: str = "pending"
    destination: str | None = None
    basis: str = ""
    proof: str | None = None

    def __post_init__(self):
        """功能名：限定提名状态与去向。
        适用条件：阈值或单条教训产生的候选。
        子功能：固定来源数、选中版本和人工裁定所需字段，驳回无去向。
        不适用条件：修改外部规则或配置。
        """
        check(
            self.reason in ("threshold", "manual")
            and type(self.members) is tuple
            and len(self.members) == (THRESHOLD if self.reason == "threshold" else 1)
            and all(key(k) for k in self.members)
            and len(self.members) == len(set(self.members))
            and self.selection in self.members
            and self.state in ("pending", "promoted", "rejected")
            and self.destination == (RULES if self.state == "promoted" else None)
            and (
                (self.basis == "" and self.proof is None)
                if self.state == "pending"
                else short(self.basis, 240) and key(self.proof)
            ),
            "nomination",
        )

    @classmethod
    def parse(cls, data: dict) -> Nomination:
        """功能名：读取已登记的候选状态。
        适用条件：已核对同一事项的清单。
        子功能：严格核对字段和来源列表。
        不适用条件：从未知状态恢复审批。
        """
        check(
            set(data) == set(cls.__annotations__) and type(data["members"]) is list,
            "nomination",
        )
        return cls(**{**data, "members": tuple(data["members"])})
