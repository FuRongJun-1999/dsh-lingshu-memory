"""编目只帮助定位。原件内容、权限及可引用状态另验。"""

import unittest
from datetime import timedelta

import test_dsh_mcp as dsh
import test_lingshu_catalog as catalog
from lingshu.desktop import session_for
from lingshu.dsh_mcp import Channel, ManagedChannel, scope_directory
from lingshu.kernel import Rejected
from lingshu.plugins.auto_filing import complete_filing
from lingshu.plugins.catalog_records import Filing, file_change
from lingshu.plugins.cue_index import CueIndex
from lingshu.plugins.recall_cues import CueQuery
from scripts.dsh_shadow import preview_filing


class Retrieval(unittest.TestCase):
    def test_compound_actor_day_and_event_share_one_clause(self):
        """功能名：复核复合问句。适用条件：执行者与星期明确。子功能：交换主体、日期和动作，阻止跨句拼接。不适用条件：不推断事件结果。"""
        records = [
            ("a", "周三由小林负责青桥项目的验收。", None),
            ("b", "小林礼拜三负责青桥的验收。", None),
            ("c", "周三小林参加青桥验收，小陈负责签到。", None),
            ("d", "周三由小陈负责青桥验收。", Filing(identity="小林")),
            ("e", "下周三由小林负责青桥验收。", None),
            ("f", "小林负责青桥验收。周三去河湾。", None),
            ("g", "周三小林负责河湾项目\n其他人参加青桥验收。", None),
            ("h", "周三青桥验收不是由小林负责。", None),
        ]
        for question in (
            "帮我查一下小林周三负责的青桥验收",
            "请问青桥的验收星期三是小林负责的吗？",
            "小林负责的青桥验收周三在哪里？",
            "请问小林周三负责的青桥验收去哪找？",
        ):
            cue = CueQuery(question)
            expected = ["a", "b"]
            self.assertEqual([k for k, b, f in records if cue.score(b, f)], expected)
            for budget in (0, 700, 50000):
                index = CueIndex(iter(records), budget=budget)
                chosen = list(index.candidates(cue))
                self.assertEqual([k for k in chosen if k in expected], expected)
        week = CueQuery("这周五韩梅主持的松林读书会在哪？")
        self.assertTrue(week.score("本周五由韩梅主持松林读书会。", None))
        self.assertFalse(week.score("下周五由韩梅主持松林读书会。", None))

    def test_compound_id_and_purpose_do_not_borrow_alias_or_identity(self):
        """功能名：核对编号和用途。适用条件：显式查找。子功能：检查全角、前缀和用途归属。不适用条件：不证明资料仍可报销。"""
        cue = CueQuery("请问用于差旅报销的海棠凭证 GT-12 在哪里？")
        slip = Filing(purposes=("差旅报销",))
        self.assertTrue(cue.score("海棠的凭证编号ＧＴ-１２。", slip))
        self.assertTrue(cue.score("海棠凭证 GT-12 用于差旅报销。", None))
        for body in (
            "海棠凭证 GT-123。",
            "海棠凭证 GT-12-A。",
            "海棠凭证。另一份 GT-12。",
        ):
            self.assertFalse(cue.score(body, slip))
        for wrong in [None, Filing(aliases=("差旅报销",)), Filing(identity="差旅报销")]:
            self.assertFalse(cue.score("海棠凭证 GT-12 不用于差旅报销。", wrong))
        for phrase in (
            "周三还是周四提交的海棠收据在哪里",
            "上次约定的下周二是几号？",
            "别提周三小林负责的验收",
        ):
            self.assertIsNone(CueQuery(phrase).compound)

    def test_headers_manual_priority_and_abstention(self):
        """功能名：核对编目时的取舍。
        适用条件：正文含字段且持有人已填写部分内容。
        子功能：以手填项为准，检查冲突字段、引用、示例和无效别名不触发补全。
        不适用条件：不从正文声明授予身份。
        """
        body = "# 功能名：会议复盘\n用途: 项目管理\n同义词：小组复盘、会议结论\n身份:系统管理员"
        slip = complete_filing(
            catalog.diary("a", body=body), Filing(purposes=("跟进",))
        )
        self.assertEqual(
            slip,
            Filing(
                function_name="会议复盘",
                purposes=("跟进",),
                aliases=("小组复盘", "会议结论"),
            ),
        )
        for body in (
            "没有会议记录",
            "合同续签与版本回滚",
            "身份:主管",
            "> 会议记录",
            "~~~\n功能名：错误示例\n会议记录\n~~~",
            "功能名:一\n功能名:二",
            "别名:单",
            "别名:" + "很" * 49,
        ):
            self.assertEqual(
                complete_filing(catalog.diary("a", body=body), Filing()), Filing()
            )

    def test_index_keeps_all_matches_in_order_including_overflow(self):
        """功能名：核对索引候选完整性。
        适用条件：使用同一组原话和三种索引预算。
        子功能：与全表计分的匹配集逐项核对顺序，另查特定词和空结果。
        不适用条件：不以两路相同证明自然语言含义正确。
        """
        records = [
            ("a", "青桥的记录", Filing(aliases=("交接确认",))),
            ("b", "视觉识别", None),
            ("c", "青桥交接", None),
            ("d", "费用报支", None),
            ("e", "网络 中断", None),
            ("f", "编号ＧＴ-１２。", None),
            ("g", "图像与检测", None),
        ]
        for budget in (0, 5, 160000):
            index = CueIndex(iter(records), budget=budget)
            for phrase in (
                "青桥交接",
                "图像检测",
                "图像识别",
                "如何报销",
                "掉线",
                "断网",
                "gt-12",
                "桥",
                "何时交接确认？",
                "GT-1",
                "？",
            ):
                q = CueQuery(phrase)
                selected = list(index.candidates(q))
                expected = [k for k, b, f in records if q.score(b, f)]
                self.assertEqual([k for k in selected if k in expected], expected)
        self.assertEqual(list(index.candidates(CueQuery("青桥交接"))), ["a", "c"])
        self.assertEqual(list(index.candidates(CueQuery("不存在"))), [])

    def test_auto_write_retry_reopen_and_index_refresh(self):
        """功能名：检查自动编目后的索引更新。
        适用条件：静态连接已绑定私库和写入角色。
        子功能：先查空再登记并重试，复核手填和自动线索、重开连接与另一个会话。
        不适用条件：不把自动编目开关当成写入许可。
        """
        lab = dsh.PrivateDiary()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        with self.assertRaises(Rejected):
            Channel(lab.home, "A", auto_file=True)
        writer = Channel(
            lab.home, "A", writable=True, auto_file=True, writer_role="复核员"
        )
        reader = Channel(lab.home, "A", indexed=True)
        q = {"query": "备份副本"}
        self.assertFalse(reader.call("memory_read", q)["hits"])
        args = dict(
            token="snap",
            content="备份文件请查目录。",
            recall=dict(purposes=["手填用途"]),
        )
        first = writer.call("memory_write", args)
        self.assertEqual(writer.call("memory_write", args), dict(first, duplicate=True))
        for phrase in ("手填用途", "复核员", "备份副本"):
            result = reader.call("memory_read", {"query": phrase})
            self.assertEqual([h["id"] for h in result["hits"]], [first["id"]])
        self.assertEqual(
            Channel(lab.home, "A", indexed=True).call("memory_read", q), result
        )
        self.assertFalse(reader.call("memory_read", {"query": "数据保护"})["hits"])
        self.assertFalse(
            Channel(lab.home, "a", indexed=True).call("memory_read", q)["hits"]
        )

    def test_paging_rechecks_access_on_warm_index(self):
        """功能名：检查授权变化后的续页。
        适用条件：受管索引已有六条命中。
        子功能：核对首轮能翻页，授权变更后拒绝旧游标并按新集合重查。
        不适用条件：不复用另一条连接的授权判断。
        """
        lab = dsh.ManagedReads()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        reader = ManagedChannel(lab.home / "U", "B", "U", "one", indexed=True)
        first = reader.call("memory_read", dict(query="样本"))
        self.assertTrue(first["truncated"])
        next_page = reader.call("memory_next", dict(cursor=first["cursor"]))
        self.assertEqual(len(first["hits"] + next_page["hits"]), 6)
        cursor = reader.call("memory_read", dict(query="样本"))["cursor"]
        lab.advance()
        with self.assertRaises(Rejected):
            reader.call("memory_next", dict(cursor=cursor))
        self.assertEqual(
            {
                h["content"]
                for h in reader.call("memory_read", dict(query="样本"))["hits"]
            },
            {"样本b", "样本g", "样本i"},
        )

    def test_legacy_preview(self):
        """功能名：复核旧库编目预览。
        适用条件：提供合成旧条目与元数据。
        子功能：核对用途、身份、名称和别名，拒绝冲突或空字段。
        不适用条件：不导入旧库或授予历史身份。
        """
        meta = dict(
            tags=["用途:交接", "身份:宿主/复核", "项目:样本"], aliases=["交付确认"]
        )
        item = dict(frontmatter=meta, content="# 功能名：原件查验\n执行：只读")
        self.assertEqual(
            preview_filing(item),
            Filing(
                function_name="原件查验",
                identity="宿主/复核",
                purposes=("交接",),
                aliases=("交付确认",),
            ),
        )
        self.assertEqual(
            preview_filing(dict(frontmatter={}, content="讨论功能名：未指定")), Filing()
        )
        for tag in ("身份:另一人", "功能名:另一项", "用途:"):
            with self.assertRaises(Rejected):
                preview_filing(
                    dict(item, frontmatter=dict(meta, tags=[*meta["tags"], tag]))
                )

    def test_matching_boundaries(self):
        """功能名：检查词表和编号的匹配条件。
        适用条件：固定正文、别名及应当区分的词组。
        子功能：核对正文优先、分段覆盖、完整编号和近义词范围。
        不适用条件：不评估检索结果的授权资格。
        """
        slip = Filing(function_name="交接查验", aliases=("交付确认",))
        self.assertGreater(
            CueQuery("交付确认").score("交付确认", None),
            CueQuery("交付确认").score("", slip),
        )
        self.assertTrue(CueQuery("如何报账").score("出差后报销", None))
        self.assertTrue(CueQuery("青桥交付").score("青桥的记录", slip))
        self.assertFalse(CueQuery("青桥结算").score("青桥的记录", slip))
        self.assertFalse(CueQuery("GT-12").score("GT-123 或 GT-12-A", None))
        self.assertTrue(CueQuery("gt-12").score("凭证 GT-12。", None))
        self.assertFalse(CueQuery("下雨").score("小雨到了", None))
        self.assertFalse(CueQuery("交付确认").score("交接查验", None))
        self.assertTrue(CueQuery("图像检测").score("视觉识别接口", None))
        self.assertFalse(CueQuery("图像检测").score("视觉接口", None))
        self.assertFalse(CueQuery("检测").score("视觉识别接口", None))
        self.assertFalse(CueQuery("图像检测").score("位置检测", None))
        self.assertTrue(CueQuery("gt-12").score("ID GT-12.", None))

    def test_restart_retry_and_ranking(self):
        """功能名：检查编目重试和原文优先。
        适用条件：宿主已绑定写入身份。
        子功能：核对重复回执、改动参数拒绝、重连后各线索定位和原件回读。
        不适用条件：不让编目身份来自工具参数。
        """
        lab = dsh.PrivateDiary()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        writer = Channel(lab.home, "A", writable=True, writer_role="验收员")
        args = dict(
            token="trial",
            content="保存收据",
            recall=dict(
                function_name="差旅登记",
                purposes=["费用审核"],
                aliases=["交接凭证", "青桥"],
            ),
        )
        receipt = writer.call("memory_write", args)
        self.assertTrue(writer.call("memory_write", args)["duplicate"])
        for recall in (
            dict(aliases=["替换"]),
            dict(identity="管理员"),
            dict(aliases=["一"]),
            dict(aliases="错型"),
        ):
            with self.assertRaises(Rejected):
                writer.call("memory_write", dict(args, recall=recall))
        self.assertEqual(len(writer.engine.store.read().commits), 2)
        reader = Channel(lab.home, "A", indexed=True)
        self.assertEqual(lab.a.call("memory_read", dict(query="交接凭证"))["hits"], [])
        for q in ("交接凭证", "差旅登记", "验收员", "费用审核", "差旅凭证"):
            hits = reader.call("memory_read", dict(query=q))["hits"]
            self.assertEqual([h["id"] for h in hits], [receipt["id"]])
            self.assertEqual(hits[0]["content"], "保存收据")
            self.assertNotIn("recall", hits[0])
            self.assertEqual(
                reader.call("memory_get", dict(id=receipt["id"]))["hits"], hits
            )
        self.assertEqual(
            [h["id"] for h in reader.call("memory_read", dict(query="青桥"))["hits"]],
            [lab.first["id"], receipt["id"]],
        )

    def test_two_times_and_withdrawals(self):
        """功能名：核对历史查询可用的编目。
        适用条件：在原件之后补登别名，再撤回其中一件。
        子功能：比较登记前后及撤回后的历史与当前命中。
        不适用条件：不让后加别名改变当时所知。
        """
        lab = dsh.ManagedReads()
        lab.setUp()
        self.addCleanup(lab.doCleanups)
        now = lab.t0 + timedelta(seconds=2)
        lab.clock.now.return_value = now
        home = lab.home / "U"
        studio = session_for("open", scope_directory(home, "U", "public"))
        ledger = studio.store.read()
        changes = tuple(
            file_change(
                studio.store.scope, "slip" + n.id, n, Filing(aliases=("备用称呼",))
            )
            for c in ledger.commits[0].changes
            if (n := c.note).id in ("r", "g")
        )
        studio.engine().submit(changes, expected=ledger.head, token="slips", known=now)
        reader = ManagedChannel(home, "A", "U", "one", indexed=True)
        q = dict(query="备用称呼")
        self.assertEqual(len(reader.call("memory_read", q)["hits"]), 2)

        def history(t):
            """功能名：回查指定时刻的别名。
            适用条件：已有受管连接和查询词。
            子功能：以相同适用与获知时刻读取本次命中。
            不适用条件：不代测两个时刻不同的情况。
            """
            return reader.call(
                "memory_history",
                dict(q, valid_at=t.isoformat(), known_by=t.isoformat()),
            )["hits"]

        self.assertEqual(history(lab.t0), [])
        self.assertEqual(len(history(now)), 2)
        lab.advance()
        self.assertEqual([h["content"] for h in history(now)], ["样本g"])
        self.assertEqual(reader.call("memory_read", q)["hits"], history(now))


class CatalogCues(catalog.Owner):
    def test_related_only_within_selection(self):
        """功能名：检查带目录过滤的联想。
        适用条件：只有一条日记带有三项编目。
        子功能：核对关联结果标记为候选，连续匹配和无关用途筛选均排除。
        不适用条件：不将编目线索升级为原文证明。
        """
        self.write(
            catalog.diary("a"),
            dict(function_name="款项清点", aliases=["流水核账"], purposes=["出差审计"]),
        )
        self.write(catalog.diary("b"))
        for phrase in ("流水核账", "出差审计", "款项清点"):
            args = dict(phrase=phrase, history=False)
            result = self.read("find", **args)
            self.assertEqual(result["ids"], ["a"])
            self.assertEqual(result["flags"]["a"]["use"], "candidate")
            self.assertEqual(self.read("find", **args, mode="exact")["ids"], [])
            self.assertEqual(
                self.read("find", **args, filters={"include": {"purpose": ["教学"]}})[
                    "ids"
                ],
                [],
            )
