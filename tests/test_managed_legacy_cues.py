"""在临时授权库中，沿真实迁入、查询、换版与维护路径验证旧目录。"""

from contextlib import closing, nullcontext
import sqlite3
from unittest.mock import patch

from test_managed_import import Trial
from test_managed_records import table

from lingshu.adapters import issued_access, managed_batches, originals, record_store
from lingshu.adapters.record_index import maintain, migrate
from lingshu.adapters.records import Records
from lingshu.kernel.legacy_cues import Context, project
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel


class Catalog(Trial):
    def publish(self, **options):
        """功能名：导入并发布一份旧件清单。适用条件：隔离的完整合成副本。
        子功能：先按名单预演，再检查实际批次回执。不适用条件：授权读取现实账户。
        """
        plan, _ = self.plan(**options)
        self.assertEqual(plan.execute("apply")["status"], "READY")
        return plan

    def test_match(self):
        """功能名：沿受管工具查回旧词。适用条件：词只出现在源头，标题与功能名不同。
        子功能：逐类核对来源、旧标记、条件排除、字界、单次原文回读、隔离与回退。
        不适用条件：证明任意同义改写均可命中。
        """
        self.node(
            "one",
            tags=["远航"],
            aliases=["T-47"],
            synonyms=["三桅船"],
            function_name="数字罗盘",
            importance=0.61,
            condition_space={"weather": "晴空", "other": "自定义条件值"},
        )
        plan = self.publish()
        endpoint = RecordChannel(self.home, "b", "home", "peer", "project:P")
        for query, field in (
            ("远航", "tags"),
            ("请看Ｔ-４７", "aliases"),
            ("三桅船", "synonyms"),
            ("数字罗盘", "function_name"),
            ("晴空", "condition_space"),
        ):
            with patch.object(originals, "read", wraps=originals.read) as read:
                (hit,) = endpoint.call("memory_read", dict(query=query))["hits"]
                self.assertEqual(read.call_count, 1)
            self.assertEqual(hit["legacy_route"]["fields"], [field])
            self.assertEqual(hit["legacy_route"]["conditions"], "needs_review")
            self.assertEqual(hit["verification"], "unverified")
            self.assertEqual(hit["use"], "reference_only")
            self.assertNotIn("自定义条件值", str(hit))
            self.assertFalse(endpoint.call("memory_recall", dict(query=query))["hits"])
            self.assertFalse(self.foreign.search(query)["hits"])
        self.assertEqual(
            self.peer.original(hit["id"])["raw"], self.originals[hit["id"]]
        )
        for q in (
            "节假日",
            "节假日远航",
            "T-470",
            "自定义条件值",
            "previous",
            "自定义",
        ):
            self.assertFalse(self.peer.search(q)["hits"])
        for params in (
            dict(purpose="远航"),
            dict(part="diary"),
            dict(since="9999-12-31"),
        ):
            self.assertFalse(self.peer.search("远航", **params)["hits"])
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.peer.search("远航")["hits"])

    def test_pages(self):
        """功能名：在同等目录匹配间调度。适用条件：正文、别名同时命中，且重要度与写入顺序不同。
        子功能：核准优先，直接证据优先，过滤后分页，热页复查与独立会话结果一致。
        不适用条件：把旧分值解释为可信分或因高分跳过复核。
        """
        self.node("text", title="特殊线索", aliases=["特殊线索"])
        for n, weight in enumerate((0.36, 0.51, 0.17, 0.68, 0.01, 0.57, 0.39)):
            self.node(f"k{n}", tags=["特殊线索"], importance=weight)
        self.publish()
        q = "特殊线索"
        item = self.peer.search(q)["hits"][-1]
        self.assertEqual(item["old_id"], "k4")
        self.judge.submit(
            "verify",
            id=item["id"],
            scope=item["scope"],
            expected=item["version"],
            token="review",
            basis="独立对照",
            evidence="external",
        )
        result = self.peer.search(q)
        self.assertEqual(
            [x["old_id"] for x in result["hits"]],
            ["text", "k4", "k3", "k5", "k1", "k6", "k0", "k2"],
        )
        self.assertEqual(
            self.peer.search(q, verification="unverified", limit=1)["hits"][0][
                "verification"
            ],
            "unverified",
        )
        for count in (1, 2, 5, 8):
            for offset in range(0, 9, count):
                args = dict(limit=count, offset=offset, snapshot=result["snapshot"])
                page = self.peer.search(q, **args)
                with (
                    patch.object(originals, "read", wraps=originals.read) as reads,
                    patch(
                        "lingshu.adapters.record_cues.candidates",
                        side_effect=AssertionError,
                    )
                    if page["hits"]
                    else nullcontext(),
                ):
                    self.assertEqual(page, self.peer.search(q, **args))
                    self.assertEqual(reads.call_count, len(page["hits"]))
                self.assertEqual(page["truncated"], offset + count < 8)
                self.assertEqual(page["hits"], result["hits"][offset : offset + count])
        self.assertFalse(
            RecordChannel(self.home, "b", "home", "peer", "project:P").call(
                "memory_recall", {"query": q}
            )["hits"]
        )

    def test_brief_page(self):
        """功能名：控制句中标签候选。适用条件：标签相同，正文支持度不同。
        子功能：正文重合先于旧分，首批补近期、翻页不跳号、整词保留页长，宽泛标签不触发主动。
        不适用条件：由相关度判断正确性。
        """
        for i in range(9):
            self.node(
                f"n{i}",
                title="午间停靠" if i == 0 else "航线",
                importance=(9 - i) / 20,
                tags=["西港"],
                condition_space={},
                non_applicable_conditions=[],
            )
        self.publish()
        ch = RecordChannel(self.home, "b", "home", "peer", "project:P")
        phrase = dict(query="西港午间停靠")
        page = ch.call("memory_read", phrase)
        self.assertEqual(len(page["hits"]), 5)
        self.assertEqual(page["hits"][0]["old_id"], "n0")
        hits = list(page["hits"])
        while page["truncated"]:
            page = ch.call("memory_next", dict(cursor=page["cursor"]))
            hits.extend(page["hits"])
        self.assertEqual(
            [x["old_id"] for x in hits],
            ["n0", "n1", "n2", "n8", "n7", "n3", "n4", "n5", "n6"],
        )
        self.assertEqual(len(ch.call("memory_read", dict(query="西港"))["hits"]), 5)
        first = hits[0]
        self.judge.submit(
            "verify",
            token="inspect",
            id=first["id"],
            scope=first["scope"],
            expected=first["version"],
            basis="独立核对",
            evidence="log-1",
        )
        self.assertFalse(ch.call("memory_recall", phrase)["hits"])
        self.assertEqual(
            ch.call("memory_recall", dict(query="西港"))["hits"][0]["old_id"], "n0"
        )

    def test_conditions_and_version(self):
        """功能名：核对位置、工具和观测日。适用条件：明确审批后跨天的旧件。
        子功能：秒与毫秒互查，缺条件仅供参考，订正重验不沿用旧词，撤回后无法回读。
        不适用条件：推断未给定的时区和自然语言前提。
        """
        self.node(
            "sky",
            aliases=["海鸟"],
            condition_space=dict(
                observation_position="海岸",
                observation_tool="镜头",
                time_window=[1704067200, 1704153600000],
            ),
            non_applicable_conditions=[],
        )
        self.publish()
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        ask = dict(
            query="海鸟",
            observation_position="海岸",
            observation_tool="镜头",
            observed_on="2024-01-02",
        )
        (hit,) = channel.call("memory_read", ask)["hits"]
        self.assertEqual(hit["legacy_route"]["conditions"], "compatible")
        self.assertFalse(channel.call("memory_recall", ask)["hits"])
        target = dict(id=hit["id"], scope=hit["scope"])
        proof = dict(basis="独立对照", evidence="external")
        checked = self.judge.submit(
            "verify", token="review", expected=hit["version"], **target, **proof
        )
        self.assertTrue(channel.call("memory_recall", ask)["hits"])
        for readback in (
            self.peer.search()["hits"][0],
            self.peer.get(hit["id"]),
            channel.call("memory_get", {"id": hit["id"]})["item"],
        ):
            self.assertEqual(
                (readback["verification"], readback["use"]),
                ("verified", "reference_only"),
            )
            self.assertEqual(readback["legacy_route"]["conditions"], "needs_review")
        self.assertFalse(channel.call("memory_recall", dict(query="海鸟"))["hits"])
        (unsure,) = channel.call("memory_read", dict(query="海鸟"))["hits"]
        self.assertEqual(
            (unsure["verification"], unsure["use"]), ("verified", "reference_only")
        )
        for kwargs in (
            dict(observation_tool="目测"),
            dict(observation_position="内陆"),
            dict(observed_on="2024-01-03"),
        ):
            self.assertFalse(channel.call("memory_read", ask | kwargs)["hits"])
            self.assertFalse(self.peer.search("展览", **kwargs)["hits"])
        with self.assertRaises(Rejected):
            channel.call("memory_read", dict(ask, observed_on="2024-02-31"))
        edit = self.account.submit(
            "edit",
            token="fix",
            expected=checked["version"],
            title="新版",
            content="仅保留新说法",
            **target,
        )
        ok = self.judge.submit(
            "verify", token="recheck", expected=edit["version"], **target, **proof
        )
        self.assertFalse(channel.call("memory_read", ask)["hits"])
        self.assertTrue(channel.call("memory_recall", dict(query="新版"))["hits"])
        self.assertEqual(self.peer.get(hit["id"])["use"], "reviewed")
        self.account.submit("withdraw", token="close", expected=ok["version"], **target)
        self.assertFalse(channel.call("memory_read", ask)["hits"])
        with self.assertRaises(Rejected):
            self.peer.original(hit["id"])

    def test_backfill(self):
        """功能名：在旧格式副本重建目录。适用条件：整户维护者核对预演摘要。
        子功能：识别缺表和索引偏差，拒绝无权或过期操作，保留原件、业务版本与审批状态。
        不适用条件：从派生词表恢复坏原件。
        """
        self.node("a")
        self.publish()
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = Records(self.home, "home", "owner", "a")
        peer = Records(self.home, "home", "peer", "b")
        hit = peer.search("绿色")["hits"][0]
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP TABLE legacy_terms_v1")
            db.execute("DROP TABLE legacy_cues_v1")
            db.commit()
        page = peer.search("绿色")
        self.assertFalse(page["hits"])
        self.assertEqual(page["legacy_index"], "rebuild_required")
        literal = peer.search("展览")["hits"][0]
        self.assertEqual(literal["version"], hit["version"])
        self.assertEqual(literal["use"], "reference_only")
        self.assertEqual(literal["legacy_route"]["conditions"], "needs_review")
        plan = migrate(admin, "plan")
        self.assertEqual(plan["legacy_index"], "missing")
        for who, ticket in ((peer, plan["ticket"]), (admin, "0" * 64)):
            with self.assertRaises(Rejected):
                migrate(who, "index", ticket)
        fixed = migrate(admin, "index", plan["ticket"])
        self.assertEqual(migrate(admin, "verify", plan["ticket"]), fixed)
        self.assertEqual(peer.search("绿色")["hits"], [hit])
        with self.assertRaises(Rejected):
            peer.search("绿色", snapshot=page["snapshot"])
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("UPDATE legacy_cues_v1 SET weight=0.8")
            db.commit()
        self.assertEqual(peer.search("绿色")["legacy_index"], "rebuild_required")
        self.assertEqual(maintain(admin)["status"], "REBUILD_REQUIRED")
        maintain(admin, rebuild=True)
        self.assertEqual(peer.search("绿色")["hits"], [hit])

    def test_mixed_versions(self):
        """功能名：识别早期客户端漏编和目录偏差。适用条件：同一工作副本上先后有不同写入端。
        子功能：模拟只编正文的旧写入，逐项核对索引缺失、缺行、修复和旧原件回读。
        不适用条件：证明不同客户端共用一份正在写入的库可任意热切换。
        """
        self.node(
            "item", tags=["新目录词"], condition_space={}, non_applicable_conditions=[]
        )
        self.policy = issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        self.account = Records(self.home, "home", "owner", "a")
        with patch("lingshu.adapters.record_cues.store"):
            plan, _ = self.plan()
            with self.assertRaisesRegex(Rejected, "legacy_index"):
                plan.execute("apply")
        self.assertFalse(self.account.search("展览")["hits"])
        self.assertEqual(maintain(self.account)["legacy_index"], "stale")
        maintain(self.account, rebuild=True)
        self.assertEqual(plan.execute("resume")["status"], "READY")
        (hit,) = self.account.search("新目录词")["hits"]
        for sql in (
            "DELETE FROM legacy_terms_v1",
            "DROP INDEX by_legacy_term",
            "DROP TRIGGER queue_legacy_import; CREATE TRIGGER queue_legacy_import AFTER INSERT ON records BEGIN SELECT 1; END;",
        ):
            with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
                db.executescript(sql)
                db.commit()
            result = self.account.search("新目录词")
            self.assertEqual(result["legacy_index"], "rebuild_required")
            self.assertFalse(result["hits"])
            self.assertEqual(self.account.search("展览")["hits"][0]["id"], hit["id"])
            self.assertEqual(maintain(self.account)["status"], "REBUILD_REQUIRED")
            maintain(self.account, rebuild=True)
            self.assertEqual(self.account.search("新目录词")["hits"], [hit])

    def test_headings(self):
        """功能名：查旧正文的明确标题行。适用条件：缺少头字段，正文写明功能名、别名或同义词。
        子功能：识别不适用条件和域标签，排除引用、围栏和互相矛盾的声明。不适用条件：从一句描述补造词表。
        """
        common = dict(aliases=[], non_applicable_conditions=[], condition_space={})
        self.node(
            "sky",
            body="# 功能名：夜航定位\n# 同义词：识星、看海图\n# 别名：观星定位\n# 不适用条件：雾霾",
            **common,
        )
        self.node(
            "example",
            body="> # 功能名：夜航定位\n~~~text\n# 同义词：看海图\n~~~",
            **common,
        )
        self.node("clash", body="# 功能名：夜航定位\n# 功能名：晨雾标记", **common)
        self.node("area", tags=["domain:工程学"], **common)
        self.publish()
        for query, field in (
            ("请查夜航定位", "function_name"),
            ("能看海图吗", "synonyms"),
            ("如何观星定位", "aliases"),
        ):
            (hit,) = self.peer.search(query)["hits"]
            self.assertEqual(hit["old_id"], "sky")
            self.assertEqual(hit["legacy_route"]["fields"], [field])
            self.assertEqual(hit["legacy_route"]["conditions"], "needs_review")
        self.assertEqual(self.peer.search("工程学的条件")["hits"][0]["old_id"], "area")
        self.assertFalse(self.peer.search("雾霾时看海图")["hits"])

    def test_related(self):
        """功能名：限制旧词组联想。适用条件：标签完整、近义联想和已知别名同时出现。
        子功能：核对明确别名优先，近义不扩身份、条件和弱词，不触发主动调阅，整时窗无须另填。
        不适用条件：把强相关当成等价或用全时窗推定效力。
        """
        params = dict(
            condition_space={"time_window": [0, 9999999999]},
            non_applicable_conditions=[],
        )
        self.node("visual", tags=["图像"], **params)
        self.node("direct", aliases=["图片"], **params)
        self.node("unknown", aliases=["图像"], **params)
        self.node("condition", condition_space={"existence_constraint": "图像"})
        self.node("experiment", tags=["实现"], **params)
        self.publish()
        query = "如何处理图片"
        found = self.peer.search(query)["hits"]
        self.assertEqual([h["old_id"] for h in found], ["direct", "visual"])
        self.assertEqual(found[1]["legacy_route"]["fields"], ["related"])
        self.assertFalse(self.peer.search("实验")["hits"])
        second = found[1]
        self.judge.submit(
            "verify",
            id=second["id"],
            scope=second["scope"],
            expected=second["version"],
            token="independent",
            basis="人工对照",
            evidence="observation",
        )
        ch = RecordChannel(self.home, "b", "home", "peer", "project:P")
        self.assertFalse(ch.call("memory_recall", dict(query="图片"))["hits"])
        phrase = "请在已经登记的旧图书馆目录中找一找图片"
        explicit = ch.call("memory_read", dict(query=phrase))["hits"]
        self.assertEqual([row["old_id"] for row in explicit], ["direct", "visual"])
        self.assertEqual(explicit[1]["use"], "reference_only")
        self.assertEqual(
            ch.call("memory_recall", dict(query="图像"))["hits"][0]["old_id"], "visual"
        )

    def test_heading_window(self):
        """功能名：区分编目窗口和原文边界。
        适用条件：限制标题可位于前缀内、截断点或后文。
        子功能：检查围栏、引用、长列表和尾部别名。
        不适用条件：把普通叙述猜作条件。
        """
        head = '---\nid: "a"\n---\n'
        for start in (60, 8189, 8192, 9000):
            prefix = "# 功能名：夜航定位\n".ljust(start - 1, "字") + "\n"
            text = head + prefix + "# 不适用条件：雾霾\n"
            cues = project(text.encode())
            self.assertEqual(cues["excluded"], ["雾霾"])
            self.assertIsNone(Context("雾霾").assess(cues))
            self.assertEqual(Context("夜航").assess(cues), "needs_review")
            self.assertIn("夜航定位", cues["terms"])
        sample = head + "~~~\n" + "字" * 9000 + "\n# 不适用条件：误读\n~~~\n"
        sample += "> # 生效条件：误读\n# 别名：后文别名\n"
        plain = project(sample.encode())
        self.assertFalse(plain["pending"])
        self.assertNotIn("后文别名", plain["terms"])
        for key in ("生效条件", "适用条件"):
            self.assertTrue(
                project((sample + "# " + key + "：白天").encode())["pending"]
            )
        many = project(
            (head + "# 不适用条件：前项\n" * 65 + "# 不适用条件：末项").encode()
        )
        self.assertIsNone(Context("末项").assess(many))

    def test_late_conditions_after_review(self):
        """功能名：末尾排除项贯穿检索、详情和主动调阅。
        适用条件：已有独立复核，原始正文的后半段仍有限制。
        子功能：换版前的目录要求重建，重建后保留证据和限制。
        不适用条件：从核准事实推断已满足所有条件。
        """
        self.node(
            "a",
            condition_space={},
            non_applicable_conditions=[],
            body="夜航定位\n" + "甲" * 9000 + "\n# 不适用条件：雾霾\n",
        )
        self.publish()
        (hit,) = self.peer.search("夜航定位")["hits"]
        self.judge.submit(
            "verify",
            token="review",
            basis="独立对照",
            evidence="external",
            expected=hit["version"],
            id=hit["id"],
            scope=hit["scope"],
        )
        channel = RecordChannel(self.home, "b", "home", "peer", "project:P")
        self.assertFalse(channel.call("memory_recall", dict(query="夜航定位"))["hits"])
        self.assertFalse(self.peer.search("雾霾")["hits"])
        self.assertEqual(self.peer.get(hit["id"])["use"], "reference_only")
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = Records(self.home, "home", "owner", "a")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            db.execute("DROP TRIGGER queue_legacy_import")
            db.execute(
                "CREATE TRIGGER queue_legacy_import AFTER INSERT ON records "
                "WHEN NEW.run IS NOT NULL BEGIN INSERT OR IGNORE INTO "
                "legacy_pending_v1 VALUES(NEW.id); END"
            )
            db.commit()
        self.assertEqual(admin.search("夜航")["legacy_index"], "rebuild_required")
        self.assertFalse(
            admin.search("夜航", automatic=True, verification="verified")["hits"]
        )
        ticket = migrate(admin, "plan")["ticket"]
        self.assertEqual(migrate(admin, "index", ticket)["written"], 0)
        self.assertEqual(migrate(admin, "verify", ticket)["legacy_index"], "ready")
        self.assertFalse(admin.search("雾霾")["hits"])
        self.assertEqual(admin.get(hit["id"])["verification"], "verified")
        self.assertEqual(admin.original(hit["id"])["raw"], self.originals[hit["id"]])

    def test_missing_empty_catalog(self):
        """功能名：空库同样检查旧词目录。
        适用条件：已完成 Markdown 初始化，旧词相关表缺失。
        子功能：查阅、维护、预演均提示补建，原票重建后才可核对通过。
        不适用条件：以记录数为零推断索引完好。
        """
        issued_access.issue(
            self.home, table(revision=2, maintainers=["a"]), expected=self.policy.stamp
        )
        admin = Records(self.home, "home", "owner", "a")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            for part in ("terms", "cues", "pending"):
                db.execute(f"DROP TABLE legacy_{part}_v1")
            db.commit()
        self.assertEqual(admin.search("空")["legacy_index"], "rebuild_required")
        self.assertEqual(maintain(admin)["status"], "REBUILD_REQUIRED")
        plan = migrate(admin, "plan")
        self.assertEqual(plan["legacy_index"], "missing")
        with self.assertRaisesRegex(Rejected, "incomplete"):
            migrate(admin, "verify", plan["ticket"])
        result = migrate(admin, "index", plan["ticket"])
        self.assertEqual(result, migrate(admin, "verify", plan["ticket"]))
        self.assertEqual(
            (result["status"], result["legacy_index"]), ("MATCHED", "ready")
        )
        self.assertEqual(maintain(admin)["status"], "OK")
