"""仅核对旧表头的引用声明。所有位置按原始字面分组，永不解引用。"""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import re

from ..kernel.model import short


@dataclass(frozen=True, slots=True, repr=False)
class Reference:
    """单个引用的进程内比较键。位置、短校验位和节点都不出现在回执里。"""

    status: str
    precision: str = "unknown"
    src: bool = False
    location: bytes | None = None
    interval: tuple[int, int] | None = None
    mark: str | None = None


def _binding(ref, label):
    """功能名：从文档或代码引用取得区间。适用条件：旧候选头部有对应键。
    子功能：分别核对定位文字、相对路径、行号和旧式短标记，另记精度及转写来源指针。
    不适用条件：访问路径、归一大小写、比较真实内容或确认文件仍然存在。
    """
    if type(ref) is not dict:
        return Reference("not_object")
    detail = ref.get("precise")
    precision = (
        "exact" if detail is True else "approximate" if detail is False else "unknown"
    )
    src = "src" in ref
    if not all(short(ref.get(k), 4096) for k in ("root", "path", label)):
        return Reference("labels", precision, src)
    path = ref["path"]
    if ":" in path or any(
        p in ("", ".", "..") for p in path.replace("\\", "/").split("/")
    ):
        return Reference("relative_path", precision, src)
    lo, hi = ref.get("lineno"), ref.get("end")
    if type(lo) is not int or type(hi) is not int or not 1 <= lo <= hi <= 2**63 - 1:
        return Reference("line_range", precision, src)
    # short 已排除控制字符，分隔符不可能出现在两侧字符串里。
    location = sha256((ref["root"] + "\0" + path).encode()).digest()
    mark = ref.get("hash")
    if type(mark) is not str or not re.fullmatch("[0-9a-f]{12}", mark):
        return Reference("short_mark", precision, src, location, (lo, hi))
    return Reference("located", precision, src, location, (lo, hi), mark)


def collect(header):
    """功能名：登记单件来源声明。适用条件：本轮已核验原件。
    子功能：区分坏头、无引用、单路与同时具备两路。不适用条件：把缺字段猜作某份原文。
    """
    if header is None:
        return None
    return (
        _binding(header["doc_ref"], "anchor") if "doc_ref" in header else None,
        _binding(header["code_ref"], "name") if "code_ref" in header else None,
    )


def _summary(items):
    """功能名：同类引用的反向计数。适用条件：同一冻结清单及同一筛选范围。
    子功能：按根和相对路径分组，分别统计位置、行区间、重复和同区间不同短标记。
    不适用条件：以短标记相同认定原文相同，或以不同标记认定哪份更新。
    """
    totals, precision, states = Counter(), Counter(), Counter()
    locations, spans = Counter(), {}
    for item in items:
        if item is None:
            continue
        states[item.status] += 1
        precision[item.precision] += 1
        if item.src:
            totals["src_key"] += 1
        if item.location is None:
            continue
        locations[item.location] += 1
        key = (item.location, item.interval)
        first, n, different = spans.get(key, (None, 0, False))
        if item.mark is not None:
            if first is not None and item.mark != first:
                different = True
            first = first or item.mark
        spans[key] = first, n + 1, different
    totals.update(
        references=sum(states.values()),
        locations=len(locations),
        most_at_one_location=max(locations.values(), default=0),
        spans=len(spans),
        repeated_spans=sum(n > 1 for _, n, _ in spans.values()),
        different_marks=sum(different for _, _, different in spans.values()),
        references_at_different_marks=sum(
            n for _, n, different in spans.values() if different
        ),
    )
    return {"totals": totals, "shape": states, "precision": precision}, locations.keys()


def report(rows):
    """功能名：汇总候选来源去向。适用条件：已从同一批表头收集两种声明。
    子功能：逐件分桶，分文档和代码复核，返回固定计数。不适用条件：从预览重建原件或授权。
    """
    files = Counter()
    for row in rows:
        if row is None:
            files["bad_header"] += 1
        elif all(row):
            files["both"] += 1
        elif row[0]:
            files["document"] += 1
        elif row[1]:
            files["code"] += 1
        else:
            files["neither"] += 1
    docs, doc_keys = _summary(row[0] for row in rows if row is not None)
    code, code_keys = _summary(row[1] for row in rows if row is not None)
    shared = len(doc_keys & code_keys)
    return dict(
        files=files,
        locations=len(doc_keys) + len(code_keys) - shared,
        shared_locations=shared,
        doc_ref=docs,
        code_ref=code,
    )
