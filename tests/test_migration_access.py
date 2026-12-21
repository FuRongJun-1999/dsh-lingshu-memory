"""跨重连、身份与撤回回归。只用临时目录和现场生成的主体标记。"""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from lingshu.adapters import issued_access as access
from lingshu.adapters.dsh_access import current
from lingshu.desktop import session_for
from lingshu.dsh_mcp import Channel, ManagedChannel, directory, scope_directory
from lingshu.kernel import Change, Note, Rejected
from lingshu.plugins.legacy_authority import Binding, OLD, record_id, review
from lingshu.plugins.legacy_fields import protection, PROTECTION_SOURCE


def authority(**kwargs):
    """功能名：生成合成授权。适用条件：临时账户。子功能：各范围显式列举。不适用条件：认证。"""
    return dict(
        dict(
            account="site",
            revision=1,
            status="current",
            sessions={"s": "u", "t": "v"},
            public=False,
            identities=[],
            projects={"P": ["s"]},
            shares={},
            withdrawn={},
        ),
        **kwargs,
    )


class TransferAccess(unittest.TestCase):
    def setUp(self):
        """功能名：独立授权根。适用条件：合成样本。子功能：固定旧映射。不适用条件：真实用户。"""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.old = dict(zip(OLD, ("site0", "op", "own", "c", "W")))
        self.fm = dict(
            self.old,
            id="one",
            layer="knowledge",
            sensitivity="internal",
            protected=False,
        )

    def binding(self, p, scope="project:P"):
        """功能名：构造独立映射。适用条件：合成工作区。子功能：明确读者。不适用条件：自授权。"""
        return Binding.from_data(
            dict(
                old=self.old,
                account="site",
                subject="u",
                session="s",
                scope=scope,
                readers=list(p.audiences[scope]),
                stamp=p.stamp,
            )
        )

    def test_mapping_all_axes(self):
        """功能名：判定旧字段缺省。适用条件：完整表与当前凭据。
        子功能：逐项删字段、替换作用域、撤回旧号和稳定新号。不适用条件：授予写权限。
        """
        p = access.issue(self.home, authority(), expected=None)
        b = self.binding(p)
        self.assertEqual(review("knowledge", self.fm, b, p), "access_checked")
        for k in self.fm:
            bad = self.fm.copy()
            bad.pop(k)
            self.assertNotEqual(review("knowledge", bad, b, p), "access_checked")
        for bad in (
            replace(b, subject="v"),
            replace(b, account="else"),
            replace(b, stamp="a" * 64),
            replace(b, readers=frozenset({"s", "t"})),
            None,
        ):
            self.assertNotEqual(review("knowledge", self.fm, bad, p), "access_checked")
        for old in (True, 0, None, "false"):
            self.assertEqual(
                review("knowledge", dict(self.fm, protected=old), b, p),
                "protection_defer",
            )
        for layer in ("anchor", "self"):
            self.assertEqual(review(layer, self.fm, b, p), "manual_identity")
        strict = dict(self.fm, sensitivity="secret")
        self.assertEqual(review("knowledge", strict, b, p), "secret_hold")
        self.assertEqual(
            review("knowledge", dict(self.fm, sensitivity=None), b, p),
            "classification_defer",
        )
        for item in ("one", record_id("site0", "one")):
            denied = replace(p, withdrawn={b.scope: frozenset([item])})
            self.assertEqual(review("knowledge", self.fm, b, denied), "withdrawn")
        self.assertNotEqual(record_id("site0", "one"), record_id("other", "one"))

    def test_protection_is_not_a_bit(self):
        """功能名：核对旧版保护判据。适用条件：阈值、来源与独立确认。
        子功能：未显式选择旧规则时缺保护位仍不通过。不适用条件：解除已有保护。
        """
        p = access.issue(self.home, authority(), expected=None)
        b = self.binding(p)
        approved = replace(b, protection_source=PROTECTION_SOURCE)
        fm = dict(self.fm, importance=0.69)
        fm.pop("protected")
        self.assertEqual(review("knowledge", fm, b, p), "protection_defer")
        self.assertEqual(review("knowledge", fm, approved, p), "access_checked")
        fm.update(importance=0.7)
        for extra, expected in (
            ({}, "score"),
            ({"importance_source": "hint"}, "undeclared"),
            (
                {"importance_source": "hint", "importance_confirmed_by": "other"},
                "score",
            ),
            ({"importance_source": "heuristic"}, "undeclared"),
            ({"importance_source": "recalc", "importance": 0.69}, "undeclared"),
            ({"importance_source": "recalc"}, "uncertain"),
            ({"importance_source": "recalc_rollback"}, "undeclared"),
            ({"protected": False}, "score"),
            ({"immutable": True}, "explicit"),
            ({"importance": "x"}, "uncertain"),
            ({"self_state": True}, "identity"),
        ):
            node = dict(fm, **extra)
            self.assertEqual(protection(node), expected)
            self.assertEqual(
                review("knowledge", node, approved, p) == "access_checked",
                expected == "undeclared",
            )

    def test_scope_matrix(self):
        """功能名：核对密级到范围。适用条件：四种目的范围和三种可评估旧级别。
        子功能：逐格比较允许集合，单独检查自我范围主体。不适用条件：开放密钥或自我数据。
        """
        p = access.issue(
            self.home,
            authority(public=True, identities=["u", "v"], shares={"A": ["s", "t"]}),
            expected=None,
        )
        expected = {
            "public": {"public", "self:u", "project:P", "shared:A"},
            "internal": {"self:u", "project:P", "shared:A"},
            "private": {"self:u"},
            "secret": set(),
        }
        for level, allowed in expected.items():
            for scope in ("public", "self:u", "project:P", "shared:A"):
                answer = review(
                    "knowledge",
                    dict(self.fm, sensitivity=level),
                    self.binding(p, scope),
                    p,
                )
                self.assertEqual(answer == "access_checked", scope in allowed)
        self.assertEqual(
            review("knowledge", self.fm, replace(self.binding(p), scope="self:v"), p),
            "scope_defer",
        )

    def test_restart_and_permanent_retirement(self):
        """功能名：重连后核对撤权。适用条件：已登记账户。
        子功能：旧文件回退、复用会话、增员和同版冲突均拒绝。不适用条件：整体目录回滚。
        """
        p = access.issue(self.home, authority(), expected=None)
        head, stamp = self.home / access.HEAD, self.home / access.TABLE
        old = head.read_bytes(), stamp.read_bytes()
        narrowed = authority(
            revision=2,
            sessions={"s": "u", "new": "u"},
            projects={},
            withdrawn={"project:P": ["one"]},
        )
        q = access.issue(self.home, narrowed, expected=p.stamp)
        self.assertEqual(access.issue(self.home, narrowed, expected=p.stamp), q)
        now = head.read_bytes(), stamp.read_bytes()
        self.assertFalse(current(self.home, "site", "u", "new").scopes)
        for change in (
            dict(sessions={"s": "v"}),
            dict(sessions={"s": "u", "t": "v"}),
            dict(projects={"P": ["s", "new"]}),
            dict(withdrawn={}),
            dict(account="other"),
        ):
            with self.assertRaises(Rejected):
                access.issue(
                    self.home, dict(narrowed, revision=3, **change), expected=q.stamp
                )
        for i, source in enumerate((head, stamp)):
            source.write_bytes(old[i])
            with self.assertRaises(Rejected):
                current(self.home, "site", "u", "s")
            source.write_bytes(now[i])
        with self.assertRaises(Rejected):
            access.issue(self.home, dict(narrowed, public=True), expected=p.stamp)

    def test_partial_commit(self):
        """功能名：版本交接遇中断。适用条件：授权已写一半。
        子功能：读写停下，只有同一请求可补齐。不适用条件：断电保证。
        """
        p = access.issue(self.home, authority(), expected=None)
        after = authority(revision=2, projects={})
        write = access.atomic_write_text

        def interrupt(path, *args, **kwargs):
            """功能名：模拟中断。适用条件：版本落盘。子功能：阻止第二步。不适用条件：硬件故障。"""
            if path.name == access.TABLE:
                raise OSError
            write(path, *args, **kwargs)

        with (
            patch.object(access, "atomic_write_text", side_effect=interrupt),
            self.assertRaises(OSError),
        ):
            access.issue(self.home, after, expected=p.stamp)
        with self.assertRaises(Rejected):
            current(self.home, "site", "u", "s")
        with self.assertRaises(Rejected):
            access.issue(self.home, dict(after, public=True), expected=p.stamp)
        access.issue(self.home, after, expected=p.stamp)
        self.assertFalse(current(self.home, "site", "u", "s").scopes)

    def test_unissued_trial_has_no_upgrade(self):
        """功能名：分开旧试验表。适用条件：已经配置试验账户。
        子功能：不默许接管或降级。不适用条件：自动迁移旧认证。
        """
        path = self.home / access.TABLE
        original = json.dumps(authority()).encode()
        path.write_bytes(original)
        self.assertFalse(current(self.home, "site", "u", "s").issued)
        with self.assertRaises(Rejected):
            current(self.home, "site", "u", "s", require_issued=True)
        with self.assertRaises(Rejected):
            access.issue(self.home, authority(), expected=None)
        self.assertEqual(path.read_bytes(), original)

    def test_dsh_rebind_and_numbered_access(self):
        """功能名：验证受管检索和逐号读取。适用条件：两个连接共用同一版表。
        子功能：换主体、撤回、翻页、重新连接、查询历史。不适用条件：接管真实宿主。
        """
        p = access.issue(self.home, authority(), expected=None)
        scope = scope_directory(self.home, "site", "project:P")
        for folder in (directory(self.home, "s"), directory(self.home, "t"), scope):
            folder.mkdir()
            studio = session_for("create", folder)
        now = datetime(2025, 1, 1, tzinfo=timezone.utc)
        changes = tuple(
            Change(
                "add",
                note=Note(
                    f"n{i}",
                    "library",
                    "claim",
                    "例",
                    "例" + str(i),
                    "例",
                    now,
                    "source",
                ),
            )
            for i in range(7)
        )
        studio.engine().submit(
            changes, expected=studio.store.read().head, token="add", known=now
        )
        reader = ManagedChannel(self.home, "s", "site", "u", require_issued=True)
        other = ManagedChannel(self.home, "t", "site", "v", require_issued=True)
        page = reader.call("memory_read", {"query": "例"})
        ref = page["hits"][0]["id"]
        self.assertTrue(reader.call("memory_get", {"id": ref})["hits"])
        self.assertFalse(other.call("memory_get", {"id": ref})["hits"])
        with self.assertRaises(Rejected):
            ManagedChannel(self.home, "s", "site", "v", require_issued=True)
        with self.assertRaises(Rejected):
            Channel(self.home, "s")
        access.issue(self.home, authority(revision=2, projects={}), expected=p.stamp)
        with self.assertRaises(Rejected):
            reader.call("memory_next", {"cursor": page["cursor"]})
        for client in (
            reader,
            ManagedChannel(self.home, "s", "site", "u", require_issued=True),
        ):
            self.assertFalse(client.call("memory_get", {"id": ref})["hits"])
            self.assertFalse(
                client.call(
                    "memory_history",
                    dict(
                        query="例", valid_at=now.isoformat(), known_by=now.isoformat()
                    ),
                )["hits"]
            )
