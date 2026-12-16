"""One explicit practice batch. Never import contacts from existing notes."""

from ..kernel import Change, Engine, Horizon, Note, Rejected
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
    """Host must allow this only in practice mode. No matching by display name."""
    check(_REQUIRED <= engine.registry.enabled, "unavailable")
    view = engine.snapshot(Horizon(now, now))
    changes = []

    def record(tag, data):
        change = annotate(view, _PREFIX + tag, data)
        changes.append(change)
        return change.note.id

    def source(tag, part, kind, title, body, *, matter=_SHOW, **fields):
        edition = _PREFIX + tag
        check(edition not in view.editions, "example_loaded")
        note = Note(edition, part, kind, title, body, matter, now, edition, **fields)
        changes.append(Change("add", note=note))
        return edition

    def connect(tag, left, right, label, title, body, *, symmetric=False, matter=_SHOW):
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

    try:
        return engine.submit(tuple(changes), expected=expected, token=token, known=now)
    except Rejected as error:
        # Withdrawn examples disappear from the view. Reserved edition IDs
        # still cannot be reused, even if every example source was withdrawn.
        if str(error) == "duplicate_id":
            raise Rejected("example_loaded") from None
        raise
