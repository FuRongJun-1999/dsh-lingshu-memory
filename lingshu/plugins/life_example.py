"""虚构的旧书修复练习，只由练习宿主显式导入。"""

from datetime import datetime, time, timedelta, timezone

from ..kernel import Change, Note, Rejected
from ..kernel.model import check
from .catalog_records import Filing, Heading, check_headings, file_change
from .contact_records import KINDS, Experience, Item, Person, Relation, annotate

_BOOK = "旧书修复"
_CLASS = "书坊义课"
_PREFIX = "life-demo-"
_REQUIRED = {
    *(("contacts", kind) for kind in KINDS),
    ("diary", "event"),
    ("contacts", "promise"),
    ("library", "hypothesis"),
}
_ZONE = timezone(timedelta(hours=8))


def _slips(view, token, changes, log):
    """功能名：为旧书修复练习配套编目。
    适用条件：允许给日记编目，准备提交的原件和当前账本已确定。
    子功能：区分同名会话，检查物品与会话的编号含义，按部件为指定原件生成分类卡。
    不适用条件：不为停用的编目类型或未列明的原件生成卡片。
    """
    book = Heading("demo-book", "《花木记》")
    film = Heading("demo-film", "卷二底片")
    paper = Heading("demo-paper", "补纸样片")
    meeting = Heading("demo-day1", "修复例会")
    review = Heading("demo-day2", "修复例会")
    class_ = Heading("demo-class", "书坊义课")
    studio = "书坊/古籍修复"
    photo = "书坊/影像资料"
    teaching = "教学/修复示范"
    bindings = {
        "book": Filing(meeting, (book,), ("交接",), (studio,)),
        "negative": Filing(meeting, (film,), ("溯源",), (photo,)),
        "paper": Filing(meeting, (paper,), ("教学",), (studio, teaching)),
        "lesson": Filing(class_, (book,), ("教学",), (teaching,)),
        "sample": Filing(meeting, (paper,), ("试验",), (studio,)),
        "check": Filing(review, (paper,), ("验收",), (studio,), ("接缝",)),
        "scan": Filing(
            review, (book, film), ("验收", "溯源"), (studio, photo), ("印章",)
        ),
    }
    if ("diary", "filing") not in view.enabled:
        return
    check_headings(log, *bindings.values())
    for change in changes:
        n = change.note
        slip = bindings.get(n.id.removeprefix(_PREFIX))
        if slip and (n.part, "filing") in view.enabled:
            yield file_change(view.scope, token, n, slip)


def load_example(engine, *, expected, token, now):
    """功能名：导入一组可以按人和按日复核的修复经历。
    适用条件：由练习宿主显式发起，所需部件已启用。
    子功能：按当前状态确定最近完整场景的日期，一次提交原件、角色标注、人物关系与可用编目，重复编号报告为已加载。
    不适用条件：不把原件发生时间当成登记时间，不导入日常会话。
    """
    check(_REQUIRED <= engine.registry.enabled, "unavailable")
    try:
        return engine.submit_initial(
            lambda base: _changes(base, token),
            expected=expected,
            token=token,
            known=now,
        )
    except Rejected as error:
        if str(error) == "duplicate_id":
            raise Rejected("example_loaded") from None
        raise


