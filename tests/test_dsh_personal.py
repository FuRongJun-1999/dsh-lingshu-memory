"""本机个人库模板：新会话共享获准的个人原件，不继承原会话权限。"""

import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lingshu.adapters import dsh_binding, dsh_personal
from lingshu.adapters.local_authority import LocalAuthority
from lingshu.adapters.records import Records
from lingshu.kernel.ledger import canonical
from lingshu.kernel.model import Rejected
from lingshu.record_channel import RecordChannel

SELF = "self:finn"


def row(sid, subject="finn"):
    """功能名：登记合成执行人。适用条件：临时账户。子功能：额外授予项目和私有范围作对照。不适用条件：真实用户。"""
    return dict(
        session=sid,
        subject=subject,
        subject_kind="human",
        operator="bot",
        operator_kind="ai",
        maintain=False,
        grants={
            "session:" + sid: ["write"],
            "self:" + subject: ["write"],
            "project:shared": ["write"],
        },
    )


class PersonalTests(unittest.TestCase):
    def setUp(self):
        """功能名：固定授权基线。适用条件：空库。子功能：两个主体及停用编号。不适用条件：真实账户。"""
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.home = self.root / "account"
        self.home.mkdir()
        self.file = self.root / "f.lsbind"
        self.a = LocalAuthority(
            self.home, "local", "lin", self.root / "key", mode="new"
        )
        self.rows = [row("anchor"), row("other", "kira")]
        self.a.confirm(
            self.a.preview(None, dict(rows=self.rows + [row("gone")], retire=[]))[0],
            None,
        )
        self.edit(["gone"])
        self.anchor = Records(self.home, "local", "finn", "anchor")

    def edit(self, retire=None):
        """功能名：合成改版。适用条件：当前表。子功能：通过正常签发入口替换。不适用条件：改写授权文件。"""
        stamp = self.a.state()["stamp"]
        self.a.confirm(
            self.a.preview(stamp, dict(rows=self.rows, retire=retire or []))[0], stamp
        )

    def enable(self, write=True):
        """功能名：确认模板。适用条件：仅合成持有人。子功能：固定私有文件和摘要。不适用条件：审批真实授权。"""
        stamp, table, data = dsh_personal.draft(
            self.a, "anchor", host=self.root, profile=self.root, write=write
        )
        fp = dsh_binding.create(self.file, canonical(data).encode())
        self.a.confirm(table, stamp)
        self.lease = dict(
            path=self.file,
            fingerprint=fp,
            write=write,
            until=int(time.time() * 1000) + 30000,
        )

    def connect(self, sid="fresh", scope=SELF, **delta):
        """功能名：创建受管连接。适用条件：独立现场。子功能：模拟宿主交接。不适用条件：代替真实宿主的审批。"""
        params = dict(self.lease, stamp=self.a.state()["stamp"])
        params.update(delta)
        return RecordChannel(
            self.home,
            sid,
            "local",
            "finn",
            scope,
            writable=params["write"],
            personal=params,
        )

    def test_self_only(self):
        """功能名：验证同一主体多窗口。适用条件：有写权。子功能：隔离原窗口、项目、其他主体和幂等键。不适用条件：审核提权。"""
        hidden = []
        note = dict(part="diary", title="日程", content="周二", token="same")
        for scope in ["session:anchor", "project:shared"]:
            hidden.append(
                self.anchor.submit(
                    "add", scope=scope, **dict(note, token=scope.replace(":", "-"))
                )["id"]
            )
        hidden.append(
            Records(self.home, "local", "kira", "other").submit(
                "add", scope="self:kira", **note
            )["id"]
        )
        self.enable()
        x, y = self.connect("windowA"), self.connect("windowB")
        self.assertEqual(x.store.scopes(), {SELF: ["write"]})
        for rid in hidden:
            for op in ("memory_get", "memory_history"):
                with self.assertRaises(Rejected):
                    x.call(op, dict(id=rid))
        self.assertEqual(x.call("memory_read", dict(query="日程"))["hits"], [])
        first = x.call("memory_write", note)["receipt"]
        self.assertTrue(x.call("memory_write", note)["receipt"]["duplicate"])
        self.assertNotEqual(first["id"], y.call("memory_write", note)["receipt"]["id"])
        hits = y.call("memory_read", dict(query="日程"))["hits"]
        self.assertEqual(len(hits), 2)
        self.assertTrue(all(h["verification"] == "unverified" for h in hits))
        self.assertEqual(y.call("memory_recall", dict(query="日程"))["hits"], [])
        with self.assertRaises(Rejected):
            x.store.submit("add", scope="session:windowA", **note)
        self.assertEqual(x.store.get(first["id"])["operator"], "bot")
        self.assertEqual(len(self.a.state()["rows"]), 2)

    def test_limits(self):
        """功能名：只读上限。适用条件：授权源本可写。子功能：拒绝改范围、过期、停用号与伪造改写。不适用条件：自动发证。"""
        self.enable(False)
        self.assertEqual(self.connect().store.scopes(), {SELF: []})
        for opts in [
            dict(write=True),
            dict(until=0),
            dict(until=int(time.time() * 1000) + 86400000),
            dict(stamp="wrong"),
            dict(fingerprint="wrong"),
            dict(sid="other"),
            dict(sid="anchor"),
            dict(sid="gone"),
            dict(scope="project:shared"),
            dict(scope="self:kira"),
            dict(scope="session:fresh"),
        ]:
            with self.subTest(opts=opts), self.assertRaises(Rejected):
                self.connect(**opts)
        x = self.connect()
        with self.assertRaises(Rejected):
            x.store.submit(
                "add",
                scope=SELF,
                token="new",
                part="library",
                title="样例",
                content="文字",
            )
        with (
            patch("lingshu.adapters.dsh_personal.time.monotonic", return_value=10**12),
            self.assertRaises(Rejected),
        ):
            x.store.snapshot()
        self.file.write_bytes(self.file.read_bytes() + b" ")
        with self.assertRaises(Rejected):
            x.store.snapshot()

    def test_revocation(self):
        """功能名：无关改版与模板撤销。适用条件：在线会话。子功能：拒绝旧凭据、允许重新审批、保留原登记。不适用条件：旧连接复活。"""
        self.enable()
        old = self.connect()
        self.rows.append(row("another", "x"))
        self.rows[-1]["grants"].pop("project:shared")
        self.edit()
        with self.assertRaises(Rejected):
            old.store.snapshot()
        new = self.connect()
        stamp, table, _ = dsh_personal.draft(self.a, "anchor")
        self.a.confirm(table, stamp)
        with self.assertRaises(Rejected):
            new.store.snapshot()
        with self.assertRaises(Rejected):
            self.connect()
        with self.assertRaises(Rejected):
            dsh_binding.descriptor(self.file, self.root)
        Records(self.home, "local", "finn", "anchor").snapshot()

    def test_lost_write_not_restored(self):
        """功能名：降权后重新授予。适用条件：持有人修订模板来源。子功能：拒绝旧模板复活。不适用条件：签发新模板。"""
        self.enable()
        for verbs in ([], ["write"]):
            self.rows[0]["grants"][SELF] = verbs
            self.edit()
            with self.assertRaises(Rejected):
                self.connect()

    def test_human_source(self):
        """功能名：保护审批资格。适用条件：执行人改为人类。子功能：禁止模型借人类登记接入。不适用条件：本人工作台。"""
        self.rows.append(dict(row("manual"), operator="lin", operator_kind="human"))
        self.rows[-1]["grants"].pop("project:shared")
        self.edit()
        with self.assertRaises(Rejected):
            dsh_personal.draft(self.a, "manual", host=self.root, profile=self.root)

    def test_history_opt_in(self):
        """功能名：旧会话须独立批准。适用条件：同主体的个人库。
        子功能：核对普通模板无续接、跨主体、执行人、任务和畸形短名拒绝。不适用条件：凭会话号自动批准。"""
        self.rows.append(dict(row("otherbot"), operator="otherAI"))
        self.rows.append(
            dict(row("task"), duty=dict(task="books", level="internal", role="guest"))
        )
        for r in self.rows[2:]:
            r["grants"] = {"session:" + r["session"]: [], SELF: []}
        self.edit()
        kwargs = dict(host=self.root, profile=self.root)
        stamp, table, data = dsh_personal.draft(self.a, "anchor", **kwargs)
        self.assertNotIn("history", data)
        self.assertNotIn("sources", table["governance"]["personal"]["anchor"])
        for ids in (
            [["旧件", "other"]],
            [["旧件", "otherbot"]],
            [["旧件", "task"]],
            [["旧件", "gone"]],
            [["旧件", "unknown"]],
            [["标题\n", "anchor"]],
            [["a", "anchor"], ["b", "anchor"]],
            [["a", "anchor"], ["a", "otherbot"]],
            [["无编号"]],
            "bad",
            [["甲", "a"]] * 33,
        ):
            with self.subTest(ids=ids), self.assertRaises(Rejected):
                dsh_personal.draft(self.a, "anchor", history=ids, **kwargs)
        self.assertEqual(self.a.state()["stamp"], stamp)

    def test_history_retire_source(self):
        """功能名：按来源撤权。适用条件：模板有两个已核准的来源。
        子功能：停用其一，保留个人库及另一来源，旧授权和改动的文件均失效。不适用条件：更改旧会话。"""
        old = row("old")
        old["grants"].pop("project:shared")
        self.rows.append(old)
        self.edit()
        history = [["手记", "old"], ["图书", "anchor"]]
        stamp, table, data = dsh_personal.draft(
            self.a, "anchor", host=self.root, profile=self.root, history=history
        )
        self.assertEqual(
            table["governance"]["personal"]["anchor"]["sources"], ["old", "anchor"]
        )
        fp = dsh_binding.create(self.file, canonical(data).encode())
        self.a.confirm(table, stamp)
        self.assertEqual(
            dsh_binding.descriptor(self.file, self.root)["bindingSha256"], fp
        )
        self.rows.pop()
        self.edit(["old"])
        updated, _ = dsh_personal.authority(self.home)
        self.assertEqual(
            updated["governance"]["personal"]["anchor"]["sources"], ["anchor"]
        )
        self.assertEqual(
            dsh_binding.descriptor(self.file, self.root)["bindingSha256"], fp
        )
        data["history"] = []
        self.file.write_bytes(canonical(data).encode())
        with self.assertRaises(Rejected):
            dsh_binding.descriptor(self.file, self.root)
