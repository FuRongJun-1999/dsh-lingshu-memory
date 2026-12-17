"""可选的合成布展任务。只有示例工作台提供载入按钮。"""

from datetime import datetime, time, timedelta

from ..kernel import Change, Note
from ..kernel.ledger import digest
from ..kernel.model import check, key
from .catalog_records import annotation
from .planning_rules import KINDS, ZONE, settings


def load_example(engine, *, expected, token, now):
    """功能名：在练习空间添加一套跨日的布展计划。
    适用条件：本机练习请求已经通过会话检查，三个内置部件均可用。
    子功能：同批准备四种优先级、两级分工、跨日承诺、待排期任务和定量验收条件。
    不适用条件：不接触个人资料，不伪造已验收记录。
    """
    check(key(token) and engine.scope.project == "example", "request")
    log = engine._load()
    old = log.lookup(token)
    if old["status"] == "committed":
        now = log.commits[old["revision"] - 1].known
    day = now.astimezone(ZONE).date()
    event = "山海书展"
    data = []
    for k, kind, title, detail in (
        ("book-count", "event", "清点样书到货", "现场签收后抽样清点，共有十二件。"),
        ("book-rule", "method", "交付按件核对", "按独立包装计件，重量不能替代件数。"),
        ("book-visit", "event", "勘察一层展厅", "确定入口和展台位置，记录疏散通道。"),
    ):
        observed = kind == "event"
        stamp = day - timedelta(days=int(k == "book-visit"))
        data.append(
            Change(
                "add",
                note=Note(
                    k,
                    "diary" if observed else "library",
                    kind,
                    title,
                    detail,
                    event,
                    datetime.combine(stamp, time.min, ZONE),
                    k,
                    origin="observed" if observed else "stated",
                ),
            )
        )
    tasks = (
        ("show", "goal", "完成书展布置", 4, "10:00", "小满", True, None),
        ("table", "agreement", "确认展台位置", 0, "22:45", "林青", True, "show"),
        ("proof", "goal", "核对样书数量", 0, "23:15", "小满", True, "show"),
        ("print", "goal", "补印导览卡", 1, "08:30", "小禾", False, "show"),
        ("box", "promise", "交付样书", 1, "15:30", "林青", True, "show"),
        ("labels", "goal", "检查书脊标签", 2, None, "明川", False, "box-group"),
        ("box-group", "goal", "陈列与归档", 3, "14:00", "明川", True, "show"),
        ("files", "goal", "整理展台照片", 6, None, None, False, "box-group"),
        ("talk", "agreement", "约定复盘时间", 7, "16:00", "小满", True, None),
        ("list", "goal", "收集读者建议", None, None, None, False, None),
        ("archive", "goal", "核对往届目录", -2, None, "明川", False, None),
    )
    for code, kind, title, offset, clock, owner, important, parent in tasks:
        ident = "book-" + code
        due = (
            datetime.combine(day + timedelta(days=3), time(16), ZONE)
            if kind == "promise"
            else None
        )
        n = Note(
            ident,
            KINDS[kind],
            kind,
            title,
            title,
            event,
            now,
            ident,
            role="duty" if due else "normal",
            due=due,
        )
        p = settings(
            {
                "day": str(day + timedelta(days=offset))
                if offset is not None
                else None,
                "time": clock,
                "owner": owner,
                "important": important,
                "parent": "book-" + parent if parent else None,
                "check": {
                    "fact": "book-count",
                    "rule": "book-rule",
                    "unit": "件",
                    "value": 12,
                }
                if code == "proof"
                else None,
            }
        )
        data.append(Change("add", note=n))
        data.append(
            annotation(
                engine.scope,
                digest([token, code]),
                n.part,
                "schedule",
                "日期规划",
                event,
                now,
                {"target": ident, "settings": p},
            )
        )
    return engine.submit(tuple(data), expected=expected, token=token, known=now)
