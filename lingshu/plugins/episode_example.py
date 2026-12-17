"""练习空间可选的相反结果，不自动保存经历登记。"""

from dataclasses import asdict
from datetime import timedelta

from ..kernel import Change, Horizon, Ledger, Note, Trial, View
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .contact_records import Person, annotate

EVENT = "雨量杯校准"


def load_example(engine, *, expected, token, now):
    """功能名：载入一组可切换说话者的合成原件。
    适用条件：本人在临时练习库主动选择示例，三个部件可用。
    子功能：一次准备三个人物、七份原件和待确认的角色草稿，重试使用原快照。
    不适用条件：不导入个人库，不替使用者保存经历，也不声称执行过真实测量。
    """
    check(key(token) and engine.scope.project == "example", "request")
    log = engine._load()
    old = log.lookup(token)
    if old["status"] == "committed":
        index = old["revision"] - 1
        now = log.commits[index].known
        log = Ledger(log.scope, log.commits[:index])
    check(expected == log.head, "stale_snapshot")
    view = View(log, Horizon(now, now), engine.registry.enabled)
    changes, people, links = [], {}, {}
    for name, role, caption in (
        ("乔安", "read", "查阅规程"),
        ("苏桐", "start", "现场校准"),
        ("陈砚", "repeat", "换人复测"),
    ):
        edit = annotate(view, digest([token, role]), Person(name, caption, ()))
        changes.append(edit)
        people[role] = edit.note.id
    people["plan"] = people["read"]
    for minute, (role, kind, title, body) in enumerate(
        (
            (
                "paper",
                "claim",
                "雨量杯的读数规程",
                "十毫升刻度允许误差不超过零点二毫升。",
            ),
            ("read", "event", "查阅读数规程", "乔安读过这份规程，标出了允许误差。"),
            (
                "plan",
                "goal",
                "检查十毫升刻度",
                "乔安提出在水平桌面上校准，并请另一人复测。",
            ),
            ("start", "event", "开始校准", "苏桐把雨量杯放上水平桌面，准备核对刻度。"),
            ("finish", "event", "完成第一轮测量", "苏桐读数并填完第一张记录表。"),
            ("result", "trial", "初测记录", "苏桐读到 10.1 毫升，登记为通过。"),
            (
                "repeat",
                "trial",
                "复测记录",
                "陈砚另取记录表，读到 10.6 毫升，登记为未通过。",
            ),
        ),
        start=-6,
    ):
        ident = "gauge-" + role
        trial = (
            Trial(
                "十毫升刻度复核",
                "v1",
                "check",
                (("水平放置", True), ("室内", True)),
                role == "result",
            )
            if kind == "trial"
            else None
        )
        diary = kind in ("event", "trial")
        note = Note(
            ident,
            "diary" if diary else "library",
            kind,
            title,
            body,
            EVENT,
            now + timedelta(minutes=minute),
            ident,
            origin="observed" if diary else "stated",
            trial=trial,
        )
        changes.append(Change("add", note=note))
        links[role] = {"id": ident}
        if role in people:
            links[role]["person"] = people[role]
    receipt = engine.submit(tuple(changes), expected=expected, token=token, known=now)
    return {**asdict(receipt), "event": EVENT, "links": links}
