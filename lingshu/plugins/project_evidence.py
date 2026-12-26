"""同一工作台账本、同一可读视图上的双通道查证，不接受工具调用者提供的身份和评分。"""

from dataclasses import dataclass
from typing import Callable

from framework.evidence_delivery import canonical

from ..kernel import Engine, Horizon, Query, Scope, Selection
from ..kernel.model import Rejected, check, text
from ..kernel.parts import document
from ..kernel.proof import View
from ..kernel.review import Receipt, ReviewSubject, applies, subjects
from .evidence import Delivery, Quota, _item, _pack
from .matching import clean


@dataclass(frozen=True)
class Assessment:
    """宿主独立复核的读法。所核问题、主体、内容和时间必须与本次一致。"""

    receipt: Receipt
    anchor: str
    role: str
    speech: str
    position: str


Resolver = Callable[[ReviewSubject, str], Assessment | None]


def _rank(
    engine: Engine, view: View, phrase: str, pool: frozenset[str]
) -> tuple[list[str], bool, bool]:
    """功能名：一个通道在同一事项的三个部件中检索。
    适用条件：已按当前时点、权限、用途和可读依据限制候选。
    子功能：独立施加结果上限，重复排序不共享配额，任何截断、弱匹配或争议均留下信号。
    不适用条件：部件失效时不可用其他部件拼成完整结果。
    """
    within = Selection(view, pool)
    matches = []
    partial = dispute = False
    for part in engine.registry.readers:
        result = engine.in_view(part, Query(phrase, 64, 262144), view, within=within)
        check(
            result.status in {"found", "unknown", "review", "partial", "budget"},
            "unavailable",
        )
        dispute |= bool(result.disputes or result.review_limited)
        partial |= bool(
            result.omitted
            or result.weak
            or result.status in ("budget", "partial", "review")
        )
        for hit in result.hits:
            check(hit.use == "ready" and hit.document.id in pool, "selection")
            matches.append((-hit.score, hit.document.id))
    return [key for _, key in sorted(matches)], partial, dispute


def _record(
    view: View,
    bound: ReviewSubject,
    phrase: str,
    parents: tuple,
    resolve: Resolver | None,
) -> dict | None:
    """功能名：把当前版本对齐到作者、用途和复核状态。
    适用条件：绑定和直接父项均从同一事项内取得。可另由可信宿主提供独立复核。
    子功能：普通来源只作为未定立场的文档，承诺和计划保留语气，复核不合则暂缓。
    不适用条件：标签、正文、题名和检索分不能认证事实，来源不明的画像不作原件。
    """
    note = view.live[bound.ident]
    if note.kind == "profile" and not parents:
        return None
    role, position = "document", "uncertain"
    speech = {"goal": "plan", "promise": "promise", "agreement": "plan"}.get(
        note.kind, "statement"
    )
    if parents:
        speech = "profile" if note.kind == "profile" else "summary"
    if resolve is not None:
        verdict = resolve(bound, phrase)
        if (
            type(verdict) is not Assessment
            or verdict.anchor != phrase
            or not applies(bound, verdict.receipt, view.horizon.known_by, "recall")
        ):
            return None
        if speech != "statement" and speech != verdict.speech:
            return None
        role, speech, position = verdict.role, verdict.speech, verdict.position
    # 来源闭集不匹配时剔除该行，不能因为另外一条同题原件存在就认证整包。
    try:
        return _item(
            bound.ident,
            bound.revision,
            bound.source,
            note.body,
            phrase,
            role=role,
            speech=speech,
            position=position,
            parents=parents,
        )
    except Rejected as exc:
        if str(exc) not in ("source", "lineage"):
            raise
        return None


def _rows(
    view: View,
    event: str,
    phrase: str,
    hits: list[str],
    summaries: list[str],
    resolve: Resolver | None,
) -> tuple[list[dict], list[dict], bool]:
    """功能名：回到派生结论指定的每一份原件。
    适用条件：命中范围已固定，依据只能是本事项可读的单层、唯一来源组。
    子功能：独立排原件，追加摘要的未命中父件，去重。复核缺失或血缘不明时整项暂缓。
    不适用条件：不猜多条论证中哪一条生成了摘要，不改挂到新版本，不降级为原件。
    """
    keys = dict.fromkeys(hits)
    groups = {}
    held = False
    for ident in summaries:
        paths = view.live[ident].paths
        if (
            len(paths) != 1
            or len(paths[0]) > 8
            or any(k not in view.live or not view.live[k].root for k in paths[0])
        ):
            held = True
            continue
        groups[ident] = paths[0]
        keys.update(dict.fromkeys(paths[0]))
    bindings = subjects(view, [*keys, *groups], event)
    originals = {}
    for ident in keys:
        row = _record(view, bindings[ident], phrase, (), resolve)
        if row is None:
            held = True
        else:
            originals[ident] = row
    derived = []
    for ident, path in groups.items():
        if not originals.keys() >= set(path):
            held = True
            continue
        row = _record(
            view, bindings[ident], phrase, tuple(originals[k] for k in path), resolve
        )
        if row is None:
            held = True
        else:
            derived.append(row)
    return list(originals.values()), derived, held


