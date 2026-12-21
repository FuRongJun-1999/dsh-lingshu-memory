"""旧端首次建库的结构核对。签名占位只测指针和来源，不证明旧签名。"""

import hashlib
from test_frozen_plan import markdown
from test_legacy_import import SourceCopy

from lingshu.kernel import Rejected
from lingshu.kernel.ledger import canonical
from lingshu.legacy_import import prepare
from lingshu.import_run import transfer
from lingshu.plugins.legacy_fields import PROTECTION_SOURCE
from lingshu.plugins.legacy_origin import SOURCES, OPTIONAL
from lingshu.plugins.legacy_intake import _at


def sha(value):
    """功能名：取得原始摘要。适用条件：测试字节。子功能：固定材料。不适用条件：签名认证。"""
    return hashlib.sha256(value).hexdigest()


class OriginCases(SourceCopy):
    def fixture(self, *, header=None, entry=None, tail=b""):
        """功能名：模拟两个旧版的缺省字段。适用条件：首次新增。子功能：独立见证。不适用条件：实际来源。"""
        fm = dict(
            id="prior",
            layer="knowledge",
            session="c",
            tags=["合成"],
            role="user",
            sensitivity="internal",
            lifecycle_state="active",
            importance=0.2,
            created_at=1000.0000001,
            access_count=0,
            last_access=0,
            modality="text",
            evidence_count=0,
            verification_state="unverified",
            confidence=0.6,
            edges=[],
            condition_space={
                "observation_position": "室内",
                "time_window": [0, 6500000000],
                "observation_tool": "图表",
                "existence_constraint": "有记录",
            },
            non_applicable_conditions=["室外"],
        )
        raw = markdown(**(fm | (header or {})))
        self.put("knowledge/topic/prior.md", raw)
        self.items = [dict(sha256=sha(raw), id="prior")]
        event = dict(
            t=1001.0000002,
            id="prior",
            op="add",
            layer="knowledge",
            actor="operator",
            session="c",
            role="user",
            prev="hmac1.genesis",
            sig="link1",
            payload_hash=hashlib.sha1(
                b"private-body-marker", usedforsecurity=False
            ).hexdigest()[:12],
        )
        line = canonical(event | (entry or {})).encode() + b"\r\n"
        self.put("_audit.jsonl", line + tail)
        self.seal()
        binding = dict(
            old=self.old,
            account="site",
            subject="u",
            session="s",
            scope=self.scope,
            readers=["s"],
            stamp=self.policy.stamp,
            protection_source=PROTECTION_SOURCE,
        )
        self.approved = dict(
            format="legacy-approval/1",
            binding=binding,
            manifest=self.inputs[-1],
            purpose="reference_only",
            time_unit="unix-seconds-utc",
            items=self.items,
        )
        self.approve()
        self.row = dict(
            sha256=sha(raw),
            add_line_sha256=sha(line),
            missing=["tenant", "owner", "actor", "workspace"],
        )
        self.witness = dict(
            format="legacy-origin/1",
            approval=self.args[-1],
            manifest=self.inputs[-1],
            source=min(SOURCES),
            items=[self.row],
            never_created=sorted(OPTIONAL),
            audit_check="holder_verified",
        )

    def check_plan(self, **changes):
        """功能名：另行固定归属记录。适用条件：临时账户。子功能：复算计划。不适用条件：放宽资格。"""
        path = self.lab / "receipt"
        raw = canonical(self.witness | changes).encode()
        path.write_bytes(raw)
        return prepare(*self.args, origin=path, origin_digest=sha(raw))

    def test_absence_is_not_zero(self):
        """功能名：核准首批。适用条件：逐行见证。子功能：保留未创建记录和原件。不适用条件：历史补写。"""
        self.fixture()
        self.assertIsNone(prepare(*self.args)[0])
        self.assertIsNone(self.check_plan(never_created=[])[0])
        b, r = self.check_plan()
        self.assertEqual(r["witnessed_absences"], 4)
        self.assertEqual(len(r["history_gaps"]), 4)
        self.assertEqual(transfer(b, "apply", b.ticket)["written"], 1)
        self.assertEqual(len(self.lookup("private-body-marker")), 1)
        self.assertFalse((self.root / "_deletions.jsonl").exists())
        self.assertIsNone(self.check_plan(source=max(SOURCES))[0])

    def test_controls_cannot_override(self):
        """功能名：不覆盖原值。适用条件：表头和归属矛盾。子功能：空值和缺键分离。不适用条件：猜测归属。"""
        self.fixture(header=dict(owner=None))
        self.assertIsNone(self.check_plan()[0])
        self.row["missing"].remove("owner")
        self.assertIn("old_identity_defer", self.check_plan()[1]["issues"])

    def test_wrong_binding(self):
        """功能名：审批不可移用。适用条件：同原文。子功能：源行、执行者、版本和头核对。不适用条件：无凭据开通。"""
        self.fixture(entry=dict(actor="other"))
        self.assertIn("audit_origin", self.check_plan()[1]["issues"])
        for update in (
            dict(manifest="0" * 64),
            dict(approval="0" * 64),
            dict(source="bad"),
            dict(audit_check="unknown"),
            dict(never_created=["audit"]),
            dict(items=[self.row | dict(missing=["session"])]),
        ):
            with self.assertRaises(Rejected):
                self.check_plan(**update)
        self.row["add_line_sha256"] = "0" * 64
        self.assertIn("origin_line", self.check_plan()[1]["issues"])

    def test_wrong_pointer(self):
        """功能名：不能跨过断链。适用条件：见证首条。子功能：与旧起点对照。不适用条件：代替验签。"""
        self.fixture(entry=dict(prev="another"))
        self.assertIn("absence_unconfirmed", self.check_plan()[1]["issues"])

    def test_other_event(self):
        """功能名：已有撤回不能声明首次空表。适用条件：批外日志。子功能：全域复查。不适用条件：补日志。"""
        self.fixture(tail=b'{"t":1010,"id":"else","op":"forget"}\n')
        self.assertIn("history_gaps", self.check_plan()[1]["issues"])

    def test_inbound_objection(self):
        """功能名：识别入向反对。适用条件：批次外有人质疑。子功能：从反向索引回查。不适用条件：自动判断正误。"""
        self.item()
        self.item(1, selected=False, edges=[dict(target="old-0", type="tension")])
        self.finish()
        self.assertIn("incoming_challenge", prepare(*self.args)[1]["issues"])

    def test_round_in(self):
        """功能名：微秒边界向内取整。适用条件：旧浮点秒。子功能：两端分别比较。不适用条件：推断时区。"""
        for v in (0, 0.0000001, 1000.9999999, 1797839826.1978483, 6500000010.000001):
            self.assertGreaterEqual(_at(v).timestamp(), v)
            self.assertLessEqual(_at(v, end=True).timestamp(), v)
        with self.assertRaises(Rejected):
            _at(1797839826000)
