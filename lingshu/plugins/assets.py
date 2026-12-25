"""本机技能版次与确认记录。外部清单只携带说明，接收方必须在自己的视图内核对试验。"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING

from ..kernel import Change, Horizon, Note, Rejected, View
from ..kernel.ledger import canonical, digest, loads
from ..kernel.model import check, key
from .skill_package import FORMAT as FORMAT
from .skill_package import Recipe, Replay, replay, unpack

if TYPE_CHECKING:
    from .learning import Skill


@dataclass(frozen=True)
class Audit:
    status: str
    local: Replay | None = None
    transfer: Replay | None = None
    basis: str | None = None
    fingerprint: str | None = None


def _skill(view, name, version):
    """功能名：在本次试验结果中找指定名称与版本。
    适用条件：调用者提供持有人视图及技能标识。
    子功能：重新评估该视图的试验后精确匹配，没有相符项则返回空。
    不适用条件：不取相邻版本代替，不使用以前的学习结果。
    """
    from .learning import learn

    return next(
        (s for s in learn(view) if s.name == name and s.version == version), None
    )


def extract(view, *, name, version, steps, boundary):
    """功能名：根据已通过独立检查的候选整理清单。
    适用条件：名称和版本对应一项候选，持有人已给出步骤与边界。
    子功能：提取训练字段和已获支持的必需条件，构造可携带的数据。
    不适用条件：不把尚未通过检查的规则输出为已确认技能，不写入账本。
    """
    skill = _skill(view, name, version)
    check(skill and skill.status == "candidate", "need_check")
    fields = tuple(k for k, _ in view.live[skill.training[0]].trial.inputs)
    return Recipe(name, version, fields, skill.conditions, steps, boundary)


def audit(view, recipe, *, mode):
    """功能名：核对本机是否已有足够试验证据。
    适用条件：清单通过结构校验，使用方式为本地或迁移。
    子功能：先核对图书馆技能功能，再找同名同版的本地候选并重放。
    不适用条件：不接收发送者的审批，不用本地成功替代迁移验证。
    """
    check(type(recipe) is Recipe and mode in ("local", "transfer"), "recipe")
    if ("library", "asset") not in view.enabled:
        return Audit("unavailable")
    return _audit(view, recipe, mode, _skill(view, recipe.name, recipe.version))


def _audit(view, recipe, mode, s):
    """功能名：判断一份清单能否交给持有人复核。
    适用条件：使用同一份视图产生的候选、清单和明确的使用方式。
    子功能：核对条件与字段，重放留出组和迁移组，按模式验证覆盖并绑定依据和预览。
    不适用条件：不可验证的迁移记录不能支持迁移，也不因此否定已通过的本地结果。
    """
    if not s or s.status != "candidate":
        return Audit(s.status if s else "need_examples")
    fields = dict(view.live[s.training[0]].trial.inputs)
    if set(recipe.required) != set(s.conditions) or set(recipe.fields) != set(fields):
        return Audit("rule_changed")

    def run(ids):
        """功能名：将一组当前试验交给独立回放。
        适用条件：输入是本次候选列出的一个验证组。
        子功能：按版本取出来源、布尔输入和结果，按组交给清单核对器。
        不适用条件：不混入学习用例，不更换试验原件。
        """
        return replay(
            recipe,
            tuple(
                (n.source, dict(n.trial.inputs), n.trial.passed)
                for n in (view.live[k] for k in ids)
            ),
        )

    local = run(s.held)
    moved = (
        run(s.transfer)
        if not s.transfer_unverified
        else Replay("unverified", 0, (), ())
    )
    if local.status != "covered" or mode == "transfer" and moved.status != "covered":
        return Audit(
            "need_transfer" if local.status == "covered" else "need_check", local, moved
        )
    ids = s.training + s.held + (s.transfer if mode == "transfer" else ())
    basis = digest([[k, view.editions[k].revision, asdict(view.live[k])] for k in ids])
    stamp = digest([view.head, sorted(view.enabled), mode, recipe.pack(), basis])
    return Audit("review", local, moved, basis, stamp)


@dataclass(frozen=True)
class Asset:
    id: str
    previous: str | None
    name: str
    version: str
    mode: str
    status: str
    recipe: Recipe | None
    audit: Audit | None


def _approval_id(recipe, basis, source):
    # 即使撤回后恢复了相同依据，再次确认也要绑定确认前的账本版本。
    """功能名：为同版清单的再次确认生成独立编号。
    适用条件：已有清单、证据摘要和确认前账本版本。
    子功能：保留清单编号前缀，加入依据与确认前版本的联合摘要。
    不适用条件：即使依据恢复为从前的组合，也不重用之前的确认编号。
    """
    return recipe.id + "." + digest([basis, source])[:24]


def _stored(n):
    """功能名：还原一条已登记的清单。
    适用条件：输入是本机账本里的技能控制记录。
    子功能：核对正文结构、包内容、依据、版本编号、所属技能和使用模式。
    不适用条件：不自行重算试验，不据此决定能否使用。
    """
    data = loads(n.body)
    check(type(data) is dict and set(data) == {"recipe", "basis", "mode"}, "format")
    recipe = unpack(data["recipe"])
    check(
        key(data["basis"])
        and n.id in (recipe.id, _approval_id(recipe, data["basis"], n.source))
        and recipe.name == n.event
        and data["mode"] in ("local", "transfer"),
        "recipe",
    )
    return recipe, data["mode"], data["basis"]


def _open(view, row, *, skills=None):
    """功能名：判定一个确切的技能版本当前处境。
    适用条件：输入是本次视图的技能记录，可以附上本次评估索引。
    子功能：损坏记录单列无效，到期或归档保留状态，在用记录需核对本机验证和登记时的依据。
    不适用条件：不把读回清单当作执行许可，不用新试验结果悄悄替换旧依据。
    """
    n = row.note
    previous = row.predecessor
    try:
        recipe, mode, basis = _stored(n)
    except Rejected:
        return Asset(n.id, previous, n.event, "", "", "invalid", None, None)
    report = None
    status = "archived" if row.archived else row.state
    if status == "live":
        report = (
            audit(view, recipe, mode=mode)
            if skills is None
            else _audit(view, recipe, mode, skills.get((recipe.name, recipe.version)))
        )
        status = (
            "ready"
            if report.status == "review" and report.basis == basis
            else "recheck"
        )
    return Asset(
        n.id,
        previous,
        recipe.name,
        recipe.version,
        mode,
        status,
        recipe,
        report,
    )


def _catalog(view, *, current_only=False, include_candidates=False):
    """功能名：按当前视图构建技能目录并按需返回候选。
    适用条件：已确定是否只需要当前项、是否同时列出学习结果。
    子功能：逆序筛选控制记录，在本次调用中评估试验一次，再按名称和版本核对各项。
    不适用条件：不接受外部提供的预计算候选。没有记录且不需要候选时不启动学习。
    """
    rows = [
        row
        for row in reversed(view.controls)
        if (row.note.part, row.note.kind) == ("library", "asset")
        and (not current_only or (row.state == "live" and not row.archived))
    ]
    if not rows and not include_candidates:
        return (), ()
    from .learning import learn

    # 在同一视图内只评估一次。先前的结论可能已过期，或来自其他部件组合。
    trials = learn(view)
    index = {(s.name, s.version): s for s in trials}
    items = tuple(_open(view, row, skills=index) for row in rows)
    return trials if include_candidates else (), items


def catalog(view):
    """功能名：列出可见的已登记技能版本。
    适用条件：持有人需要查询当前项和可见历史。
    子功能：按版本逆序返回每项的清单、状态与适用的核验结果。
    不适用条件：不交还未登记候选，不以历史验证承诺当前可用。
    """
    return _catalog(view)[1]


def pending(view, *, learned=None):
    """功能名：查询本次仍须复核的技能。
    适用条件：持有人需要清单摘要，旧调用方可以继续传入 learned 参数。
    子功能：只按当前视图重算并返回待办，不采用旧参数中的学习结果。
    不适用条件：不返回步骤，不允许过期、跨部件或撤回前的候选消除当前待办。
    """
    return review(view, include_candidates=False)[1]


def review(
    view: View, *, include_candidates: bool
) -> tuple[tuple[Skill, ...], list[dict[str, str]]]:
    """功能名：在同一视图内核对技能并按需列出候选。
    适用条件：提供经过核对的视图和是否请求候选的布尔开关。
    子功能：从一次目录评估取出候选及未通过复核的当前技能，后者只返回标识和原因。
    不适用条件：不接受其他请求的试验判断，不把历史版本列入当前待办。
    """
    check(type(include_candidates) is bool, "selection")
    trials, items = _catalog(
        view, current_only=True, include_candidates=include_candidates
    )
    return trials, [
        {
            "id": item.id,
            "name": item.name,
            "version": item.version,
            "reason": item.audit.status if item.audit else item.status,
        }
        for item in items
        if item.status != "ready"
    ]


@dataclass(frozen=True)
class Placement:
    """核对后的清单对可见版本历史可能产生的影响。"""

    action: str
    previous: str | None = None
    current_version: str | None = None


def placement(view, recipe, report, *, mode):
    """功能名：判断清单确认后会怎样影响本地版本。
    适用条件：清单已经重放，持有人准备查看登记方案。
    子功能：核对可用部件、在用记录和曾用版本，区分新建、换版、复核更新、已保存与不可用。
    不适用条件：预览不代替提交，不根据版本名称排序，不因旧版本还能通过试验就回退。
    """
    check(type(recipe) is Recipe and mode in ("local", "transfer"), "recipe")
    check(type(report) is Audit, "unreviewed")
    if report.status != "review":
        return None
    if ("library", "asset") not in view.enabled:
        return Placement("unavailable")
    rows = [
        row
        for row in view.controls
        if row.note.part == "library"
        and row.note.kind == "asset"
        and row.note.event == recipe.name
    ]
    active = [row for row in rows if row.state == "live"]
    if len(active) > 1 or (active and active[0].archived):
        return Placement("unavailable")
    # 版本名只作标识。旧清单能通过当天的试验，也不能据此覆盖现行版本。
    key_id = recipe.id
    used = any(
        row.note.id == key_id or row.note.id.startswith(key_id + ".") for row in rows
    )
    if not active:
        return Placement("past_version" if used else "create")
    current = active[0].note
    try:
        old, old_mode, old_basis = _stored(current)
    except Rejected:
        return Placement("unavailable")
    if old.version != recipe.version:
        action = "past_version" if used else "replace"
    elif old != recipe or old_mode != mode:
        action = "new_version_required"
    elif old_basis != report.basis:
        action = "renew"
    else:
        action = "already_saved"
    return Placement(action, current.id, old.version)


def approval_change(view, recipe, *, mode, previous, fingerprint, now):
    """功能名：复核后准备一项技能登记。
    适用条件：持有人已经在固定版本预览，调用方按相同版本提交。
    子功能：复算本机试验与版次计划，生成与原技能入口相同的单项变更，供连同裁定原子提交。
    不适用条件：本函数不写账本，不确认用户身份或代替点击确认。
    """
    check(view.horizon == Horizon(now, now), "stale_snapshot")
    report = audit(view, recipe, mode=mode)
    check(report.status == "review" and report.fingerprint == fingerprint, "unreviewed")
    plan = placement(view, recipe, report, mode=mode)
    check(plan.action != "unavailable" and plan.previous == previous, "stale_target")
    check(plan.action in ("create", "replace", "renew"), "new_version_required")
    data = canonical({"recipe": recipe.pack(), "mode": mode, "basis": report.basis})
    edition = recipe.id
    source = recipe.id
    if plan.action == "renew":
        source = view.head
        edition = _approval_id(recipe, report.basis, source)
    note = Note(
        edition,
        "library",
        "asset",
        recipe.name,
        data,
        recipe.name,
        now,
        source,
        role="control",
        complete=False,
    )
    return Change("change" if previous else "add", previous, note)


def pin(engine, recipe, *, mode, previous, fingerprint, expected, token, now):
    """功能名：保存已确认的技能新版本或同版新依据。
    适用条件：持有人提供清单、使用模式、当前版、复核指纹、操作标记与预期账本版本。
    子功能：重新核对视图、证据和登记方案，在确需变更时提交控制记录。
    不适用条件：不接受调用者自报的登记结论，不在原版本内修改步骤或模式。
    """
    view = engine.snapshot(Horizon(now, now))
    check(view.head == expected, "stale_snapshot")
    change = approval_change(
        view, recipe, mode=mode, previous=previous, fingerprint=fingerprint, now=now
    )
    return engine.submit((change,), expected=expected, token=token, known=now)


def edition(view, id):
    """功能名：按编号读回一个确切的技能版本。
    适用条件：指定合法编号并具备本次可见的控制记录。
    子功能：按编号、部件和类别定位记录，重查可用状态。
    不适用条件：不按名称回退到别的版本。
    """
    check(key(id), "target")
    row = next(
        (
            row
            for row in view.controls
            if row.note.id == id
            and row.note.part == "library"
            and row.note.kind == "asset"
        ),
        None,
    )
    check(row is not None, "missing_target")
    return _open(view, row)


def active(view, id):
    """功能名：选出已经核对且当前可用的技能。
    适用条件：持有人明确指定某版技能。
    子功能：读回记录并要求状态为就绪，其他情况要求再次复核。
    不适用条件：不从已归档、失效或待核记录中取步骤。
    """
    item = edition(view, id)
    check(item.status == "ready", "recheck")
    return item


def inspect(view, id, *, version, values):
    """功能名：给出技能所缺条件与可见的文字步骤。
    适用条件：当前确切版本已通过复核，输入仅含已声明的布尔字段或未知值。
    子功能：分别列出明确缺失与仍未知的必需项，全部满足才附上步骤。
    不适用条件：不执行任何步骤，不据此宣告工作完成。
    """
    selected = active(view, id)
    recipe = selected.recipe
    check(version == recipe.version, "version")
    check(
        type(values) is dict
        and values.keys() <= set(recipe.fields)
        and all(type(v) is bool or v is None for v in values.values()),
        "inputs",
    )
    missing = tuple(k for k in recipe.required if values.get(k) is False)
    unknown = tuple(k for k in recipe.required if values.get(k) is None)
    status = "missing" if missing else "unknown" if unknown else "conditions_met"
    return {
        "status": status,
        "missing": missing,
        "unknown": unknown,
        "boundary": recipe.boundary,
        "steps": recipe.steps if status == "conditions_met" else (),
        "executed": False,
    }