def _suppressed_match(engine, view, phrase, contested):
    """功能名：复查因争议组不完整而未参与排序的线索。
    适用条件：同一事项内有可见争议件，另一成员未启用。
    子功能：只用内置复核排序器检查可见侧，无法判定时暂缓，仅返回缺口信号。
    不适用条件：向外部插件、复核者或答卷交付残缺争议组。
    """
    pending = {}
    incomplete = {}
    for key in sorted(contested):
        group = view.disputes[key]
        if group not in incomplete:
            incomplete[group] = not group <= view.live.keys()
        if incomplete[group]:
            row = view.editions[key]
            pending.setdefault(row.note.part, []).append(document(row.note, row.subject))
    for part, docs in pending.items():
        if engine.registry._route is None:
            return True
        rank = engine.registry.readers[part].review_rank
        if rank is None or rank(phrase, tuple(docs), view.horizon.valid_at):
            return True
    return False


def recall_evidence(
    engine: Engine,
    scope: Scope,
    event: str,
    phrase: str,
    *,
    horizon: Horizon,
    quota: Quota = Quota(),
    resolve: Resolver | None = None,
) -> Delivery:
    """功能名：在工作台的实际读取链路上分开交付原件和摘要。
    适用条件：宿主绑定项目、持有人、事项、时点和预算，独立复核器只能由宿主提供。
    子功能：聚焦临时条件，先按事项过滤再分路检索，核定来源和立场，按最终交付重算并复查账本。
    不适用条件：不读旧摘录或停用部件，不从其他事项补证，不把未核实的结果当成完整证据。
    """
    check(type(scope) is Scope and scope == engine.scope and not engine.paused, "scope")
    check(
        text(event, 96) and type(horizon) is Horizon and type(quota) is Quota, "request"
    )
    check(text(phrase) and phrase == phrase.strip(), "queries")
    check(resolve is None or callable(resolve), "review_provider")
    original = engine.snapshot(horizon)
    view = engine.focus(original, phrase)
    if view is None:
        delivery = _pack(phrase, [], [], quota, gaps=("retrieval_incomplete",))
    else:
        ready = view.readable(event)
        roots = frozenset(k for k in ready if view.live[k].root)
        contested = frozenset(
            k
            for k in view.disputes
            if k in view.live
            and view.live[k].event == event
            and not view.editions[k].archived
        )
        raw, incomplete, dispute = _rank(engine, view, phrase, roots | contested)
        derived, limited, blocked = _rank(engine, view, phrase, ready - roots)
        disputed = (
            dispute
            or blocked
            or any(clean(view.live[k].title) == clean(phrase) for k in contested)
            or _suppressed_match(engine, view, phrase, contested)
        )
        # 争议组可能涉及已停用部件。不能尝试以另一通道取回其中一方。
        gaps = []
        if incomplete or limited:
            gaps.append("retrieval_incomplete")
        if disputed:
            delivery = _pack(phrase, [], [], quota, disputed=True)
        else:
            left, right, held = _rows(view, event, phrase, raw, derived, resolve)
            if held:
                gaps.append("unverified")
            delivery = _pack(phrase, left, right, quota, gaps=tuple(gaps))
    engine.validate(original)
    return delivery


def expand(
    engine: Engine,
    scope: Scope,
    event: str,
    phrase: str,
    provenance: dict,
    *,
    horizon: Horizon,
    resolve: Resolver | None = None,
) -> str | None:
    """功能名：重新查询后精确回查一项交付的原文。
    适用条件：可信宿主重新提供范围、查询、时钟及复核器，旧回执仅用于比较。
    子功能：重新执行两通道检索，在新包内逐字节核对出处、版本、摘要和父件。
    不适用条件：找不到同版或当前已不可见则不交付，不以回执扩大搜索或重开已撤回内容。
    """
    if type(provenance) is not dict:
        return None
    result = recall_evidence(
        engine,
        scope,
        event,
        phrase,
        horizon=horizon,
        quota=Quota(262144, 262144, 262144),
        resolve=resolve,
    )
    for lane in ("raw", "derived"):
        for row in result.packet[lane]:
            if row["provenance"] == provenance and canonical(
                row["provenance"]
            ) == canonical(provenance):
                return row["body"]
    return None
