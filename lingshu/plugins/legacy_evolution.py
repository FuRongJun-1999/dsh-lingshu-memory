"""演化账本的逐行只读核对。文件顺序和本地钟都不能替代操作审计。"""

from __future__ import annotations

import hashlib
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime

from ..kernel.ledger import digest
from ..kernel.model import check, short
from .graph_format import decode
from .legacy_events import MAX_NODES, MAX_REFS
from .legacy_sidecars import EVOLUTION

KEY = r"evo-[0-9]{8}-[0-9]{6}-[0-9a-f]{4}"
HEADING = re.compile(r"## (" + KEY + r") · `([^`]{1,256})`")
BULLET = re.compile(r"- \*\*(规律|缺失条件|动作|状态|证据|来源|时间|回滚自)\*\*：(.+)")
KINDS = ("condition_gap", "general", "layer_shift", "rollback")
FIELDS = (
    "confidence",
    "importance",
    "layer",
    "verification_basis",
    "condition_space",
    "non_applicable_conditions",
    "edges",
    "valid_until",
)


@dataclass(frozen=True)
class Span:
    """仅供持有人在原件内定位。区间含末行和下一条标题之前的空行。"""

    path: str
    file_sha256: str
    start: int
    end: int
    sha256: str
    entry: str
    kind: str
    local_time: str
    rollback_of: str | None


def _fingerprints(state):
    """功能名：按八个固定字段分别核对。适用条件：已解析的旧状态。
    子功能：保留字段是否存在的差别，摘要只留进程内。不适用条件：校验旧签名或判断真伪。
    """
    return tuple(
        bytes.fromhex(digest(state[k])) if k in state else None for k in FIELDS
    )


def _compare_fields(left, right, changed):
    """功能名：统计不符字段。适用条件：两份已有状态。
    子功能：按固定名称计数，同一次可命中多项。不适用条件：推断差异原因。
    """
    if left == right:
        return "aligned"
    changed.update(k for k, a, b in zip(FIELDS, left, right, strict=True) if a != b)
    return "different"


def projection(layer, header):
    """功能名：投影冻结节点的状态。适用条件：可解析的候选原件。
    子功能：按旧版 state_of 忽略空值并以目录补层，保留空数组和空对象。
    不适用条件：以投影相同证明同一主体、正文相同或从未撤回。
    """
    state = {k: header[k] for k in FIELDS if header.get(k) is not None}
    state.setdefault("layer", layer)
    return _fingerprints(state)


def _state(obj):
    """功能名：识别旧演化状态。适用条件：唯一状态块。
    子功能：拒绝未知字段、无类型及不成对的前后像。缺省和空对象分别计数。
    不适用条件：推测旧作者未写明的意图。
    """
    check(type(obj) is dict and obj.get("kind") in KINDS, "kind")
    check(obj.keys() in ({"kind"}, {"kind", "before", "after"}), "fields")
    for key in ("before", "after"):
        if key in obj:
            check(type(obj[key]) is dict and obj[key].keys() <= set(FIELDS), "fields")
    return obj


