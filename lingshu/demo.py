"""Deterministic locally generated examples. The live workspace is never implicitly seeded."""

from datetime import date, datetime, time, timedelta, timezone

from .kernel import Change, Cost, Feeling, Note, Trial
from .kernel.model import check

ZONE = timezone(timedelta(hours=8))


def examples(day: date):
    def stamp(offset, hm):
        return datetime.combine(
            day + timedelta(days=offset), time.fromisoformat(hm), tzinfo=ZONE
        )

    def add(id, part, kind, title, body, event, at, *, op="add", replaces=None, **opts):
        return Change(
            op,
            replaces,
            Note(
                id, part, kind, title, body, event, at, opts.pop("source", id), **opts
            ),
        )

    fields = ("收到入队通知", "能够读回", "内容一致")
    trials = []
    # A complete training split and independent positive + one-condition-out checks.
    # The last separate transfer task deliberately has a different acceptance condition.
    rows = (
        ("learn", "111", True),
        ("learn", "011", True),
        ("learn", "101", False),
        ("learn", "110", False),
        ("check", "011", True),
        ("check", "110", False),
        ("check", "101", False),
        ("transfer", "011", False),
        ("transfer", "111", True),
    )
    for i, (split, bits, passed) in enumerate(rows, 1):
        ins = tuple((label, v == "1") for label, v in zip(fields, bits, strict=True))
        group = {"learn": "学习", "check": "独立复核", "transfer": "换任务"}[split]
        text = "，".join(k + (" ✓" if v else " ×") for k, v in ins)
        trials.append(
            add(
                f"test-{i}",
                "diary",
                "trial",
                f"{group} · 第 {i} 次交付",
                text + "。结果" + ("通过。" if passed else "未通过。"),
                "文件交付",
                stamp(-3, f"10:{i:02}"),
                origin="observed",
                trial=Trial("文件交付核验", "v1", split, ins, passed),
            )
        )
    for value in (False, True):
        # These two outcomes leave three rules alive. Neither alone picks the next answer.
        i = int(value) + 1
        trials.append(
            add(
                f"shelf-{i}",
                "diary",
                "trial",
                f"归档练习 · 第 {i} 次",
                "附上原件并校验，归档成功。"
                if value
                else "没有附原件，也没有校验，归档失败。",
                "资料归档",
                stamp(-3, f"10:{16 + i}"),
                origin="observed",
                trial=Trial(
                    "资料归档",
                    "v1",
                    "learn",
                    (("附上原件", value), ("完成校验", value)),
                    value,
                ),
            )
        )
    yield stamp(-3, "10:30"), tuple(trials)
    yield (
        stamp(-1, "21:00"),
        (
            add(
                "rule",
                "library",
                "method",
                "周报交接的核对方法",
                "对方能读回文件且内容一致，或已有独立验收单，才有交付依据。",
                "周报交接",
                stamp(-1, "09:15"),
                tags=("文件交付", "工作"),
            ),
            add(
                "owner",
                "contacts",
                "promise",
                "小满负责复核周报",
                "周报交接由小满复核，明天交班后再确认一次。",
                "周报交接",
                stamp(-1, "11:30"),
                role="duty",
                due=stamp(1, "09:00"),
                tags=("小满", "工作"),
            ),
            add(
                "home-old",
                "diary",
                "message",
                "昨晚报到",
                "我到家了。",
                "昨天报到",
                stamp(-1, "18:00"),
                source="self",
            ),
            add(
                "club-old",
                "diary",
                "message",
                "读书会原定三点",
                "周六读书会下午三点开始，地点还在老书店。",
                "读书会",
                stamp(-1, "19:00"),
                source="self",
            ),
            add(
                "agreement",
                "contacts",
                "agreement",
                "明晚到家后报个平安",
                "约好明天进门后回一句消息。",
                "今天报到",
                stamp(-1, "20:00"),
                tags=("家人",),
            ),
        ),
    )
    yield (
        stamp(0, "09:30"),
        (
            add(
                "readback",
                "diary",
                "event",
                "对方已读回周报",
                "收件方从共享目录读回文件，确认能打开。",
                "周报交接",
                stamp(0, "09:10"),
                origin="observed",
                tags=("工作", "读回"),
            ),
            add(
                "same",
                "diary",
                "event",
                "核对文件内容",
                "读回的正文与交付版本逐字相同。",
                "周报交接",
                stamp(0, "09:16"),
                origin="observed",
                tags=("工作",),
            ),
            add(
                "signed",
                "diary",
                "event",
                "另一份验收回执",
                "独立复核人已确认这一版周报。",
                "周报交接",
                stamp(0, "09:20"),
                origin="observed",
                tags=("回执",),
            ),
            add(
                "delivery",
                "library",
                "goal",
                "这版周报有交付依据",
                "保留读回与内容核对，或保留独立验收回执。尚未代替本人交班。",
                "周报交接",
                stamp(0, "09:25"),
                paths=(("rule", "readback", "same"), ("rule", "signed")),
                cost=Cost(12, 30, 5, 0.6),
                tags=("工作", "交班"),
            ),
        ),
    )
    yield (
        stamp(0, "14:00"),
        (
            add(
                "club",
                "diary",
                "message",
                "读书会改到四点",
                "周六读书会下午四点开始，地点还在老书店。",
                "读书会",
                stamp(0, "14:00"),
                op="change",
                replaces="club-old",
                source="self",
                feeling=Feeling(0.05),
                cost=Cost(maintenance=0.4),
                tags=("改期", "书店"),
            ),
            add(
                "time-goal",
                "library",
                "goal",
                "确认周六的集合时间",
                "准备出发前核对最新通知，老通知的时间已变更。",
                "读书会",
                stamp(0, "14:00"),
                paths=(("club",),),
                cost=Cost(1, 20, 2, 0.8),
            ),
        ),
    )
    yield (
        stamp(0, "18:20"),
        (
            add(
                "sky",
                "diary",
                "message",
                "傍晚的鲸鱼云",
                "云朵变成了一头紫色鲸鱼！",
                "傍晚散步",
                stamp(0, "18:20"),
                source="self",
                role="personal",
                feeling=Feeling(0.9),
                tags=("晚霞", "散步"),
            ),
        ),
    )
    yield (
        stamp(0, "22:00"),
        (
            add(
                "home",
                "diary",
                "message",
                "今天的报平安",
                "我到家了。",
                "今天报到",
                stamp(0, "22:00"),
                source="self",
                feeling=Feeling(0, 0.2),
                tags=("家人",),
            ),
            add(
                "home-check",
                "contacts",
                "agreement",
                "今晚已收到报到消息",
                "这次约定和今天的回复都在，可以核对报到。",
                "今天报到",
                stamp(0, "22:00"),
                role="duty",
                paths=(("agreement", "home"),),
            ),
        ),
    )


def seed(engine, day):
    check(not engine.store.read().commits, "not_empty")
    for i, (known, ops) in enumerate(examples(day)):
        engine.submit(
            ops, expected=engine.store.read().head, token=f"example-{i}", known=known
        )
