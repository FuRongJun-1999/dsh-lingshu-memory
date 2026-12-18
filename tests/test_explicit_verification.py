"""基于合成账本的显式查证验收。无模型调用。"""

import json
import unittest
from datetime import UTC, datetime, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters.journal import FileStore, MemoryStore
from lingshu.kernel import Change, Engine, Horizon, Note, Rejected, Scope
from lingshu.plugins.search import builtins
from lingshu.plugins.verification import Receipt, Request, verify

OWNER = Scope("trial-private", "owner-private")
MON = datetime(2026, 1, 5, 9, tzinfo=UTC)
TUE = MON + timedelta(days=1)
WED = TUE + timedelta(days=1)
THU = WED + timedelta(days=1)
EVENT = "印刷"


def note(
    i,
    body="预算 38 元",
    *,
    title="预算",
    event=EVENT,
    date=MON,
    part="diary",
    kind="message",
    **kw,
):
    """功能名：构造独立原件。
    适用条件：已知编号与明文。
    子功能：保留可单独核对的来源、类型和时间。
    不适用条件：不从运行结果生成预期。
    """
    return Note(i, part, kind, title, body, event, date, "origin-" + i, **kw)


def save(e, day, *changes):
    """功能名：写入一批已知变化。
    适用条件：合成数据保存在独立引擎。
    子功能：绑定最新摘要和批次标识。
    不适用条件：不覆盖已有批次。
    """
    log = e.store.read()
    return e.submit(
        tuple(changes), expected=log.head, known=day, token="tx" + str(len(log.commits))
    )


def sample(*notes):
    """功能名：建立内存试验环境。
    适用条件：同一批初始条目。
    子功能：启用试行版默认三个部件。
    不适用条件：不复用已有资料。
    """
    e = Engine(MemoryStore(OWNER), OWNER, builtins())
    save(e, MON, *(Change("add", note=n) for n in notes))
    return e


def allowed(req, enabled):
    """功能名：模拟宿主授予指定事项的查阅权限。
    适用条件：单个合成持有人。
    子功能：核对项目、持有人、事项及允许的部件。
    不适用条件：不提供真实登录或身份认证。
    """
    return req.scope == OWNER and req.event == EVENT and enabled <= builtins().enabled


def ask(
    e,
    query="预算",
    *,
    mode="current",
    when=None,
    pin=None,
    review=False,
    authorize=allowed,
    **opts,
):
    """功能名：用固定时钟发起查证。
    适用条件：明确的单项请求。
    子功能：绑定查询用途和宿主授权回调。
    不适用条件：不把旧结果混进下一次查询。
    """
    r = Request(OWNER, EVENT, query, when or Horizon(THU, THU), mode, pin, review)
    return verify(e, r, now=THU, authorize=authorize, **opts)