class Evolution:
    """只保存计数、对照摘要、回滚指向和小批选中项的原始位置。"""

    def __init__(self, file_sha256, selected):
        """功能名：新建一份核对。适用条件：已枚举演化文件及已检查的小批目标。
        子功能：限制条目和引用数。不适用条件：跨文件、跨域拼接。
        """
        self.file_sha256 = file_sha256
        self.selected = selected
        self.refs = defaultdict(list)
        self.kept = 0
        self.latest = {}
        self.entries = {}
        self.uncertain = set()
        self.counts, self.gaps, self.kinds = Counter(), Counter(), Counter()
        self.changed = Counter()
        self.start = 0
        self.end = 0

    def line(self, n, raw):
        """功能名：承接一行。适用条件：按文件物理顺序、含原换行，过长行交空标志。
        子功能：严格识别旧写入器的标题、说明和状态块，保留断行缺口并在下个标题恢复。
        不适用条件：容错修补原件或把多行自由文本重写进新库。
        """
        self.end = n
        try:
            text = raw.decode("utf-8").rstrip("\r\n") if raw is not None else None
        except UnicodeError:
            text = None
        if text is None:
            self.gaps["oversize_line" if raw is None else "invalid_utf8"] += 1
            if self.start:
                self.bad = True
            return
        match = HEADING.fullmatch(text)
        if match:
            if self.start:
                self._finish(n - 1)
            check(self.counts["entries"] < MAX_NODES, "capacity")
            self.start = n
            self.entry, self.node = match.groups()
            self.block = hashlib.sha256(raw)
            self.bad = not short(self.node, 256)
            self.labels = set()
            self.when = self.target = None
            self.phase = "fields"
            self.state = None
            return
        if not self.start:
            if text and not (text == "# 演化账本 · md_cg" or text.startswith("> ")):
                self.gaps["outside"] += 1
            return
        self.block.update(raw)
        if self.bad:
            return
        try:
            self._field(text)
        except (ValueError, OverflowError, RecursionError):
            self.bad = True

    def _field(self, text):
        """功能名：按固定顺序取证。适用条件：标题之后。
        子功能：检查重复标签、时间和唯一一行状态对象。不适用条件：将无时区时间变为 UTC。
        """
        if self.phase == "json":
            self.state = _state(decode(text))
            self.phase = "fence"
        elif self.phase == "fence":
            check(text == "```", "fence")
            self.phase = "done"
        elif text:
            check(self.phase == "fields", "suffix")
            if text == "```json state":
                self.phase = "json"
                return
            match = BULLET.fullmatch(text)
            check(match is not None and match[1] not in self.labels, "bullet")
            label, value = match.groups()
            check(value.strip(), "blank")
            self.labels.add(label)
            if label == "时间":
                parsed = datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
                check(parsed.isoformat(" ") == value, "date")
                self.when = value
            if label == "回滚自":
                check(re.fullmatch(KEY, value), "target")
                self.target = value

    def _finish(self, end):
        """功能名：结算一条变更。适用条件：已看到下一标题或文件末尾。
        子功能：区分无归属、重复号、回滚指向和相邻状态差异，保留小批原件位置。
        不适用条件：根据状态相等撤销撤回、判定恢复成功或认定身份连续。
        """
        c = self.counts
        c["entries"] += 1
        node = None if self.node == "—" else self.node
        if node is None:
            c["unbound"] += 1
        if self.entry in self.entries:
            self.gaps["duplicate_entry"] += 1
            self.uncertain.add(self.entries[self.entry])
            self.bad = True
        valid = (
            not self.bad
            and self.phase == "done"
            and self.when
            and "规律" in self.labels
        )
        kind = self.state["kind"] if valid else "unknown"
        if kind == "rollback":
            if not self.target:
                self.gaps["rollback_without_target"] += 1
                self.uncertain.add(node)
            elif not node or self.entries.get(self.target) != node:
                self.gaps["rollback_unmatched"] += 1
                self.uncertain.add(node)
        elif self.target:
            valid, kind = False, "unknown"
        self.entries[self.entry] = node if valid and kind != "rollback" else None
        self.kinds[kind] += 1
        if not valid:
            self.gaps["invalid_entry"] += 1
            self.uncertain.add(node)
        else:
            self._compare(node)
        if node and not valid:
            self.latest[node] = None
        if valid and node in self.selected:
            check(self.kept < MAX_REFS, "capacity")
            self.kept += 1
            self.refs[node].append(
                Span(
                    EVOLUTION,
                    self.file_sha256,
                    self.start,
                    end,
                    self.block.hexdigest(),
                    self.entry,
                    kind,
                    self.when,
                    self.target,
                )
            )

    def _compare(self, node):
        """功能名：比较同号相邻状态。适用条件：旧编号相同且两份状态非空。
        子功能：分开统计空侧、完全未记、相同和不符。不适用条件：将缺口判为写入错误。
        """
        c = self.counts
        before, after = self.state.get("before"), self.state.get("after")
        if before is None:
            c["no_pair"] += 1
        else:
            c["pairs"] += 1
            c["empty_before"] += not before
            c["empty_after"] += not after
        if node:
            if node in self.latest:
                prior = self.latest[node]
                if prior and before:
                    c[_compare_fields(prior, _fingerprints(before), self.changed)] += 1
                else:
                    c["not_comparable"] += 1
            self.latest[node] = _fingerprints(after) if after else None

    def finish(self, nodes):
        """功能名：归总演化证据。适用条件：文件摘要核验成功后调用一次。
        子功能：与旧事件中的可定位编号求交集。不适用条件：用演化条目填补操作审计空档。
        """
        if self.start:
            self._finish(self.end)
            self.start = 0
        if not self.counts["entries"]:
            self.gaps["no_entries"] += 1
        return {
            "file_sha256": self.file_sha256,
            "lines": self.end,
            "counts": self.counts,
            "kinds": self.kinds,
            "different_fields": self.changed,
            "gaps": self.gaps,
            "ids": len(self.latest),
            "without_event": len(self.latest.keys() - nodes.keys()),
            "status": "DEFER",
        }

    def reconcile(self, current):
        """功能名：核对冻结候选的最后投影。适用条件：同一清单已核完全部候选层。
        子功能：分开统计缺号、同号多件、不可核对、相同和不同。
        不适用条件：同号多件择一覆盖，或认定文件末项是时间上最新事实。
        """
        counts, changed = Counter(), Counter()
        for node, last in self.latest.items():
            if node not in current:
                key = "not_in_candidates"
            elif current[node] is None:
                key = "multiple_candidates"
            elif node in self.uncertain or not last:
                key = "not_comparable"
            else:
                key = _compare_fields(last, current[node], changed)
            counts[key] += 1
        return {"counts": counts, "different_fields": changed}
