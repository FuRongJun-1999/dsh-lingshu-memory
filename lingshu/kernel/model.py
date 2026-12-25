"""Values crossing the host/kernel boundary. No I/O, clock, model or plugin discovery."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime
from math import isfinite
from unicodedata import category


# Controls have no evidentiary weight. Keep the owner-only kinds local to
# their shelf so that unrelated third-party readers can still use those names.
def control_kind(part, kind):
    """功能名：辨认持有人管理用的记录。
    适用条件：已知所属部件和记录种类。
    子功能：按部件区分事件关系、经历核对、工作现场、复盘提名、规则引用、能力缺口、技能草稿、偏好裁定、日程、核对单、摘录、编目和人物等管理数据，另识别资产和注意力设置。
    不适用条件：不解析记录正文，也不把管理标记当作事实依据。
    """
    if kind in ("filing", "schedule") and part in ("diary", "contacts", "library"):
        return True
    if part == "diary" and kind in ("episode", "event_link"):
        return True
    if part == "library" and kind in (
        "saved_search", "excerpt", "bookmark", "checklist", "workpoint", "self_pin",
        "retrospect", "nomination", "rule_use", "capability_gap", "skill_nomination",
    ):
        return True
    return kind in ("asset", "attention") or (
        part == "contacts"
        and kind in ("person", "relation", "contact_item", "experience", "preference_choice")
    )


class Rejected(ValueError):
    """A stable reason code, never the caller's text."""


def check(ok, reason):
    """功能名：按约定原因拒绝不满足条件的输入。
    适用条件：调用者已经得到判断结果和固定原因码。
    子功能：条件不成立时抛出 Rejected，由上层决定如何报告。
    不适用条件：不翻译异常，不负责撤销调用前已经发生的写入。
    """
    if not ok:
        raise Rejected(reason)


_INVALID_TEXT = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff]")
_KEY = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,95}")


def text(value, limit=128):
    """功能名：确认文本非空且没有禁用字符。
    适用条件：输入应为字符串，长度上限按字符计算。
    子功能：核对长度、非空白内容、低位控制字符及代理码位，保留制表符、回车和换行。
    不适用条件：不计算传输字节，不修剪或改写原文。
    """
    return (
        type(value) is str
        and 0 < len(value) <= limit
        and bool(value.strip())
        and _INVALID_TEXT.search(value) is None
    )


def short(value, limit):
    """功能名：核对供显示的单行短文本。
    适用条件：名称、出处、用途或别名等字段有明确字符上限。
    子功能：排除首尾空白和指定的控制、换行与方向标记，至少包含一个字母、数字、标点或符号。
    不适用条件：不用于多行原文，不保证名称唯一，不认证人物身份。
    """
    return (
        text(value, limit)
        and value == value.strip()
        and any(category(c)[0] in "LNPS" for c in value)
        and "\u200b" not in value
        and "\ufeff" not in value
        and all(
            category(c) not in ("Cc", "Zl", "Zp")
            and c not in "\u202a\u202b\u202c\u202d\u202e\u2066\u2067\u2068\u2069"
            for c in value
        )
    )


def key(value):
    """功能名：检查本地标识符的写法。
    适用条件：项目、持有人、来源或条目需要一个稳定的短编号。
    子功能：要求首位为英文字母或数字，其后也可用点、短横线和下划线，总长至多 96。
    不适用条件：不保证编号唯一，也不证明编号属于某人。
    """
    return type(value) is str and _KEY.fullmatch(value) is not None


def number(value, limit=10_000_000):
    """功能名：限定非负数值的范围。
    适用条件：字段接受整数或浮点数，已有闭区间上界。
    子功能：先核对精确类型，再检查上下界和有限性。
    不适用条件：不接受布尔值、数字字符串或非有限数。
    """
    return type(value) in (float, int) and 0 <= value <= limit and isfinite(value)


def instant(value):
    """功能名：核对带时区的时间点。
    适用条件：输入已解析为日期时间。
    子功能：要求明确的时区偏移，年份在 1900 到 2199 之间。
    不适用条件：不为无时区读数猜测本地时区。
    """
    return (
        type(value) is datetime
        and value.utcoffset() is not None
        and 1900 <= value.year <= 2199
    )


