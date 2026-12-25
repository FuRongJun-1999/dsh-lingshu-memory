"""Pure append/verify logic. A commit is one indivisible, host-stamped batch."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, fields
from datetime import datetime
from itertools import chain
from typing import Protocol

from .model import (
    Change,
    Commit,
    Cost,
    Feeling,
    Horizon,
    Note,
    Receipt,
    Rejected,
    Scope,
    Trial,
    check,
    instant,
    key,
    parse_time,
)


def unique(items):
    """功能名：拒绝同一对象重复的字段名。
    适用条件：解码器按书写顺序传入尚未合并的键值对。
    子功能：比较原项数和转换为字典后的键数，重复时报告 duplicate_field。
    不适用条件：已变成字典的输入无法还原被覆盖的字段。
    """
    values = dict(items)
    check(len(values) == len(items), "duplicate_field")
    return values


def _reject_constant(_):
    """功能名：拒绝非标准数值常量。
    适用条件：严格解码器遇到常量标记。
    子功能：立即停止解析，由外层统一报告格式错误。
    不适用条件：不把异常数值换成零或缺失值。
    """
    raise Rejected("number")


_TEXT_DECODER = json.JSONDecoder(
    object_pairs_hook=unique, parse_constant=_reject_constant
)


def loads(blob):
    """功能名：读取严格的账本数据。
    适用条件：输入是一份待解析的结构化文本。
    子功能：文本复用严格解码器，字节保留编码检测。逐层查重，拒绝非标准数值。
    不适用条件：不验证版本链或字段是否符合某个业务对象。
    """

    try:
        if type(blob) is str:
            return _TEXT_DECODER.decode(blob)
        return json.loads(
            blob, object_pairs_hook=unique, parse_constant=_reject_constant
        )
    except (ValueError, UnicodeError, RecursionError) as exc:
        raise Rejected("json") from exc


def canonical(obj):
    """功能名：按固定格式写出可比较的文本。
    适用条件：数据由可序列化的值和日期时间组成。
    子功能：排序字段名、压紧分隔符、保留中文，并使用指定的日期时间编码。
    不适用条件：不接受非有限数值，不能代替结构或权限检查。
    """

    def encode(o):
        """功能名：补充日期时间的标准写法。
        适用条件：标准编码器遇到不能直接处理的对象。
        子功能：只把日期时间转换为带原偏移的标准字符串。
        不适用条件：不把任意对象的显示文本混入账本。
        """
        if type(o) is datetime:
            return o.isoformat()
        raise Rejected("value")

    return json.dumps(
        obj,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        default=encode,
        separators=(",", ":"),
    )


def digest(obj):
    """功能名：计算结构化材料的内容摘要。
    适用条件：同一套规范编码用于生成和复查材料。
    子功能：把规范文本转成 UTF-8 字节并计算 SHA-256 十六进制摘要。
    不适用条件：没有签名，不能证明作者或排除整份材料被重建。
    """
    return hashlib.sha256(canonical(obj).encode("utf-8")).hexdigest()


def sequence(raw):
    """功能名：把外部数组固定为内部序列。
    适用条件：解析到需要保留顺序的列表字段。
    子功能：仅接收列表，按原有顺序返回元组。
    不适用条件：不把文本拆成字符序列，不深入校验元素类型。
    """
    check(type(raw) is list, "sequence")
    return tuple(raw)


_NO_FEELING = Feeling()
_NO_COST = Cost()
_ZERO_FEELING = asdict(_NO_FEELING)
_ZERO_COST = asdict(_NO_COST)


def note_from(raw):
    """功能名：从存档复原一个版本。
    适用条件：记录已解码为字典，外部列表和日期仍需还原。
    子功能：复制字段，复原日期、标签、依据组、情绪、成本及可选试验，再交由记录类型核对。
    不适用条件：不追查来源真实性，缺字段或字段类型不符时拒绝。
    """
    check(type(raw) is dict, "note")
    values = dict(raw)
    for name in ("occurred", "until", "due"):
        if name in values and values[name] is not None:
            values[name] = parse_time(values[name])
    for name in ("tags", "against"):
        if name in values:
            values[name] = sequence(values[name])
    if "paths" in values:
        values["paths"] = tuple(sequence(p) for p in sequence(values["paths"]))
    try:
        if "feeling" in values:
            raw_feeling = values["feeling"]
            values["feeling"] = (
                _NO_FEELING
                if type(raw_feeling) is dict and raw_feeling == _ZERO_FEELING
                else Feeling(**raw_feeling)
            )
        if "cost" in values:
            raw_cost = values["cost"]
            # 0、0.0 与 False 在 Python 可相等，但存档字节和接受条件不同。
            values["cost"] = (
                _NO_COST
                if type(raw_cost) is dict
                and type(raw_cost.get("maintenance")) is int
                and raw_cost == _ZERO_COST
                else Cost(**raw_cost)
            )
        if values.get("trial") is not None:
            trial = dict(**values["trial"])
            trial["inputs"] = tuple(sequence(r) for r in sequence(trial["inputs"]))
            values["trial"] = Trial(**trial)
        return Note(**values)
    except (KeyError, TypeError) as exc:
        raise Rejected("note_fields") from exc


def change_from(data):
    """功能名：把外部变更还原为内部动作。
    适用条件：对象含动作名和允许的目标、原件、原话或对象范围。
    子功能：拒绝额外字段，复原可选原件，再核对动作所需字段。
    不适用条件：不接受自定义操作参数，不直接写入账本。
    """
    check(
        type(data) is dict
        and "op" in data
        and set(data) <= {"op", "target", "note", "utterance", "subject"},
        "change_fields",
    )
    raw = data.get("note")
    return Change(
        data["op"],
        data.get("target"),
        None if raw is None else note_from(raw),
        data.get("utterance"),
        data.get("subject"),
    )


def check_batch(changes):
    """功能名：检查一批变更的基本组成。
    适用条件：准备追加或重放一次不可拆开的提交。
    子功能：要求元组内有一至 4096 个已构造的变更。
    不适用条件：不在此处检查目标之间的冲突和顺序。
    """
    check(
        type(changes) is tuple
        and 1 <= len(changes) <= 4096
        and all(type(c) is Change for c in changes),
        "changes",
    )


def _descendants(target, successor):
    # Edges point to new editions only. The graph is acyclic by construction.
    """功能名：逐版列出某个版本及其后继。
    适用条件：索引中的每次换版只指向新编号。
    子功能：从目标开始顺着后继逐条产生编号，直到链尾。
    不适用条件：不用于可能成环的任意关系图。
    """
    while target is not None:
        yield target
        target = successor.get(target)


# Only exact original imports are interchangeable. Preserve distinct views
# and avoid sharing an exception with a successor or a different source.
_VIEW_FIELDS = tuple(f.name for f in fields(Note) if f.name != "id")


def _original(note, prior, utterance):
    """功能名：比较原件内容和沿革。
    适用条件：两条记录允许编号不同，仍须核对来源和版本。
    子功能：保留前身、原话和除编号外的记录字段。
    不适用条件：不按标题相似度或正文相同认定同源。
    """
    return prior, utterance, tuple(getattr(note, key) for key in _VIEW_FIELDS)


def original_key(row):
    """功能名：生成交付去重的原件比较值。
    适用条件：给定可比较的版本行。
    子功能：在原件信息外加入覆盖目标和适用对象。
    不适用条件：不可跨对象合并临时例外，也不作为读取凭证。
    """
    return (
        row.override_of,
        row.subject,
        _original(row.note, row.predecessor, row.utterance),
    )


def _preference_key(note, prior, utterance):
    """功能名：确定偏好例外适用的默认项。
    适用条件：建立或回放特定时间的偏好窗口。
    子功能：无前身的联系人偏好按相同原件分组，其他记录按自身编号区分。
    不适用条件：新版本不会自动继承旧窗口。
    """
    if note.part == "contacts" and note.kind == "preference" and prior is None:
        return _original(note, prior, utterance)
    return note.id


class _Index:
    """Rebuilt during verified replay. Never persisted or trusted separately."""

    def __init__(self):
        """功能名：为本次重放建立临时索引。
        适用条件：已确定要从头重建一份历史。
        子功能：初始化版本、后继、例外、状态集合与试验来源分配表。
        不适用条件：不从磁盘载入独立索引，也不在不同账本间共用。
        """
        self.items = {}
        self.successor = {}
        self.temporary = set()
        self.windows = {}
        self.defaults = {}
        self.closed = set()
        self.archived = set()
        self.withdrawn = set()
        self.assignments = {}

    def apply(self, changes):
        """功能名：把已验证的一批变更记入临时索引。
        适用条件：前置校验已经通过，按提交顺序逐批重放。
        子功能：登记条目和换版关系，更新例外区间、试验分配及结案、撤回、归档状态。
        不适用条件：不能在校验前先应用，也不负责持久化。
        """
        for c in changes:
            if c.note:
                n = c.note
                self.items[n.id] = n
                if n.trial:
                    self.assignments[n.source] = (
                        n.trial.method,
                        n.trial.version,
                        n.trial.split,
                    )
                if c.op == "override":
                    self.temporary.add(n.id)
                    scope = (self.defaults[c.target], c.subject)
                    self.windows.setdefault(scope, []).append(c)
                else:
                    if n.part == "contacts" and n.kind == "preference":
                        self.defaults[n.id] = _preference_key(n, c.target, c.utterance)
                    if c.target:
                        self.successor[c.target] = n.id
            elif c.op == "close":
                self.closed.update(_descendants(c.target, self.successor))
            elif c.op == "withdraw":
                self.withdrawn.add(c.target)
            elif c.op == "archive":
                self.archived.add(c.target)
            elif c.op == "restore":
                self.archived.remove(c.target)

    def _ended(self, name, known):
        """功能名：判断常规版本在指定时点是否已结束。
        适用条件：索引已应用相关提交，提供要比较的时点。
        子功能：核对结案标记和下一版本的生效时间。
        不适用条件：不单独判定归档、撤回或读取资格。
        """
        successor = self.successor.get(name)
        return name in self.closed or (
            successor is not None and self.items[successor].occurred <= known
        )

    def validate(self, changes, known):
        """功能名：结合已有历史检查整批动作。
        适用条件：当前索引只含先前已确认的提交。
        子功能：检查编号、引用、时钟、来源分组、继承关系、例外冲突和操作前提。
        不适用条件：不自动补齐缺失依赖，不写入索引或裁决正文真假。
        """
        additions = {c.note.id for c in changes if c.note}
        check(
            len(additions) == sum(c.note is not None for c in changes)
            and all(k not in self.items for k in additions),
            "duplicate_id",
        )
        targets = {c.target for c in changes if c.target}
        check(
            len(targets) == sum(c.target is not None for c in changes),
            "duplicate_target",
        )
        withdrawn = {c.target for c in changes if c.op == "withdraw"}
        assignments = {}
        proposed = {}
        for c in changes:
            n = c.note
            if n:
                check(
                    all(
                        (k in self.items or k in additions)
                        and k not in self.withdrawn
                        and k not in withdrawn
                        for k in n.references
                    ),
                    "missing_reference",
                )
                check(
                    n.occurred <= known
                    or (
                        n.origin == "stated"
                        and n.kind in ("promise", "preference", "agreement")
                    ),
                    "future_observation",
                )
                if n.trial:
                    # A withdrawal suppresses content but cannot recycle its source into a new split.
                    identity = (n.trial.method, n.trial.version, n.trial.split)
                    previous = self.assignments.get(
                        n.source, assignments.setdefault(n.source, identity)
                    )
                    check(previous == identity, "trial_lineage")
            if c.target is None:
                continue
            k = c.target
            check(k in self.items and k not in self.withdrawn, "missing_target")
            old = self.items[k]
            if c.op == "override":
                # An exception is tied to one exact default, never to its successors.
                check(
                    (old.part, old.kind, old.event) == (n.part, n.kind, n.event)
                    and old.root
                    and old.complete
                    and not old.against
                    and k not in self.temporary
                    and k not in self.archived
                    and not self._ended(k, n.occurred)
                    and old.occurred <= n.occurred
                    and (old.until is None or n.until <= old.until),
                    "override",
                )
                scope = (self.defaults[k], c.subject)
                batch = proposed.setdefault(scope, [])
                for existing in chain(self.windows.get(scope, ()), batch):
                    check(
                        existing.note.id in self.withdrawn
                        or existing.note.id in withdrawn
                        or existing.target in self.withdrawn
                        or existing.target in withdrawn
                        or self._ended(existing.target, n.occurred)
                        or n.until <= existing.note.occurred
                        or n.occurred >= existing.note.until,
                        "override_overlap",
                    )
                batch.append(c)
            elif c.op in ("correct", "change"):
                check(k not in self.temporary, "override")
                check(k not in self.successor and k not in self.closed, "stale_target")
                check(
                    (n.part, n.kind, n.event) == (old.part, old.kind, old.event),
                    "wrong_lineage",
                )
                check(n.origin in ("observed", "stated"), "unconfirmed_revision")
                if old.against:
                    # Do not downgrade a challenge by silently rewriting it to an ungrounded
                    # objection. Changing its premise or target requires an explicit withdrawal.
                    check(
                        n.complete
                        and n.against == old.against
                        and n.paths == old.paths,
                        "unconfirmed_revision",
                    )
                if old.trial:
                    check(n.source == old.source, "trial_lineage")
                check(
                    n.occurred == old.occurred
                    if c.op == "correct"
                    else n.occurred >= old.occurred,
                    "effective_time",
                )
                check(k not in n.references, "self_replacement")
            elif c.op == "close":
                check(old.kind == "promise", "not_promise")
                check(old.occurred <= known and not self._ended(k, known), "not_active")
                # Closing an active duty also cancels all pre-entered future versions.
                pending = set(_descendants(k, self.successor)) - {k}
                check(not pending & targets, "duplicate_target")
            elif c.op == "archive":
                check(
                    k not in self.archived
                    and (old.role != "duty" or self._ended(k, known)),
                    "protected",
                )
            elif c.op == "restore":
                check(k in self.archived, "not_archived")


_WIRE_FIELDS = {
    cls: tuple(f.name for f in fields(cls))
    for cls in (Change, Note, Feeling, Cost, Trial)
}


def _row(value):
    """功能名：提取不可变值的存档字段。
    适用条件：变更、条目及其已核对的值对象。
    子功能：按声明的字段取值，复用时间、文本和元组，避免对每次时间戳执行深拷贝。
    不适用条件：不可传入含可变成员或任意附加字段的外部数据。
    """
    return {k: getattr(value, k) for k in _WIRE_FIELDS[type(value)]}


def _change_data(change):
    # Keep the canonical bytes of earlier entries, including their hash chain.
    """功能名：保持旧版变更的字段写法。
    适用条件：把变更转换为计算摘要或保存账本的字典。
    子功能：导出数据字段，省略未填写的原话和适用对象。
    不适用条件：不删除已经填写的原话，不给旧记录补造新字段。
    """
    raw = _row(change)
    n = change.note
    if n is not None:
        note = raw["note"] = _row(n)
        note["feeling"] = _ZERO_FEELING if n.feeling is _NO_FEELING else _row(n.feeling)
        note["cost"] = _ZERO_COST if n.cost is _NO_COST else _row(n.cost)
        if n.trial is not None:
            note["trial"] = _row(n.trial)
    if change.utterance is None:
        del raw["utterance"]
    if change.subject is None:
        del raw["subject"]
    return raw


def _commit_data(commit):
    """功能名：组合一次提交的存档结构。
    适用条件：已有提交令牌、获知时间、变更与摘要。
    子功能：保持变更顺序，逐项转成存档字典并附上这一批的摘要。
    不适用条件：不在导出时重新解释动作或调整发生时间。
    """
    return {
        "token": commit.token,
        "known": commit.known,
        "changes": [_change_data(c) for c in commit.changes],
        "digest": commit.digest,
    }


def _stamp(head, token, known, changes):
    """功能名：把一批变更接到前一版摘要。
    适用条件：已有前一摘要、本批令牌、获知时间及有序变更。
    子功能：按固定顺序整体编码后取内容摘要。
    不适用条件：不能代替密钥签名，也不检查令牌是否重复。
    """
    return digest([head, token, known, [_change_data(c) for c in changes]])


@dataclass(frozen=True)
class Ledger:
    scope: Scope
    commits: tuple[Commit, ...] = ()

    @property
    def head(self):
        """功能名：取当前账本末端摘要。
        适用条件：手头已有指定范围的账本对象。
        子功能：有提交就取最后一批的摘要，空账本用格式标识和范围计算起点。
        不适用条件：不重新验算所有提交，不凭此值判断两份历史谁更可信。
        """
        return (
            self.commits[-1].digest
            if self.commits
            else digest(["lingshu/1", asdict(self.scope)])
        )

    def includes(self, checkpoint):
        """功能名：核对眼前历史是否包含已知锚点。
        适用条件：持有人保留了空账本或某次提交的摘要。
        子功能：先比对相同范围的起点，再顺序比对各提交。
        不适用条件：不能把时间较新的陌生分支自动接入。
        """
        return checkpoint == Ledger(self.scope).head or any(
            c.digest == checkpoint for c in self.commits
        )

    def lookup(self, token):
        """功能名：由写入令牌找回提交回执。
        适用条件：持有人提供格式合规的令牌。
        子功能：命中时返回当次提交版本和摘要，否则报告未知。
        不适用条件：回执不能证明外部行动已经执行或原件仍可读。
        """
        check(key(token), "stamp")
        for i, c in enumerate(self.commits, 1):
            if token == c.token:
                return {"status": "committed", "revision": i, "head": c.digest}
        return {"status": "unknown"}

    def append(self, changes, *, expected, token, known):
        """功能名：核对并追加一批变动。
        适用条件：在给定账本上提交非空变动、预期版本、令牌和获知时间。
        子功能：先核对同令牌重试，首次提交才检查账本头与时间顺序，重建索引验证整批并生成新账本和回执。
        不适用条件：同令牌不同内容会被拒绝，返回对象不代表已经写到磁盘。
        """
        check(key(token) and instant(known), "stamp")
        check_batch(changes)
        for i, old in enumerate(self.commits, 1):
            if token == old.token:
                check(
                    canonical([_change_data(c) for c in changes])
                    == canonical([_change_data(c) for c in old.changes]),
                    "token_conflict",
                )
                return self, Receipt(
                    i, old.digest, True, tuple(c.note.id for c in old.changes if c.note)
                )
        check(expected == self.head, "stale_snapshot")
        check(not self.commits or self.commits[-1].known <= known, "clock_regression")
        index = _Index()
        for commit in self.commits:
            index.apply(commit.changes)
        index.validate(changes, known)
        stamp = _stamp(self.head, token, known, changes)
        event = Commit(token, known, changes, stamp)
        return Ledger(self.scope, (*self.commits, event)), Receipt(
            len(self.commits) + 1,
            stamp,
            False,
            tuple(c.note.id for c in changes if c.note),
        )

    def dump(self):
        """功能名：把整份账本导出为规范存档。
        适用条件：账本内容已在内存中，调用者需要落盘或逐字复验。
        子功能：输出格式标识、范围、末端摘要和全部提交，以换行结束。
        不适用条件：不负责落盘、加密或清除已撤回的历史内容。
        """
        return (
            canonical(
                {
                    "format": "lingshu/1",
                    "scope": asdict(self.scope),
                    "head": self.head,
                    "commits": [_commit_data(c) for c in self.commits],
                }
            )
            + "\n"
        )

    @classmethod
    def load(cls, blob, scope, *, max_changes=None):
        """功能名：从存档复算完整历史。
        适用条件：宿主已提供预期范围和完整文本。
        子功能：在重放前核对可选变更上限，再校验范围、顺序、每批变更、摘要与规范文本。
        不适用条件：不能跳过损坏批次继续读取，不判断提供范围的宿主是谁。
        """
        data = loads(blob)
        check(
            type(scope) is Scope
            and type(data) is dict
            and set(data) == {"scope", "format", "head", "commits"}
            and data["format"] == "lingshu/1",
            "format",
        )
        check(data["scope"] == asdict(scope), "scope")
        if max_changes is not None:
            check(type(max_changes) is int and max_changes >= 0, "budget")
            events = data["commits"]
            check(type(events) is list, "format")
            check(len(events) <= max_changes, "input_budget")
            remaining = max_changes
            for entry in events:
                check(
                    type(entry) is dict and type(entry.get("changes")) is list, "commit"
                )
                remaining -= len(entry["changes"])
                check(remaining >= 0, "input_budget")
        out = cls._replay(scope, data["head"], sequence(data["commits"]))
        check(blob == out.dump(), "integrity")
        return out

    @classmethod
    def _replay(cls, scope, expected, events, *, limit=None, max_changes=None):
        """功能名：逐批核对并重放提交。
        适用条件：上层已核对范围和清单，提供完整内联历史或分批还原的 Markdown 提交。
        子功能：共用令牌、时序、语义及摘要检查。分批读取还逐笔核对规范字段与还原长度。
        不适用条件：仅凭目录判断原件仍可用，或以局部提交代替全部历史。
        """
        empty = cls(scope)
        head = empty.head
        # 所有版本号均为 64 个 ASCII 字符，外壳字节数恒定。批次间各有一个逗号。
        size = len(empty.dump().encode("utf8"))
        index = _Index()
        commits = []
        tokens = set()
        for event in events:
            check(
                type(event) is dict
                and set(event) == {"token", "known", "changes", "digest"},
                "commit",
            )
            token = event["token"]
            known = parse_time(event["known"])
            check(
                key(token)
                and token not in tokens
                and (not commits or commits[-1].known <= known),
                "integrity",
            )
            if max_changes is not None:
                check(type(event["changes"]) is list, "commit")
                max_changes -= len(event["changes"])
                check(max_changes >= 0, "input_budget")
            changes = tuple(change_from(c) for c in sequence(event["changes"]))
            check_batch(changes)
            index.validate(changes, known)
            if limit is not None:
                wire = canonical(event)
                size += len(wire.encode("utf8")) + bool(commits)
                check(size <= limit, "journal_limit")
                # 内联账本由 load 比对完整字节。此处分批比对，不能默认补齐丢失的字段。
                normalized = [_change_data(c) for c in changes]
                check(
                    wire == canonical(dict(event, changes=normalized, known=known)),
                    "integrity",
                )
                head = digest([head, token, known, normalized])
            else:
                head = _stamp(head, token, known, changes)
            check(head == event["digest"], "integrity")
            tokens.add(token)
            commits.append(Commit(token, known, changes, head))
            index.apply(changes)
        check(limit is None or size <= limit, "journal_limit")
        check(head == expected, "integrity")
        return cls(scope, tuple(commits))


class Store(Protocol):
    scope: Scope

    def read(self) -> Ledger:
        """功能名：约定存储端口读取结果。
        适用条件：调用方持有已绑定范围的存储端口。
        子功能：实现方返回完整、不可变的账本版本。
        不适用条件：不保证下次读取仍是同一版本。
        """
        ...

    def write(
        self, changes: tuple[Change, ...], *, expected: str, token: str, known: datetime
    ) -> Receipt:
        """功能名：约定端口批量提交。
        适用条件：给定变更、预期版本、写入令牌和获知时间。
        子功能：实现方在同一提交边界核对重试和版本并返回回执。
        不适用条件：不能将部分完成当成整批成功，也不承诺跨机持久化。
        """
        ...


@dataclass(frozen=True)
class Edition:
    note: Note
    known: datetime
    revision: int
    predecessor: str | None
    state: str
    archived: bool
    utterance: str | None = None
    override_of: str | None = None
    subject: str | None = None
    corrected: bool = False


def scheduled(log: Ledger, now: datetime, enabled: frozenset[tuple[str, str]]):
    """功能名：取得已登记、到生效时可见的未来常规版本。
    适用条件：持有人给定当前时间和允许预览的种类。
    子功能：按提交顺序复用换版和结案索引，排除撤回、归档、同刻替代和临时例外。
    不适用条件：不预测新增变更，不把预告加入当前事实或可读依据。
    """
    index = _Index()
    for commit in log.commits:
        if commit.known <= now:
            index.apply(commit.changes)
        else:
            # 与 project 一致，撤回和归档也约束回看。
            index.apply(
                tuple(
                    c
                    for c in commit.changes
                    if c.op in ("archive", "restore", "withdraw")
                )
            )
    return tuple(
        n
        for k, n in index.items.items()
        if (n.part, n.kind) in enabled
        and n.occurred > now
        and k not in index.temporary
        and k not in index.archived
        and k not in index.withdrawn
        and not index._ended(k, n.occurred)
    )


def project(log: Ledger, horizon: Horizon):
    """功能名：按生效与获知时间还原版本状态。
    适用条件：已有通过核验的提交历史和两个时间截点。
    子功能：逐批区分纠错、更改、结案、到期和临时例外，遇撤回追溯隐藏，归档单独标注。
    不适用条件：归档不等于反证，旧编号不会自动引用新版的正文。
    """
    hidden = set()
    archived = set()
    replaced = set()
    closed = set()
    successor = {}
    temporary = {}
    active = {}
    rows = []
    for rev, commit in enumerate(log.commits, 1):
        for c in commit.changes:
            if c.op == "withdraw":
                hidden.add(c.target)
            elif c.op == "archive":
                archived.add(c.target)
            elif c.op == "restore":
                archived.discard(c.target)
            if commit.known > horizon.known_by:
                continue
            if c.op == "override":
                if c.note.occurred <= horizon.valid_at:
                    temporary[c.note.id] = c
                    rows.append((c.note, commit.known, rev, None, c.utterance, False))
                continue
            if c.note and c.target:
                successor[c.target] = c.note.id
            if c.note is not None and c.note.occurred <= horizon.valid_at:
                if c.target:
                    replaced.add(c.target)
                rows.append((c.note, commit.known, rev, c.target, c.utterance, c.op == "correct"))
            if c.op == "close" and commit.known <= horizon.valid_at:
                closed.update(_descendants(c.target, successor))
    # Withdrawal is retroactive. Only resolve windows after seeing the full
    # journal. A specific subject wins over the unqualified window, regardless
    # of arrival order. Overlap at the same specificity is rejected on write.
    defaults = (
        {
            n.id: _preference_key(n, prior, utterance)
            for n, _, _, prior, utterance, _ in rows
            if n.part == "contacts" and n.kind == "preference" and n.id not in temporary
        }
        if temporary
        else {}
    )
    for k, c in temporary.items():
        target = defaults[c.target]
        if (
            k not in hidden
            and c.target not in hidden
            and c.target not in replaced
            and horizon.valid_at < c.note.until
            and (c.subject is None or c.subject == horizon.subject)
            and (target not in active or c.subject is not None)
        ):
            active[target] = k
    result = []
    for n, known, rev, prior, utterance, corrected in rows:
        exception = temporary.get(n.id)
        if n.id in hidden or (exception and exception.target in hidden):
            continue
        state = "live"
        if n.id in replaced:
            state = "superseded"
        elif n.id in closed:
            state = "closed"
        elif n.until and horizon.valid_at >= n.until:
            state = "expired"
        elif defaults.get(n.id) in active:
            state = "overridden"
        elif exception and exception.target in replaced:
            state = "superseded"
        elif exception and active.get(defaults[exception.target]) != n.id:
            state = "conditional"
        result.append(
            Edition(
                n,
                known,
                rev,
                prior if prior not in hidden else None,
                state,
                n.id in archived,
                utterance if prior not in hidden else None,
                exception.target if exception else None,
                exception.subject if exception else None,
                corrected and prior not in hidden,
            )
        )
    return tuple(result)


@dataclass(frozen=True)
class Comparison:
    relation: str
    common_revisions: int
    candidate_only: int
    current_only: int
    competing_tokens: int
    unmatched_withdrawals: int


def compare(current: Ledger, candidate: Ledger):
    """功能名：比较同一范围内的两份历史。
    适用条件：当前账本和候选账本均已核对。
    子功能：逐项比较公共前缀，报告相同、较旧、延伸或分叉，以及尾部令牌和撤回差别。
    不适用条件：不按时间拼接历史，不写入任何版本。
    """
    check(
        type(current) is Ledger
        and type(candidate) is Ledger
        and current.scope == candidate.scope,
        "scope",
    )
    common = 0
    for a, b in zip(current.commits, candidate.commits, strict=False):
        if a.digest != b.digest:
            break
        common += 1
    local = current.commits[common:]
    incoming = candidate.commits[common:]
    if local and incoming:
        relation = "diverged"
    elif local:
        relation = "older"
    elif incoming:
        relation = "extends"
    else:
        relation = "same"

    def withdrawals(commits):
        """功能名：收集某段历史中的撤回对象。
        适用条件：两份账本已确定公共前缀。
        子功能：从后续变动提取不重复的撤回编号。
        不适用条件：不计归档、结案或一般换版。
        """
        return {
            c.target for entry in commits for c in entry.changes if c.op == "withdraw"
        }

    return Comparison(
        relation,
        common,
        len(incoming),
        len(local),
        len({c.token for c in local} & {c.token for c in incoming}),
        len(withdrawals(local) ^ withdrawals(incoming)),
    )
