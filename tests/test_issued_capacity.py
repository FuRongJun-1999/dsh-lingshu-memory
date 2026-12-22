"""合成授权交接。所有目录由每个测试独立持有。"""

import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_migration_access import authority
from lingshu.adapters import issued_access as access
from lingshu.adapters.dsh_access import current
from lingshu.kernel import Rejected


def rotation(revision, count=300):
    """功能名：模拟长期换班。适用条件：合成账户。子功能：每版换新项目和会话。不适用条件：发布真实身份。"""
    sessions = {f"s{revision:03d}{i:04d}".ljust(93, "z"): "u" for i in range(count)}
    return authority(
        revision=revision,
        sessions=sessions,
        projects={f"P{revision}": list(sessions)} if count else {},
    )


class IssuedCapacity(unittest.TestCase):
    def setUp(self):
        """功能名：隔离目录。适用条件：本机。子功能：指定临时根。不适用条件：真实切换。"""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()

    def test_close_with_operators_and_maintainers(self):
        """功能名：复验带维护者与操作权的紧急停用。适用条件：已签发临时账户。
        子功能：遗漏任一项都不换版，完整停用保留撤回清单，拒绝旧会话且可重放回执。
        不适用条件：不停止真实宿主进程。
        """
        table = authority(
            rights={"project:P": {"write": ["s"], "review": ["s"], "import": ["s"]}},
            maintainers=["s"],
            withdrawn={"project:P": ["old-id"]},
        )
        first = access.issue(self.home, table, expected=None)
        stop = dict(
            table, revision=2, sessions={}, projects={}, rights={}, maintainers=[]
        )
        for key, error in (("rights", "rights"), ("maintainers", "maintenance")):
            with self.assertRaisesRegex(Rejected, error):
                access.issue(self.home, {**stop, key: table[key]}, expected=first.stamp)
            self.assertEqual(
                access.load_policy(self.home, require_issued=True).stamp, first.stamp
            )
        closed = access.issue(self.home, stop, expected=first.stamp)
        self.assertEqual(closed, access.issue(self.home, stop, expected=first.stamp))
        self.assertEqual(closed.withdrawn, first.withdrawn)
        self.assertFalse(
            closed.sessions or closed.audiences or closed.rights or closed.maintainers
        )
        for sid, user in table["sessions"].items():
            with self.assertRaises(Rejected):
                current(self.home, "site", user, sid, require_issued=True)

    def test_nineteen_policies_keep_first_ceiling(self):
        """功能名：越过原容量。适用条件：长标识。子功能：换代后停用与复用拒绝。不适用条件：无限容量。"""
        stamp = None
        for version in range(1, 20):
            p = access.issue(self.home, rotation(version), expected=stamp)
            stamp = p.stamp
            if version == 17:
                self.assertEqual(p.capacity["notice"], "upgrade_readers")
        report = access.capacity(self.home)
        self.assertTrue(report["side_file"])
        self.assertGreater(report["bytes"], 2**20)
        self.assertLess((self.home / access.HEAD).stat().st_size, 512)
        self.assertEqual(p.ceilings["project:P1"], frozenset(rotation(1)["sessions"]))
        with self.assertRaises(Rejected):
            access.issue(self.home, dict(rotation(1), revision=20), expected=stamp)
        with self.assertRaises(Rejected):
            access.issue(
                self.home,
                dict(rotation(20), projects={"P1": list(rotation(20)["sessions"])}),
                expected=stamp,
            )
        sid = next(iter(p.sessions))
        current(self.home, "site", "u", sid, require_issued=True)
        closed = access.issue(self.home, rotation(20, 0), expected=stamp)
        self.assertEqual(
            closed, access.issue(self.home, rotation(20, 0), expected=stamp)
        )
        with self.assertRaises(Rejected):
            current(self.home, "site", "u", sid, require_issued=True)
        with self.assertRaises(Rejected):
            access.issue(
                self.home, dict(rotation(19), revision=21), expected=closed.stamp
            )

    def test_withdrawal_capacity_separate_from_current_bindings(self):
        """功能名：追加大批撤回。适用条件：小型当前授权。子功能：验证不可删减。不适用条件：扩展活跃表。"""
        ids = [f"tag{i:05d}".ljust(91, "x") for i in range(12000)]
        table = authority(withdrawn={"project:P": ids})
        p = access.issue(self.home, table, expected=None)
        self.assertTrue(p.capacity["side_file"])
        q = access.issue(
            self.home,
            authority(revision=2, withdrawn={"project:P": ids + ["another"]}),
            expected=p.stamp,
        )
        self.assertEqual(len(q.withdrawn["project:P"]), 12001)
        with self.assertRaises(Rejected):
            access.issue(self.home, dict(table, revision=3), expected=q.stamp)
        with self.assertRaises(Rejected):
            access.issue(
                self.home,
                dict(rotation(3, 500), withdrawn=table["withdrawn"]),
                expected=q.stamp,
            )

    def test_corrupt_current_never_uses_previous_slot(self):
        """功能名：旁文件逐字节核验。适用条件：两个已提交版本。子功能：损坏阻断。不适用条件：静默退版。"""
        with patch.object(access, "LIMIT", 256):
            p = access.issue(self.home, authority(), expected=None)
            q = access.issue(
                self.home, authority(revision=2, projects={}), expected=p.stamp
            )
            old = (self.home / "read-access.state.1.json").read_bytes()
            target = self.home / "read-access.state.0.json"
            raw = target.read_bytes()
            for bad in (old, raw + b" ", b"{}", b""):
                target.write_bytes(bad)
                with self.assertRaises(Rejected):
                    access.capacity(self.home)
                with self.assertRaises(Rejected):
                    access.issue(self.home, authority(revision=3), expected=q.stamp)
            target.write_bytes(raw)
            self.assertEqual(q, access.load_policy(self.home, require_issued=True))

    def test_inactive_slot_recovery(self):
        """功能名：复核非当前槽损坏时的停用。适用条件：静止合成账户，有同版完整备份。
        子功能：核对发布失败后旧会话仍有效，仅复原与前版摘要相符的非当前槽，再停用。
        不适用条件：不得用旧槽覆盖当前、其他账户或未来版，不能靠容量读数确认停用。
        """
        table = authority(withdrawn={"project:P": ["old-id"]})
        update = dict(table, revision=3)
        stop = dict(update, projects={}, sessions={})
        active = self.home / "read-access.state.0.json"
        inactive = self.home / "read-access.state.1.json"
        with patch.object(access, "LIMIT", 256):
            one = access.issue(self.home, table, expected=None)
            two = access.issue(self.home, dict(table, revision=2), expected=one.stamp)
            saved = {
                f: f.read_bytes()
                for f in (
                    active,
                    inactive,
                    self.home / access.HEAD,
                    self.home / access.TABLE,
                )
            }
            self.assertEqual(hashlib.sha256(saved[active]).hexdigest(), two.stamp)
            self.assertEqual(hashlib.sha256(saved[inactive]).hexdigest(), one.stamp)
            self.assertEqual(json.loads(saved[active])["previous"], one.stamp)
            for bad, reason in (
                (saved[active], "occupied"),
                (b"{corrupt", "json"),
                (b"", "access"),
            ):
                inactive.write_bytes(bad)
                self.assertEqual(access.capacity(self.home), two.capacity)
                for request in (update, stop):
                    with self.assertRaisesRegex(Rejected, reason):
                        access.issue(self.home, request, expected=two.stamp)
                    self.assertEqual(inactive.read_bytes(), bad)
                    self.assertEqual(
                        access.load_policy(self.home, require_issued=True), two
                    )
                    current(self.home, "site", "u", "s", require_issued=True)
                    for path, data in saved.items():
                        if path != inactive:
                            self.assertEqual(path.read_bytes(), data)
            inactive.write_bytes(saved[inactive])
            self.assertEqual(access.load_policy(self.home, require_issued=True), two)
            closed = access.issue(self.home, stop, expected=two.stamp)
            self.assertEqual(closed.withdrawn, one.withdrawn)
            self.assertEqual(closed, access.issue(self.home, stop, expected=two.stamp))
            with self.assertRaises(Rejected):
                current(self.home, "site", "u", "s", require_issued=True)

    def test_interrupted_publication_and_retry(self):
        """功能名：定位三步发布。适用条件：逐次模拟中断。子功能：原请求补齐。不适用条件：断电承诺。"""
        write = access.atomic_write_text
        with patch.object(access, "LIMIT", 256):
            p = access.issue(self.home, authority(), expected=None)
            update = authority(revision=2, projects={})
            for stage in ("read-access.state.0.json", access.HEAD, access.TABLE):

                def crash(path, *args, **kwargs):
                    """功能名：故障注入。适用条件：合成试验。子功能：在指定文件写前停止。不适用条件：生产。"""
                    if path.name == stage:
                        raise OSError
                    write(path, *args, **kwargs)

                with (
                    patch.object(access, "atomic_write_text", side_effect=crash),
                    self.assertRaises(OSError),
                ):
                    access.issue(self.home, update, expected=p.stamp)
                if stage != access.TABLE:
                    self.assertEqual(access.load_policy(self.home), p)
                else:
                    with self.assertRaises(Rejected):
                        access.load_policy(self.home)
                    with self.assertRaises(Rejected):
                        access.issue(
                            self.home, dict(update, public=True), expected=p.stamp
                        )
            q = access.issue(self.home, update, expected=p.stamp)
            self.assertEqual(q.revision, 2)
            self.assertFalse(q.audiences)

    def test_headroom_keeps_emergency_stop_possible(self):
        """功能名：缩小上限测预警和保留空间。适用条件：原撤回表保持。子功能：停用全部。不适用条件：磁盘满。"""
        initial = authority(withdrawn={"project:P": ["w" + "1" * 70]})
        p = access.issue(self.home, initial, expected=None)
        with (
            patch.object(access, "TOTAL", p.issued_bytes + 96),
            patch.object(access, "RESERVE", 96),
        ):
            self.assertEqual(access.capacity(self.home)["notice"], "handover")
            with self.assertRaisesRegex(Rejected, "access_capacity"):
                access.issue(self.home, dict(initial, revision=2), expected=p.stamp)
            closed = access.issue(
                self.home,
                dict(initial, revision=2, projects={}, sessions={}),
                expected=p.stamp,
            )
            self.assertEqual(closed.withdrawn, p.withdrawn)
            self.assertFalse(closed.sessions)
            self.assertEqual(access.capacity(self.home)["ordinary_remaining"], 0)