def parse_time(value):
    """功能名：把账本的时间文本还原为时间点。
    适用条件：读入带偏移的标准日期时间字符串。
    子功能：解析文本，再核对年份和时区，解析错误统一报告 time。
    不适用条件：不解析“下周五”等相对时间。
    """
    check(type(value) is str, "time")
    try:
        parsed = datetime.fromisoformat(value)
    except (ValueError, OverflowError):
        raise Rejected("time") from None
    check(instant(parsed), "time")
    return parsed


def keys(items, limit=32):
    """功能名：检查一组引用编号。
    适用条件：调用者用元组提交一列有上限的编号。
    子功能：检查总数、逐项格式和组内唯一性。
    不适用条件：不查每个编号是否存在，也不判定依赖是否成环。
    """
    return (
        type(items) is tuple
        and len(items) <= limit
        and all(map(key, items))
        and len(items) == len(set(items))
    )


@dataclass(frozen=True)
class Scope:
    project: str
    owner: str

    def __post_init__(self):
        """功能名：绑定项目和持有人。
        适用条件：宿主已经选定两项身份范围标识。
        子功能：分别检查两个编号，任一格式错误都拒绝构造。
        不适用条件：不验证凭据或授权来源。
        """
        check(key(self.project) and key(self.owner), "scope")


@dataclass(frozen=True)
class Feeling:
    """Already normalized personal deviation. Expression is never used as a substitute."""

    deviation: float | None = None
    expression: float | None = None

    def __post_init__(self):
        """功能名：分别记录内在偏差与外在表达。
        适用条件：两项均可缺失，有读数时已经归一化。
        子功能：独立检查两项是否落在零至一之间。
        不适用条件：不从表达反推内在感受，不处理情绪预测。
        """
        check(
            all(v is None or number(v, 1) for v in (self.deviation, self.expression)),
            "feeling",
        )

    @classmethod
    def predicted(
        cls, *, forecast_at, seen_at, expected, observed, scale=1, expression=None
    ):
        """功能名：由事前预期和观察值估计偏差。
        适用条件：预期早于观察，尺度为正，读数在约定范围内。
        子功能：按尺度归一化绝对差并封顶为一，缺任一读数则保留未知，表达单列。
        不适用条件：不把事后预测当事前信息，不以表达填补观察。
        """
        check(
            instant(forecast_at) and instant(seen_at) and forecast_at < seen_at,
            "late_forecast",
        )
        check(number(scale) and scale > 0, "scale")
        for v in (expected, observed):
            check(
                v is None or (type(v) in (int, float) and -1e6 <= v <= 1e6), "feeling"
            )
        diff = (
            None
            if observed is None or expected is None
            else min(1.0, abs(observed - expected) / scale)
        )
        return cls(diff, expression)


@dataclass(frozen=True)
class Cost:
    """Comparable minutes only. Acquisition is sunk. None means not measured."""

    acquisition: float | None = None
    rebuild: float | None = None
    verify: float | None = None
    chance: float | None = None
    maintenance: float = 0

    def __post_init__(self):
        """功能名：确认记忆成本与重用概率的量纲范围。
        适用条件：各项成本已折合成可比较的分钟数，概率以零至一表示。
        子功能：核对取得、重建、核验、维护成本及概率，保留可选项的缺测状态。
        不适用条件：不把未知成本写成零，不计算收益或采纳资格。
        """
        check(
            all(
                x is None or number(x)
                for x in (self.acquisition, self.rebuild, self.verify)
            )
            and (self.chance is None or number(self.chance, 1))
            and number(self.maintenance),
            "cost",
        )


