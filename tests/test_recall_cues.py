"""编目只帮助定位。原件内容、权限及可引用状态另验。"""

import unittest
from datetime import timedelta

import test_dsh_mcp as dsh
import test_lingshu_catalog as catalog
from lingshu.desktop import session_for
from lingshu.dsh_mcp import Channel, ManagedChannel, scope_directory
from lingshu.kernel import Rejected
from lingshu.plugins.catalog_records import Filing, file_change
from lingshu.plugins.recall_cues import CueQuery
from scripts.dsh_shadow import preview_filing


class Retrieval(unittest.TestCase):
    def test_legacy_preview(self):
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
