"""高频旧词试排的正确性边界。使用真实临时账户，所有原件均为合成。"""

import os
import sqlite3
from contextlib import closing
from hashlib import sha256
from unittest.mock import patch

from test_managed_import import Trial
from test_managed_records import table

from lingshu.adapters import (
    issued_access,
    managed_batches,
    originals,
    record_cue_order,
    record_cues,
    record_store,
    record_terms,
)
from lingshu.adapters.records import Records
from lingshu.kernel.model import Rejected


class Frequent(Trial):
    def publish(self, size=34):
        """功能名：准备同一项目的高频词。适用条件：合成受管账户。
        子功能：安排整问、句中词、同分、次要词、稀疏与密集正文及未编入倒排的末两条。
        不适用条件：读取实际账户、测量响应时间。
        """
        if size < 128:
            self.enterContext(patch.object(record_cue_order, "_WINDOW", 8))
            self.enterContext(patch.object(record_cue_order, "_SAMPLE", 16))
            self.enterContext(patch.object(record_terms, "_GROUP", 8))
        for i in range(size):
            self.node(
                f"n{i:03}",
                tags=["北岬", "图像"] + (["晨雾"] if i == 5 else []),
                aliases=["MP4"] if i == 5 else [],
                body="晨雾警示"
                if i == 0
                else "晨雾"
                if i == size - 1
                else "船票"
                if i >= 40
                else "晴朗",
                importance=0.01 if i in (0, size - 1) else 0.66 if i == 1 else 0.5,
                condition_space={"observation_position": "岸边" if i < 3 else "甲板"},
                non_applicable_conditions=[],
            )
        plan, _ = self.plan(batch_size=128)
        self.assertEqual(plan.execute("apply")["status"], "READY")
        return plan

    def compare(self, query, **options):
        """功能名：核对完整页和原件读取次数。适用条件：两次独立查询使用同一授权和快照。
        子功能：关掉试排取得全序，逐字段比较，跳过或仅用来确认有下一页的记录不读原件。
        不适用条件：把两条路径共同的实现当作唯一判据。
        """
        reader = Records(self.home, "home", "peer", "b")
        with (
            patch.object(record_cue_order, "dense", return_value=[]),
            patch.object(record_cue_order, "rare_state", return_value=False),
        ):
            expected = reader.search(query, **options)
        with patch.object(originals, "read", wraps=originals.read) as reads:
            result = Records(self.home, "home", "peer", "b").search(query, **options)
        self.assertEqual(result, expected)
        self.assertEqual(reads.call_count, len(result["hits"]))
        return [h["old_id"] for h in result["hits"]]

    def test_order(self):
        """功能名：核对实际分段边界。适用条件：共享标签超过两倍试排窗口。
        子功能：区分权重和相关性，检查稀有双字、常见双字、多个标签、索引尾段、近期补位与整问。
        不适用条件：把地址当成读取许可。
        """
        self.publish(258)
        q = "北岬晨雾警示"
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            fts = record_terms.supported(db)
        with (
            patch.object(record_cues, "_words", wraps=record_cues._words) as fallback,
            patch.object(originals, "read", wraps=originals.read) as reads,
        ):
            first = self.peer.search(q, limit=5)
        if fts:
            fallback.assert_not_called()
        self.assertEqual(reads.call_count, 5)
        self.assertEqual(
            [h["old_id"] for h in first["hits"]],
            ["n000", "n257", "n005", "n256", "n255"],
        )
        self.assertTrue(first["truncated"])
        self.assertEqual(self.compare("北岬", limit=3), ["n001", "n256", "n255"])
        self.assertEqual(self.compare("北岬船票", limit=1), ["n256"])
        # “船票”非常常见，最重的 n001 没有这两个字。其后同组有足够的确定命中。
        if fts:
            with patch.object(record_cues, "_words", side_effect=AssertionError):
                self.assertEqual(
                    self.peer.search("北岬船票", limit=1)["hits"][0]["old_id"], "n256"
                )
        # “晴朗”稀少，“船票”常见。上界较高的一组未达上界，可能仍在同分时胜出。
        self.assertEqual(self.compare("北岬晴朗船票", limit=1), ["n001"])
        for offset in (0, 27, 100, 127, 128, 200, 256):
            self.compare(q, snapshot=first["snapshot"], offset=offset, limit=100)
        with patch.object(record_cue_order, "_priority", side_effect=AssertionError):
            for offset in (28, 128):
                self.compare(
                    "北岬", snapshot=first["snapshot"], offset=offset, limit=100
                )

    def test_resume(self):
        """功能名：补齐被条件挡住的记录。适用条件：高分均不合适或近期段为空。
        子功能：查低分末项、无命中、长问、弱联想、全半角、过滤和倒排不可用时的返回。
        不适用条件：据试排数量提前判断没有下一页。
        """
        self.publish()
        self.assertEqual(
            self.compare("北岬", observation_position="岸边", limit=3),
            ["n001", "n002", "n000"],
        )
        self.assertFalse(self.compare("北岬", observation_position="城内"))
        with (
            patch.object(record_cue_order, "_SAMPLE", 64),
            patch.object(record_cue_order, "_priority", side_effect=AssertionError),
        ):
            self.assertFalse(self.compare("北岬", observation_position="城内"))
        for q in ("北岬联系", "北岬视觉", "北岬ＭＰ４", "关于北岬" + "的" * 36, "视觉"):
            self.compare(q, limit=10)
        self.assertFalse(self.compare("北岬", part="diary"))
        self.assertFalse(self.compare("北岬", through="1900-01-01"))
        q = "北岬晨雾"
        with patch.object(record_terms, "supported", return_value=False):
            self.assertEqual(self.compare(q, limit=1), ["n033"])

    def test_authority_and_versions(self):
        """功能名：检验授权和核验先于排序。适用条件：有共同标签的核准件与未核准件。
        子功能：同主体的其他会话不可读，核准优先，撤回后不复用热页，撤权后旧读者失效。
        不适用条件：由标签或高分获得自动引用资格。
        """
        self.publish()
        q = "北岬"
        auto = dict(
            verification="verified", automatic=True, observation_position="岸边"
        )
        with patch.object(originals, "read", wraps=originals.read) as reads:
            self.assertFalse(self.foreign.search(q)["hits"])
            self.assertFalse(self.peer.search(q, **auto)["hits"])
            reads.assert_not_called()
        page = self.peer.search(q, limit=1)
        last = self.peer.search(q, limit=1, offset=33, snapshot=page["snapshot"])[
            "hits"
        ][0]
        target = dict(id=last["id"], scope=last["scope"])
        review = self.judge.submit(
            "verify",
            token="pass",
            expected=last["version"],
            basis="独立对照",
            evidence="log-1",
            **target,
        )
        self.assertEqual(self.compare(q, limit=2), ["n000", "n001"])
        self.assertEqual(self.compare("北岬航向", limit=2), ["n000", "n001"])
        # 未核准件达到重合上界，也不能越过实际重合较少的已核准件。
        with patch.object(record_terms, "_PAIR_BUDGET", 0):
            self.assertEqual(self.compare("北岬晴朗", limit=1), ["n000"])
        self.assertEqual(self.peer.search(q, **auto)["hits"][0]["id"], last["id"])
        self.account.submit(
            "withdraw", token="stop", expected=review["version"], **target
        )
        with self.assertRaisesRegex(Rejected, "stale_snapshot"):
            self.peer.search(q, limit=1, snapshot=page["snapshot"])
        self.assertFalse(self.peer.search(q, **auto)["hits"])
        self.assertEqual(self.compare(q, limit=1), ["n001"])
        issued_access.issue(
            self.home,
            table(revision=2, projects={"P": ["a", "c", "d"]}),
            expected=self.policy.stamp,
        )
        with self.assertRaisesRegex(Rejected, "stale_access"):
            self.peer.search(q)
        self.assertFalse(Records(self.home, "home", "peer", "b").search(q)["hits"])

    def test_few_verified(self):
        """功能名：少量核准版从状态查回编号。适用条件：大量同词未核准件和重复复核并存。
        子功能：对照整问主动调阅、句中补位、弱联想，重审后不读历史核准版。
        不适用条件：用上一次核准直接给新修订放行。
        """
        self.publish()
        q = "北岬"
        targets = self.peer.search(q, limit=100)["hits"][3:7]
        for n, item in enumerate(targets):
            ref = dict(id=item["id"], scope=item["scope"])
            ok = self.judge.submit(
                "verify",
                token=f"check-{n}",
                expected=item["version"],
                basis="交叉核对",
                evidence="chart",
                **ref,
            )
        opts = dict(verification="verified", observation_position="甲板")
        with patch.object(record_cue_order, "dense", side_effect=AssertionError):
            page = self.peer.search(q, automatic=True, **opts)
        self.assertEqual({h["id"] for h in page["hits"]}, {h["id"] for h in targets})
        self.assertEqual(len(self.compare("北岬通航", **opts)), 4)
        self.assertEqual(len(self.compare("视觉", **opts)), 4)
        self.assertFalse(self.compare("北岬通航", automatic=True, **opts))
        self.judge.submit(
            "reopen", token="again", basis="现场有变", expected=ok["version"], **ref
        )
        self.assertEqual(len(self.compare(q, automatic=True, **opts)), 3)

    def test_integrity_and_rollback(self):
        """功能名：核对每次实际交付的原件。适用条件：新旧地址命中同一条，等长修改后恢复文件时间。
        子功能：冷查和热查均报告原件异常，恢复后可查，整批回退后停止交付。
        不适用条件：把检索当作全库内容审计。
        """
        plan = self.publish()
        q = "北岬"
        first = self.peer.search(q, limit=1)
        raw = self.originals[first["hits"][0]["id"]]
        path = self.home / originals.location("legacy", sha256(raw).hexdigest())
        info = path.stat()
        path.write_bytes(raw[:-1] + b"?")
        os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        for reader in (self.peer, Records(self.home, "home", "peer", "b")):
            with self.assertRaisesRegex(Rejected, "integrity"):
                reader.search(q, limit=1)
        path.write_bytes(raw)
        self.assertEqual(self.peer.search(q, limit=1), first)
        managed_batches.rollback(self.account, plan.ticket)
        self.assertFalse(self.peer.search(q)["hits"])

    def test_incomplete(self):
        """功能名：拒绝用残缺索引推断顺序。适用条件：倒排中段缺行，旧词目录仍完整。
        子功能：核对回退全序，缺少可选加速索引时不影响完整排序，旧词表本身变化时停止目录查找。
        不适用条件：从坏目录恢复原件。
        """
        self.publish()
        q = "北岬晨雾警示"
        first = self.peer.search(q, limit=1)
        self.assertEqual(first["hits"][0]["old_id"], "n000")
        with closing(sqlite3.connect(self.home / record_store.FILE)) as db:
            if record_terms.supported(db):
                db.execute(
                    "INSERT INTO record_terms_v1(record_terms_v1) VALUES('delete-all')"
                )
                db.execute(
                    "INSERT INTO record_terms_v1(rowid,terms) VALUES(1,'abc'),(32,'xyz')"
                )
                db.commit()
                with patch.object(
                    record_cue_order, "_priority", side_effect=AssertionError
                ):
                    self.assertEqual(self.compare(q, limit=1), ["n000"])
            db.execute("DROP INDEX by_state")
            db.commit()
            self.assertEqual(self.compare("北岬", limit=1), ["n001"])
            db.execute("UPDATE legacy_cues_v1 SET weight=0.7")
            db.commit()
        page = self.peer.search(q, limit=1)
        self.assertFalse(page["hits"])
        self.assertEqual(page["legacy_index"], "rebuild_required")
