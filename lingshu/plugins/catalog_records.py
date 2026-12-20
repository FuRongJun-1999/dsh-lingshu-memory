"""编目卡绑定原件的确切版本，只供持有人分类，不提供证据或偏好。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from ..kernel import Change, Note
from ..kernel.ledger import canonical, digest, loads, sequence
from ..kernel.model import check, key, short


@dataclass(frozen=True)
class Heading:
    """名称供显示，同一维度下用编号区分重名。"""

    id: str
    name: str

    def __post_init__(self):
        """功能名：核对分类项编号和显示名称。
        适用条件：会话或物品分类已明确提供这两个值。
        子功能：按编号规则和单行名称长度检查，拒绝空白或超长名称。
        不适用条件：不以同名断定同一对象，不检查其他版本。
        """
        check(key(self.id) and short(self.name, 64), "heading")

    @classmethod
    def from_data(cls, raw):
        """功能名：从原始字段建立分类项。
        适用条件：收到会话或物品的编号及名称。
        子功能：只接收这两个字段，再交给分类项自身校验。
        不适用条件：不从名称猜编号，也不保留其他输入字段。
        """
        check(type(raw) is dict and set(raw) == {"id", "name"}, "heading")
        return cls(**raw)


def _terms(values, size):
    """功能名：检查一组短词。
    适用条件：编目已将标签、别名、用途或目录路径收成元组。
    子功能：检查数量、每项长度和单行要求，排除完全相同的重复项。
    不适用条件：不归并同义词，不替用户增删术语。
    """
    return (
        type(values) is tuple
        and len(values) <= 16
        and all(short(s, size) for s in values)
        and len(values) == len(set(values))
    )


def path_ok(path):
    """功能名：核对分类目录层级。
    适用条件：目录采用斜线逐级分隔。
    子功能：检查路径总长、最多六级和每一段的长度及非空性。
    不适用条件：只适用于分类名，不能据此访问文件系统。
    """
    return (
        short(path, 144)
        and len(path.split("/")) <= 6
        and all(short(piece, 48) for piece in path.split("/"))
    )


@dataclass(frozen=True)
class Filing:
    session: Heading | None = None
    objects: tuple[Heading, ...] = ()
    purposes: tuple[str, ...] = ()
    collections: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    function_name: str = ""
    identity: str = ""
    aliases: tuple[str, ...] = ()

    def __post_init__(self):
        """功能名：核对一份原件的完整编目。
        适用条件：可提供会话、物品、用途、分类、标签和检索线索。
        子功能：逐组核对类型、数量、物品编号唯一性、分类层级和别名最小长度。
        不适用条件：不把身份线索当作认证凭据，不判定线索与原文是否相符。
        """
        check(self.session is None or type(self.session) is Heading, "heading")
        check(
            type(self.objects) is tuple
            and len(self.objects) <= 16
            and all(type(x) is Heading for x in self.objects)
            and len({x.id for x in self.objects}) == len(self.objects),
            "heading",
        )
        check(
            _terms(self.purposes, 48)
            and (self.function_name == "" or short(self.function_name, 64))
            and (self.identity == "" or short(self.identity, 48))
            and _terms(self.aliases, 48)
            and all(len(s) >= 2 for s in self.aliases)
            and _terms(self.tags, 48)
            and _terms(self.collections, 144)
            and all(path_ok(p) for p in self.collections),
            "filing",
        )

    @classmethod
    def from_data(cls, raw):
        """功能名：将已知编目字段还原成不可变记录。
        适用条件：输入为一份编目映射，旧记录可以缺少扩展字段。
        子功能：按字段白名单读取会话和物品分类，序列转为元组，遗漏项取相应空值。
        不适用条件：不静默接受未知字段，不在恢复时增添自动推断。
        """
        check(
            type(raw) is dict
            and set(raw)
            <= {
                "session",
                "objects",
                "purposes",
                "collections",
                "tags",
                "function_name",
                "identity",
                "aliases",
            },
            "filing",
        )
        return cls(
            Heading.from_data(raw["session"])
            if raw.get("session") is not None
            else None,
            tuple(Heading.from_data(h) for h in sequence(raw.get("objects", []))),
            sequence(raw.get("purposes", [])),
            sequence(raw.get("collections", [])),
            sequence(raw.get("tags", [])),
            raw.get("function_name", ""),
            raw.get("identity", ""),
            sequence(raw.get("aliases", [])),
        )

    def headings(self):
        """功能名：逐项列出有编号的分类名称。
        适用条件：需要核对会话和物品的名称绑定。
        子功能：如有会话先给出会话，再按原顺序给出各物品，保留分类维度。
        不适用条件：不把自由标签、用途或人物名称当作有编号的分类项。
        """
        if self.session:
            yield "session", self.session
        for item in self.objects:
            yield "object", item


def _seal(scope, note, prior):
    """功能名：计算控制记录的来源摘要。
    适用条件：已有持有人范围、编目或笔记记录及其前版编号。
    子功能：将版本标记、所属部件、标识、标题、事项、时间、正文和前版一并取摘要。
    不适用条件：不认证操作者，不替代账本核验或外部签章。
    """
    return digest(
        [
            "catalog/1",
            asdict(scope),
            note.id,
            note.part,
            note.kind,
            note.title,
            note.event,
            note.occurred,
            note.body,
            prior,
        ]
    )


def annotation(scope, token, part, kind, title, event, when, body, prior=None):
    """功能名：构造本机持有人的一条管理变更。
    适用条件：已明确部件、动作令牌、记录类型、事项和登记内容。
    子功能：生成稳定编号，绑定范围与前版，标记为不参与证明的管理记录，按有无前版选择新增或更正。
    不适用条件：不直接提交，不把管理字段作为原件证据。
    """
    check(key(token), "stamp")
    ident = kind + "-" + digest([asdict(scope), token, kind, event])[:32]
    n = Note(
        ident,
        part,
        kind,
        title,
        canonical(body),
        event,
        when,
        "pending",
        role="control",
        complete=False,
    )
    n = replace(n, source=_seal(scope, n, prior))
    return Change("correct" if prior else "add", prior, n)


def decode(scope, row):
    """功能名：复核并读取管理记录。
    适用条件：持有人在指定范围内取得一版管理记录。
    子功能：核对编号前缀、无失效时间和包含前版的来源摘要，严格解码正文。
    不适用条件：不代替调用者检查具体业务字段和可见状态。
    """
    n = row.note
    check(
        n.id.startswith(n.kind + "-")
        and n.until is None
        and n.source == _seal(scope, n, row.predecessor),
        "filing",
    )
    return loads(n.body)


def file_change(scope, token, note, filing, *, prior=None):
    """功能名：编排原件的检索线索。适用条件：绑定明确版本。
    子功能：追加或更正编目，省略未用扩展字段以保持旧令牌重试一致。
    不适用条件：不改写原件、来源或可见范围。
    """
    check(type(filing) is Filing and note.role != "control", "filing")
    check(prior is not None or filing != Filing(), "filing")
    data = asdict(filing)
    # 不给未使用新字段的旧编目增加空值，保持同令牌重放的原始字节。
    for name in ("identity", "function_name", "aliases"):
        if not data[name]:
            del data[name]
    return annotation(
        scope,
        token,
        note.part,
        "filing",
        "filing",
        note.id,
        note.occurred,
        data,
        prior,
    )


def check_headings(ledger, *filings):
    """功能名：在写入前核对分类编号的既有含义。
    适用条件：准备新增或改动一份或多份编目。
    子功能：先查本批同维度编号是否冲突，再对照历次编目，已撤回来源的编号仍不能改指其他名称。
    不适用条件：不向当前目录交付不可见的旧名称、编号或数量，不用于浏览。
    """
    wanted = {}
    for filing in filings:
        for field, heading in filing.headings():
            name = wanted.setdefault((field, heading.id), heading.name)
            check(name == heading.name, "heading_conflict")
    if not wanted:
        return
    for commit in ledger.commits:
        for change in commit.changes:
            n = change.note
            if n and n.role == "control" and n.kind == "filing":
                prior = Filing.from_data(loads(n.body))
                for field, heading in prior.headings():
                    check(
                        wanted.get((field, heading.id), heading.name) == heading.name,
                        "heading_conflict",
                    )


class Files:
    """在同一次观察中，按部件和原件版本关联可见的编目卡。"""

    def __init__(self, view, *, only=None, allowed=None):
        """功能名：取本版编目。适用条件：已有读取视图。
        子功能：先限制目标，再验证版本和分类。不适用条件：不能用标签扩大读取范围。
        """
        self.items = {}
        self.previous = {}
        self.names = {}
        for row in view.controls:
            n = row.note
            if n.kind != "filing" or row.state != "live" or row.archived:
                continue
            if only is not None and n.event != only:
                continue
            if allowed is not None and n.event not in allowed:
                continue
            target = view.editions.get(n.event)
            if not target:
                continue  # withdrawn source, including during historical replay
            check(
                n.part == target.note.part
                and n.occurred == target.note.occurred
                and target.revision <= row.revision
                and n.event not in self.items,
                "filing",
            )
            filing = Filing.from_data(decode(view.scope, row))
            self.verify(filing)
            for field, heading in filing.headings():
                self.names[field, heading.id] = heading.name
            self.items[n.event] = filing
            self.previous[n.event] = n.id

    def verify(self, filing):
        """功能名：核对本次视图内的分类命名。
        适用条件：已有可见的名称映射和待加入的编目。
        子功能：按分类维度与编号逐项比较名称，有冲突立即停止。
        不适用条件：不检查未投影的旧编目，写入时仍须核对全账本。
        """
        for field, heading in filing.headings():
            check(
                self.names.get((field, heading.id), heading.name) == heading.name,
                "heading_conflict",
            )