def _changes(base, token):
    """功能名：准备旧书修复的经历、关系与分类。
    适用条件：当前练习的部件已启用，持有人已确定登记时刻。
    子功能：在同一视图核对固定编号，按场景整理每条原件及其标注。
    不适用条件：不直接修改资料，重复原件不能再次初始化。
    """
    view, now = base.view, base.known
    changes = []
    local = now.astimezone(_ZONE)
    # 下午三点半前导入，则以上一天作为最近完整场景的日期。
    today = local.date() - timedelta(days=int(local.time() < time(15, 30)))

    def label(tag, record):
        """功能名：把一条修复练习标注加入当前批次。
        适用条件：给定练习专用标签与结构化记录。
        子功能：用本次视图生成标注并返回编号，供后续记录引用。
        不适用条件：不立即落盘，不独立确认事实。
        """
        change = annotate(view, _PREFIX + tag, record)
        changes.append(change)
        return change.note.id

    def source(tag, days, hour, title, body, *, matter=_BOOK, kind="event", **kw):
        """功能名：按场景时间准备修复练习原件。
        适用条件：类别为事件、承诺或推断，已给出相对日期和时刻。
        子功能：检查专用编号，将类别映射到部件与来源，按北京时间生成对应半点的原件。
        不适用条件：不接受未定义类别，不覆盖已存在的示例材料。
        """
        edition = _PREFIX + tag
        check(edition not in view.editions, "example_loaded")
        part, origin = {
            "event": ("diary", "observed"),
            "promise": ("contacts", "stated"),
            "hypothesis": ("library", "inferred"),
        }[kind]
        when = datetime.combine(today - timedelta(days=days), time(hour, 30), _ZONE)
        note = Note(
            edition, part, kind, title, body, matter, when, edition, origin=origin, **kw
        )
        changes.append(Change("add", note=note))
        return edition

    def mark(tag, person, edition, topic, role, matter=_BOOK):
        """功能名：记录练习人物在某份原件中的角色。
        适用条件：人物与原件已有编号，事项、主题和角色已指定。
        子功能：构造经历标注，加入同一批次。
        不适用条件：不自动建立人物关系，不据此签发承诺。
        """
        label(tag, Experience(person, edition, matter, role, topic))

    restorer = label("restorer", Person("沈青", "古籍修复师", ("沈师傅",)))
    student = label("student", Person("许禾", "学徒", ()))
    photographer = label("photo", Person("沈青", "摄影志愿者", ()))
    me = label("self", Person("我", "记录者", ()))

    book = source(
        "book",
        43,
        10,
        "接下缺页的《花木记》",
        "沈师傅逐页点数。我在封底的交接单上写下，卷二缺一页，先找旧照片核对。",
    )
    mark("book-a", restorer, book, "修复", "接书人")
    mark("book-b", me, book, "修复", "记录人")

    photo = source(
        "negative",
        42,
        16,
        "找回一张旧底片",
        "摄影志愿者沈青找到了卷二的旧底片，交给我扫描。底片的右下角只剩半枚印章。",
    )
    mark("negative-a", photographer, photo, "影像", "提供者")
    mark("negative-b", me, photo, "影像", "接收者")

    test = source(
        "paper",
        6,
        9,
        "在窗边比对纸纹",
        "沈师傅带许禾把两张样纸举到窗边，沿帘纹比对透光处，留下较薄的一张。",
    )
    mark("paper-a", restorer, test, "修复", "示范人")
    mark("paper-b", student, test, "研习", "学习者")
    label("teach", Relation(restorer, student, "指导", _BOOK, False, (test,)))

    promise = source(
        "promise",
        2,
        15,
        "答应带一册练习本",
        "沈师傅说，下次义课会带一本练习册，让大家先在旧纸上练手。",
        matter=_CLASS,
        kind="promise",
        role="duty",
    )
    label("promise-card", Item(restorer, promise, _CLASS))

    lesson = source(
        "lesson",
        1,
        10,
        "示范怎样托住书脊",
        "义课开始，沈师傅把书打开到合适的角度，许禾在书脊两侧垫上软枕。",
        matter=_CLASS,
    )
    mark("lesson-a", restorer, lesson, "授课", "主讲人", _CLASS)
    mark("lesson-b", student, lesson, "研习", "协助者", _CLASS)
    trial = source(
        "sample",
        1,
        14,
        "试作一页补纸",
        "沈师傅将补纸贴在练习页边缘。我记下接缝的宽度，留到明天再看。",
    )
    mark("sample-a", restorer, trial, "修复", "修复人")
    mark("sample-b", me, trial, "修复", "记录人")
    first = source(
        "check",
        0,
        9,
        "晨检补纸接缝",
        "接缝干后平整。沈师傅用侧光复查，许禾把检查结果添进修复簿。",
    )
    mark("check-a", restorer, first, "修复", "复核人")
    mark("check-b", student, first, "研习", "记录人")
    guess = source(
        "guess",
        0,
        11,
        "每次都会等到次日再检查吗？",
        "只有今天这一次记录。换一种纸、换一个季节，还需再问。",
        kind="hypothesis",
        paths=((first,),),
    )
    label("guess-card", Item(restorer, guess, _BOOK))
    image = source(
        "scan",
        0,
        15,
        "两位沈青核对缺页影像",
        "修复师沈青拿出原书，摄影志愿者沈青调亮扫描图。我将二人核对出的半枚印章位置记入交接簿。",
    )
    mark("scan-a", restorer, image, "修复", "校核人")
    mark("scan-b", photographer, image, "影像", "摄影人")
    mark("scan-c", me, image, "记录", "记录人")
    label("pair", Relation(restorer, photographer, "合作", _BOOK, True, (image,)))
    label("scan-card", Item(restorer, image, _BOOK))
    changes.extend(_slips(view, token, tuple(changes), base.ledger))
    return tuple(changes)
