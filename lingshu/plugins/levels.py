"""分别计量地址、原文和同一事项内完整依据的实际交付内容。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace

from ..kernel import Horizon
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, keys, text

# 独立限制证据路径的整包计量次数。达到上限只表示本次停止，未排除其他路径。
MAX_PACKAGES = 64


@dataclass(frozen=True)
class Request:
    event: str
    targets: tuple[str, ...]
    level: str
    max_bytes: int = 8192
    max_items: int = 16
    max_states: int = 2048
    max_tokens: int | None = None
    optional: tuple[str, ...] = ()
    packing: str = "standard"

    def __post_init__(self):
        """功能名：核对分层调阅参数。
        适用条件：请求指定同一事项和地址、原文或依据层级。
        子功能：复用阅读额度检查，核对可选项、令牌上限和材料封装策略。
        不适用条件：仅原文层可带可选项或请求额外压缩，不检验实际访问资格。
        """
        check(
            text(self.event, 96) and self.level in ("address", "original", "evidence"),
            "level",
        )
        from . import reading

        reading.Request(
            self.targets, self.max_items, self.max_bytes, self.max_states, self.event
        )
        check(
            keys(self.optional)
            and not set(self.targets).intersection(self.optional)
            and (not self.optional or self.level == "original"),
            "selection",
        )
        check(
            type(self.packing) is str
            and self.packing in ("standard", "compact", "conserve")
            and (self.packing == "standard" or self.level == "original"),
            "encoding",
        )
        check(
            self.max_tokens is None
            or type(self.max_tokens) is int
            and 0 <= self.max_tokens <= 262144,
            "budget",
        )


@dataclass(frozen=True)
class Usage:
    """Plain-line selection at the same limits, before trying alternate wire formats."""

    items: int
    bytes_used: int
    tokens_used: int | None


@dataclass(frozen=True)
class Packet:
    status: str
    head: str
    request_digest: str
    reached: str = "none"
    ids: tuple[str, ...] = ()
    encoding: str = ""
    payload: str = ""
    bytes_used: int = 0
    tokens_used: int | None = None
    excluded: tuple[str, ...] = ()
    oversized: tuple[str, ...] = ()
    examined: int = 0
    packages_checked: int = 0
    plain_bytes: int = 0
    baseline: Usage | None = None


def _share(rows, *, columns):
    """功能名：把多行完全相同的元数据提取到公共部分。
    适用条件：输入为同一视图生成且字段一致的原文记录。
    子功能：保持每条正文独立，可按列重排，逐行发生和获知时间都相同时才共享时间值。
    不适用条件：不概括正文、不创造新编号，不因部分日期相同就省略其他行的时间差。
    """
    shared = {
        k: v
        for k, v in rows[0].items()
        if k != "body" and all(r[k] == v for r in rows[1:])
    }
    if not columns:
        data = [{k: v for k, v in row.items() if k not in shared} for row in rows]
        return canonical({"common": shared, "rows": data}) + "\n"

    fields = sorted(rows[0].keys() - shared.keys())
    table = {"common": shared, "columns": fields}
    # 两列只有逐行相同才能共用。只要有一次补录就保留两项时间。
    if (
        "learned" in fields
        and "occurred" in fields
        and all(r["learned"] == r["occurred"] for r in rows)
    ):
        fields.remove("learned")
        table["same_as"] = {"learned": "occurred"}
    table["rows"] = [[r[k] for k in fields] for r in rows]
    return canonical(table) + "\n"


_LINE_FIELDS = frozenset(
    (
        "scope",
        "id",
        "revision",
        "event",
        "origin",
        "part",
        "kind",
        "source",
        "occurred",
        "learned",
        "due",
        "until",
        "title",
        "body",
        "basis",
    )
)


def _unpack_table(obj):
    # 列顺序固定，行宽必须匹配。只允许复用已声明的时间列，来源和正文都不能靠推测补齐。
    """功能名：将按列存放的原文还原为逐行文本。
    适用条件：已确认存在公共字段和行数组。
    子功能：核对列名顺序、字段全集、各行宽度和可复用的时间列，再按原顺序还原。
    不适用条件：不接受以其他字段推导正文或来源，不核验引用资格。
    """
    check(
        {"common", "columns", "rows"}
        <= obj.keys()
        <= {"common", "columns", "rows", "same_as"}
        and 2 <= len(obj["rows"]) <= 64,
        "packet",
    )
    fields = obj["columns"]
    common = obj["common"]
    check(
        type(fields) is list
        and 2 <= len(fields) <= len(_LINE_FIELDS)
        and all(type(k) is str for k in fields)
        and fields == sorted(set(fields))
        and {"id", "body"} <= set(fields)
        and common.keys().isdisjoint(fields),
        "packet",
    )
    names = set(fields) | set(common)
    if "same_as" in obj:
        check(
            obj["same_as"] == {"learned": "occurred"}
            and "occurred" in fields
            and "learned" not in names,
            "packet",
        )
        names.add("learned")
    check(names == _LINE_FIELDS, "packet")
    lines = []
    for values in obj["rows"]:
        check(type(values) is list and len(values) == len(fields), "packet")
        row = common | dict(zip(fields, values, strict=True))
        if "same_as" in obj:
            row["learned"] = row["occurred"]
        lines.append(canonical(row) + "\n")
    return "".join(lines)


def expand(encoding, payload):
    """功能名：为本地展示还原调阅材料。
    适用条件：收到指定编码且大小受限的文本。
    子功能：逐行文本原样返回，共享字段和列式材料按各自格式展开。
    不适用条件：不验证原文真伪或交付资格，逐行格式在此处不做业务校验。
    """
    check(type(payload) is str and len(payload.encode("utf8")) <= 262144, "packet")
    if encoding == "lines":
        return payload
    check(encoding in ("shared", "columns"), "encoding")
    obj = loads(payload)
    check(
        type(obj) is dict
        and {"common", "rows"} <= obj.keys()
        and type(obj["common"]) is dict
        and type(obj["rows"]) is list
        and 1 <= len(obj["rows"]) <= 64,
        "packet",
    )
    if encoding == "columns":
        return _unpack_table(obj)
    base = obj["common"]
    check(
        set(obj) == {"common", "rows"}
        and all(type(r) is dict and base.keys().isdisjoint(r) for r in obj["rows"]),
        "packet",
    )
    return "".join(canonical(base | row) + "\n" for row in obj["rows"])


def _best(lines, request, meter, encodings, decoded=None):
    """功能名：按本次预算选择较省的材料表示。
    适用条件：给定同一批原文行、可用格式和可选的宿主计量器。
    子功能：逐个比较完整表示，排除超限项，有计量器时优先令牌再比较字节，返回选中表示及原行。
    不适用条件：不改变所选原件，不以正文长度替代最终计量。
    """
    plain = "".join(lines)
    best = None
    for encoding in encodings:
        if encoding == "lines":
            payload = plain
        else:
            if len(lines) < 2:
                continue
            if decoded is None:
                decoded = {}
            for line in lines:
                if line not in decoded:
                    decoded[line] = loads(line)
            payload = _share(
                [decoded[line] for line in lines], columns=encoding == "columns"
            )
        size = len(payload.encode("utf8"))
        if size > request.max_bytes:
            continue
        count = None
        if meter is not None:
            count = meter(payload)
            check(type(count) is int and count >= 0, "meter")
            if request.max_tokens is not None and count > request.max_tokens:
                continue
        choice = (count, size, encoding, payload)
        if best is None or choice[:2] < best[:2]:
            best = choice
    return (*best, plain) if best is not None else None


def collect(view, request, *, count_tokens=None):
    """功能名：生成指定层级的本机调阅结果。
    适用条件：已限定本人视图、事项、目标版本和预算。
    子功能：地址只作定位，原文先保必需项，依据按可行路径逐包核对，计入来源和依据后再检查能否逐字还原。
    不适用条件：不把地址当作可引用原文，不用残缺依据代替完整证据，不授予外部访问权。
    """
    from . import context, reading

    check(type(request) is Request, "request")
    q = request
    signature = digest([asdict(view.scope), sorted(view.enabled), asdict(q)])
    examined = packages_checked = 0

    def fail(reason):
        """功能名：留下本次调阅的停止原因。
        适用条件：预算、资格、计量或搜索条件不足。
        子功能：保留快照、请求摘要、已检查状态数及已计量的证据包数量。
        不适用条件：不夹带部分材料，不由检查次数推定不存在其他证据。
        """
        return Packet(
            reason,
            view.head,
            signature,
            examined=examined,
            packages_checked=packages_checked,
        )

    if not q.max_bytes or q.max_tokens == 0 or len(q.targets) > q.max_items:
        return fail("budget")
    if q.max_tokens is not None and count_tokens is None:
        return fail("meter_unavailable")
    ids = q.targets
    witnesses = {}
    excluded = oversized = ()
    baseline = None
    if q.level == "address":
        if any(
            k not in view.live
            or view.editions[k].archived
            or view.live[k].event != q.event
            for k in ids
        ):
            return fail("blocked")
        # 有争议但仍可定位的条目只提供地址，供复核时使用。
        lines = [
            canonical(
                {
                    "scope": asdict(view.scope),
                    "id": k,
                    "revision": view.editions[k].revision,
                    "event": q.event,
                    "part": view.live[k].part,
                }
            )
            + "\n"
            for k in ids
        ]
        picked = _best(lines, q, count_tokens, ("lines",))
    elif q.level == "evidence":
        # 从正文最小的路径开始。封装后超限时沿用同一次搜索，不重置额度。
        plan = reading.Request(ids, q.max_items, q.max_bytes, q.max_states, q.event)
        picked = None
        for route in reading.routes(view, plan):
            examined = route.examined
            if route.status != "ready":
                return fail(route.status)
            if packages_checked == MAX_PACKAGES:
                return fail("limit")
            packages_checked += 1
            proved = set()
            lines = []
            for step in route.steps:
                note = view.live[step.id]
                basis = step.via
                check(
                    note.event == q.event
                    and step.id in view.ready
                    and not view.editions[step.id].archived
                    and (
                        (not basis and note.root)
                        or (basis in note.paths and proved.issuperset(basis))
                    ),
                    "witness",
                )
                proved.add(step.id)
                lines.append(context.line(view, step.id, basis))
            check(proved.issuperset(q.targets), "witness")
            picked = _best(lines, q, count_tokens, ("lines", "shared"))
            if picked is not None:
                ids = route.ids
                break
    else:
        eligible = view.readable(q.event, witnesses=witnesses)
        if not eligible.issuperset(ids):
            return fail("blocked")
        order = ids + q.optional
        excluded = tuple(k for k in q.optional if k not in eligible)
        # 正文逐字保留，可用于提前排除超限方案。最终按完整材料计费，本轮缓存仅在当前视图使用。
        body_bytes = {
            k: len(view.live[k].body.encode("utf8")) for k in order if k in eligible
        }
        serialized = {}
        decoded = {}

        def price(selected, formats):
            """功能名：试算当前原文组合的完整交付成本。
            适用条件：本次视图已确认所有所选编号可读。
            子功能：先用正文成本排除必然超限的组合，再按需生成带依据的原文行并比较完整格式。
            不适用条件：不把正文能装下当作整包一定能装下，缓存不跨请求。
            """
            if sum(body_bytes[x] for x in selected) > q.max_bytes:
                return None
            for x in selected:
                if x not in serialized:
                    serialized[x] = context.line(view, x, witnesses.get(x, ()))
            return _best(
                [serialized[x] for x in selected], q, count_tokens, formats, decoded
            )

        # 后续轮次只节省开销或补充可选项，保留前面已经装入的材料。
        passes = [("lines",), ("lines", "shared")]
        if q.packing != "standard":
            passes.append(("columns",))
        picked = None
        for stage, encodings in enumerate(passes):
            candidate = price(ids, encodings)
            if candidate is not None and (picked is None or candidate[:2] < picked[:2]):
                picked = candidate
            if picked is None:
                if stage == 0 and q.packing == "conserve":
                    # 原格式装不下时没有可以沿用的实际开销。
                    return fail("budget")
                continue
            for k in q.optional:
                if len(ids) == q.max_items:
                    break
                if k not in eligible or k in ids:
                    continue
                trial = tuple(x for x in order if x in ids or x == k)
                fit = price(trial, encodings)
                if fit is not None:
                    ids, picked = trial, fit
            if stage == 0:
                baseline = Usage(len(ids), picked[1], picked[0])
                if len(body_bytes) == 1:
                    break
                if q.packing == "conserve":
                    # 有计量器时保持基线令牌开销，否则保持字节开销。两项显式上限仍有效。
                    q = (
                        replace(q, max_tokens=baseline.tokens_used)
                        if count_tokens is not None
                        else replace(q, max_bytes=baseline.bytes_used)
                    )
        oversized = tuple(k for k in q.optional if k in eligible and k not in ids)
    if picked is None:
        return fail("budget")
    count, size, encoding, payload, plain = picked
    # 交付前逐行还原一次，连同每项时间和来源一起比对。
    check(expand(encoding, payload) == plain, "encoding")
    plain_bytes = len(plain.encode("utf8"))
    return Packet(
        "partial" if excluded or oversized else "ready",
        view.head,
        signature,
        q.level,
        ids,
        encoding,
        payload,
        size,
        count,
        excluded,
        oversized,
        examined,
        packages_checked,
        plain_bytes,
        baseline,
    )


def verify(engine, request, draft, *, present, now, count_tokens=None):
    """功能名：核对实际在场的分层材料。
    适用条件：宿主持有齐备或部分可用的草稿、当前请求、当前时间和实际输入。
    子功能：先比对在场文本，再以当前账本重新组包和核对版本，要求结果完全相同。
    不适用条件：不能用旧回执证明材料仍在场，不验证模型已经采用或外部授权。
    """
    if (
        type(draft) is not Packet
        or draft.status not in ("ready", "partial")
        or present != draft.payload
    ):
        return False
    view = engine.snapshot(Horizon(now, now))
    if view.head != draft.head:
        return False
    current = collect(view, request, count_tokens=count_tokens)
    engine.validate(view)
    return draft == current