@dataclass(frozen=True)
class Trial:
    """A host-labelled outcome, with a preassigned split and an independent source root."""

    method: str
    version: str
    split: str
    inputs: tuple[tuple[str, bool], ...]
    passed: bool

    def __post_init__(self):
        """功能名：核对试验记录的字段。
        适用条件：宿主已分配方法、版本、用途和检验结果。
        子功能：检查学习、检查或迁移分组，一至八个条件名互异且判断均为布尔值。
        不适用条件：不检验分组是否真正独立，也不证明试验有效。
        """
        check(
            text(self.method, 80)
            and key(self.version)
            and self.split in ("learn", "check", "transfer"),
            "trial",
        )
        check(
            type(self.passed) is bool
            and type(self.inputs) is tuple
            and 1 <= len(self.inputs) <= 8,
            "trial",
        )
        check(
            all(
                type(x) is tuple
                and len(x) == 2
                and text(x[0], 48)
                and type(x[1]) is bool
                for x in self.inputs
            ),
            "trial",
        )
        check(len({x[0] for x in self.inputs}) == len(self.inputs), "trial")


@dataclass(frozen=True)
class Note:
    """An immutable edition. References bind to exact ids and never float to later editions."""

    id: str
    part: str
    kind: str
    title: str
    body: str
    event: str
    occurred: datetime
    source: str
    origin: str = "stated"
    role: str = "normal"
    tags: tuple[str, ...] = ()
    until: datetime | None = None
    due: datetime | None = None
    paths: tuple[tuple[str, ...], ...] = ()
    against: tuple[str, ...] = ()
    complete: bool = True
    feeling: Feeling = Feeling()
    cost: Cost = Cost()
    trial: Trial | None = None

    def __post_init__(self):
        """功能名：核定一条记忆版本的字段与内部约束。
        适用条件：构造不可变记录，种类、正文、时间和引用已传入。
        子功能：检查编号、来源、有效期、路径与反证，并核对承诺、试验和管理记录的附加要求。
        不适用条件：不检查其他记录是否已入库，也不凭字段齐全认定内容为真。
        """
        check(all(map(key, (self.id, self.part, self.kind, self.source))), "identifier")
        check(
            text(self.title, 96) and text(self.body, 16000) and text(self.event, 96),
            "content",
        )
        check(
            self.origin in ("stated", "observed", "inferred", "retold", "imagined"),
            "origin",
        )
        check(self.role in ("normal", "duty", "personal", "review", "control"), "role")
        check(
            instant(self.occurred)
            and (
                self.until is None or instant(self.until) and self.until > self.occurred
            ),
            "time",
        )
        check(
            self.due is None
            or instant(self.due)
            and self.due >= self.occurred
            and self.kind == "promise",
            "due",
        )
        check(
            type(self.tags) is tuple
            and len(self.tags) <= 20
            and all(text(s, 48) for s in self.tags)
            and len(set(self.tags)) == len(self.tags),
            "tags",
        )
        check(
            type(self.paths) is tuple
            and len(self.paths) <= 16
            and all(p and keys(p) for p in self.paths),
            "paths",
        )
        check(
            len({frozenset(p) for p in self.paths}) == len(self.paths), "duplicate_path"
        )
        check(keys(self.against) and self.id not in self.references, "reference")
        check(
            type(self.complete) is bool
            and type(self.feeling) is Feeling
            and type(self.cost) is Cost,
            "metadata",
        )
        check(
            (self.trial is None and self.kind != "trial")
            or (
                type(self.trial) is Trial
                and self.kind == "trial"
                and self.part == "diary"
                and self.origin == "observed"
            ),
            "trial",
        )
        # Owner controls live in the same journal but cannot assert, challenge,
        # fulfil, or become evidence for a fact. Plugins own the payload schemas.
        check(
            control_kind(self.part, self.kind) == (self.role == "control")
            and (
                self.role != "control"
                or (
                    self.origin == "stated"
                    and not self.complete
                    and not self.references
                    and not self.tags
                    and self.trial is None
                )
            ),
            "control",
        )
        check(self.kind != "feeling" or self.until is not None, "feeling_end")
        check(
            self.kind != "promise"
            or (self.role == "duty" and self.origin == "stated" and self.until is None),
            "promise",
        )

    @property
    def references(self):
        """功能名：列出此版本直接引用的所有编号。
        适用条件：需要检查自引或缺失的引用目标。
        子功能：合并所有依据组及反证目标，按编号去重。
        不适用条件：不展开间接依赖。合并结果不能替代原来的与或关系。
        """
        return frozenset(self.against).union(*self.paths)

    @property
    def archive_only(self):
        """功能名：识别旧库摘录。
        适用条件：导入器保留的来源摘要或原件编号，包括已写入的旧账。
        子功能：按保留格式识别，不依赖可改动的标题或标签。
        不适用条件：无法凭此认证任意外部来源或识别人工改写。
        """
        return bool(
            self.source.startswith("legacy-")
            and re.fullmatch(r"legacy-[0-9a-f]{64}", self.source)
            or self.id.startswith("legacy-")
            and re.fullmatch(r"legacy-[0-9a-f]{24}-node-[1-9][0-9]{0,15}", self.id)
        )

    @property
    def root(self):
        # A possible explanation is not a verified observation.
        """功能名：判断一条记录能否成为推导起点。
        适用条件：检查一条未展开的记录，尚未决定能否交付。
        子功能：排除管理记录、带前提的结论和假设，仅保留陈述或观察来源。
        不适用条件：不能据此跳过时效、完整性和争议检查。
        """
        return (
            self.role != "control"
            and not self.archive_only
            and not self.paths
            and self.origin in ("observed", "stated")
            and self.kind != "hypothesis"
        )