class ExplicitTests(unittest.TestCase):
    def test_three_versions_matrix(self):
        """功能名：独立枚举三版账本的可见值。
        适用条件：改价后纠错，最老、中间、最新版本可分别归档或撤回。
        子功能：逐个检查双时间组合及当前上一版，按手写时间表给出预期。
        不适用条件：不以投影器计算预期，不把失效版本自动复活。
        """
        for governance in ("keep", "archive", "withdraw"):
            for target in ("a", "b", "c"):
                e = sample(note("a"))
                save(e, TUE, Change("change", "a", note("b", "40 元", date=TUE)))
                save(e, WED, Change("correct", "b", note("c", "45 元", date=TUE)))
                if governance != "keep":
                    save(e, THU, Change(governance, target))
                hidden = target if governance != "keep" else None
                for valid in (MON, TUE, WED, THU):
                    for known in (MON, TUE, WED, THU):
                        expected = (
                            "a"
                            if valid == MON or known == MON
                            else "b"
                            if known == TUE
                            else "c"
                        )
                        with self.subTest(
                            op=governance, target=target, valid=valid, known=known
                        ):
                            r = ask(e, mode="as_of", when=Horizon(valid, known))
                            if expected == hidden:
                                self.assertEqual(r, Receipt("unknown"))
                            else:
                                self.assertEqual(
                                    json.loads(r.payload)["targets"], [expected]
                                )
                history = ask(e, mode="history")
                if hidden == "c":
                    self.assertEqual(history, Receipt("unknown"))
                elif hidden == "b":
                    self.assertEqual(history, Receipt("history_gap"))
                else:
                    self.assertEqual(json.loads(history.payload)["previous"], ["b"])

    def test_no_external_ranker_or_control(self):
        """功能名：原文查询只取可用的原件。
        适用条件：有管理记录、派生说法和真正的原文。
        子功能：禁用排序扩展和网络，检查只返回直接原件，核对无写入。
        不适用条件：不测宿主回调自身的费用或网络。
        """
        e = sample(
            note("a", "旧书铺", title="位置"),
            note("b", "旧书铺", title="推论", paths=(("a",),)),
            note(
                "c",
                "旧书铺",
                title="登记",
                kind="episode",
                role="control",
                complete=False,
            ),
        )
        with (
            patch("socket.socket", side_effect=AssertionError),
            patch("lingshu.plugins.search.hybrid", side_effect=AssertionError),
            patch("lingshu.plugins.search.Shelf.rank", side_effect=AssertionError),
            patch.object(e.store, "write", side_effect=AssertionError),
        ):
            r = ask(e, "旧书铺", mode="source")
            self.assertEqual(json.loads(r.payload)["targets"], ["a"])
            self.assertEqual(ask(e, "登记"), Receipt("unknown"))
            self.assertEqual(ask(e, "位置", max_bytes=0), Receipt("budget"))

    def test_conditions_and_dormant_dispute(self):
        """功能名：检查临时例外和未激活反证。
        适用条件：宿主明确指定适用对象，另有未到生效时间的反证。
        子功能：验证对象专用窗口、默认选择和生效后整组待核。
        不适用条件：不从聊天句子自行猜测对象。
        """
        e = sample(note("a", "热茶", part="contacts", kind="preference"))
        override = note(
            "b", "温水", part="contacts", kind="preference", date=TUE, until=THU
        )
        save(e, TUE, Change("override", "a", override, subject="甲"))
        save(
            e,
            WED,
            Change(
                "add",
                note=note(
                    "c",
                    "冰茶",
                    part="contacts",
                    kind="agreement",
                    date=THU,
                    against=("a",),
                ),
            ),
        )
        for who, value in (("甲", "温水"), ("乙", "热茶")):
            r = ask(e, when=Horizon(WED, WED, who), mode="as_of")
            self.assertEqual(json.loads(r.payload)["sources"][0]["body"], value)
        self.assertEqual(ask(e), Receipt("disputed"))

    def test_correction_two_clocks_and_source(self):
        """功能名：区分当时所知和追溯更正。
        适用条件：周一登记，周三纠错。
        子功能：独立核对原文、版本、双时间和历史角色。
        不适用条件：不能从现在的版本推断当时已知。
        """
        e = sample(note("old"))
        save(e, WED, Change("correct", "old", note("new", "预算 45 元")))
        before = e.store.read().dump()
        now = ask(e)
        self.assertEqual(now.status, "found")
        self.assertNotIn("38 元", now.payload)
        self.assertNotIn("owner-private", now.payload)
        self.assertNotIn("trial-private", now.payload)
        old = ask(e, mode="as_of", when=Horizon(TUE, TUE))
        self.assertIn("38 元", old.payload)
        self.assertNotIn("45 元", old.payload)
        self.assertIn("45 元", ask(e, mode="as_of", when=Horizon(TUE, THU)).payload)
        h = json.loads(ask(e, mode="history").payload)
        self.assertEqual((h["targets"], h["previous"]), (["new"], ["old"]))
        self.assertEqual(
            [(s["body"], s["state"], s["revision"], s["source"]) for s in h["sources"]],
            [
                ("预算 45 元", "live", 2, "origin-new"),
                ("预算 38 元", "superseded", 1, "origin-old"),
            ],
        )
        self.assertEqual(h["sources"][0]["occurred"], MON.isoformat())
        self.assertEqual(h["sources"][0]["learned"], WED.isoformat())
        self.assertEqual(ask(e, "38 元", mode="source").status, "unknown")
        self.assertIn("45 元", ask(e, "45 元", mode="source").payload)
        self.assertEqual(ask(e, "45 元").status, "unknown")
        self.assertEqual(before, e.store.read().dump())

    def test_reschedule_pending_then_superseded(self):
        """功能名：验证未来变化先登记后生效。
        适用条件：已知周三改价，周二尚未切换。
        子功能：检验两个方向的时间过滤与未来查询拒绝。
        不适用条件：不将变价混作追溯纠错。
        """
        e = sample(note("a", part="contacts", kind="agreement"))
        save(
            e,
            TUE,
            Change(
                "change",
                "a",
                note("b", "新价", date=WED, part="contacts", kind="agreement"),
            ),
        )
        r = ask(e, mode="as_of", when=Horizon(TUE, THU))
        self.assertNotIn("新价", r.payload)
        self.assertIn("38 元", r.payload)
        self.assertIn("新价", ask(e).payload)
        for h in [
            Horizon(THU, THU + timedelta(seconds=1)),
            Horizon(THU + timedelta(hours=1), THU),
        ]:
            with self.assertRaisesRegex(Rejected, "time"):
                ask(e, mode="as_of", when=h)
        with self.assertRaisesRegex(Rejected, "time"):
            ask(e, when=Horizon(MON, MON))

    def test_withdraw_and_archive(self):
        """功能名：历史读取服从当前治理。
        适用条件：先更正再归档、撤回或撤销新版。
        子功能：检验回看、当前和历史三种读取的边界。
        不适用条件：不主张物理删除。
        """
        e = sample(note("old"))
        save(e, WED, Change("correct", "old", note("new", "预算 45 元")))
        for op in ("archive", "withdraw"):
            save(e, THU, Change(op, "old"))
            self.assertEqual(ask(e, mode="history"), Receipt("history_gap"))
            self.assertEqual(
                ask(e, mode="as_of", when=Horizon(TUE, TUE)), Receipt("unknown")
            )
            self.assertIn("45 元", ask(e).payload)
        save(e, THU, Change("withdraw", "new"))
        self.assertEqual(ask(e), Receipt("unknown"))

    def test_no_fabricated_history(self):
        """功能名：禁止把无关记录当作上一版。
        适用条件：只有新材料，另有跨事项同名和已过期记录。
        子功能：验证缺口、原文词面和同名干扰。
        不适用条件：不依据数值相近拼接历史。
        """
        e = sample(
            note("a", "预算 45 元", tags=("38 元",)),
            note("b", event="展板"),
            note("c", until=TUE),
        )
        self.assertEqual(ask(e, mode="history"), Receipt("history_gap"))
        self.assertEqual(ask(e, "38 元", mode="source"), Receipt("unknown"))
        self.assertNotIn("38 元", ask(e).payload)

    def test_ambiguity_and_pin(self):
        """功能名：阻止同名合并。
        适用条件：两位同名联系人和一个外部项目。
        子功能：要求消歧，钉选仅能缩小可见集合。
        不适用条件：不把编号当作访问凭据。
        """

        def person(i):
            """功能名：制作同名条目。
            适用条件：合成人物。
            子功能：绑定来源与事项。
            不适用条件：不创建身份凭证。
            """
            return note(
                i,
                i + "的记录",
                title="小许",
                part="contacts",
                kind="profile",
                event="其他" if i == "z" else EVENT,
            )

        e = sample(*(person(i) for i in ("x", "y", "z")))
        self.assertEqual(ask(e, "小许"), Receipt("ambiguous"))
        self.assertEqual(ask(e, "记录", mode="source"), Receipt("ambiguous"))
        self.assertIn("x的记录", ask(e, "小许", pin="x").payload)
        self.assertEqual(ask(e, "小许", pin="z"), Receipt("unknown"))
        self.assertEqual(ask(e, "错误题名", pin="x"), Receipt("unknown"))

    def test_conflicts_all_or_none(self):
        """功能名：争议双方一同交付或一同暂缓。
        适用条件：有来源的异议和跨部件冲突。
        子功能：检查未授权、授权、字节精确边界、归档、禁用和跨事项。
        不适用条件：不决定双方谁为真。
        """

        def pair(event):
            """功能名：建立一对反证。
            适用条件：两部件均可用。
            子功能：为反证增加单独原件。
            不适用条件：不把结论视为原件。
            """
            return sample(
                note("a"),
                note(
                    "b",
                    "新价",
                    part="library",
                    kind="claim",
                    event=event,
                    against=("a",),
                    paths=(("c",),),
                ),
                note("c", "发票", title="票据", event=event),
            )

        e = pair(EVENT)
        self.assertEqual(ask(e), Receipt("disputed"))
        full = ask(e, review=True)
        self.assertEqual(full.status, "disputed")
        data = json.loads(full.payload)
        self.assertEqual(data["targets"], ["a", "b"])
        self.assertEqual({n["id"] for n in data["sources"]}, {"a", "b", "c"})
        self.assertEqual(ask(e, review=True, max_bytes=full.bytes_used), full)
        for limit in (full.bytes_used // 2, full.bytes_used - 1):
            self.assertEqual(ask(e, review=True, max_bytes=limit), Receipt("budget"))
        narrowed = Engine(e.store, e.scope, e.registry.subset(("diary",)))
        for limited in (pair("其他"), narrowed):
            self.assertEqual(ask(limited, review=True), Receipt("disputed"))
        save(e, TUE, Change("archive", "c"))
        self.assertEqual(ask(e, review=True), Receipt("disputed"))

    def test_shared_roots_and_unsupported(self):
        """功能名：检查共享依据和不可用路线。
        适用条件：同一原件支撑两个前提。
        子功能：检验替代路径、去重、跨事项缺口和来源资格。
        不适用条件：不以推测或转述直接作证。
        """
        e = sample(
            note("a", title="原件"),
            note("b", title="甲", paths=(("a",),)),
            note("c", title="乙", paths=(("a",),)),
            note("d", paths=(("f",), ("b", "c"))),
            note("f", "范围外", event="其他"),
            note("g", title="猜测", origin="imagined"),
            note("h", title="转述", origin="retold"),
        )
        data = json.loads(ask(e).payload)
        self.assertEqual(len(data["sources"]), 4)
        self.assertEqual({n["id"] for n in data["sources"]}, {"a", "b", "c", "d"})
        self.assertEqual(data["sources"][0]["basis"], ["b", "c"])
        save(e, TUE, Change("archive", "a"))
        for title in ("预算", "猜测", "转述"):
            self.assertEqual(ask(e, title), Receipt("needs_evidence"))

    def test_scope_role_and_revocation(self):
        """功能名：强制宿主在交付前重验角色。
        适用条件：只准当前题名查证或计量时丧失权限。
        子功能：拒绝越权查询，复核拒绝时不交付任何正文。
        不适用条件：不把单人测试回调当成生产级认证。
        """
        e = sample(note("a"))
        with patch.object(e.store, "read", side_effect=AssertionError):
            self.assertEqual(
                ask(e, mode="history", authorize=lambda q, s: q.mode == "current"),
                Receipt("denied"),
            )
            self.assertEqual(
                ask(e, review=True, authorize=lambda q, s: not q.review),
                Receipt("denied"),
            )
            self.assertEqual(ask(e, authorize=lambda q, s: 1), Receipt("denied"))
            wrong = Request(
                Scope("other", "owner-private"), EVENT, "预算", Horizon(THU, THU)
            )
            with self.assertRaisesRegex(Rejected, "scope"):
                verify(e, wrong, now=THU, authorize=allowed)
        permission = [True]

        def revoke(blob):
            """功能名：在计量期间撤权。
            适用条件：模拟宿主授权变化。
            子功能：使第二次授权失败。
            不适用条件：不模拟持久化。
            """
            permission[0] = False
            return len(blob)

        self.assertEqual(
            ask(e, authorize=lambda q, s: permission[0], count_tokens=revoke),
            Receipt("denied"),
        )

    def test_meter_and_atomic_history(self):
        """功能名：核对全包计量。
        适用条件：中文、换行、引号及整数词元计量替身。
        子功能：验证字节、词元与多版本整体边界。
        不适用条件：字符数不等于真实模型词元数。
        """
        e = sample(note("a"))
        save(e, WED, Change("correct", "a", note("b", '预算 "45" 元\n税前')))
        x = ask(e, mode="history", count_tokens=len)
        self.assertEqual(
            (x.bytes_used, x.tokens_used), (len(x.payload.encode()), len(x.payload))
        )
        self.assertEqual(
            ask(
                e,
                mode="history",
                count_tokens=len,
                max_tokens=x.tokens_used,
                max_bytes=x.bytes_used,
            ),
            x,
        )
        self.assertEqual(
            ask(e, mode="history", max_bytes=x.bytes_used - 1), Receipt("budget")
        )
        self.assertEqual(
            ask(e, mode="history", count_tokens=len, max_tokens=x.tokens_used - 1),
            Receipt("budget"),
        )
        self.assertEqual(ask(e, max_tokens=1000), Receipt("meter_unavailable"))
        with self.assertRaisesRegex(Rejected, "meter"):
            ask(e, count_tokens=lambda _: True)

    def test_file_reopen_and_stale(self):
        """功能名：文件库跨实例复查。
        适用条件：临时目录中新建试验库，两个实例读写。
        子功能：核对只读、旧摘要拒绝、组包中途原文换版及重新查证。
        不适用条件：不测试真实掉电。
        """
        with TemporaryDirectory() as tmp:
            a = Engine(FileStore(tmp, OWNER, create=True), OWNER, builtins())
            save(a, MON, Change("add", note=note("a")))
            e = Engine(FileStore(tmp, OWNER), OWNER, builtins())
            first = ask(e)

            def change(blob):
                """功能名：在交付前更正。
                适用条件：持有另一个端口实例。
                子功能：写入新版本并完成计量。
                不适用条件：不重试写入。
                """
                save(a, WED, Change("correct", "a", note("b", "45 元")))
                return len(blob)

            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                ask(e, count_tokens=change)
            with self.assertRaisesRegex(Rejected, "stale_snapshot"):
                ask(e, expected=first.head)
            self.assertIn("45 元", ask(e).payload)
            self.assertIn("38 元", ask(e, mode="history").payload)
