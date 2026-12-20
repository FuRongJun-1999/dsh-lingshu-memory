"""由持有人显式导入的虚构布展练习，不从现有资料提取联系人。"""

from ..kernel import Change, Engine, Note, Rejected
from ..kernel.model import Receipt, check
from .contact_records import NETWORK_KINDS, Item, Person, Relation, annotate

_SHOW = "星河展览"
_PREFIX = "contact-demo-"
_REQUIRED = {
    ("diary", "event"),
    ("library", "hypothesis"),
    ("contacts", "profile"),
    ("contacts", "promise"),
    *(("contacts", kind) for kind in NETWORK_KINDS),
}


def load_example(engine: Engine, *, expected, token, now) -> Receipt:
    """功能名：导入一次虚构的布展联系人练习。
    适用条件：宿主限定为练习环境，人物、关系和原件所需类型可用。
    子功能：按当前状态将不同身份的同名人物、事件、显式关系与推断同批提交，把重复示例编号报告为已加载。
    不适用条件：不扫描现有日记自动添人，不允许撤回后复用原件编号。
    """
    check(_REQUIRED <= engine.registry.enabled, "unavailable")
    try:
        return engine.submit_initial(
            _changes,
            expected=expected,
            token=token,
            known=now,
        )
    except Rejected as error:
        # 即使练习原件全被撤回，保留的版本编号仍不能复用。
        if str(error) == "duplicate_id":
            raise Rejected("example_loaded") from None
        raise


def _changes(base):
    """功能名：准备布展人物、关系和原件。
    适用条件：当前练习的部件已启用，持有人已确定登记时刻。
    子功能：在同一视图核对固定编号，按场景整理每条原件及其标注。
    不适用条件：不直接修改资料，重复原件不能再次初始化。
    """
    view, now = base.view, base.known
    changes = []

    def record(tag, data):
        """功能名：为练习人物或关系准备一条标注。
        适用条件：已选定示例标签与结构化标注内容。
        子功能：结合本次视图生成控制记录，加入待提交批次并返回版本编号。
        不适用条件：不单独提交，不按显示名关联。
        """
        change = annotate(view, _PREFIX + tag, data)
        changes.append(change)
        return change.note.id

    def source(tag, part, kind, title, body, *, matter=_SHOW, **fields):
        """功能名：为布展示例准备一份原件。
        适用条件：给定练习标签、部件、类别、文本和事项。
        子功能：核对保留编号未占用，在当前时刻建立原件并加入同一批次。
        不适用条件：不替换已有原件，不从真实工作区复制材料。
        """
        edition = _PREFIX + tag
        check(edition not in view.editions, "example_loaded")
        note = Note(edition, part, kind, title, body, matter, now, edition, **fields)
        changes.append(Change("add", note=note))
        return edition

    def connect(tag, left, right, label, title, body, *, symmetric=False, matter=_SHOW):
        """功能名：为一条示例关系准备一次明确的现场记录。
        适用条件：练习双方的编号已生成，事项和方向明确。
        子功能：先创建观察事件，再将事件编号列为关系的唯一依据。
        不适用条件：不把间接路径或推断当作这条关系的依据。
        """
        proof = source(
            tag, "diary", "event", title, body, matter=matter, origin="observed"
        )
        record("link-" + tag, Relation(left, right, label, matter, symmetric, (proof,)))
        return proof

    curator = record("curator", Person("林舟", "策展人", ("林老师",)))
    photographer = record("photo", Person("季青", "摄影师", ()))
    designer = record("design", Person("周禾", "设计师", ()))
    printer = record("print", Person("夏遥", "印刷联络", ()))
    coordinator = record("venue", Person("陈砚", "场地协调", ()))
    volunteer = record("volunteer", Person("林舟", "志愿者", ("小舟",)))

    connect(
        "invite",
        curator,
        photographer,
        "邀请",
        "布展拍摄邀请",
        "策展人林舟邀请季青拍摄星河展览的布展过程。",
    )
    connect(
        "layout",
        curator,
        designer,
        "合作",
        "一起排展签",
        "林舟和周禾合作排版，给每张照片留出两行说明。",
        symmetric=True,
    )
    review = connect(
        "review",
        curator,
        photographer,
        "审稿",
        "组照说明缺少日期",
        "林舟审阅季青提交的组照说明，圈出两处缺失的拍摄日期。",
    )
    connect(
        "order",
        designer,
        printer,
        "委托",
        "印制展签样张",
        "周禾委托夏遥印制一套展签样张。",
    )
    connect(
        "visit",
        photographer,
        coordinator,
        "对接",
        "展厅机位核对",
        "季青和陈砚在展厅对照机位图，确认拍摄时段。",
        symmetric=True,
    )
    connect(
        "sample",
        printer,
        coordinator,
        "送样",
        "样张送到展厅",
        "夏遥把首批展签样张交给了陈砚。",
    )
    connect(
        "book",
        volunteer,
        photographer,
        "推荐",
        "阅读小组的新书",
        "志愿者林舟向季青推荐了一本夜空摄影图册。",
        matter="阅读小组",
    )

    profile = source(
        "profile",
        "contacts",
        "profile",
        "林舟的分工",
        "林舟自述「我负责星河展览的选片和展签定稿。」",
        origin="stated",
    )
    promise = source(
        "promise",
        "contacts",
        "promise",
        "送印前交付展签",
        "林舟承诺在送印前把核对好的展签交给周禾。",
        origin="stated",
        role="duty",
    )
    hypothesis = source(
        "hypothesis",
        "library",
        "hypothesis",
        "林舟是否每次都核对日期？",
        "林舟可能会逐张核对拍摄日期。下次交稿时再确认。",
        origin="inferred",
        paths=((review,),),
    )
    for tag, edition in (
        ("profile", profile),
        ("promise", promise),
        ("event", review),
        ("hypothesis", hypothesis),
    ):
        record("card-" + tag, Item(curator, edition, _SHOW))
    return tuple(changes)