@dataclass(frozen=True)
class Change:
    op: str
    target: str | None = None
    note: Note | None = None
    # Optional operator-supplied provenance. Never ranked as a second fact.
    utterance: str | None = None
    # A bounded exception may apply to exactly one named subject.
    subject: str | None = None

    def __post_init__(self):
        """功能名：核对一次变更所需的字段组合。
        适用条件：提交新增、换版、撤回、结案、归档、恢复或临时例外。
        子功能：核对动作名、目标、新版本、可选原话与对象，对临时例外追加限制。
        不适用条件：不决定目标是否仍然有效，交给账本结合历史检查。
        """
        check(
            self.op
            in (
                "add",
                "correct",
                "change",
                "override",
                "withdraw",
                "close",
                "archive",
                "restore",
            ),
            "action",
        )
        check(
            self.utterance is None
            or (
                self.op in ("add", "correct", "change", "override", "withdraw", "close")
                and text(self.utterance, 4000)
            ),
            "utterance",
        )
        check((self.target is None if self.op == "add" else key(self.target)), "target")
        check(
            (
                type(self.note) is Note
                if self.op in ("add", "correct", "change", "override")
                else self.note is None
            ),
            "note",
        )
        check(
            self.subject is None
            or self.op == "override"
            and valid_subject(self.subject),
            "subject",
        )
        if self.op == "override":
            check(
                self.note.part == "contacts"
                and self.note.kind == "preference"
                and self.note.origin == "stated"
                and self.note.until is not None
                and self.note.complete
                and not self.note.references,
                "override",
            )


def valid_subject(value):
    """功能名：判断适用对象名称能否登记。
    适用条件：收到待登记的对象标签。
    子功能：核对长度、首尾空白及控制字符。
    不适用条件：名称格式合格不代表人物身份已核准。
    """
    return (
        text(value, 48)
        and value == value.strip()
        and not any(ord(c) < 32 for c in value)
    )


@dataclass(frozen=True)
class Commit:
    token: str
    known: datetime
    changes: tuple[Change, ...]
    digest: str


@dataclass(frozen=True)
class Receipt:
    revision: int
    digest: str
    duplicate: bool
    ids: tuple[str, ...]


@dataclass(frozen=True)
class Horizon:
    valid_at: datetime
    known_by: datetime
    subject: str | None = None

    def __post_init__(self):
        """功能名：明确事实与已知信息的两个时间截点。
        适用条件：宿主指定要查看的生效时间和获知截止时间。
        子功能：分别验证时间格式及可选的例外对象。
        不适用条件：不读取系统时钟，也不要求两个时间相同。
        """
        check(instant(self.valid_at) and instant(self.known_by), "time")
        check(self.subject is None or valid_subject(self.subject), "subject")
